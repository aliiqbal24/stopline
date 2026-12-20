"""Build a change receipt for each effective policy in a Stopline shift.

This is a view over the recorded data, not an attestation from OpenShell.
The two clocks are kept distinct. The scanner and the controller share a
clock. A CONFIG:LOADED event is a sandbox timestamp.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from .trace import check
from .verify import HEADER, RELOAD, verify


def stamp(seconds):
    whole, millis = divmod(round(seconds * 1000), 1000)
    moment = datetime.fromtimestamp(whole, UTC)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{millis:03d}Z"


def receipts(run):
    """Check the run, then pair each native load with its policy inspection."""
    rows = verify(run)
    events = run["events"]
    policies = [e for e in events if e["kind"] == "policy"]
    scan = next(e for e in events if e["kind"] == "scan")
    loads = []
    for line in run["openshell"]:
        head = HEADER.match(line)
        if head and RELOAD.match(line, head.end()):
            loads.append(float(head[1]))
    binary = policies[0]["info"]["policy"]["network_policies"]["stopline"]["binaries"][
        0
    ]["path"]
    previous = None
    routes = set()
    records = []
    for i, (event, loaded) in enumerate(zip(policies, loads, strict=True)):
        info = event["info"]
        policy = info["policy"]["network_policies"]["stopline"]
        endpoint = policy["endpoints"][0]
        active = {
            r["allow"]["method"] + " " + r["allow"]["path"] for r in endpoint["rules"]
        }
        item = {
            "stage": event["stage"],
            "previous_version": previous["version"] if previous else None,
            "active_version": info["active_version"],
            "previous_hash": previous["hash"] if previous else None,
            "active_hash": info["hash"],
            "loaded_utc": stamp(loaded),
            "confirmed_utc": stamp(event["at"]),
            "added": sorted(active - routes),
            "removed": sorted(routes - active),
            "retained": sorted(active & routes),
        }
        if event["stage"] == "repack":
            check(
                loaded <= scan["at"] <= loads[i + 1],
                "scanner outside the native read-only interval",
            )
            post = next(
                r for r in rows if r["stage"] == "repack" and r["method"] == "POST"
            )
            check(
                post["at"] >= scan["at"] and not post["allowed"],
                "expected denial after the move",
            )
            item["repack"] = {
                "scan_utc": stamp(scan["at"]),
                "ms_after_confirmation": round((scan["at"] - event["at"]) * 1000),
                "kit": scan["kit"],
                "from": scan["origin"],
                "to": scan["destination"],
                "denied_utc": stamp(post["at"]),
                "denied": "POST " + post["path"],
            }
        records.append(item)
        previous = info
        routes = active
    return {
        "schema": 1,
        "source": "Stopline reconstruction from policy inspections, native load events and warehouse records",
        "sandbox": run["sandbox"],
        "endpoint": events[0]["endpoint"],
        "binary": binary,
        "changes": records,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="path to a Stopline run.json")
    try:
        result = receipts(
            json.loads(parser.parse_args().record.read_text(encoding="utf-8"))
        )
    except (
        ValueError,
        RuntimeError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        StopIteration,
    ) as exc:
        parser.exit(1, f"STOP   Could not reconstruct the policy changes. {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
