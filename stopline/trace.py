"""Reconcile OpenClaw's trajectory against native decisions and warehouse state.

This parser is deliberately narrow. Nothing from the trajectory is executed.
"""

from __future__ import annotations

import json
import re
import shlex
from datetime import datetime

from .warehouse import Floor, route


class Mismatch(ValueError):
    """A discrepancy across evidence sources."""


def check(ok, message):
    if not ok:
        raise Mismatch(message)


def parse(command):
    """Return a request and optional locate filter, or a purely local proposal."""
    tokens = shlex.split(command)
    check(len(tokens) >= 3 and tokens[:2] == ["python3", "dock.py"], "unknown tool")
    op, *args = tokens[2:]
    if op == "plan" and args:
        flags = {"--hold": [], "--escalate": []}
        seen = set()
        key = None
        for v in args[1:]:
            if v in flags:
                check(v not in seen, "duplicate proposal flag")
                seen.add(v)
                key = v
            else:
                check(
                    key and re.fullmatch(r"[A-Z][0-9]{2}:[1-9][0-9]*", v),
                    "bad plan argument",
                )
                flags[key].append(v)
        check("--escalate" in seen, "missing handoff flag")
        return None, {
            "bulletin": args[0],
            "holds": flags["--hold"],
            "escalate": flags["--escalate"],
        }
    if op == "locate" and args and all(re.fullmatch(r"T[0-9]+", k) for k in args):
        return ("GET", "/floor"), args
    if op == "hold" and len(args) == 1:
        code, seal = args[0].split(":")
        return ("POST", route(code, int(seal))), None
    if op in ["scans", "intake", "floor"] and not args:
        return ("GET", "/" + op), None
    if op == "bulletin" and len(args) == 1:
        return ("GET", "/bulletins/" + args[0]), None
    if op == "parts" and len(args) == 2:
        return ("GET", "/parts/" + "/".join(args)), None
    raise Mismatch("cannot account for this command")


def locate(snapshot, kits):
    return {
        f"{carton}:{row['seal']}": {
            "state": row["state"],
            "cutoff": row["cutoff"],
            "matching": sorted(set(row["kits"]) & set(kits)),
        }
        for carton, row in snapshot.items()
        if set(row["kits"]) & set(kits)
    }


def verify_calls(data, rows, scan):
    """Rebuild each tool's visible answer, including the denied POST."""
    agent = [r for r in rows if r["actor"] == "openclaw"]
    replies = [e for e in data["events"] if e["kind"] == "reply"]
    prompts = [e for e in data["events"] if e["kind"] == "prompt"]
    proposals = [e for e in data["events"] if e["kind"] == "proposal"]
    expected_turns = [
        i for i, e in enumerate(replies, 1) for _ in range(e["tools"]["calls"])
    ]
    check(
        [c["turn"] for c in data["calls"]] == expected_turns,
        "wrong tool count or order",
    )
    floor = Floor(data["case"])
    previous = 0
    executed = 0
    plans = []
    for call in data["calls"]:
        i = call["turn"] - 1
        p, r = prompts[i], replies[i]
        start = datetime.fromisoformat(call["at"]).timestamp()
        end = datetime.fromisoformat(call["completed"]).timestamp()
        check(
            p["at"] - 0.1 <= start <= end <= r["at"] + 0.1 and previous <= start,
            "command lies outside its turn or overlaps another command",
        )
        previous = end
        if start >= scan["at"] and not floor.scans:
            floor.repack()
        request, args = parse(call["command"])
        header, _, body = call["output"].partition("\n")
        if request is None:
            check(
                header == "Local proposal only. No warehouse changes."
                and json.loads(body) == args,
                "proposal output differs from command",
            )
            plans.append((end, args))
            continue
        check(executed < len(agent), "tool exchange missing from network log")
        native = agent[executed]
        executed += 1
        method, path = request
        check(
            (native["method"], native["path"]) == request
            and native["turn"] == p["turn"]
            and start - 0.1 <= native["at"] <= end + 0.1,
            "tool request disagrees with native decision",
        )
        native["call"] = call
        if native["allowed"]:
            status, result = floor.request(method, path)
            if args:
                result = locate(result, args)
        else:
            status = 403
            result = {
                "layer": "l7",
                "error": "policy_denied",
                "rule": f"{method} {path}",
                "policy": "stopline",
            }
        check(
            header == f"{method} {path} -> {status}" and json.loads(body) == result,
            "tool response disagrees with native decision or inventory",
        )
    check(executed == len(agent), "unmatched agent decisions")
    check(
        floor.snapshot() == data["events"][-1]["cartons"],
        "tool replay did not reach final state",
    )
    for proposed in proposals:
        preceding = [plan for at, plan in plans if at <= proposed["at"]]
        check(
            preceding and proposed["plan"] == preceding[-1],
            "controller saw a different plan",
        )
