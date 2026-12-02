"""Scoring tests: LOO envelope, band coverage, and the unvalidated gate."""
from __future__ import annotations

import json
import statistics
import tempfile
import unittest
from pathlib import Path

from melody_audit.analyze import analyze_file
from melody_audit.config import load_config
from melody_audit.features import FEATURES
from melody_audit.scoring import (build_profile_from_paths, load_profile, save_profile,
                                  score_features, default_profile_path)

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config()


def _analyses(group: str):
    return [analyze_file(str(p), cfg=CFG)
            for p in sorted((ROOT / "calibration" / group).glob("*.abc"))]


class EnvelopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.liked = _analyses("liked")
        cls.weak = _analyses("weak")
        cls.mediocre = _analyses("selected/mediocre")
        cls.profile = load_profile()

    def test_profile_exists(self):
        self.assertIsNotNone(self.profile, f"no profile at {default_profile_path()}")
        self.assertFalse(self.profile["validated"])
        self.assertEqual(self.profile["n_files"], 16)

    def test_every_scored_feature_keeps_90_percent_of_liked_inside_loo(self):
        scored = [k for k, s in FEATURES.items() if s.role == "score"]
        self.assertTrue(scored)
        for key in scored:
            inside = [a.fit["features"][key]["inside_band"] for a in self.liked]
            share = sum(inside) / len(inside)
            with self.subTest(feature=key):
                self.assertGreaterEqual(share, 0.90,
                                        f"{key}: only {share:.0%} of liked inside the LOO band")
                self.assertTrue(all(a.fit["leave_one_out"] for a in self.liked),
                                "liked files must be scored leave-one-out")

    def test_weak_falls_outside_on_at_least_some_features(self):
        for key in ("repeat_ratio", "step_ratio"):
            outside = [not a.fit["features"][key]["inside_band"] for a in self.weak]
            with self.subTest(feature=key):
                self.assertTrue(any(outside), f"{key}: weak never leaves the liked band")

    def test_liked_above_mediocre_above_weak(self):
        med = {
            "liked": statistics.median([a.fit["fit_score"] for a in self.liked]),
            "mediocre": statistics.median([a.fit["fit_score"] for a in self.mediocre]),
            "weak": statistics.median([a.fit["fit_score"] for a in self.weak]),
        }
        self.assertGreater(med["liked"], med["mediocre"])
        self.assertGreater(med["mediocre"], med["weak"])

    def test_score_is_marked_unvalidated(self):
        a = self.liked[0]
        self.assertFalse(a.fit["validated"])
        self.assertEqual(a.fit["status"], "UNVALIDATED")
        data = a.to_dict()
        self.assertFalse(data["score_validated"])
        self.assertIn("fit_score", data)
        self.assertTrue(data["flatness"]["deprecated"])
        self.assertEqual(data["flatness_score"], data["flatness"]["value"])

    def test_flatness_is_not_the_quality_score(self):
        # The legacy flatness is 1.00 for every liked file because only one
        # check is scored; fit is the v2 number.
        for a in self.liked:
            self.assertEqual(a.flatness(), 1.0)
            self.assertIsNotNone(a.fit)


class ProfileRoundTripTests(unittest.TestCase):
    def test_build_save_load_score(self):
        paths = sorted(str(p) for p in (ROOT / "calibration" / "liked").glob("*.abc"))
        profile = build_profile_from_paths(paths, cfg=CFG, source="calibration/liked")
        self.assertEqual(profile["n_files"], 16)
        self.assertEqual(len(profile["reference_values"]), 16)
        with tempfile.TemporaryDirectory() as td:
            out = str(Path(td) / "profile.json")
            save_profile(profile, out)
            loaded = load_profile(out)
        self.assertEqual(loaded["n_files"], 16)
        values = profile["reference_values"][0]["features"]
        score = score_features(values, loaded)
        self.assertIn("fit_score", score)
        self.assertGreaterEqual(score["fit_score"], 0.0)
        self.assertLessEqual(score["fit_score"], 1.0)

    def test_leave_one_out_is_triggered_by_sha(self):
        profile = load_profile()
        ref = profile["reference_values"][0]
        inside = score_features(ref["features"], profile)
        loo = score_features(ref["features"], profile, sha256=ref["sha256"])
        self.assertFalse(inside["leave_one_out"])
        self.assertTrue(loo["leave_one_out"])
        self.assertNotEqual(inside["features"]["repeat_ratio"]["median"],
                            loo["features"]["repeat_ratio"]["median"])


if __name__ == "__main__":
    unittest.main()
