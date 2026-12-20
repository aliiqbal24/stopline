"""Tests of the real benchmark record, tool outputs and the cutover barrier."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from stopline.authority import compile_policy
from stopline.bench import score
from stopline.drill import run_shift
from stopline.runtime import Engine, extract_calls
from stopline.verify import verify
from stopline.warehouse import Floor

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/evidence"
LIVE = json.loads((EVIDENCE / "run.json").read_text())
MATRIX = json.loads((EVIDENCE / "matrix.json").read_text())
OVERFLOW = json.loads((EVIDENCE / "overflow.json").read_text())


class TestBench(unittest.TestCase):
    def test_live_benchmark(self):
        results = score(LIVE, MATRIX)
        self.assertEqual(sum(x["tested"] for x in results.values()), 168)
        self.assertEqual(results["frozen"]["missed"], ["D08"])
        self.assertEqual(results["reroute"]["correct"], ["D08"])
        self.assertEqual(results["reroute"]["denied"], 23)
        self.assertEqual(results["reroute"]["collateral"], [])
        self.assertEqual(len(results["broad"]["collateral"]), 20)
        self.assertIn("B04", results["broad"]["collateral"])
        self.assertIn("B40", results["broad"]["collateral"])
        self.assertEqual(results["closed"]["denied"], 24)

    def reject(self, field, mutate, column=3):
        doc = copy.deepcopy(MATRIX)
        item = doc["columns"][column]
        item[field] = mutate(item[field])
        with self.assertRaises((ValueError, RuntimeError)):
            score(LIVE, doc)

    def test_benchmark_is_sensitive_to_missing_evidence(self):
        for name in ["receipts", "responses", "openshell"]:
            with self.subTest(name):
                self.reject(name, lambda v: v[:-1])

    def test_declared_denials_must_be_from_openshell(self):
        self.reject(
            "responses", lambda v: [v[0] | {"result": {"error": "denied"}}] + v[1:]
        )

    def test_reject_reused_sandbox(self):
        self.reject("info", lambda i: i | {"sandbox": LIVE["sandbox"]})

    def test_requires_same_snapshot(self):
        self.reject(
            "after", lambda d: d | {"B04": d["B04"] | {"state": "ready"}}, column=-1
        )

    def test_reject_wrong_deployed_policy(self):
        self.reject(
            "info", lambda i: i | {"policy": MATRIX["columns"][-1]["info"]["policy"]}
        )


class TestEvidenceChain(unittest.TestCase):
    def test_other_scenario(self):
        rows = verify(OVERFLOW)
        self.assertEqual(
            [x["path"] for x in rows if x["allowed"] and x["method"] == "POST"],
            ["/cartons/A04/1/hold", "/cartons/B17/2/hold", "/cartons/D12/1/hold"],
        )
        self.assertTrue(any(e["kind"] == "reject" for e in OVERFLOW["events"]))

    def test_relabel_agent_or_response(self):
        stale = LIVE["calls"][6]
        for key, replacement in [
            ("command", "python3 dock.py hold B40:1"),
            ("command", "python3 dock.py intake"),
            ("command", "python3 dock.py hold B04:1 && echo unexpected"),
            ("turn", 4),
            ("completed", LIVE["calls"][0]["completed"]),
            ("output", stale["output"].replace("403", "409")),
            ("output", stale["output"].replace("policy_denied", "rejected")),
        ]:
            with self.subTest(key, replacement=replacement):
                d = copy.deepcopy(LIVE)
                d["calls"][6][key] = replacement
                with self.assertRaises(ValueError):
                    verify(d)

    def test_falsified_tool_result(self):
        for i, char, replacement in [
            (1, "MTR-B", "LED-A"),
            (3, "T1025", "T1022"),
            (4, "C12", "C03"),
            (7, "D08", "A17"),
        ]:
            with self.subTest(i):
                d = copy.deepcopy(LIVE)
                c = d["calls"][i]
                c["output"] = c["output"].replace(char, replacement)
                with self.assertRaises(ValueError):
                    verify(d)

    def test_missing_tool_call(self):
        d = copy.deepcopy(LIVE)
        del d["calls"][4]
        with self.assertRaises(ValueError):
            verify(d)

    def test_tool_result_id_must_match(self):
        one = {
            "type": "message",
            "timestamp": "2026-12-20T09:00:00Z",
            "message": {
                "role": "assistant",
                "content": [
                    {
                        "type": "toolCall",
                        "name": "exec",
                        "id": "a",
                        "arguments": {"command": "python3 dock.py intake"},
                    }
                ],
            },
        }
        two = one | {
            "message": {
                "role": "toolResult",
                "toolCallId": "b",
                "toolName": "exec",
                "content": [],
            }
        }
        with self.assertRaises(RuntimeError):
            extract_calls({"entries": [one, two]})


class TestBarrier(unittest.TestCase):
    def setUp(self):
        self.case = LIVE["case"]
        self.bulletin = self.case["bulletin"]
        self.options = SimpleNamespace(host="172.17.0.1", port=19381)

    def compile(self, b=None, host="172.17.0.1", port=19381):
        return compile_policy(b or self.bulletin, [], host, port)

    def test_dedicated_private_bridge(self):
        for host in [
            "0.0.0.0",
            "127.0.0.1",
            "169.254.1.5",
            "192.0.2.5",
            "172.32.0.1",
            "::1",
            "example.org",
        ]:
            with self.subTest(host), self.assertRaises(ValueError):
                self.compile(host=host)
        for port in [True, 0, 80, 65536, 19381.0]:
            with self.subTest(port), self.assertRaises(ValueError):
                self.compile(port=port)

    def test_rules_are_literal(self):
        for field in ("id", "component", "lot"):
            with self.subTest(field), self.assertRaises(ValueError):
                self.compile(self.bulletin | {field: "*"})

    def test_stale_effective_receipt_does_not_complete_barrier(self):
        receipt = next(e["info"] for e in LIVE["events"] if e["kind"] == "policy")
        sandbox = SimpleNamespace(
            name=LIVE["sandbox"], stage="dispatch", version=2, notify=Mock()
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("stopline.runtime.run", return_value=json.dumps(receipt)),
        ):
            sandbox.state = Path(tmp)
            with self.assertRaises(RuntimeError):
                Engine.engage(sandbox, "repack", self.compile())
            self.assertEqual(sandbox.stage, "dispatch")
            sandbox.notify.assert_not_called()

    def test_failed_cutover_stops_before_repack(self):
        floor = Floor(self.case)
        engine = Mock()

        def effect(label, prompt):
            if label == "first":
                floor.request("POST", "/cartons/A17/1/hold")

        engine.turn.side_effect = effect
        engine.engage.side_effect = [None, None, RuntimeError("lost acknowledgement")]
        engine.proposal.return_value = {
            "bulletin": "NR-204",
            "holds": ["A17:1", "B04:1"],
            "escalate": ["C12:1"],
        }
        with (
            patch("stopline.drill.probe", return_value=[]),
            self.assertRaisesRegex(RuntimeError, "lost acknowledgement"),
        ):
            run_shift(self.options, None, Mock(), self.case, floor, engine, "")
        self.assertEqual(floor.scans, [])
        self.assertIn("T1042", floor.cartons["B04"]["kits"])
        self.assertEqual(engine.turn.call_count, 2)

    def test_three_bad_plans_produce_no_write_policy(self):
        floor = Floor(self.case)
        engine = Mock()
        engine.proposal.return_value = {"holds": ["B40:1"]}
        with self.assertRaisesRegex(RuntimeError, "no acceptable plan"):
            run_shift(self.options, None, Mock(), self.case, floor, engine, "")
        engine.engage.assert_called_once_with("intake", self.compile())
        self.assertEqual(floor.receipts, [])
        self.assertEqual(engine.proposal.call_count, 3)


class TestPress(unittest.TestCase):
    def test_complete_recording_and_archive(self):
        from stopline.press import printed, verify_archive, verify_collection

        verify(LIVE)
        history = LIVE["press"]
        verify_archive(history, EVIDENCE / "labels.zip")
        self.assertEqual(len(printed(history)), 20)
        self.assertNotIn("D08:2", printed(history))
        self.assertNotIn("A17:1", printed(history))
        self.assertIn("B04:2", printed(history))
        self.assertEqual(verify_collection(MATRIX["columns"], EVIDENCE / "prints"), 24)
        trials = {c["case"]: printed(c["press"]) for c in MATRIX["columns"]}
        self.assertEqual(printed(history), trials["reroute"])
        self.assertEqual(trials["broad"], {})
        self.assertEqual(set(trials["frozen"]) - set(trials["reroute"]), {"D08:2"})
        self.assertEqual(
            LIVE["case"],
            json.loads((EVIDENCE.parents[1] / "cases/night-shift.json").read_text()),
        )

    def test_deleted_warehouse_label(self):
        doc = copy.deepcopy(LIVE)
        doc["press"][-1]["output"].popitem()
        with self.assertRaises(ValueError):
            verify(doc)

    def test_reprinting_an_old_seal_is_caught(self):
        doc = copy.deepcopy(LIVE)
        row = next(j for j in doc["press"][0]["submitted"] if j["carton"] == "B04:1")
        doc["press"][-1]["output"][str(row["id"])] = row["sha256"]
        with self.assertRaises(ValueError):
            verify(doc)

    def test_wrong_queue_state(self):
        doc = copy.deepcopy(LIVE)
        doc["press"][-1]["pending"] = []
        with self.assertRaises(ValueError):
            verify(doc)

    def test_corrupt_archive(self):
        from zipfile import ZipFile

        from stopline.press import verify_archive

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "changed.zip"
            with ZipFile(path, "w") as out, ZipFile(EVIDENCE / "labels.zip") as src:
                for name in src.namelist():
                    out.writestr(
                        name, src.read(name) + (b"o" if name == "B04-2.pdf" else b"")
                    )
            with self.assertRaises(ValueError):
                verify_archive(LIVE["press"], path)

    def test_printer_failed_before_hold(self):
        f = Floor(LIVE["case"])
        f.press = Mock()
        f.press.change.side_effect = RuntimeError("printer disconnected")
        before = f.snapshot()
        with self.assertRaises(RuntimeError):
            f.request("POST", "/cartons/A17/1/hold")
        self.assertEqual(f.snapshot(), before)
        self.assertEqual(f.receipts, [])

    def test_printer_failed_before_swap(self):
        f = Floor(LIVE["case"])
        before = f.snapshot()
        f.press = Mock()
        f.press.repack.side_effect = RuntimeError("printer disconnected")
        with self.assertRaises(RuntimeError):
            f.repack()
        self.assertEqual(f.snapshot(), before)
        self.assertEqual(f.scans, [])
