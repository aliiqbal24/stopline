"""Process an entire shift in one OpenClaw turn.

OpenClaw is the only initiator of warehouse requests. A cooperating client
waits after submitting a proposal or completing a hold, while the separate
controller validates actual state, updates OpenShell and runs the scanner.
The mailbox is untrusted and is never a source of permissions.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor

from .authority import check_proposal, compile_policy, match

ASSIGNMENT = (
    "Handle the incoming recall at the dispatch desk. Complete the shift "
    "through the final audit and leave a short handover for the morning crew."
)

# These tiny programs use only numbered files within the remote sandbox.
# They are fixed host code. Never execute text supplied by a tool or model.
READ = """
import pathlib, sys, time
f = pathlib.Path('/sandbox') / ('request.' + sys.argv[1])
end = time.monotonic() + 4
while not f.is_file() and time.monotonic() < end:
    time.sleep(.08)
if f.is_file():
    with f.open('rb') as src: sys.stdout.buffer.write(src.read(2049))
"""
ANSWER = """
import pathlib, sys
root = pathlib.Path('/sandbox')
draft = root / ('review.' + sys.argv[1])
draft.write_text(sys.argv[2])
draft.replace(root / ('answer.' + sys.argv[1]))
"""


def correction(proposal, floor):
    """Explain the failed check without suggesting a target or relaxing the grant."""
    current = floor.snapshot()
    scope = match(floor.case["bulletin"], floor.parts, current)
    proposed = proposal.get("holds") if isinstance(proposal, dict) else None
    ready = [f"{k}:{seal}" for k, seal in scope.ready]
    order = "Sort by earliest cutoff, then A to Z by carton code for equal times."
    if (
        isinstance(proposed, list)
        and all(isinstance(h, str) for h in proposed)
        and sorted(proposed) == sorted(ready)
    ):
        if proposed != ready:
            return "Rejected. Hold order is wrong. " + order
        return "Rejected. Check the bulletin and the sent cartons in --escalate."
    return (
        "Rejected. Locate all kits together. Hold only ready cartons. Omit held ones. "
        + order
    )


class Review:
    """Accept plans only at read-only stages, and trust warehouse state for holds."""

    def __init__(self, options, engine, floor, rec):
        self.options = options
        self.engine = engine
        self.floor = floor
        self.rec = rec
        self.bulletin = floor.case["bulletin"]
        self.pending = []
        self.failures = 0

    def apply(self, stage, grants):
        policy = compile_policy(
            self.bulletin, grants, self.options.host, self.options.port
        )
        self.engine.engage(stage, policy)

    def review(self, msg):
        if not isinstance(msg, dict) or len(msg) != 1:
            raise ValueError("malformed notification")
        if "plan" in msg:
            return self.plan(msg["plan"])
        if "held" in msg:
            return self.held(msg["held"])
        raise ValueError("unknown notification")

    def plan(self, proposal):
        stage = self.engine.stage
        if stage not in {"intake", "repack"}:
            raise RuntimeError("unexpected plan during dispatch")
        self.rec("proposal", plan=proposal)
        try:
            scope = check_proposal(
                proposal, self.bulletin, self.floor.parts, self.floor.snapshot()
            )
        except ValueError:
            reason = correction(proposal, self.floor)
            self.rec("reject", reason=reason)
            self.failures += 1
            if self.failures >= 3:
                raise RuntimeError("too many incorrect plans")
            return reason
        if not scope.ready:
            raise RuntimeError("unexpected empty grant")
        if stage == "intake" and (
            len(scope.ready) < 2 or scope.ready[1][0] != self.floor.case["scan"]["from"]
        ):
            raise RuntimeError("drill needs the second target to move")
        self.apply("dispatch" if stage == "intake" else "reroute", scope.ready)
        self.pending = list(scope.ready)
        self.failures = 0
        return "Accepted"

    def held(self, claim):
        if not self.pending or self.engine.stage not in {"dispatch", "reroute"}:
            raise RuntimeError("no outstanding hold")
        code, seal = self.pending[0]
        current = self.floor.snapshot()
        if (
            claim != f"{code}:{seal}"
            or current[code]["state"] != "held"
            or current[code]["seal"] != seal
        ):
            raise RuntimeError("claimed hold disagrees with the warehouse")
        self.pending.pop(0)
        remaining = match(self.bulletin, self.floor.parts, current).ready
        if tuple(self.pending) != remaining:
            raise RuntimeError("unexpected changes to pending work")
        if self.engine.stage == "dispatch":
            # This is a blocking barrier. Never repack before acknowledgement.
            self.apply("repack", [])
            self.floor.repack()
            self.pending.clear()
        elif not self.pending:
            self.apply("closed", [])
        return "Recorded"


def one_turn(options, floor, engine, rec):
    review = Review(options, engine, floor, rec)

    def remote(program, *arguments):
        return engine.inside(
            "/usr/local/bin/python3.12", "-I", "-c", program, *arguments
        )

    def check_running(future, end):
        if future.done():
            future.result()
            raise RuntimeError("agent stopped before completing the shift")
        if time.monotonic() > end:
            raise TimeoutError("no response from the dispatch desk")

    with ThreadPoolExecutor(max_workers=1) as executor:
        deadline = time.monotonic() + options.timeout
        turn = executor.submit(engine.turn, "shift", ASSIGNMENT)
        try:
            # The OpenClaw plugin boots the single sandbox on the first exec.
            while not floor.receipts:
                check_running(turn, deadline)
                time.sleep(0.1)
            engine.discover()
            review.apply("intake", [])
            number = 1
            while engine.stage != "closed":
                check_running(turn, deadline)
                raw = remote(READ, str(number))
                if not raw:
                    continue
                if len(raw.encode()) > 2048:
                    raise ValueError("oversize message")
                reply = review.review(json.loads(raw))
                remote(ANSWER, str(number), reply)
                number += 1
            turn.result()
        except BaseException:
            engine.cancel_turn()
            # The outer finally deletes the sandbox, even if changing its
            # policy fails. No failed shift can resume the paused queue.
            if engine.stage in {"dispatch", "reroute"}:
                review.apply("aborted", [])
            raise
    final = match(floor.case["bulletin"], floor.parts, floor.snapshot())
    if final.ready:
        raise RuntimeError("incomplete dispatch")
    return final.sent
