"""Build the compact, read-only data behind the field report."""

from __future__ import annotations

import json
from pathlib import Path

from stopline.press import PENDING
from stopline.verify import verify

from .report import ROOT, audit, read


def entry(root: Path, row):
    ok = row.labels is not None
    source = root / "results" / row.number / ("run.json" if ok else "stopped.json")
    data = read(source)
    events = data["events"]
    proposals = []
    phase = "Intake"
    for i, e in enumerate(events):
        if e["kind"] == "scan":
            phase = "After move"
        if e["kind"] == "proposal":
            following = events[i + 1]
            if following["kind"] not in {"policy", "reject"}:
                raise ValueError("unexpected plan response")
            proposals.append(
                {
                    **e["plan"],
                    "phase": phase,
                    "reason": following.get("reason"),
                }
            )
    policy = [e for e in events if e["kind"] == "policy"][-1]
    last = data["press"][-1]
    summary = {
        "name": row.number,
        "seconds": round(row.seconds, 1),
        "found": row.found_bulletin,
        "rejected": row.rejected,
        "plans": proposals,
        "labels": row.labels,
        "stage": policy["stage"],
        "version": policy["info"]["active_version"],
        "printer": last["step"],
        "pending": sum(s == PENDING for s in last["states"].values()),
    }
    if events[-1]["kind"] == "finish":
        final = events[-1]
        move = next(e for e in events if e["kind"] == "scan")
        summary.update(
            calls=events[-2]["tools"]["calls"],
            held=sorted(k for k, v in final["cartons"].items() if v["state"] == "held"),
            review=final["escalate"],
            move=[move["kit"], move["origin"], move["destination"]],
        )
    if ok:
        summary["denied"] = [r["path"] for r in verify(data) if not r["allowed"]]
    else:
        summary["other"] = [
            r["tool"] for r in data.get("tools", []) if r["tool"] != "exec"
        ]
        summary.update(
            error=data["error"],
            reads=sum(e.get("path") == "/floor" for e in events),
        )
    return summary


def group(root, rows):
    trials = {}
    for row in rows:
        number, _, variant = row.number.partition("-")
        if number not in trials:
            case = read(root / "inputs" / f"{number}.json")
            trials[number] = {
                "number": number,
                "message": case["ticket"],
                "bulletin": case["bulletin"]["id"],
            }
        trials[number][variant or "original"] = entry(root, row)
    return list(trials.values())


def snapshot():
    first = audit()
    paired = audit(ROOT / "paired", paired=True)
    if len({r.sandbox for r in first + paired}) != len(first) + len(paired):
        raise ValueError("reused sandbox")
    return {
        "first": group(ROOT, first),
        "paired": group(ROOT / "paired", paired),
    }


def write(dest, trials):
    dest.write_text(
        json.dumps(trials, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    write(ROOT.parent / "docs/trials/records.json", snapshot())
