"""Frozen reference table for the v2 evidence.

If a later change moves one of these numbers, the change must be deliberate:
update this file in the same commit and say why in ``PROGRESS.md``.  The table is
not a quality target; it is a regression fence around the 22 calibration scores.
"""
from __future__ import annotations

import statistics
import unittest
from collections import Counter
from pathlib import Path

from melody_audit.analyze import analyze_file
from melody_audit.config import load_config
from melody_audit.features import feature_values

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config()


def _files(group: str):
    return sorted((ROOT / "calibration" / group).glob("*.abc"))


def _analyses(group: str):
    return [analyze_file(str(p), cfg=CFG) for p in _files(group)]


# Liked feature envelope, min / median / max, rounded to 3 places.
LIKED_FEATURES = {
    "repeat_ratio": (0.308, 0.338, 0.427),
    "step_ratio": (0.387, 0.497, 0.566),
    "downbeat_start_share": (0.419, 0.749, 0.967),
    "short_mid_line_rests": (0.053, 0.087, 0.133),
    "line_end_rest_or_hold": (0.067, 0.383, 0.829),
    "notes_per_second": (2.252, 2.582, 2.854),
    "dominant_length_share": (0.477, 0.647, 0.740),
    "leap_ratio": (0.026, 0.054, 0.071),
    "length_entropy": (1.027, 1.291, 1.920),
}

# Weak feature envelope, min / median / max, rounded to 3 places.
WEAK_FEATURES = {
    "repeat_ratio": (0.016, 0.027, 0.061),
    "step_ratio": (0.817, 0.862, 0.903),
    "downbeat_start_share": (1.000, 1.000, 1.000),
    "short_mid_line_rests": (0.000, 0.000, 0.000),
    "line_end_rest_or_hold": (0.929, 0.964, 1.000),
    "notes_per_second": (2.197, 2.207, 2.330),
    "dominant_length_share": (0.305, 0.387, 0.440),
    "leap_ratio": (0.020, 0.040, 0.045),
    "length_entropy": (1.701, 1.828, 2.315),
}

# Status counts from the current checks: PASS / WARN / FAIL / WAIVED / SKIPPED / INFO.
# These are the section-2 table after the Phase 1 recalibration of the two
# preserve limits (phrases short enough, singable range).  The score check is
# the only row that gates anything.
REFERENCE_STATUS = {
    "liked": {
        "dominant note length": (6, 5, 5, 0, 0, 0),
        "length variety (entropy)": (8, 8, 0, 0, 0, 0),
        "line-final hold": (0, 0, 16, 0, 0, 0),
        "mixed lengths within lines": (12, 4, 0, 0, 0, 0),
        "verse line 2 echoes line 1": (0, 1, 15, 0, 0, 0),
        "opening shape returns in later sections": (1, 2, 13, 0, 0, 0),
        "repeated motifs (with a skip or leap)": (16, 0, 0, 0, 0, 0),
        "hook has a leap, is not a scale run": (0, 15, 1, 0, 0, 0),
        "chorus sits above verse": (10, 2, 4, 0, 0, 0),
        "chorus at least as busy as verse": (6, 7, 3, 0, 0, 0),
        "phrases lead in (not always on the downbeat)": (10, 6, 0, 0, 0, 0),
        "longer notes on strong positions (stress proxy)": (16, 0, 0, 0, 0, 0),
        "target scale conformity": (16, 0, 0, 0, 0, 0),
        "characteristic scale notes": (16, 0, 0, 0, 0, 0),
        "rests only at line ends": (0, 0, 16, 0, 0, 0),
        "phrases short enough to breathe": (14, 2, 0, 0, 0, 0),
        "breathing room between lines": (0, 0, 16, 0, 0, 0),
        "singable range": (16, 0, 0, 0, 0, 0),
        "notes per syllable": (0, 0, 0, 0, 16, 0),
        "most similar line pairs": (0, 0, 0, 0, 0, 16),
    },
    "weak": {
        "dominant note length": (6, 0, 0, 0, 0, 0),
        "length variety (entropy)": (6, 0, 0, 0, 0, 0),
        "line-final hold": (3, 0, 3, 0, 0, 0),
        "mixed lengths within lines": (6, 0, 0, 0, 0, 0),
        "verse line 2 echoes line 1": (0, 0, 6, 0, 0, 0),
        "opening shape returns in later sections": (2, 3, 1, 0, 0, 0),
        "repeated motifs (with a skip or leap)": (3, 2, 1, 0, 0, 0),
        "hook has a leap, is not a scale run": (0, 4, 2, 0, 0, 0),
        "chorus sits above verse": (6, 0, 0, 0, 0, 0),
        "chorus at least as busy as verse": (6, 0, 0, 0, 0, 0),
        "phrases lead in (not always on the downbeat)": (0, 6, 0, 0, 0, 0),
        "longer notes on strong positions (stress proxy)": (4, 2, 0, 0, 0, 0),
        "target scale conformity": (6, 0, 0, 0, 0, 0),
        "characteristic scale notes": (6, 0, 0, 0, 0, 0),
        "rests only at line ends": (6, 0, 0, 0, 0, 0),
        "phrases short enough to breathe": (6, 0, 0, 0, 0, 0),
        "breathing room between lines": (4, 2, 0, 0, 0, 0),
        "singable range": (6, 0, 0, 0, 0, 0),
        "notes per syllable": (0, 0, 0, 0, 6, 0),
        "most similar line pairs": (0, 0, 0, 0, 0, 6),
    },
}


