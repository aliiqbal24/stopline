"""Exercise the observer and offline checks with the published uncut shift."""

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stopline import follow
from stopline.__main__ import EVIDENCE, audit, load, verify_feed
from stopline.verify import verify


class LiveJournal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.work = self.home / ".stopline" / "20261220-112216-b66e14"
        self.work.mkdir(parents=True)
        self.source = EVIDENCE / "continuous"
        self.run = load(self.source / "run.json")
        self.log = []
        self.watch = follow.Observer(
            self.work, lambda k, **args: self.log.append({"kind": k, **args})
        )

    def journals(self):
        for target, key in (("events", "events"), ("printer", "press")):
            self.write(target, self.run[key])

    def write(self, target, entries):
        (self.work / (target + ".ndjson")).write_text(
            "".join(json.dumps(e) + "\n" for e in entries)
        )

    def copy_run(self):
        for f in ("labels.zip", "run.json"):
            shutil.copy(self.source / f, self.work / f)

    def test_only_the_run_directory_is_accepted(self):
        def line(p):
            return f"Private run directory {p}\n"

        link = self.work.with_name("20261220-112216-000000")
        link.symlink_to(self.work, target_is_directory=True)
        with patch.object(Path, "home", return_value=self.home):
            self.assertEqual(follow.workspace(line(self.work)), self.work)
            for p in (
                self.home,
                self.work.parent,
                link,
                self.work / "..",
                self.home / self.work.name,
            ):
                with self.subTest(p=p), self.assertRaises(ValueError):
                    follow.workspace(line(p))
            with self.assertRaises(ValueError):
                follow.workspace(str(self.work))

    def test_a_partial_line_never_updates_the_desk(self):
        journal = self.work / "events.ndjson"
        raw = json.dumps(self.run["events"][0])
        for text in (raw[:10], raw, raw + "\r"):
            journal.write_bytes(text.encode())
            self.watch.observe()
            self.assertEqual(self.log, [])
        journal.write_text(raw + "\n")
        self.watch.observe()
        self.watch.observe()
        self.assertEqual([e["kind"] for e in self.log], ["floor"])
        journal.write_text("")
        with self.assertRaisesRegex(ValueError, "journal changed"):
            self.watch.observe()

    def test_changed_logs_cannot_pass_as_live_decisions(self):
        self.watch.event(self.run["events"][0])
        lines = self.run["openshell"]
        self.watch.decisions(lines[:4])
        size = len(self.log)
        self.watch.decisions(lines[:4])
        self.assertEqual(len(self.log), size)
        with self.assertRaisesRegex(ValueError, "log prefix"):
            self.watch.decisions(lines[3:])

    def test_no_prose_or_paths_from_agent_plans(self):
        self.watch.event(
            {
                "kind": "proposal",
                "at": 1,
                "plan": {
                    "holds": ["A12:1", "bad", "A12:0", "B33:2/hold", "do nothing"]
                },
            }
        )
        self.assertEqual(self.log, [{"kind": "proposal", "at": 1, "holds": ["A12:1"]}])
        self.watch.event(
            {
                "kind": "reply",
                "at": 2,
                "tools": {"calls": 4},
                "answer": "the desk must never render this",
            }
        )
        self.assertEqual(self.log[-1], {"kind": "reply", "at": 2, "calls": 4})

    @patch("stopline.follow.run")
    def test_poll_deduplicates_and_finishes_from_the_verified_archive(self, cli):
        self.journals()
        lines = self.run["openshell"]
        cli.return_value = "\n".join(lines[:-2])
        self.watch.observe()
        self.assertEqual(
            cli.call_args.args[:3], ("openshell", "logs", self.run["sandbox"])
        )
        self.assertNotIn("verified", [e["kind"] for e in self.log])
        self.copy_run()
        self.watch.finish()
        self.assertEqual(self.log[-1]["kind"], "verified")
        self.assertEqual(self.log[-1]["calls"], 14)
        decisions = [e for e in self.log if e["kind"] == "decision"]
        self.assertEqual(len(decisions), 11)
        denied = [e["path"] for e in decisions if not e["allowed"]]
        self.assertEqual(denied, ["/cartons/B04/1/hold"])
        self.assertFalse(
            any(e["kind"] == "receipt" and e["path"] in denied for e in self.log)
        )
        batch = [e for e in self.log if e["kind"] == "printer"][-1]
        self.assertEqual(batch["printed"], 20)
        self.assertCountEqual(
            [k for k, i, state in batch["jobs"] if state == 4], ["A17:1", "D08:2"]
        )

    def test_mismatched_output_cannot_produce_a_verification_message(self):
        self.copy_run()
        self.journals()
        (self.work / "labels.zip").unlink()
        with self.assertRaises(FileNotFoundError):
            self.watch.finish()
        self.assertNotIn("verified", [e["kind"] for e in self.log])

    def test_no_overwriting_a_terminal_record(self):
        self.copy_run()
        self.journals()
        dest = self.work / "console.ndjson"
        dest.write_text("preserve this")
        src = io.StringIO(f"Private run directory {self.work}\n")
        out = io.StringIO()
        with (
            patch.object(Path, "home", return_value=self.home),
            patch("sys.stdin", src),
            patch("sys.stdout", out),
            patch("sys.stderr", io.StringIO()),
            self.assertRaises(FileExistsError),
        ):
            follow.main()
        self.assertEqual(dest.read_text(), "preserve this")
        self.assertEqual(json.loads(out.getvalue().splitlines()[-1])["kind"], "stop")

    def test_observer_cannot_display_an_unrecorded_result(self):
        feed = self.source / "feed.ndjson"
        rows = verify(self.run)
        verify_feed(self.run, rows, feed)
        for value in ('"printed": 20', '"allowed": false', '"requests": 11'):
            before = feed.read_text()
            self.assertIn(value, before)
            path = self.work / "feed.ndjson"
            path.write_text(before.replace(value, value.split(":")[0] + ": 432"))
            with self.subTest(value=value), self.assertRaises(ValueError):
                verify_feed(self.run, rows, path)

    @patch("subprocess.Popen", side_effect=AssertionError("not offline"))
    def test_full_check_is_offline(self, proc):
        text = []
        audit(EVIDENCE, text.append)
        proc.assert_not_called()
        self.assertIn("PASS", text[-1])
        self.assertIn("168 recorded hold attempts", "\n".join(text))
