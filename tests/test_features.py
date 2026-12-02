"""Feature robustness: two defensible definitions must keep the same sign.

The weak set is a sanity check, not a target.  These tests only ask whether a
feature's direction survives a reasonable change of definition; they do not fit
weights or tune thresholds.
"""
from __future__ import annotations

import statistics
import unittest
from pathlib import Path
from typing import Callable, List

from melody_audit.analyze import analyze_file
from melody_audit.config import load_config
from melody_audit.features import FEATURES, feature_values
from melody_audit.checks.common import entropy_bits

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config()


def _melodies(group: str):
    return [analyze_file(str(p), cfg=CFG).melody
            for p in sorted((ROOT / "calibration" / group).glob("*.abc"))]


def _med(fn: Callable, melodies) -> float:
    return statistics.median([fn(m) for m in melodies])


class SignRobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.liked = _melodies("liked")
        cls.weak = _melodies("weak")

    def assert_same_sign(self, primary, alternative, expected: str):
        """``expected`` is '+' when liked should be higher, '-' when lower."""
        for label, fn in (("primary", primary), ("alternative", alternative)):
            l, w = _med(fn, self.liked), _med(fn, self.weak)
            sign = "+" if l > w else "-"
            with self.subTest(definition=label):
                self.assertEqual(sign, expected,
                                 f"{label}: liked {l:.4f} vs weak {w:.4f}")

    def test_repeat_ratio(self):
        from melody_audit.features import repeat_ratio
        self.assert_same_sign(lambda m: repeat_ratio(m),
                              lambda m: repeat_ratio(m, within_lines=True), "+")

    def test_step_ratio(self):
        from melody_audit.features import step_ratio
        self.assert_same_sign(lambda m: step_ratio(m),
                              lambda m: step_ratio(m, within_lines=True), "-")

    def test_leap_ratio(self):
        from melody_audit.features import leap_ratio
        self.assert_same_sign(lambda m: leap_ratio(m),
                              lambda m: leap_ratio(m, min_semitones=4), "+")

    def test_downbeat_start_share(self):
        from melody_audit.features import downbeat_start_share
        self.assert_same_sign(lambda m: downbeat_start_share(m),
                              lambda m: downbeat_start_share(m, tolerance_beats=0.25), "-")

    def test_short_mid_line_rests(self):
        from melody_audit.features import short_mid_line_rests
        self.assert_same_sign(lambda m: short_mid_line_rests(m),
                              lambda m: short_mid_line_rests(m, inner_only=True), "+")

    def test_line_end_rest_or_hold(self):
        from melody_audit.features import line_end_rest_or_hold
        self.assert_same_sign(lambda m: line_end_rest_or_hold(m),
                              lambda m: line_end_rest_or_hold(m, include_hold=False), "-")

    def test_notes_per_second_two_defensible_definitions(self):
        from melody_audit.features import notes_per_second
        self.assert_same_sign(lambda m: notes_per_second(m),
                              lambda m: notes_per_second(m, exclude_all_rests=True), "+")

    def test_dominant_length_share(self):
        from melody_audit.features import dominant_length_share
        self.assert_same_sign(lambda m: dominant_length_share(m),
                              lambda m: dominant_length_share(m, top_n=2), "+")

    def test_length_entropy(self):
        from melody_audit.features import length_entropy
        self.assert_same_sign(
            length_entropy,
            lambda m: statistics.mean([entropy_bits([n.dur for n in ln.notes])
                                       for ln in m.lines]), "-")

    def test_notes_per_second_is_fragile_when_interludes_are_included(self):
        """Including long rests flips the sign, so density stays info-only."""
        from melody_audit.features import notes_per_second

        def span_including_interludes(m):
            span = float(m.notes[-1].end - m.notes[0].onset) * m.sec_per_beat
            return len(m.notes) / span if span > 0 else 0.0

        primary = _med(notes_per_second, self.liked) > _med(notes_per_second, self.weak)
        naive = _med(span_including_interludes, self.liked) > _med(span_including_interludes, self.weak)
        self.assertTrue(primary)
        self.assertFalse(naive, "the interlude-inclusive definition should flip, not replicate")


class FeatureMetadataTests(unittest.TestCase):
    def test_every_feature_has_a_definition_and_positive_floor(self):
        for key, spec in FEATURES.items():
            with self.subTest(feature=key):
                self.assertTrue(spec.definition.strip())
                self.assertGreater(spec.floor, 0)
                self.assertIn(spec.role, {"score", "flag", "info"})
                self.assertIn(spec.direction, {"higher", "lower", "none"})

    def test_repeat_and_step_are_one_family(self):
        melodies = _melodies("liked")
        reps = [feature_values(m)["repeat_ratio"] for m in melodies]
        steps = [feature_values(m)["step_ratio"] for m in melodies]
        mr, ms = statistics.mean(reps), statistics.mean(steps)
        cov = sum((r - mr) * (s - ms) for r, s in zip(reps, steps))
        den = (sum((r - mr) ** 2 for r in reps) * sum((s - ms) ** 2 for s in steps)) ** 0.5
        corr = cov / den if den else 0.0
        self.assertLess(corr, -0.7,
                        "repeat and step are the same family; they must not be weighted twice")

    def test_long_intro_rests_do_not_inflate_short_rests(self):
        # A file with a long intro rest and one short inner rest must not count
        # the intro as a "short mid-line rest".
        from melody_audit.abc_parse import parse_abc_text
        from melody_audit.features import short_mid_line_rests
        text = ("X:1\nM:4/4\nL:1/8\nQ:1/4=100\nV: Vocal\nK:C\nV: Vocal\n"
                "z8|CDEFzGAB|\n")
        m = parse_abc_text(text)
        self.assertGreater(short_mid_line_rests(m), 0)
        self.assertLess(short_mid_line_rests(m), 0.2)


if __name__ == "__main__":
    unittest.main()