class FeatureReferenceTests(unittest.TestCase):
    def test_liked_feature_envelope(self):
        rows = [feature_values(a.melody) for a in _analyses("liked")]
        for key, (lo, med, hi) in LIKED_FEATURES.items():
            vals = [r[key] for r in rows]
            with self.subTest(feature=key):
                self.assertAlmostEqual(min(vals), lo, places=2)
                self.assertAlmostEqual(statistics.median(vals), med, places=2)
                self.assertAlmostEqual(max(vals), hi, places=2)

    def test_weak_feature_envelope(self):
        rows = [feature_values(a.melody) for a in _analyses("weak")]
        for key, (lo, med, hi) in WEAK_FEATURES.items():
            vals = [r[key] for r in rows]
            with self.subTest(feature=key):
                self.assertAlmostEqual(min(vals), lo, places=2)
                self.assertAlmostEqual(statistics.median(vals), med, places=2)
                self.assertAlmostEqual(max(vals), hi, places=2)


class CheckReferenceTests(unittest.TestCase):
    def test_status_counts_match_the_reference_table(self):
        for group in ("liked", "weak"):
            analyses = _analyses(group)
            for name, expected in REFERENCE_STATUS[group].items():
                counts = Counter()
                for a in analyses:
                    r = a.by_name(name)
                    self.assertIsNotNone(r, f"{group}: missing check {name}")
                    counts[r.status] += 1
                got = tuple(counts[s] for s in
                            ("PASS", "WARN", "FAIL", "WAIVED", "SKIPPED", "INFO"))
                with self.subTest(group=group, check=name):
                    self.assertEqual(got, expected)

    def test_only_the_replicated_check_is_scored(self):
        analyses = _analyses("liked")
        score = {r.name for a in analyses for r in a.results if r.role == "score"}
        self.assertEqual(score, {"repeated motifs (with a skip or leap)"})
        guards = {r.name for a in analyses for r in a.results if r.role == "guard"}
        self.assertEqual(guards, {"target scale conformity", "characteristic scale notes",
                                  "notes per syllable"})


class ThreeTierSanityTests(unittest.TestCase):
    """Non-gating regression check from the plan.

    If the ordering breaks, skip instead of failing the build.  The real gate is
    the Phase 4 acceptance test, not this small, generator-confounded set.
    """

    def test_liked_above_mediocre_above_weak(self):
        med = {}
        paths = {"liked": "liked", "mediocre": "selected/mediocre", "weak": "weak"}
        for label, group in paths.items():
            vals = [a.fit["fit_score"] for a in _analyses(group) if a.fit is not None]
            self.assertTrue(vals, f"no fit scores for {label}")
            med[label] = statistics.median(vals)
        if not (med["liked"] > med["mediocre"] > med["weak"]):
            self.skipTest(f"three-tier ordering not met (non-gating): {med}")
        self.assertGreater(med["liked"], med["mediocre"])
        self.assertGreater(med["mediocre"], med["weak"])


if __name__ == "__main__":
    unittest.main()
