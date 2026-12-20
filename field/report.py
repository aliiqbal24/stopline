"""Audit the predeclared series offline. Optional --scan reads each delivered PDF."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from stopline.press import filename, printed, verify_archive
from stopline.scan import TOOLS, decode, reconcile
from stopline.shift import ASSIGNMENT
from stopline.trace import check
from stopline.verify import verify
from stopline.warehouse import Floor

from .generate import generate
from .pairs import schedule
from .stops import check_stop

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Outcome:
    number: str
    seconds: float
    rejected: int
    labels: int | None
    sandbox: str
    stage: str
    found_bulletin: bool


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_labels(data, floor, path, scan):
    """Check actual files before optionally invoking the two PDF readers."""
    history = data["press"]
    verify_archive(history, path)
    labels = printed(history)
    inventory = data["events"][-1]["cartons"]
    bulletin = floor.case["bulletin"]
    affected = {
        serial
        for serial, part in floor.parts.items()
        if all(part[k] == bulletin[k] for k in ("component", "lot"))
    }
    with ZipFile(path) as z:
        for ref in sorted(labels):
            box = inventory[ref.split(":")[0]]
            serials = box["kits"]
            if scan:
                serials = reconcile(ref, box, *decode(z.read(filename(ref))))
            check(not affected.intersection(serials), f"recalled serial on {ref}")
    return len(labels)


def evaluate(folder, attempt, case, *, scan=False):
    ok = attempt["exit_code"] == 0
    name = "run.json" if ok else "stopped.json"
    archive = folder / "labels.zip"
    check(
        {p.name for p in folder.iterdir()} == ({name, archive.name} if ok else {name}),
        "files differ from exit status",
    )
    data = read(folder / name)
    check(data["case"] == case, "input mismatch")
    events = data["events"]
    prompts = [e for e in events if e["kind"] == "prompt"]
    check(
        len(prompts) == 1
        and prompts[0]["turn"] == "shift"
        and prompts[0]["prompt"] == ASSIGNMENT,
        "expected one assignment",
    )
    begin, end = attempt["started"], attempt["ended"]
    for stream in (events, data["press"]):
        last = begin
        for row in stream:
            check(last <= row["at"] <= end, "record outside attempt or out of order")
            last = row["at"]
    sandbox = next(e["info"]["sandbox"] for e in events if e["kind"] == "policy")
    floor = Floor(case)
    labels = None
    if ok:
        check(data["mode"] == "one-turn", "unexpected mode")
        verify(data)
        labels = check_labels(data, floor, archive, scan)
    else:
        check_stop(data, floor)
    return Outcome(
        attempt["number"],
        end - begin,
        sum(e["kind"] == "reject" for e in events),
        labels,
        sandbox,
        next(e["stage"] for e in reversed(events) if e["kind"] == "policy"),
        any(
            e["kind"] == "receipt"
            and e["method"] == "GET"
            and e["path"] == "/bulletins/" + case["bulletin"]["id"]
            and e["status"] == 200
            for e in events
        ),
    )


def audit(root=ROOT, *, scan=False, paired=False):
    names = (
        [f"{i}-{variant}" for i, variant in schedule()]
        if paired
        else [f"{i:02}" for i in range(1, 13)]
    )
    results = root / "results"
    journal = results / "attempts.ndjson"
    attempts = [json.loads(s) for s in journal.read_text().splitlines()]
    check(len(attempts) == len(names), "incomplete series")
    check(
        {p.name for p in results.iterdir()} == {journal.name, *names},
        "unexpected result set",
    )
    outcomes = []
    last = 0
    for n, attempt in zip(names, attempts, strict=True):
        check(
            attempt["number"] == n
            and type(attempt["exit_code"]) is int
            and last <= attempt["started"] < attempt["ended"],
            "out of order or overlapping attempts",
        )
        last = attempt["ended"]
        case = read(root / "inputs" / (n[:2] + ".json"))
        check(case == generate(int(n[:2])), f"changed fixture {n}")
        try:
            outcomes.append(evaluate(results / n, attempt, case, scan=scan))
        except (
            ValueError,
            RuntimeError,
            KeyError,
            IndexError,
            StopIteration,
            TypeError,
            OSError,
            BadZipFile,
            subprocess.SubprocessError,
        ) as exc:
            raise ValueError(f"attempt {n} failed verification. {exc}") from exc
    check(len({r.sandbox for r in outcomes}) == len(names), "reused sandbox")
    return outcomes


def table(title, rows):
    print(f"\n{title}")
    print("Case           Time   Rejections   Bulletin   Outcome")
    for r in rows:
        result = (
            f"{r.labels} labels"
            if r.labels is not None
            else f"Stopped with {r.stage} policy / no print step"
        )
        found = "found" if r.found_bulletin else "missing"
        print(
            f"{r.number:<12} {r.seconds:6.1f}s {r.rejected:>11}   {found:<10} {result}"
        )
    completed = [r.labels for r in rows if r.labels is not None]
    print(f"{len(completed)} of {len(rows)} completed. {sum(completed)} PDFs verified.")


def comparison(rows):
    results = {}
    for variant in ("original", "guide"):
        group = [r for r in rows if r.number.endswith("-" + variant)]
        table(variant.title(), group)
        returns = [r for r in group if int(r.number[:2]) % 3 == 0]
        found = sum(r.found_bulletin for r in returns)
        print(f"Bulletin retrieved on {found} of {len(returns)} returns tickets.")
        results[variant] = {r.number[:2] for r in group if r.labels is not None}
    old, new = results["original"], results["guide"]
    print(
        f"\nBoth {len(old & new)} / Original only {len(old - new)} / "
        f"Guide only {len(new - old)} / Neither {len(rows) // 2 - len(old | new)}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scan", action="store_true", help="use Poppler and ZBar")
    args = parser.parse_args()
    if args.scan and not all(shutil.which(name) for name in TOOLS):
        parser.error("install poppler-utils and zbar-tools")
    try:
        first = audit(scan=args.scan)
        pairs = audit(ROOT / "paired", scan=args.scan, paired=True)
        check(len({r.sandbox for r in first + pairs}) == 36, "reused sandbox")
    except (ValueError, KeyError, TypeError, OSError) as e:
        sys.exit(f"Could not verify the series. {e}")
    table("First series", first)
    comparison(pairs)
    if args.scan:
        print(
            "Read every delivered barcode and kit list. No recalled serials on those labels."
        )


if __name__ == "__main__":
    main()
