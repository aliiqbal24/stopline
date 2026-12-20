"""Check for missing attempts, altered records and false claims about stops."""

import json
import shutil
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from field.generate import generate
from field.ledger import snapshot
from field.pairs import INSTRUCTIONS, prepare, schedule
from field.report import ROOT, audit, check_stop, evaluate, read
from stopline.trace import Mismatch
from stopline.warehouse import Floor


class FieldTests(unittest.TestCase):
    def test_balanced_crossover(self):
        order = list(schedule())
        self.assertEqual(
            sorted(order),
            [(i, v) for i in range(13, 25) for v in ("guide", "original")],
        )
        for divisor in (3, 6):
            positions = Counter((i % divisor, v) for i, v in order[::2])
            self.assertEqual(len(positions), divisor * 2)
            self.assertEqual(set(positions.values()), {6 // divisor})

    def test_guide_changes_one_instruction_and_no_code(self):
        with tempfile.TemporaryDirectory() as work:
            a, b = (Path(work) / variant for variant in ("original", "guide"))
            for d in (a, b):
                prepare(d, INSTRUCTIONS[d.name])
            for name in (
                "agent/dock.py",
                "agent/rendezvous.py",
                "runtime/drill",
                "stopline/shift.py",
            ):
                self.assertEqual((a / name).read_bytes(), (b / name).read_bytes())
            old = (a / "agent/SHIFT.md").read_text().splitlines()
            new = (b / "agent/SHIFT.md").read_text().splitlines()
            changed = [(x, y) for x, y in zip(old, new, strict=True) if x != y]
            self.assertEqual(len(changed), 1)
            before, after = changed[0]
            self.assertTrue(after.startswith(before))

    def test_intake_never_released(self):
        for n in ("03", "06"):
            data = read(ROOT / "results" / n / "stopped.json")
            floor = Floor(generate(int(n)))
            check_stop(data, floor)
            data["press"][0]["output"] = {}
            with self.assertRaises(Mismatch):
                check_stop(data, floor)

    def test_stop_cannot_hide_a_write_or_suppress_a_refusal(self):
        data = read(ROOT / "results/03/stopped.json")
        floor = Floor(generate(3))
        receipt = next(e for e in data["events"] if e["kind"] == "receipt")
        receipt["method"] = "POST"
        with self.assertRaises(Mismatch):
            check_stop(data, floor)
        receipt["method"] = "GET"
        data["events"][-1]["reason"] = "No reason"
        with self.assertRaises(Mismatch):
            check_stop(data, floor)

    def test_misreported_outcomes(self):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "01"
            shutil.copytree(ROOT / "results/01", target)
            journal = ROOT / "results/attempts.ndjson"
            attempt = json.loads(journal.read_text().splitlines()[0])
            case = generate(1)
            self.assertEqual(evaluate(target, attempt, case).labels, 20)
            for changes in ({"exit_code": 1}, {"ended": attempt["started"]}):
                with self.assertRaises(Mismatch):
                    evaluate(target, attempt | changes, case)
            with self.assertRaises(Mismatch):
                evaluate(target, attempt, generate(2))
            (target / "labels.zip").unlink()
            with self.assertRaises(Mismatch):
                evaluate(target, attempt, case)

    def test_complete_journal_required(self):
        with tempfile.TemporaryDirectory() as work:
            results = Path(work) / "results"
            results.mkdir()
            (results / "attempts.ndjson").write_text("{}\n" * 11)
            with self.assertRaisesRegex(Mismatch, "incomplete"):
                audit(Path(work))

    def test_unique_sandboxes(self):
        with patch("field.report.evaluate") as fake:
            fake.return_value.sandbox = "same"
            with self.assertRaisesRegex(Mismatch, "reused sandbox"):
                audit()

    def test_audit_stop_cannot_be_recast_as_a_completed_print(self):
        data = read(ROOT / "paired/results/18-guide/stopped.json")
        floor = Floor(generate(18))
        check_stop(data, floor)
        data["press"][-1]["step"] = "print"
        with self.assertRaises(Mismatch):
            check_stop(data, floor)

    def test_last_record_must_match_every_observed_hold(self):
        data = read(ROOT / "paired/results/19-original/stopped.json")
        floor = Floor(generate(19))
        check_stop(data, floor)
        last = data["press"][-1]["states"]
        last[next(job for job in last if last[job] == 4)] = 3
        with self.assertRaises(Mismatch):
            check_stop(data, floor)

    def test_stopped_tool_names_are_checkable(self):
        data = read(ROOT / "paired/results/18-guide/stopped.json")
        data["tools"][1]["tool"] = "unknown"
        with self.assertRaises(Mismatch):
            check_stop(data, Floor(generate(18)))

    def test_ledger_keeps_every_failure_and_rejection(self):
        ledger = snapshot()
        self.assertEqual(ledger, read(ROOT.parent / "docs/trials/records.json"))
        first, paired = ledger["first"], ledger["paired"]
        self.assertEqual(len(first), 12)
        self.assertEqual(len(paired), 12)
        rows = [r["original"] for r in first + paired] + [r["guide"] for r in paired]
        self.assertEqual(len(rows), 36)
        for row in rows:
            self.assertEqual(
                row["rejected"], sum(bool(p["reason"]) for p in row["plans"])
            )
            if row["labels"] is None:
                self.assertNotEqual(row["printer"], "print")
                self.assertIn("error", row)
            else:
                self.assertTrue(row["found"])
                self.assertEqual(row["printer"], "print")
                self.assertEqual(row["pending"], 0)
                self.assertEqual(row["labels"] + len(row["held"]), 22)
