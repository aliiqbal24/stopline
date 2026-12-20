"""Repeat only the printing part of a verified recording in a new CUPS queue.

Requires Docker and the local press image. No model calls, gateway or
host printer. No command from a recording is executed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .press import Press, printed, verify_archive, verify_press
from .trace import check
from .verify import verify
from .warehouse import Floor


def reprint(record, destination, log=print):
    """Use only reconciled warehouse effects. Never replay tool commands."""
    verify(record)
    check("press" in record, "no original printer output to compare")
    check(not destination.exists(), "choose a new path for the ZIP")
    floor = Floor(record["case"])
    start = floor.snapshot()
    actions = []
    with Press(floor) as press:
        log(f"CUPS paused with {len(press.jobs)} label jobs")
        for e in record["events"]:
            if e["kind"] == "receipt" and e["method"] == "POST":
                status, held = floor.request("POST", e["path"])
                check(status == 200 and held["state"] == "held", "expected a hold")
                ref = f"{held['carton']}:{held['seal']}"
                actions.append(("hold", [ref]))
                log(f"Hold {ref}")
            if e["kind"] == "scan":
                move = floor.repack()
                actions.append(("repack", [move["origin"], move["destination"]]))
                log(
                    f"Repack {move['kit']} from {move['origin']} to {move['destination']}"
                )
        final = floor.snapshot()
        check(final == record["events"][-1]["cartons"], "inventory differs")
        history = press.print_batch(destination)
        verify_press(history, start, actions, final)
        verify_archive(history, destination)
        check(
            printed(history) == printed(record["press"]),
            "printed PDFs differ from recording. Check the press image and fonts",
        )
        log(f"PASS  {len(printed(history))} identical PDFs in {destination}")
        for line in history[-1]["pending"]:
            log(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new ZIP file for the printout")
    parser.add_argument(
        "--record",
        type=Path,
        default=Path("docs/evidence/run.json"),
        help="Stopline recording with press evidence",
    )
    args = parser.parse_args()
    record = json.loads(args.record.read_text())
    reprint(record, args.destination)


if __name__ == "__main__":
    main()
