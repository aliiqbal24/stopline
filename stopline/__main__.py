"""Read the bundled records and recheck Stopline end to end, offline."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from zipfile import BadZipFile

from .bench import score
from .changes import receipts as policy_receipts
from .follow import Observer
from .press import printed, verify_archive, verify_collection
from .trace import check
from .verify import verify

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"

# Mode, evidence path, scenario. The earlier guided overflow run predates
# the printer, so it has warehouse history but no PDF archive.
RUNS = (
    ("Film", "run.json", "night-shift"),
    ("Uncut", "continuous/run.json", "night-shift"),
    ("One turn", "one-turn/run.json", "night-shift"),
    ("Guided repeat", "replication/guided/run.json", "night-shift"),
    ("One turn repeat", "replication/one-turn/run.json", "night-shift"),
    ("Second case", "overflow.json", "overflow"),
    ("Second one turn", "overflow-one-turn/run.json", "overflow"),
)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_feed(run, rows, path):
    """Reconstruct the display from its three independently arriving streams.

    Only the observer knows the exact poll timing. Check monotonic display
    time, source order and payloads, without claiming to authenticate timing.
    The caller has already verified the run and label files.
    """
    raw = path.read_bytes()
    check(raw.endswith(b"\n"), "truncated display feed")
    actual = [json.loads(line) for line in raw.splitlines()]
    last = 0
    for e in actual:
        now = e.pop("t")
        check(
            math.isfinite(now) and last <= now and e.get("at", now) <= now + 0.001,
            "inconsistent observation time",
        )
        last = now
    check(
        len(actual) > 2
        and actual[0] == {"kind": "open"}
        and actual[-1]
        == {
            "kind": "verified",
            "requests": len(rows),
            "receipts": sum(r["allowed"] for r in rows),
            "followup": run["followup"],
            "calls": len(run["calls"]),
        },
        "bad recording endpoints",
    )
    expected = []

    def record(kind, **fields):
        expected.append({"kind": kind, **fields})

    # Use only the pure projection functions. Do not launch any subprocess.
    projection = Observer(None, record)
    for event in run["events"]:
        projection.event(event)
    for step in run["press"]:
        projection.printer(step)
    projection.decisions(run["openshell"])

    def split(events):
        streams = {"printer": [], "decision": [], "controller": []}
        for e in events:
            streams.get(e["kind"], streams["controller"]).append(e)
        return streams

    check(split(actual[1:-1]) == split(expected), "display differs from source records")


def audit(folder, log=print):
    log("STOPLINE   /   Offline check of published records\n")
    log("Run               Tools   OpenShell   Denied   Receipts   PDFs")
    seen = set()
    results = {}
    cases = {}
    for name, path, scenario in RUNS:
        source = folder / path
        run = load(source)
        check(run["case"] == load(ROOT / "cases" / (scenario + ".json")), "wrong case")
        rows = verify(run)
        check(run["sandbox"] not in seen, "reused sandbox")
        seen.add(run["sandbox"])
        cases[path] = run
        count = "–"
        if path != "overflow.json":
            verify_archive(run["press"], source.with_name("labels.zip"))
            files = printed(run["press"])
            count = str(len(files))
            batch = (files, run["followup"])
            check(
                results.setdefault(scenario, batch) == batch,
                "different print results or follow-up",
            )
        if path == "continuous/run.json":
            check(run.get("mode") == "one-turn", "uncut shift must be one turn")
            verify_feed(run, rows, source.with_name("feed.ndjson"))
        if path in ("run.json", "continuous/run.json"):
            check(
                policy_receipts(run) == load(source.with_name("changes.json")),
                "policy change receipt mismatch",
            )
        receipts = sum(row["allowed"] for row in rows)
        log(
            f"{name:16} {len(run['calls']):6} {len(rows):11} {len(rows) - receipts:8} {receipts:10} {count:>6}"
        )
    check(
        cases["overflow.json"]["followup"] == results["overflow"][1],
        "follow-up changed",
    )
    log("\nThe film and uncut runs agree on every PDF and kit to escalate.")
    log("The dispatch display matches the journals and OpenShell decisions.")
    log("Policy receipts match the two filmed runs.")
    matrix = load(folder / "matrix.json")
    totals = score(cases["run.json"], matrix)
    columns = matrix["columns"]
    trials = {c["case"]: c for c in columns}
    for col in columns:
        name = col["info"]["sandbox"]
        check(name not in seen, "trial reused a sandbox")
        seen.add(name)
    n = verify_collection(columns, folder / "prints")
    check(
        printed(trials["reroute"]["press"]) == results["night-shift"][0],
        "the updated trial and film disagree",
    )
    count = sum(c["tested"] for c in totals.values())
    log(
        f"\n{count} recorded hold attempts in {len(columns)} test queues   /   {n} distinct PDFs"
    )
    log("After the move    Wrong holds   Missed targets    Printed")
    for label, key in (
        ("Blanket", "broad"),
        ("Frozen", "frozen"),
        ("Updated", "reroute"),
    ):
        item = totals[key]
        jobs = trials[key]["press"]
        log(
            f"{label:15} {len(item['collateral']):13} {len(item['missed']):16} {len(printed(jobs)):10}"
        )
    log("\nPASS   Records are consistent. Reproduce a live run to check provenance.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--folder",
        type=Path,
        default=EVIDENCE,
        help="copy of the full evidence directory",
    )
    try:
        audit(p.parse_args().folder)
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        RuntimeError,
        BadZipFile,
    ) as err:
        p.exit(1, f"\nSTOP   Could not verify the records. {err}\n")


if __name__ == "__main__":
    main()
