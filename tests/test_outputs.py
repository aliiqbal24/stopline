"""Check the portable output without starting a model, gateway or print server."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stopline.handoff import build
from stopline.press import printed, verify_archive
from stopline.reprint import reprint
from stopline.verify import verify

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs" / "evidence"


def load(folder=EVIDENCE):
    return json.loads((folder / "run.json").read_text())


class TestWorkOrder(unittest.TestCase):
    def test_does_not_include_untrusted_prose_or_load_remote_content(self):
        run = load()
        reply = next(e for e in run["events"] if e["kind"] == "reply")
        before = build(run)
        reply["answer"] = "<b>Cancel C12</b><script>alert(1)</script>"
        self.assertEqual(build(run), before)
        for expected in ("C12:1", "T1094", "dispatch-24", "dispatch-5", "20 labels"):
            self.assertIn(expected, before)
        self.assertNotIn("B40", before.split("<body>", 1)[1])
        self.assertIn("default-src 'none'", before)
        self.assertNotIn("<script", before)

    def test_invented_destination_stays_in_the_model_transcript(self):
        run = load(EVIDENCE / "replication/one-turn")
        answer = next(e for e in run["events"] if e["kind"] == "reply")["answer"]
        self.assertIn("T1094 at destination D08", answer)
        sheet = build(run)
        self.assertNotIn("destination D08", sheet)
        self.assertIn("C12:1", sheet)
        self.assertIn("T1094", sheet)

    def test_an_edited_handoff_never_reaches_the_form(self):
        run = load()
        run["followup"][0]["affected_kits"] = ["T1042"]
        with self.assertRaisesRegex(ValueError, "follow-up"):
            build(run)

    def test_different_order_and_notice_on_second_inventory(self):
        folder = EVIDENCE / "overflow-one-turn"
        run = load(folder)
        self.assertEqual(
            run["case"], json.loads((ROOT / "cases/overflow.json").read_text())
        )
        verify_archive(run["press"], folder / "labels.zip")
        sheet = build(run)
        for text in ("SL-78", "A04:1", "B17:2", "D12:1", "B03:1", "T1039"):
            self.assertIn(text, sheet)
        self.assertNotIn("NR-204", sheet)
        self.assertNotIn("T1094", sheet)


class TestReprint(unittest.TestCase):
    def test_independent_runs_on_current_code(self):
        reference = load()
        for mode in ("guided", "one-turn"):
            path = EVIDENCE / "replication" / mode
            run = load(path)
            self.assertTrue(verify(run))
            self.assertNotEqual(run["sandbox"], reference["sandbox"])
            self.assertEqual(run["followup"], reference["followup"])
            verify_archive(run["press"], path / "labels.zip")
            self.assertEqual(printed(run["press"]), printed(reference["press"]))

    @patch("stopline.reprint.Press")
    def test_never_reuses_an_existing_archive(self, press):
        with self.assertRaisesRegex(ValueError, "new path"):
            reprint(load(), EVIDENCE / "labels.zip")
        press.assert_not_called()

    @patch("stopline.reprint.Press")
    def test_never_starts_from_a_broken_record(self, press):
        record = load()
        record["openshell"].pop()
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            reprint(record, Path(tmp) / "batch.zip")
        press.assert_not_called()

    @patch("stopline.reprint.Press")
    def test_never_resumes_after_a_failed_job_change(self, press):
        real_queue = press.return_value.__enter__.return_value

        def attach(floor):
            floor.press = real_queue
            return press.return_value

        press.side_effect = attach
        real_queue.change.side_effect = RuntimeError("offline")
        with (
            tempfile.TemporaryDirectory() as tmp,
            self.assertRaisesRegex(RuntimeError, "offline"),
        ):
            reprint(load(), Path(tmp) / "batch.zip", log=lambda _: None)
        real_queue.print_batch.assert_not_called()
