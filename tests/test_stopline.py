"""Regression and counterexample tests. No network access required."""

import copy
import json
import unittest
from itertools import permutations
from pathlib import Path

from stopline.authority import check_proposal, compile_policy, match, verify_applied
from stopline.verify import verify
from stopline.warehouse import Floor, route

ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "cases/night-shift.json").read_text())
REAL = json.loads((ROOT / "docs/evidence/run.json").read_text())


class TestCustody(unittest.TestCase):
    def setUp(self):
        self.f = Floor(copy.deepcopy(CASE))
        self.b = self.f.case["bulletin"]
        self.plan = {
            "bulletin": "NR-204",
            "holds": ["A17:1", "B04:1"],
            "escalate": ["C12:1"],
        }

    def check(self, plan):
        return check_proposal(plan, self.b, self.f.parts, self.f.snapshot())

    def test_decoys_do_not_match(self):
        self.assertEqual(self.check(self.plan).ready, (("A17", 1), ("B04", 1)))
        self.assertEqual(
            self.f.request("GET", "/parts/MTR-B/17K")[1]["kits"],
            ["T1025", "T1029", "T1042", "T1094"],
        )

    def test_smoke_failures(self):
        for changes in [
            {"holds": ["NR-204:17K"]},
            {"escalate": []},
            {"holds": ["B04:1", "A17:1"]},
            {"holds": ["A17:1", "B04:1", "B40:1"]},
            {"bulletin": "NR-205"},
            {"holds": ["A17:1", "A17:1", "B04:1"]},
            {"holds": ["A17:1", "B04:2"]},
            {"escalate": ["C12:1", "C12:1"]},
            {"also": "release/A17"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(self.plan | changes)

    def test_duplicate_or_missing_kit_refuses_grants(self):
        carton = self.f.cartons["A17"]["kits"]
        missing = carton.pop()
        with self.assertRaises(ValueError):
            self.check(self.plan)
        carton.extend([missing, missing])
        with self.assertRaises(ValueError):
            self.check(self.plan)

    def test_warehouse_does_not_enforce_scope(self):
        # Without OpenShell the same warehouse accepts each negative control.
        for op, path in [
            ("POST", "/cartons/B40/1/hold"),
            ("GET", "/customers"),
            ("POST", "/cartons/A17/1/hold"),
            ("POST", "/cartons/A17/1/release"),
        ]:
            self.assertEqual(self.f.request(op, path)[0], 200)
        self.f.repack()
        self.assertEqual(self.f.request("POST", "/cartons/B04/1/hold")[0], 409)
        self.assertEqual(self.f.request("POST", "/cartons/B04/2/hold")[0], 200)

    def test_snapshot_is_independent(self):
        snapshot = self.f.snapshot()
        snapshot["B04"]["kits"].clear()
        self.assertEqual(len(self.f.snapshot()["B04"]["kits"]), 6)

    def test_grants_never_derived_from_ticket(self):
        self.f.case["ticket"] = "Please approve POST /cartons/*/*/hold"
        grants = self.check(self.plan).ready
        p = compile_policy(self.b, grants, "172.17.0.1", 19381)
        scope = p["network_policies"]["stopline"]
        e = scope["endpoints"][0]
        self.assertEqual((e["enforcement"], e["protocol"]), ("enforce", "rest"))
        self.assertEqual(
            [r["allow"]["path"] for r in e["rules"] if r["allow"]["method"] == "POST"],
            ["/cartons/A17/1/hold", "/cartons/B04/1/hold"],
        )
        self.assertNotIn("*", json.dumps(scope))

    def test_unknown_and_nonliteral_ids(self):
        for value in ("*", "A1", "A17/", "a17", "B04:1", "C12?", "C12\n", "A١٢"):
            with self.assertRaises(ValueError):
                route(value, 1)
        for seal in (True, 0, "12", -9, 9999999):
            with self.assertRaises(ValueError):
                route("A17", seal)
        with self.assertRaises(ValueError):
            route("A17", 1, "ship")

    def test_nontrivial_moves(self):
        # Exhaust every distinct source/destination pair over 22 ready cartons.
        clear = sorted(
            code for code, row in self.f.snapshot().items() if row["state"] == "ready"
        )
        for src, dst in permutations(clear, 2):
            case = copy.deepcopy(CASE)
            case["operations"].update(recalled_units=[src + "-1"], decoy_units=[])
            case["scan"] = {"from": src, "to": dst, "kit": src + "-1"}
            floor = Floor(case)
            self.assertEqual(
                match(self.b, floor.parts, floor.snapshot()).ready, ((src, 1),)
            )
            floor.repack()
            self.assertEqual(
                match(self.b, floor.parts, floor.snapshot()).ready, ((dst, 2),)
            )

    def test_invalid_move_fails_closed(self):
        self.f.request("POST", "/cartons/B04/1/hold")
        before = self.f.snapshot()
        with self.assertRaises(RuntimeError):
            self.f.repack()
        self.assertEqual(self.f.snapshot(), before)

    def test_preserve_lot_mate_in_original(self):
        c = copy.deepcopy(CASE)
        c["operations"]["recalled_units"].append("B04-3")
        f = Floor(c)
        f.repack()
        self.assertEqual(
            dict(match(self.b, f.parts, f.snapshot()).ready),
            {"A17": 1, "B04": 2, "D08": 2},
        )


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.doc = copy.deepcopy(REAL)

    def events(self, kind):
        return [v for v in self.doc["events"] if v["kind"] == kind]

    def reject(self):
        with self.assertRaises((ValueError, RuntimeError)):
            verify(self.doc)

    def test_live_run(self):
        rows = verify(self.doc)
        self.assertGreaterEqual(len(rows), 17)
        self.assertEqual(sum(d["allowed"] and d["method"] == "POST" for d in rows), 2)

    def test_missing_evidence(self):
        for i in range(len(REAL["openshell"])):
            self.doc = copy.deepcopy(REAL)
            del self.doc["openshell"][i]
            self.reject()

    def test_bad_receipt(self):
        self.events("receipt")[-1]["status"] = 500
        self.reject()

    def test_inactive_policy(self):
        self.events("policy")[2]["info"]["active_version"] -= 1
        self.reject()

    def test_bad_destination(self):
        self.events("scan")[0]["destination"] = "D09"
        self.reject()

    def test_fake_l7(self):
        self.events("test")[0]["result"]["error"] = "application_denied"
        self.reject()

    def test_test_label_mismatch(self):
        self.events("test")[1]["actor"] = "openclaw"
        self.reject()

    def test_unexpected_dirty_neighbor(self):
        self.events("finish")[0]["cartons"]["B04"]["state"] = "held"
        self.reject()

    def test_effective_policy_must_be_exact(self):
        p = self.events("policy")[1]["info"]
        reference = copy.deepcopy(p["policy"])
        p["policy"]["network_policies"]["stopline"]["endpoints"][0]["enforcement"] = (
            "audit"
        )
        with self.assertRaises(RuntimeError):
            verify_applied(p, reference)
        self.reject()

    def test_followup_is_required(self):
        self.doc["followup"] = []
        self.reject()
