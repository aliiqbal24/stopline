"""Read the real collection when the optional Linux tools are installed."""

import shutil
import unittest

from stopline.__main__ import EVIDENCE
from stopline.scan import TOOLS, read_batches, reconcile
from stopline.trace import Mismatch


class LabelTests(unittest.TestCase):
    def setUp(self):
        self.carton = {"seal": 2, "kits": ["T1042", "T1120"]}

    text = "KIT SERIALS 02 UNITS T1120 T1042 SL-D08-2"
    bars = "CODE-128:SL-D08-2"

    def test_printed_order_is_irrelevant(self):
        self.assertEqual(
            reconcile("D08:2", self.carton, self.bars, self.text),
            ["T1120", "T1042"],
        )

    def test_carton_with_t_prefix_is_not_a_kit(self):
        text = "T26 02 CUTOFF 18:45 " + self.text.replace("D08", "T26")
        bars = self.bars.replace("D08", "T26")
        self.assertEqual(
            reconcile("T26:2", self.carton, bars, text), ["T1120", "T1042"]
        )
        with self.assertRaises(Mismatch):
            reconcile("T26:2", self.carton, bars, text.replace("T1120", "T26"))

    def test_printed_contents_and_count(self):
        for bad in ["T1120 T1120", "T1120", "T1120 T1042 T1121"]:
            with self.subTest(bad=bad), self.assertRaises(Mismatch):
                reconcile(
                    "D08:2",
                    self.carton,
                    self.bars,
                    self.text.replace("T1120 T1042", bad),
                )
        with self.assertRaises(Mismatch):
            reconcile(
                "D08:2",
                self.carton,
                self.bars,
                self.text.replace("02 UNITS", "03 UNITS"),
            )

    def test_right_caption_wrong_bars(self):
        for bars in ["CODE-128:SL-D08-1", "CODE-128:SL-B04-2", "CODE-39:SL-D08-2", ""]:
            with self.subTest(bars=bars), self.assertRaises(Mismatch):
                reconcile("D08:2", self.carton, bars, self.text)

    def test_right_bars_wrong_caption_or_carton(self):
        with self.assertRaises(Mismatch):
            reconcile("D08:2", self.carton, self.bars, self.text.replace("D08", "B04"))
        with self.assertRaises(Mismatch):
            reconcile("D08:2", {**self.carton, "seal": 1}, self.bars, self.text)

    @unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "needs Poppler and ZBar")
    def test_real_pdfs(self):
        n, trials = read_batches(EVIDENCE)
        self.assertEqual(n, 24)
        self.assertEqual(trials["frozen"], (21, [("D08:2", "T1042")]))
        self.assertEqual(trials["reroute"], (20, []))
        self.assertEqual(trials["broad"], (0, []))
        self.assertIn(("B04:1", "T1042"), trials["intake"][1])
