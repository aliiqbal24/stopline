"""Read-only observer for a local one-prompt shift.

    python3 -u -m stopline.drill --one-turn --press ... |
      python3 -m stopline.follow >docs/desk/live.ndjson

It never calls the warehouse or changes policy. It reads the private journals,
polls OpenShell's own logs and cross-checks the results on exit. Only a small
projection is sent to the display. Keep the normal CLI output on stderr.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
from pathlib import Path
from subprocess import TimeoutExpired

from .press import verify_archive
from .runtime import run
from .shift import ASSIGNMENT
from .trace import check
from .verify import HEADER, HTTP, verify

NAME = re.compile(r"oc-[a-z0-9-]{6,60}")


def emit(kind, **fields):
    print(json.dumps({"t": round(time.time(), 3), "kind": kind, **fields}), flush=True)


def read_journal(path):
    if not path.exists():
        return []
    # Ignore an in-progress final line until its newline arrives.
    return [json.loads(line) for line in path.read_bytes().split(b"\n")[:-1]]


def workspace(first):
    text = first.rstrip().removeprefix("Private run directory ")
    path = Path(text)
    check(
        first.startswith("Private run directory ")
        and path.parent == Path.home() / ".stopline"
        and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}", path.name)
        and path.is_dir()
        and not path.parent.is_symlink()
        and not path.is_symlink(),
        "pipe the output of a new Stopline drill into this command",
    )
    return path


class Observer:
    def __init__(self, work, publish=emit):
        self.publish = publish
        self.work = work
        self.sandbox = None
        self.start = None
        self.events = []
        self.press = []
        self.native = []
        self.names = {}
        self.last_poll = 0

    def printer(self, record):
        for job in record.get("submitted", []):
            self.names[str(job["id"])] = job["carton"]
        jobs = [[self.names[k], int(k), state] for k, state in record["states"].items()]
        self.publish(
            "printer",
            at=record["at"],
            step=record["step"],
            jobs=jobs,
            printed=len(record.get("output", {})),
        )

    def event(self, event):
        kind, at = event["kind"], event["at"]
        if kind == "start":
            self.start = event
            self.publish(
                "floor",
                at=at,
                boxes={k: v["state"] for k, v in event["cartons"].items()},
            )
        elif kind == "prompt":
            check(event["prompt"] == ASSIGNMENT, "use --one-turn")
            self.publish("assignment", at=at, text=ASSIGNMENT)
        elif kind == "policy":
            info = event["info"]
            name = info["sandbox"]
            check(NAME.fullmatch(name) and self.sandbox in (None, name), "bad sandbox")
            self.sandbox = name
            rules = info["policy"]["network_policies"]["stopline"]["endpoints"][0][
                "rules"
            ]
            self.publish(
                "policy",
                at=at,
                sandbox=name,
                stage=event["stage"],
                version=info["active_version"],
                hash=info["hash"],
                writes=[
                    r["allow"]["path"] for r in rules if r["allow"]["method"] == "POST"
                ],
            )
        elif kind == "scan":
            self.publish(
                "scan",
                at=at,
                kit=event["kit"],
                origin=event["origin"],
                to=event["destination"],
                seal=event["destination_seal"],
            )
        elif kind == "proposal":
            # Never put arbitrary plan text into the display stream.
            plan = event["plan"]
            if isinstance(plan, dict) and isinstance(plan.get("holds"), list):
                refs = [
                    v
                    for v in plan["holds"]
                    if isinstance(v, str)
                    and re.fullmatch(r"[A-Z][0-9]{2}:[1-9][0-9]*", v)
                ]
                self.publish("proposal", at=at, holds=refs)
        elif kind == "reject":
            self.publish("reject", at=at)
        elif kind == "reply":
            self.publish("reply", at=at, calls=event["tools"]["calls"])
        elif kind == "receipt":
            self.publish(
                "receipt",
                at=at,
                seq=event["seq"],
                method=event["method"],
                path=event["path"],
                status=event["status"],
            )
        elif kind == "finish":
            self.publish("audit", at=at, review=event["escalate"])

    def decisions(self, lines):
        # Raw, contiguous part of each OCSF line, up to the end of the policy field.
        rows = []
        for line in lines:
            header = HEADER.match(line)
            if header and HTTP.match(line, header.end()):
                rows.append(line)
        check(rows[: len(self.native)] == self.native, "OpenShell log prefix changed")
        for line in rows[len(self.native) :]:
            head = HEADER.match(line)
            d = HTTP.match(line, head.end())
            endpoint = self.start["endpoint"]
            check(d[4].startswith(endpoint + "/"), "unexpected endpoint")
            self.publish(
                "decision",
                at=float(head[1]),
                allowed=d[2] == "ALLOWED",
                method=d[3],
                path=d[4][len(endpoint) :],
                line=line[head.end() :].split(" [http_event_kind:")[0],
            )
            self.native.append(line)

    def observe(self):
        arrivals = read_journal(self.work / "events.ndjson")
        jobs = read_journal(self.work / "printer.ndjson")
        check(
            arrivals[: len(self.events)] == self.events
            and jobs[: len(self.press)] == self.press,
            "a local journal changed under the observer",
        )
        changes = [(e["at"], self.event, e) for e in arrivals[len(self.events) :]]
        changes.extend((p["at"], self.printer, p) for p in jobs[len(self.press) :])
        for _, forward, record in sorted(changes, key=lambda x: x[0]):
            forward(record)
        self.events = arrivals
        self.press = jobs
        if (
            self.sandbox
            and not (self.work / "run.json").exists()
            and time.monotonic() - self.last_poll > 0.65
        ):
            self.last_poll = time.monotonic()
            try:
                raw = run(
                    "openshell",
                    "logs",
                    self.sandbox,
                    "--source",
                    "sandbox",
                    "-n",
                    "5000",
                    timeout=4,
                )
            except (RuntimeError, TimeoutExpired):
                # The final poll may race a successful shutdown. Finish from
                # the reconciled export, checking every previously seen row.
                return
            if raw.strip():
                self.decisions(raw.splitlines())

    def finish(self):
        self.observe()
        data = json.loads((self.work / "run.json").read_text())
        rows = verify(data)
        verify_archive(data["press"], self.work / "labels.zip")
        check(
            data["mode"] == "one-turn" and self.sandbox == data["sandbox"],
            "different run",
        )
        check(
            data["events"] == self.events and data["press"] == self.press,
            "journals changed",
        )
        self.decisions(data["openshell"])
        check(len(rows) == len(self.native), "incomplete proxy feed")
        self.publish(
            "verified",
            requests=len(rows),
            receipts=sum(r["allowed"] for r in rows),
            followup=data["followup"],
            calls=len(data["calls"]),
        )


def main():
    first = sys.stdin.readline()
    sys.stderr.write(first)
    work = workspace(first)
    emit("open")
    done = threading.Event()

    errors = []

    def relay_console():
        began = time.monotonic()
        with (work / "console.ndjson").open("x") as dst:
            print(json.dumps([0, first.rstrip()]), file=dst)
            for row in sys.stdin:
                print(row.rstrip(), file=sys.stderr, flush=True)
                print(
                    json.dumps([round(time.monotonic() - began, 3), row.rstrip()]),
                    file=dst,
                    flush=True,
                )

    def tee():
        try:
            relay_console()
        except (OSError, ValueError) as error:
            errors.append(error)
            # Continue to drain the producer if the local transcript failed.
            for _ in sys.stdin:
                pass
        finally:
            done.set()

    relay = threading.Thread(target=tee, daemon=True)
    relay.start()
    monitor = Observer(work)
    try:
        while not done.wait(0.15):
            monitor.observe()
        if errors:
            raise errors[0]
        if not (work / "run.json").is_file():
            emit("stop")
            raise SystemExit(
                "The drill ended without a run record. See its error above."
            )
        monitor.finish()
    except Exception:
        emit("stop")
        # Keep draining the CLI even if only the observer encounters a fault.
        relay.join()
        raise


if __name__ == "__main__":
    main()
