"""Report tests: the numbers must explain their own direction and definition."""
from __future__ import annotations

import json
import unittest

from melody_audit.abc_parse import parse_abc_text
from melody_audit.analyze import analyze_melody
from melody_audit.config import load_config
from melody_audit.report import (format_console, format_console_many, format_json,
                                 format_markdown)


def analyze(body: str):
    text = ("X:1\nT:Test\nM:4/4\nL:1/4\nQ:1/4=100\n"
            "V: Vocal\nK:C\nV: Vocal\n" + body)
    return analyze_melody(parse_abc_text(text), load_config())


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.a = analyze("% verse\nCDEF GABc|\nCDEF GABc|\n"
                         "% chorus\ncdef gabc'|\ncdef gabc'|\n")

    def test_flatness_breakdown_adds_up(self):
        b = self.a.flatness_breakdown()
        self.assertGreater(b["checks"], 0)
        self.assertEqual(b["checks"], b["pass"] + b["warn"] + b["fail"])
        self.assertAlmostEqual(b["value"], (b["pass"] + 0.5 * b["warn"]) / b["checks"])
        self.assertTrue(b["higher_is_better"])

    def test_console_explains_direction(self):
        out = format_console(self.a)
        self.assertIn("higher is better", out)
        self.assertIn("PASS = no shortcoming", out)
        self.assertIn("scored weakness checks", out)
        self.assertIn("preserve checks are hard constraints", out)

    def test_console_many_prints_the_legend_once(self):
        out = format_console_many([self.a, self.a])
        self.assertEqual(out.count("how to read this"), 1)

    def test_markdown_explains_direction(self):
        out = format_markdown([self.a])
        self.assertIn("higher is better", out)
        self.assertIn("scored weakness checks", out)
        self.assertIn("How to read the numbers", out)
        self.assertIn("preserve checks are separate", out)

    def test_json_has_flatness_metadata(self):
        data = json.loads(format_json([self.a]))["analyses"][0]
        self.assertEqual(data["flatness_score"], data["flatness"]["value"])
        self.assertTrue(data["flatness"]["higher_is_better"])
        self.assertEqual(data["flatness"]["checks"],
                         data["flatness"]["pass"] + data["flatness"]["warn"]
                         + data["flatness"]["fail"])


if __name__ == "__main__":
    unittest.main()
