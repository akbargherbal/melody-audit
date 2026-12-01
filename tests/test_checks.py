"""Behavioural tests for the five check groups, using small synthetic melodies."""
from __future__ import annotations

import unittest

from melody_audit.abc_parse import parse_abc_text
from melody_audit.analyze import analyze_melody
from melody_audit.checks.common import FAIL, PASS, WARN
from melody_audit.config import load_config


def analyze(body: str, *, unit: str = "1/4", meter: str = "4/4", key: str = "C",
            scale: str | None = None):
    text = (f"X:1\nT:Test\nM:{meter}\nL:{unit}\nQ:1/4=100\n"
            f"V: Vocal\nK:{key}\nV: Vocal\n{body}")
    return analyze_melody(parse_abc_text(text), load_config(), scale_spec=scale)


class RhythmTests(unittest.TestCase):
    def test_uniform_quarter_notes_are_flagged(self):
        a = analyze("% verse\nCDEF GABc|\nCDEF GABc|\n"
                    "% chorus\nCDEF GABc|\nCDEF GABc|\n")
        self.assertEqual(a.by_name("dominant note length").status, FAIL)
        self.assertEqual(a.by_name("length variety (entropy)").status, FAIL)
        self.assertEqual(a.by_name("line-final hold").status, FAIL)
        self.assertEqual(a.by_name("mixed lengths within lines").status, FAIL)

    def test_held_final_notes_pass(self):
        a = analyze("% verse\nCDEF GABC8|\nCDEF GABC8|\n"
                    "% chorus\ncdef gabc8|\ncdef gabc8|\n")
        self.assertEqual(a.by_name("line-final hold").status, PASS)

    def test_mixed_lengths_within_a_line(self):
        # Short notes then a long one: the line is not single-pace and ends held.
        a = analyze("% verse\nC2DEFG8|\nC2DEFG8|\n"
                    "% chorus\nc2defg8|\nc2defg8|\n")
        self.assertEqual(a.by_name("mixed lengths within lines").status, PASS)
        self.assertEqual(a.by_name("line-final hold").status, PASS)


class MotifTests(unittest.TestCase):
    def test_plain_scale_run_is_a_bad_hook(self):
        a = analyze("% verse\nCDEF GABC|\nCDEF GABC|\n"
                    "% chorus\ncdef gabc'|\ncdef gabc'|\n")
        r = a.by_name("hook has a leap, is not a scale run")
        self.assertEqual(r.status, FAIL)
        self.assertIn("plain scale run", r.summary)

    def test_verse_line_two_echoes_line_one(self):
        a = analyze("% verse\nCDEFGABC|\nCDEFGABD|\n"
                    "% chorus\ncdefgabc'|\ncdefgabc'|\n")
        self.assertEqual(a.by_name("verse line 2 echoes line 1").status, PASS)

    def test_opening_shape_returns_in_chorus(self):
        a = analyze("% verse\nCDEFGABC|\nCDEFGABC|\n"
                    "% chorus\ncdefgabc'|\ncdefgabc'|\n")
        self.assertEqual(a.by_name("opening shape returns in later sections").status, PASS)


class ContrastTests(unittest.TestCase):
    def test_higher_chorus_passes(self):
        a = analyze("% verse\nCDEF GABc|\nCDEF GABc|\n"
                    "% chorus\ncdef gabc'|\ncdef gabc'|\n")
        self.assertEqual(a.by_name("chorus sits above verse").status, PASS)

    def test_lower_chorus_fails(self):
        # Same octave range, but the chorus sits below the verse.
        a = analyze("% verse\ncdefgabc'|\ncdefgabc'|\n"
                    "% chorus\ncdefgabc|\ncdefgabc|\n")
        self.assertEqual(a.by_name("chorus sits above verse").status, FAIL)

    def test_busier_verse_fails_the_density_check(self):
        a = analyze("% verse\nCDEFGABc|\nCDEFGABc|\n"
                    "% chorus\nc4 d4 e4 f4|\nc4 d4 e4 f4|\n", unit="1/8")
        self.assertEqual(a.by_name("chorus at least as busy as verse").status, FAIL)


class PhrasingTests(unittest.TestCase):
    def test_all_downbeat_starts_warn(self):
        a = analyze("% verse\nCDEF GABc|\nCDEF GABc|\n"
                    "% chorus\nCDEF GABc|\nCDEF GABc|\n")
        self.assertEqual(a.by_name("phrases lead in (not always on the downbeat)").status, WARN)

    def test_pickup_starts_pass(self):
        # The second line begins half a beat before the next downbeat.
        a = analyze("% verse\nCDEF GABc|\nz7 C DEFGABc|\n"
                    "% chorus\ncdef gabc'|\ncdef gabc'|\n", unit="1/8")
        r = a.by_name("phrases lead in (not always on the downbeat)")
        self.assertEqual(r.status, PASS)
        self.assertGreaterEqual(r.metrics["pickups"], 1)


class PreserveTests(unittest.TestCase):
    def test_inner_rest_is_flagged(self):
        a = analyze("% verse\nCDEFz4GABc|\nCDEFGABc|\n")
        self.assertEqual(a.by_name("rests only at line ends").status, FAIL)

    def test_no_inner_rest_passes(self):
        a = analyze("% verse\nCDEFGABc|\nCDEFGABc|\n")
        self.assertEqual(a.by_name("rests only at line ends").status, PASS)

    def test_notes_outside_the_target_scale_fail(self):
        a = analyze("% verse\nCDE^F^GABc|\nCDEFGABc|\n", scale="C ionian")
        self.assertEqual(a.by_name("target scale conformity").status, FAIL)

    def test_characteristic_note_is_required(self):
        without = analyze("% verse\nDEFGABCD|\nDEFGABCD|\n", key="Dm", scale="D phrygian")
        self.assertEqual(without.by_name("characteristic scale notes").status, FAIL)
        with_note = analyze("% verse\nD_EFGABCD|\nD_EFGABCD|\n", key="Dm", scale="D phrygian")
        self.assertEqual(with_note.by_name("characteristic scale notes").status, PASS)

    def test_long_phrase_is_flagged(self):
        # 30 eighth notes in one physical line; the segmenter splits it, but each
        # half is still long enough to trigger the breathability warning.
        a = analyze("% verse\n" + "CDEFGABc" * 4 + "|\n")
        self.assertIn(a.by_name("phrases short enough to breathe").status, (WARN, FAIL))


if __name__ == "__main__":
    unittest.main()
