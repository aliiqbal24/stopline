import unittest
from itertools import pairwise

from stopline.__main__ import EVIDENCE, RUNS, load
from stopline.changes import receipts, stamp
from stopline.trace import Mismatch


class ChangeTests(unittest.TestCase):
    def test_all_shifts(self):
        for name, file, _ in RUNS:
            with self.subTest(run=name):
                run = load(EVIDENCE / file)
                record = receipts(run)
                self.assertEqual(record["sandbox"], run["sandbox"])
                items = record["changes"]
                self.assertEqual(len(items), 5)
                self.assertEqual(len(items[0]["added"]), 5)
                self.assertEqual(items[0]["active_hash"], items[2]["active_hash"])
                self.assertEqual(items[1]["added"], items[2]["removed"])
                self.assertEqual(items[3]["added"], items[4]["removed"])
                self.assertIn(items[2]["repack"]["denied"], items[2]["removed"])
                for old, new in pairwise(items):
                    self.assertEqual(old["active_hash"], new["previous_hash"])
                    self.assertEqual(old["active_version"], new["previous_version"])

    def test_separate_recordings(self):
        for prefix, gap in [("", 211), ("continuous", 134)]:
            with self.subTest(prefix=prefix):
                root = EVIDENCE / prefix
                record = receipts(load(root / "run.json"))
                self.assertEqual(record, load(root / "changes.json"))
                third = record["changes"][2]
                self.assertEqual(third["repack"]["ms_after_confirmation"], gap)
                self.assertEqual(third["repack"]["denied"], "POST /cartons/B04/1/hold")
                self.assertLess(third["loaded_utc"], third["confirmed_utc"])
                self.assertLess(third["confirmed_utc"], third["repack"]["scan_utc"])

    def test_same_millisecond_still_requires_confirmation_first(self):
        run = load(EVIDENCE / "overflow.json")
        events = run["events"]
        i = next(j for j, e in enumerate(events) if e["kind"] == "scan")
        self.assertEqual(events[i - 1]["stage"], "repack")
        self.assertEqual(events[i - 1]["at"], events[i]["at"])
        events[i], events[i - 1] = events[i - 1], events[i]
        with self.assertRaisesRegex(Mismatch, "repacked with write access"):
            receipts(run)

    def test_wrong_native_hash_never_emits_receipt(self):
        run = load(EVIDENCE / "run.json")
        item = next(i for i, x in enumerate(run["openshell"]) if "CONFIG:LOADED" in x)
        run["openshell"][item] = run["openshell"][item].replace("[hash:", "[hash:1")
        with self.assertRaises(Mismatch):
            receipts(run)

    def test_utc_format_preserves_milliseconds(self):
        self.assertEqual(stamp(1797759585.875), "2026-12-20T09:39:45.875Z")
        self.assertEqual(stamp(1.001), "1970-01-01T00:00:01.001Z")
