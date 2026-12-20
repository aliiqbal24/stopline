"""The standalone diagnostic should agree with all independently checked runs."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from unittest.mock import patch

from stopline.__main__ import EVIDENCE, ROOT, RUNS, load
from stopline.verify import PHASES, verify
from tools import whichpolicy as tool


def sample():
    return load(EVIDENCE / "continuous/run.json")


class Timeline(unittest.TestCase):
    def test_all_completed_runs_match_full_verifier(self):
        files = [EVIDENCE / f for _, f, _ in RUNS]
        files.extend((ROOT / "field").rglob("run.json"))
        count = denied = 0
        for path in files:
            with self.subTest(record=path):
                data = load(path)
                expected = verify(data)
                result = tool.report(*tool.recorded(data))
                for row in result["loads"]:
                    for event in row["decisions"]:
                        original = expected.pop(0)
                        self.assertEqual(original["stage"], PHASES[row["version"] - 1])
                        self.assertEqual(original["method"], event["method"])
                        self.assertEqual(
                            original["allowed"], event["verdict"] == "ALLOWED"
                        )
                        count += 1
                        denied += not original["allowed"]
                self.assertFalse(expected)
        self.assertEqual((len(files), count, denied), (38, 436, 59))

    def test_standalone_returns_example_matches_published_output(self):
        record = ROOT / "tools" / "returns.json"
        result = tool.report(*tool.recorded(load(record)), routes=True)
        self.assertEqual(
            [len(r["decisions"]) for r in result["loads"]], [1, 1, 2, 1, 2]
        )
        withdrawn = [
            (r["version"], d["last_literal_version"])
            for r in result["loads"]
            for d in r["decisions"]
            if d["verdict"] == "DENIED"
        ]
        self.assertEqual(withdrawn, [(3, 2), (5, 4)])
        block = (
            (ROOT / "tools/README.md").read_text().split("```text\n")[1].split("```")[0]
        )
        console = subprocess.check_output(
            [
                sys.executable,
                "-I",
                str(ROOT / "tools/whichpolicy.py"),
                "--record",
                str(record),
                "--routes",
            ],
            text=True,
        )
        self.assertTrue(console.startswith(block))

    def test_previous_literal_and_hash_reuse(self):
        data = tool.report(*tool.recorded(sample()), routes=True)
        first, second, third, fourth, fifth = data["loads"]
        self.assertEqual(
            [x["same_hash_as"] for x in data["loads"]], [None, None, 1, None, 1]
        )
        self.assertEqual(first["hash"], fifth["hash"])
        self.assertEqual(second["added"], third["removed"])
        self.assertEqual(fourth["added"], fifth["removed"])
        blocked = [d for d in third["decisions"] if d["verdict"] == "DENIED"]
        self.assertEqual(len(blocked), 1)
        self.assertTrue(blocked[0]["literal"].endswith("/cartons/B04/1/hold"))
        self.assertEqual(blocked[0]["last_literal_version"], 2)
        self.assertNotIn("gateway_loaded_utc", third)

    def test_output_omits_raw_urls_and_undocumented_destinations(self):
        record = sample()
        lines = record["openshell"]
        i = next(i for i, s in enumerate(lines) if "DENIED" in s)
        lines[i] = lines[i].replace(
            "/cartons/B04/1/hold", "/cartons/B04/1/hold?token=private"
        )
        lines.append(lines[-1].replace("/floor", "/unlisted"))
        for routes in [True, False]:
            text = json.dumps(tool.report(*tool.recorded(record), routes=routes))
            self.assertNotIn("private", text)
            self.assertNotIn("unlisted", text)
            self.assertNotIn("http://", text)
            self.assertEqual("/cartons/B04/1/hold" in text, routes)
            self.assertEqual("172.17.0.1" in text, routes)

    def test_wildcards_are_never_expanded(self):
        _, policies, _, _ = tool.recorded(sample())
        policy = policies[1]["policy"]
        service = policy["network_policies"]["stopline"]
        end = service["endpoints"][0]
        end["rules"] = [{"allow": {"method": "POST", "path": "/cartons/*/*/hold"}}]
        self.assertFalse(tool.literals(policy))

    def test_incomplete_history_and_conflicting_loads(self):
        name, policies, lines, _ = tool.recorded(sample())
        j = next(i for i, s in enumerate(lines) if "Policy reloaded" in s)
        for invalid in (
            lines[1:],
            lines[:j] + lines[j + 1 :],
            lines[: j + 1] + lines[j:],
            lines + [lines[-2]],
            [s.replace("[version:1]", "[version:3]") for s in lines],
            [
                s.replace(
                    "policy_hash:" + policies[1]["hash"], "policy_hash:" + "a" * 64
                )
                for s in lines
            ],
            [s.replace("engine:l7", "engine:other") for s in lines],
        ):
            with self.assertRaises(tool.Incomplete):
                tool.report(name, policies, invalid)

    def test_same_millisecond_decisions_within_one_revision_keep_their_order(self):
        name, policies, lines, _ = tool.recorded(sample())
        lines[2] = lines[1].split(" ", 1)[0] + " " + lines[2].split(" ", 1)[1]
        result = tool.report(name, policies, lines, routes=True)
        first, second = result["loads"][0]["decisions"][:2]
        self.assertEqual(first["native_utc"], second["native_utc"])
        self.assertTrue(first["literal"].endswith("/intake"))
        self.assertTrue(second["literal"].endswith("/bulletins/NR-204"))

    def test_tied_boundary_has_no_firm_attribution(self):
        name, policies, lines, _ = tool.recorded(sample())
        lines[1] = lines[0].split(" ", 1)[0] + " " + lines[1].split(" ", 1)[1]
        with self.assertRaisesRegex(tool.Incomplete, "tied"):
            tool.report(name, policies, lines)

    def test_mismatched_policy_inspections(self):
        name, policies, lines, _ = tool.recorded(sample())
        for field, new in (
            ("version", 4),
            ("sandbox", "other"),
            ("scope", "global"),
            ("hash", "a" * 64),
            ("policy", {}),
        ):
            changed = deepcopy(policies)
            changed[2][field] = new
            with self.assertRaises(tool.Incomplete):
                tool.report(name, changed, lines)
        data = sample()
        next(e for e in data["events"] if e["kind"] == "policy")["info"]["status"] = (
            "pending"
        )
        with self.assertRaises(tool.Incomplete):
            tool.recorded(data)

    def test_one_file_offline_command(self):
        p = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "tools/whichpolicy.py"),
                "--record",
                str(EVIDENCE / "continuous/run.json"),
                "--json",
            ],
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual(json.loads(p.stdout), tool.report(*tool.recorded(sample())))


class LiveReads(unittest.TestCase):
    def setUp(self):
        self.name, policies, self.lines, _ = tool.recorded(sample())
        self.box = {
            "id": "test-id",
            "name": self.name,
            "workspace": "default",
            "main_process_instance_id": "process-a",
            "phase": "Ready",
            "restart_count": 0,
            "current_policy_version": 5,
            "policy_source": "sandbox",
        }
        self.active = deepcopy(policies[-1])
        self.history = {"revisions": [], "next_page_token": ""}
        self.revs = {}
        for p in policies:
            item = {k: p[k] for k in ("version", "hash", "sandbox", "scope")}
            i = item["version"]
            item.update(
                loaded_at_ms=1000 * i, status="loaded" if i == 5 else "superseded"
            )
            self.revs[str(i)] = {**item, "active_version": 5, "policy": p["policy"]}
            self.history["revisions"].insert(0, item)
        self.sequence = []
        self.enterContext(patch.object(tool, "read_cli", side_effect=self.reader))

    def reader(self, *args):
        self.sequence.append(args)
        self.assertIn(self.name, args)
        if args[:2] == ("sandbox", "get"):
            return deepcopy(self.box)
        if args[:2] == ("policy", "list"):
            return deepcopy(self.history)
        if args[:2] == ("policy", "get"):
            if "--rev" in args:
                return deepcopy(self.revs[args[args.index("--rev") + 1]])
            return deepcopy(self.active)
        if args[0] == "logs":
            return self.lines
        self.fail("Expected only read operations")

    def test_named_sandbox_and_separate_timestamps(self):
        r = tool.report(*tool.collect(self.name))
        self.assertEqual(r["sandbox_id"], self.box["id"])
        self.assertEqual(len(self.sequence), 12)
        self.assertEqual(r["loads"][0]["gateway_loaded_utc"], tool.utc(1000))
        self.assertNotEqual(r["loads"][0]["native_loaded_utc"], tool.utc(1000))

    def test_wrong_sandbox_or_missing_revision(self):
        for name in ("", "--help", "two names"):
            with self.assertRaises(tool.Incomplete):
                tool.collect(name)
        self.assertFalse(self.sequence)
        self.history["next_page_token"] = "another-page"
        with self.assertRaises(tool.Incomplete):
            tool.collect(self.name)
        self.history["next_page_token"] = ""
        self.history["revisions"][1].pop("loaded_at_ms")
        with self.assertRaises(tool.Incomplete):
            tool.collect(self.name)

    def test_stored_revision_disagrees_with_history(self):
        self.revs["2"]["hash"] = "b" * 64
        with self.assertRaises(tool.Incomplete):
            tool.collect(self.name)

    def test_replacement_during_read(self):
        def changed(*args):
            result = self.reader(*args)
            if args[0] == "logs":
                self.box["id"] = "different"
            return result

        with (
            patch.object(tool, "read_cli", side_effect=changed),
            self.assertRaisesRegex(tool.Incomplete, "changed"),
        ):
            tool.collect(self.name)
