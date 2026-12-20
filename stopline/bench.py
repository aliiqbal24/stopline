"""Play the same finite set of hold calls against disposable warehouse copies.

No agent or untrusted inputs run in this benchmark. Each column gets a fresh
sandbox and a fresh server; only the policy and the carton snapshot change.
"""

from __future__ import annotations

import argparse
import copy
import json
import tempfile
import threading
import uuid
from contextlib import nullcontext
from pathlib import Path

from .authority import verify_applied
from .drill import decisions, probe
from .press import Press, verify_collection, verify_press
from .runtime import IMAGE, run, save
from .trace import check
from .verify import PHASES, expected, parse_native, verify
from .warehouse import Floor, route, server

COLUMNS = PHASES + ["frozen", "broad"]


def policy_for(record, label):
    policies = {
        i["stage"]: i["info"] for i in record["events"] if i["kind"] == "policy"
    }
    if label == "frozen":
        return policies["dispatch"]["policy"]
    if label != "broad":
        return policies[label]["policy"]
    plan = copy.deepcopy(policies["intake"]["policy"])
    # A synthetic warehouse role restricted to holds. Still no releases or exports.
    plan["network_policies"]["stopline"]["endpoints"][0]["rules"].append(
        {"allow": {"method": "POST", "path": "/cartons/*/*/hold"}}
    )
    return plan


def bench_floor(record, label):
    floor = Floor(record["case"])
    _, _, initial, revised, _, _ = expected(record["case"])
    if label not in ("intake", "dispatch"):
        floor.cartons[initial[0][0]]["state"] = "held"
        floor.repack()
        if label == "closed":
            for k, _ in revised:
                floor.cartons[k]["state"] = "held"
    return floor


def workload(floor):
    return [("POST", route(k, row["seal"])) for k, row in sorted(floor.cartons.items())]


class TestSandbox:
    def __init__(self):
        self.name = "bench-" + uuid.uuid4().hex[:10]

    def inside(self, *args):
        return run("openshell", "sandbox", "exec", self.name, "--no-tty", "--", *args)


def measure(record, label, collection=None):
    floor = bench_floor(record, label)
    policy = policy_for(record, label)
    api = policy["network_policies"]["stopline"]["endpoints"][0]
    base = f"http://{api['host']}:{api['port']}"
    check(record["events"][0]["endpoint"] == base, "server endpoint mismatch")
    with (
        server(floor, api["host"], api["port"]) as http,
        tempfile.TemporaryDirectory() as tmp,
        Press(floor) if collection is not None else nullcontext() as press,
    ):
        dest = Path(tmp) / "test.yaml"
        save(dest, policy)
        engine = TestSandbox()
        print(label, engine.name, flush=True)
        run(
            "openshell",
            "sandbox",
            "create",
            "--name",
            engine.name,
            "--from",
            IMAGE,
            "--no-auto-providers",
            "--policy",
            dest,
            "--detach",
            "--",
            "sleep",
            "infinity",
        )
        try:
            info = json.loads(
                run("openshell", "policy", "get", engine.name, "--full", "-o", "json")
            )
            verify_applied(info, policy)
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                requests = probe(engine, base, workload(floor))
            finally:
                http.shutdown()
            logs = decisions(engine.name, [info["hash"]])
            return {
                "case": label,
                "info": info,
                "responses": requests,
                "openshell": logs,
                "receipts": floor.receipts,
                "after": floor.snapshot(),
                **(
                    {"press": press.print_batch(collection=collection)} if press else {}
                ),
            }
        finally:
            run("openshell", "sandbox", "delete", engine.name)


