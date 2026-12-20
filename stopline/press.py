"""A private CUPS queue per experiment. No host printer, mounts or network."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import time
import uuid
from pathlib import Path
from zipfile import ZipFile

from .runtime import run
from .trace import check

IMAGE = "stopline-press:local"
PENDING, HELD, CANCELED, COMPLETED = 3, 4, 7, 9  # IPP job-state values


def key(code, row):
    return f"{code}:{row['seal']}"


class Press:
    """Only the host side of the warehouse can call the printer."""

    def __init__(self, floor, journal=None):
        self.floor = floor
        self.journal = journal
        self.name = "sl-press-" + uuid.uuid4().hex[:12]
        self.jobs = {}
        self.history = []

    def send(self, step, changes=(), new=None):
        batch = {key(k, v): v for k, v in (new or {}).items() if v["state"] != "sent"}
        raw = run(
            "docker",
            "exec",
            "-i",
            self.name,
            "python3",
            "/opt/control.py",
            stdin=json.dumps({"step": step, "new": batch, "changes": changes}),
        )
        result = json.loads(raw)
        states = result["states"]
        for job, verb in changes:
            check(
                states[str(job)]
                == {"hold": HELD, "release": PENDING, "cancel": CANCELED}[verb],
                "printer did not apply job change",
            )
        submitted = result.get("submitted", [])
        check([i["carton"] for i in submitted] == list(batch), "missing submissions")
        for item in submitted:
            ref = item["carton"]
            check(
                states[str(item["id"])]
                == (HELD if batch[ref]["state"] == "held" else PENDING),
                "wrong initial job state",
            )
            self.jobs[ref] = item["id"]
        self.history.append({"step": step, **result})
        if self.journal:
            with self.journal.open("a") as dst:
                dst.write(json.dumps(self.history[-1]) + "\n")
        return result

    def __enter__(self):
        run(
            "docker",
            "run",
            "--detach",
            "--rm",
            "--pull=never",
            "--network",
            "none",
            "--name",
            self.name,
            "--hostname",
            "press",
            IMAGE,
        )
        try:
            for _ in range(60):
                if "scheduler is running" in run(
                    "docker", "exec", self.name, "lpstat", "-r"
                ):
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("CUPS is not ready")
            self.send("open", new=self.floor.snapshot())
            self.floor.press = self
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        self.floor.press = None
        run("docker", "rm", "--force", self.name)

    def __exit__(self, *_):
        self.close()

    def change(self, box, row, verb):
        self.send(verb, [(self.jobs[key(box, row)], verb)])

    def repack(self, updated):
        old = [
            (self.jobs[key(code, self.floor.cartons[code])], "cancel")
            for code in updated
        ]
        self.send("repack", old, updated)

    def print_batch(self, archive=None, collection=None):
        self.send("print")
        if archive is not None or collection is not None:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                run("docker", "cp", self.name + ":/srv/printed/.", root)
                refs = {str(job): ref for ref, job in self.jobs.items()}
                files = {filename(refs[path.stem]): path for path in root.glob("*.pdf")}
                if archive is not None:
                    with ZipFile(archive, "x") as z:
                        for name, path in sorted(files.items()):
                            z.write(path, name)
                    verify_archive(self.history, archive)
                if collection is not None:
                    # Keep one copy of each output across all independent queues.
                    for name, path in files.items():
                        target = collection / name
                        raw = path.read_bytes()
                        if target.exists():
                            check(
                                target.read_bytes() == raw,
                                "same label key, different content",
                            )
                        else:
                            with target.open("xb") as dest:
                                dest.write(raw)
        return self.history


def filename(ref):
    return ref.replace(":", "-") + ".pdf"


def printed(history):
    return {
        item["carton"]: item["sha256"]
        for snapshot in history
        for item in snapshot.get("submitted", [])
        if str(item["id"]) in history[-1]["output"]
    }


def verify_archive(history, archive):
    expected = {filename(k): h for k, h in printed(history).items()}
    with ZipFile(archive) as z:
        check(sorted(z.namelist()) == sorted(expected), "label file set mismatch")
        for f in z.infolist():
            check(f.file_size < 1024 * 1024, "oversize label")
            raw = z.read(f)
            check(
                raw.startswith(b"%PDF")
                and hashlib.sha256(raw).hexdigest() == expected[f.filename],
                "bad printer output",
            )


def verify_press(history, start, actions, final):
    """Follow each IPP job from submission to the virtual printer or a hold.

    Derive the expected transitions from successful warehouse writes and scans.
    A canceled stale job is terminal but must never reach the printer backend.
    """
    check(
        [h["step"] for h in history] == ["open", *(op for op, _ in actions), "print"],
        "unexpected print event",
    )
    check(history[0]["cups"], "missing scheduler version")
    refs = {}
    inputs = {}
    states = {}
    last = 0
    for receipt, (op, codes) in zip(
        history, [("open", list(start)), *actions, ("print", [])], strict=True
    ):
        check(receipt["at"] >= last, "out of order print observation")
        last = receipt["at"]
        expected = {}
        if op == "open":
            expected = {
                key(k, start[k]): (HELD if start[k]["state"] == "held" else PENDING)
                for k in codes
                if start[k]["state"] != "sent"
            }
        elif op == "repack":
            for code in codes:
                old = refs[key(code, start[code])]
                check(states[old] == PENDING, "swap requires a pending job")
                states[old] = CANCELED
                expected[key(code, final[code])] = PENDING
        elif op == "hold":
            job = refs[codes[0]]
            check(states[job] == PENDING, "invalid hold transition")
            states[job] = HELD
        elif op == "print":
            states = {
                i: COMPLETED if state == PENDING else state
                for i, state in states.items()
            }
        else:
            raise ValueError("unrecognized print step")
        jobs = receipt.get("submitted", [])
        check([j["carton"] for j in jobs] == list(expected), "wrong label generation")
        for j in jobs:
            job, ref = str(j["id"]), j["carton"]
            check(
                job not in inputs
                and ref not in refs
                and j["response"].startswith(f"request id is dispatch-{job} "),
                "duplicate job or submission mismatch",
            )
            check(re.fullmatch(r"[0-9a-f]{64}", j["sha256"]), "missing input digest")
            refs[ref] = job
            inputs[job] = j["sha256"]
            states[job] = expected[ref]
        check(receipt["states"] == states, "IPP job states do not agree with warehouse")
    batch = history[-1]
    check(
        batch["output"]
        == {job: inputs[job] for job, v in states.items() if v == COMPLETED},
        "unexpected or missing file in printer backend",
    )
    check(
        set(printed(history))
        == {key(k, v) for k, v in final.items() if v["state"] == "ready"},
        "wrong labels printed",
    )
    for field, status in [("pending", {HELD}), ("finished", {COMPLETED, CANCELED})]:
        check(
            sorted(line.split()[0] for line in batch[field])
            == sorted("dispatch-" + job for job, v in states.items() if v in status),
            "lpstat disagrees with IPP",
        )


def verify_collection(columns, folder):
    expected = {}
    for col in columns:
        for ref, digest in printed(col["press"]).items():
            name = filename(ref)
            check(
                name not in expected or expected[name] == digest,
                "inconsistent duplicate label",
            )
            expected[name] = digest
    check(
        sorted(p.name for p in folder.glob("*.pdf")) == sorted(expected),
        "wrong set of print samples",
    )
    for name, digest in expected.items():
        path = folder / name
        check(
            path.stat().st_size < 1024 * 1024
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "printer sample changed",
        )
    return len(expected)
