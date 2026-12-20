"""Verify the recorded prefixes of shifts that did not reach print release.

These have no complete native log or final printer output. Only check the
claims that can be supported by the observed records.
"""

from datetime import datetime
from urllib.parse import urlsplit

from stopline.authority import check_proposal, compile_policy, verify_applied
from stopline.press import CANCELED, HELD, PENDING, key
from stopline.shift import correction
from stopline.trace import check
from stopline.verify import PHASES, expected
from stopline.warehouse import route


def intake(data, floor):
    """Check the limited evidence in a failed intake. No claim about output."""
    events, press = data["events"], data["press"]
    start = events[0]
    check(
        start["kind"] == "start" and start["cartons"] == floor.snapshot(),
        "wrong opening inventory",
    )
    policies = [e for e in events if e["kind"] == "policy"]
    check(len(policies) == 1 and policies[0]["stage"] == "intake", "expected intake")
    address = urlsplit(start["endpoint"])
    bulletin = floor.case["bulletin"]
    policy = compile_policy(bulletin, [], address.hostname, address.port)
    verify_applied(policies[0]["info"], policy)
    for i, e in enumerate(events):
        kind = e["kind"]
        if kind == "receipt":
            check(e["method"] == "GET", "warehouse write in stopped intake")
        elif kind == "proposal":
            plan = e["plan"]
            try:
                check_proposal(plan, bulletin, floor.parts, start["cartons"])
            except ValueError:
                refusal = events[i + 1]
                check(
                    refusal["kind"] == "reject"
                    and refusal["reason"] == correction(plan, floor),
                    "missing or wrong refusal",
                )
            else:
                raise ValueError("valid plan rejected")
        elif kind == "reject":
            check(i > 0 and events[i - 1]["kind"] == "proposal", "orphan refusal")
        else:
            check(kind in {"start", "prompt", "policy"}, "unexpected intake event")
    if data["error"] == "RuntimeError: too many incorrect plans":
        check(
            events[-1]["kind"] == "reject"
            and sum(e["kind"] == "reject" for e in events) == 3,
            "wrong stopping condition",
        )
    else:
        check(
            data["error"]
            == "tool=exec level=critical action=block detector=tool_repeat count=20"
            and sum(e.get("path") == "/floor" for e in events) >= 20
            and events[-1].get("path") == "/floor",
            "missing repeat diagnostic or reads",
        )
    check(len(press) == 1 and press[0]["step"] == "open", "unexpected print step")
    queue = press[0]
    refs = [key(k, v) for k, v in start["cartons"].items() if v["state"] == "ready"]
    jobs = queue["submitted"]
    check(
        "output" not in queue
        and [j["carton"] for j in jobs] == refs
        and len(queue["states"]) == len(refs)
        and queue["states"] == {str(j["id"]): PENDING for j in jobs},
        "expected only pending jobs",
    )


def before_release(data, floor):
    """A completed warehouse shift that failed the separate trajectory audit."""
    events = data["events"]
    start, scan, initial, revised, queue, final = expected(floor.case)
    check(
        events[0]["kind"] == "start"
        and events[0]["cartons"] == start
        and events[-1]["kind"] == "finish"
        and events[-1]["cartons"] == final
        and events[-1]["escalate"] == [q["carton"] for q in queue],
        "unexpected inventory at audit stop",
    )
    policies = [e for e in events if e["kind"] == "policy"]
    check([e["stage"] for e in policies] == PHASES, "missing policy before audit")
    endpoint = urlsplit(events[0]["endpoint"])
    for event, grants in zip(policies, [[], initial, [], revised, []], strict=True):
        verify_applied(
            event["info"],
            compile_policy(
                floor.case["bulletin"], grants, endpoint.hostname, endpoint.port
            ),
        )
    moves = [e for e in events if e["kind"] == "scan"]
    check(
        len(moves) == 1
        and all(moves[0][k] == v for k, v in scan.items())
        and policies[2]["at"] <= moves[0]["at"] <= policies[3]["at"],
        "wrong scanner event",
    )
    held = [initial[0], *revised]
    receipts = [e for e in events if e.get("method") == "POST"]
    check(
        [(r["path"], r["status"]) for r in receipts]
        == [(route(*ref), 200) for ref in held],
        "wrong warehouse writes",
    )
    steps = data["press"]
    check(
        [s["step"] for s in steps]
        == ["open", "hold", "repack", *(["hold"] * len(revised))],
        "unexpected queue transitions before audit",
    )
    jobs = {}
    states = {}
    for i, entry in enumerate(steps):
        new = []
        if i == 0:
            new = [key(k, v) for k, v in start.items() if v["state"] == "ready"]
        elif i == 2:
            for code in (scan["origin"], scan["destination"]):
                states[jobs[key(code, start[code])]] = CANCELED
                new.append(key(code, final[code]))
        else:
            code, seal = held[0 if i == 1 else i - 2]
            states[jobs[f"{code}:{seal}"]] = HELD
        submitted = entry.get("submitted", [])
        check([j["carton"] for j in submitted] == new, "unexpected print submissions")
        for item in submitted:
            job = str(item["id"])
            check(job not in states, "reused print job")
            jobs[item["carton"]] = job
            states[job] = PENDING
        check(states == entry["states"], "pending queue disagrees with warehouse")
    reply = events[-2]
    tools = data["tools"]
    check(
        reply["kind"] == "reply"
        and len(tools) == reply["tools"]["calls"]
        and {x["tool"] for x in tools} == set(reply["tools"]["tools"])
        and any(t["tool"] != "exec" for t in tools),
        "no evidence of a non-exec call",
    )
    last = events[0]["at"]
    for t in tools:
        at = datetime.fromisoformat(t["at"]).timestamp()
        check(last <= at <= reply["at"] + 0.1, "unexpected tool timestamp")
        last = at


def check_stop(data, floor):
    policies = [e["info"] for e in data["events"] if e["kind"] == "policy"]
    check(len({p["sandbox"] for p in policies}) == 1, "mixed sandboxes")
    check(all("output" not in x for x in data["press"]), "unexpected printer output")
    if data["error"] == "RuntimeError: unknown or ambiguous tool call":
        before_release(data, floor)
    else:
        intake(data, floor)