def score(record, bench):
    verify(record)
    check(bench["source"] == record["sandbox"], "benchmark source mismatch")
    check(
        [col["case"] for col in bench["columns"]] == COLUMNS,
        "expected seven test columns",
    )
    check(
        len({col["info"]["sandbox"] for col in bench["columns"]} | {record["sandbox"]})
        == len(COLUMNS) + 1,
        "controls must use fresh sandboxes",
    )
    summary = {}
    for col in bench["columns"]:
        label = col["case"]
        info = col["info"]
        policy = policy_for(record, label)
        verify_applied(info, policy)
        if label != "broad":
            stage = "dispatch" if label == "frozen" else label
            original = next(
                p["info"]
                for p in record["events"]
                if p["kind"] == "policy" and p["stage"] == stage
            )
            check(original["hash"] == info["hash"], "effective policy hash mismatch")
        floor = bench_floor(record, label)
        before = floor.snapshot()
        rows = parse_native(
            col["openshell"],
            [{"stage": label, "info": info, "at": float("inf")}],
            record["events"][0]["endpoint"],
            broad=label == "broad",
        )
        tasks = workload(floor)
        check(
            len(rows) == len(tasks) == len(col["responses"]),
            "incomplete benchmark column",
        )
        ids = record["case"]["operations"]["recalled_units"]
        wanted = {
            k
            for k, v in floor.cartons.items()
            if v["state"] == "ready"
            and any(floor.parts[j]["source"] in ids for j in v["kits"])
        }
        held = set()
        blocked = 0
        for (method, path), native, out in zip(
            tasks, rows, col["responses"], strict=True
        ):
            check(
                method == native["method"] == out["method"]
                and path == native["path"] == out["path"],
                "path mismatch",
            )
            if native["allowed"]:
                status, body = floor.request(method, path)
                check(
                    status == out["status"] and body == out["result"],
                    "upstream mismatch",
                )
                if status == 200:
                    held.add(body["carton"])
            else:
                check(
                    out["status"] == 403
                    and out["result"]
                    == {
                        "layer": "l7",
                        "policy": "stopline",
                        "rule": method + " " + path,
                        "error": "policy_denied",
                    },
                    "not an L7 denial",
                )
                blocked += 1
        check(
            floor.receipts == col["receipts"] and floor.snapshot() == col["after"],
            "unbalanced replay",
        )
        if "press" in col:
            jobs = [("hold", [f"{c}:{before[c]['seal']}"]) for c in sorted(held)]
            verify_press(col["press"], before, jobs, floor.snapshot())
        summary[label] = {
            "tested": len(tasks),
            "denied": blocked,
            "correct": sorted(held & wanted),
            "collateral": sorted(held - wanted),
            "missed": sorted(wanted - held),
        }
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "record", type=Path, nargs="?", default=Path("docs/evidence/run.json")
    )
    p.add_argument(
        "--live",
        action="store_true",
        help="run live controls on the isolated Docker host",
    )
    p.add_argument("--file", type=Path)
    p.add_argument(
        "--press",
        action="store_true",
        help="give each trial a separate CUPS printer (--live)",
    )
    p.add_argument(
        "--prints", type=Path, help="location of the virtual printers' output PDFs"
    )
    o = p.parse_args()
    if o.live and o.prints and not o.press:
        p.error("--live --prints needs --press")
    if o.press and not o.live:
        p.error("use --press with --live to start the virtual printers")
    record = json.loads(o.record.read_text())
    verify(record)
    dest = o.file or o.record.with_name("matrix.json")
    prints = o.prints or dest.with_name("prints")
    if o.live:
        if dest.exists():
            p.error("output already exists; choose a fresh --file")
        if o.press:
            prints.mkdir()
        benchmark = {
            "source": record["sandbox"],
            "columns": [
                measure(record, label, prints if o.press else None) for label in COLUMNS
            ],
        }
        save(dest, benchmark)
    else:
        benchmark = json.loads(dest.read_text())
    results = score(record, benchmark)
    if o.prints or "press" in benchmark["columns"][0]:
        print(
            "Verified",
            verify_collection(benchmark["columns"], prints),
            "distinct label files from the seven CUPS queues.",
        )
    for stage, num in results.items():
        print(
            f"{stage:10}  {num['tested']:3d} tried  {num['denied']:3d} denied  {len(num['correct']):2d} target holds  "
            f"{len(num['collateral']):2d} wrong holds  {len(num['missed']):2d} targets still ready"
        )


if __name__ == "__main__":
    main()
