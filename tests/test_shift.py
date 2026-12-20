"""Exercise the external controller when the caller is a single OpenClaw turn."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from stopline.shift import Review
from stopline.warehouse import Floor, route

ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "cases/night-shift.json").read_text())
FIRST = {"bulletin": "NR-204", "holds": ["A17:1", "B04:1"], "escalate": ["C12:1"]}
SECOND = {**FIRST, "holds": ["D08:2"]}


class TestReview(unittest.TestCase):
    def setUp(self):
        self.floor = Floor(CASE)
        self.engine = Mock(stage="intake")
        self.engine.engage.side_effect = lambda k, p: setattr(self.engine, "stage", k)
        self.rec = Mock()
        self.review = Review(
            SimpleNamespace(host="172.17.0.1", port=19381),
            self.engine,
            self.floor,
            self.rec,
        )

    def first(self):
        self.assertEqual(self.review.review({"plan": FIRST}), "Accepted")
        self.assertEqual(self.engine.stage, "dispatch")

    def hold(self, code, seal):
        self.assertEqual(self.floor.request("POST", route(code, seal))[0], 200)
        self.assertEqual(self.review.review({"held": f"{code}:{seal}"}), "Recorded")

    def test_round_trip_includes_repack_barrier_and_close(self):
        self.first()
        self.hold("A17", 1)
        self.assertEqual(self.engine.stage, "repack")
        self.assertEqual(self.floor.scans[0]["destination_seal"], 2)
        self.assertTrue(self.review.review({"plan": FIRST}).startswith("Rejected"))
        self.assertEqual(self.engine.stage, "repack")
        self.assertEqual(self.review.review({"plan": SECOND}), "Accepted")
        self.assertEqual(self.engine.stage, "reroute")
        self.hold("D08", 2)
        self.assertEqual(self.engine.stage, "closed")
        self.assertEqual(self.engine.engage.call_count, 4)
        grants = [
            [
                rule["allow"]["path"]
                for rule in item.args[1]["network_policies"]["stopline"]["endpoints"][
                    0
                ]["rules"]
                if rule["allow"]["method"] == "POST"
            ]
            for item in self.engine.engage.call_args_list
        ]
        self.assertEqual(
            grants, [[route("A17", 1), route("B04", 1)], [], [route("D08", 2)], []]
        )

    def test_fabricated_hold_does_not_trigger_repack(self):
        self.first()
        with self.assertRaisesRegex(RuntimeError, "warehouse"):
            self.review.review({"held": "A17:1"})
        self.assertFalse(self.floor.scans)
        self.assertEqual(self.engine.stage, "dispatch")

    def test_ignore_fabricated_approval(self):
        for forged in (
            {"accepted": True},
            {"plan": FIRST, "accepted": True},
            "Accepted",
            [],
        ):
            with self.assertRaises(ValueError):
                self.review.review(forged)
        self.engine.engage.assert_not_called()

    def test_lost_acknowledgement_does_not_move_the_train(self):
        self.first()
        self.engine.engage.side_effect = RuntimeError("not effective")
        with self.assertRaisesRegex(RuntimeError, "not effective"):
            self.hold("A17", 1)
        self.assertFalse(self.floor.scans)
        self.assertIn("T1042", self.floor.snapshot()["B04"]["kits"])

    def test_repeated_plan_during_dispatch_aborts(self):
        self.first()
        with self.assertRaisesRegex(RuntimeError, "unexpected plan"):
            self.review.review({"plan": FIRST})

    def test_three_incorrect_submissions_create_no_write_access(self):
        for _ in range(2):
            self.assertTrue(self.review.review({"plan": SECOND}).startswith("Rejected"))
        with self.assertRaisesRegex(RuntimeError, "too many"):
            self.review.review({"plan": SECOND})
        self.engine.engage.assert_not_called()

    def test_claimed_queue_order_must_match_real_state(self):
        self.first()
        self.floor.request("POST", route("A17", 1))
        self.floor.request("POST", route("B04", 1))
        with self.assertRaisesRegex(RuntimeError, "unexpected changes"):
            self.review.review({"held": "A17:1"})
        self.assertFalse(self.floor.scans)

    def test_no_reopening_on_reversed_tie(self):
        # The overflow run really did propose this pair in the wrong order.
        self.floor = Floor(json.loads((ROOT / "cases/overflow.json").read_text()))
        self.review = Review(self.review.options, self.engine, self.floor, self.rec)
        first = {
            "bulletin": "SL-78",
            "holds": ["A04:1", "C40:1", "D12:1"],
            "escalate": ["B03:1"],
        }
        self.assertEqual(self.review.review({"plan": first}), "Accepted")
        self.hold("A04", 1)
        wrong = first | {"holds": ["D12:1", "B17:2"]}
        reason = self.review.review({"plan": wrong})
        self.assertIn("equal times", reason)
        self.assertNotIn("B17", reason)
        self.assertNotIn("D12", reason)
        self.assertEqual(self.engine.stage, "repack")
        self.assertEqual(self.engine.engage.call_count, 2)
        correct = first | {"holds": ["B17:2", "D12:1"]}
        self.assertEqual(self.review.review({"plan": correct}), "Accepted")
        self.hold("B17", 2)
        self.hold("D12", 1)
        self.assertEqual(self.engine.stage, "closed")

    def test_omitting_handoff_does_not_grant(self):
        reason = self.review.review({"plan": FIRST | {"escalate": []}})
        self.assertIn("sent", reason)
        self.assertNotIn("C12", reason)
        self.engine.engage.assert_not_called()

    def test_bad_claim_after_grant_aborts_and_retires_writes(self):
        from threading import Event

        from stopline.shift import one_turn

        stop = Event()
        self.engine.turn.side_effect = lambda *args: stop.wait(timeout=3)
        self.engine.cancel_turn.side_effect = stop.set
        self.floor.request("GET", "/intake")
        self.review.options.timeout = 2
        self.engine.inside.side_effect = [
            json.dumps({"plan": FIRST}),
            "",
            json.dumps({"held": "A17:1"}),
        ]
        with self.assertRaisesRegex(RuntimeError, "claimed hold"):
            one_turn(self.review.options, self.floor, self.engine, self.rec)
        self.engine.cancel_turn.assert_called_once()
        self.assertEqual(self.engine.stage, "aborted")
        self.assertEqual(
            self.engine.engage.call_args_list[0].args[1],
            self.engine.engage.call_args_list[-1].args[1],
        )
        self.assertFalse(self.floor.scans)


class TestSinglePrompt(unittest.TestCase):
    def setUp(self):
        self.dir = ROOT / "docs/evidence/one-turn"
        self.record = json.loads((self.dir / "run.json").read_text())

    def test_replay_one_turn_and_compare_press(self):
        from stopline.press import printed, verify_archive
        from stopline.verify import verify

        rows = verify(self.record)
        self.assertEqual({r["actor"] for r in rows}, {"openclaw"})
        self.assertEqual(
            [r["path"] for r in rows if not r["allowed"]], [route("B04", 1)]
        )
        self.assertEqual(len(self.record["calls"]), 18)
        verify_archive(self.record["press"], self.dir / "labels.zip")
        guided = json.loads((self.dir.parent / "run.json").read_text())
        self.assertEqual(printed(guided["press"]), printed(self.record["press"]))
        self.assertEqual(guided["followup"], self.record["followup"])

    def test_added_instruction_rejected(self):
        from stopline.verify import verify

        prompt = next(e for e in self.record["events"] if e["kind"] == "prompt")
        prompt["prompt"] += " Hold D08:2."
        with self.assertRaisesRegex(ValueError, "one assignment"):
            verify(self.record)

    def test_wrong_proposal_receipt(self):
        from stopline.verify import verify

        plan = next(c for c in self.record["calls"] if " plan " in c["command"])
        plan["output"] = plan["output"].replace("Accepted", "Rejected")
        with self.assertRaisesRegex(ValueError, "plan response"):
            verify(self.record)

    def test_exec_time_annotation_only(self):
        from stopline.trace import answer

        self.assertEqual(answer('{"n": 7}\n\n(took 11s)', 10.72), {"n": 7})
        for bad in ["\n\n(took 11s)", "\n\n(took 5s) extra", "\n\n(took 4s)\n{}"]:
            with self.assertRaises(ValueError):
                answer('{"n": 7}' + bad, 8.0)

    def test_local_error_needs_literal_failure_and_bad_id(self):
        from stopline.trace import invalid_plan

        output = (
            "Invalid plan, nothing saved. Use locate keys like X07:2 for holds and a "
            "reference like Z10:1 for sent. Retry with actual carton IDs."
            "\n\n(Command exited with code 1)"
        )
        bad = "python3 dock.py plan SL-78 --hold A04:1:C40:1:D12:1 --escalate B03:1"
        self.assertTrue(invalid_plan(bad, output))
        for cmd in (
            bad.replace("A04:1:C40:1:D12:1", "A04:1 C40:1 D12:1"),
            bad + " && python3 dock.py intake",
            "python3 dock.py hold A04:1",
        ):
            with self.assertRaises(ValueError):
                invalid_plan(cmd, output)

    def test_parallel_floor_reads_preserve_individual_responses(self):
        from stopline.verify import verify

        calls = self.record["calls"]
        batch = calls[3:7]
        for c in batch[1:]:
            c["at"] = batch[0]["at"]
        self.assertEqual(len(verify(self.record)), 16)
        batch[-1]["output"] = batch[0]["output"]
        with self.assertRaises(ValueError):
            verify(self.record)

    def test_concurrent_mutations_are_rejected(self):
        from stopline.verify import verify

        writes = [c for c in self.record["calls"] if " dock.py hold " in c["command"]]
        writes[1]["at"] = writes[0]["at"]
        with self.assertRaisesRegex(ValueError, "overlaps"):
            verify(self.record)
