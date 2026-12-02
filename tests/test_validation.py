"""Phase 4 harness mechanics and the ``score_validated`` gate.

These tests use synthetic ratings only to exercise the machinery.  They are not
validation evidence: the committed ``validation/labels.csv`` stays empty until a
real same-lyric rating set is supplied.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from melody_audit import validation
from melody_audit.scoring import default_profile_path

ROOT = Path(__file__).resolve().parents[1]
LIKED = sorted((ROOT / "calibration" / "liked").glob("*.abc"))


def _write_labels(path: Path, rows) -> None:
    lines = ["file,lyric_id,generator,rating"]
    for file, lyric, gen, rating in rows:
        lines.append(f"{file},{lyric},{gen},{rating}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class LabelLoadingTests(unittest.TestCase):
    def test_blank_ratings_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "labels.csv"
            p.write_text("file,lyric_id,generator,rating\n"
                         f"{LIKED[0]},a,gen1,\n", encoding="utf-8")
            self.assertEqual(validation.load_labels(str(p)), [])

    def test_missing_file_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "labels.csv"
            p.write_text("file,lyric_id,generator,rating\n"
                         "nope.abc,a,gen1,7\n", encoding="utf-8")
            rows = validation.load_labels(str(p))
            self.assertEqual(len(rows), 1)
            self.assertFalse(rows[0]["exists"])


class CriteriaTests(unittest.TestCase):
    def test_committed_criteria_are_pre_registered(self):
        criteria = validation.load_criteria()
        for key in ("min_pooled_concordance", "min_ci_lower", "min_lyric_concordance",
                    "min_pairs", "permutation_alpha", "min_lyrics", "min_runs_per_lyric",
                    "bootstrap_seed"):
            self.assertIn(key, criteria)
        self.assertGreaterEqual(criteria["min_lyrics"], 4)
        self.assertGreaterEqual(criteria["min_runs_per_lyric"], 6)

    def test_committed_labels_are_header_only(self):
        rows = validation.load_labels()
        self.assertEqual(rows, [], "do not commit fabricated ratings")


class EvaluationTests(unittest.TestCase):
    def test_concordance_counts_pairs_and_ties(self):
        rows = [
            {"rating": 9, "fit": 0.9, "lyric_id": "a", "generator": "g"},
            {"rating": 7, "fit": 0.7, "lyric_id": "a", "generator": "g"},
            {"rating": 5, "fit": 0.6, "lyric_id": "a", "generator": "g"},
            {"rating": 3, "fit": 0.3, "lyric_id": "a", "generator": "g"},
        ]
        value, pairs = validation.pooled_concordance(rows, gap=2)
        self.assertEqual(pairs, 6)
        self.assertEqual(value, 1.0)

    def test_permutation_p_is_bounded(self):
        rows = [{"rating": r, "fit": f, "lyric_id": "a", "generator": "g"}
                for r, f in ((9, 0.9), (7, 0.8), (5, 0.4), (3, 0.2))]
        p = validation.permutation_p(rows, gap=2, observed=1.0, iterations=200, seed=7)
        self.assertIsNotNone(p)
        self.assertGreaterEqual(p, 0.0)
        self.assertLessEqual(p, 1.0)

    def test_run_validation_refuses_empty_labels(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "labels.csv"
            _write_labels(p, [])
            with self.assertRaises(ValueError):
                validation.run_validation(str(p))


class GateTests(unittest.TestCase):
    def test_gate_closed_without_a_run(self):
        with tempfile.TemporaryDirectory() as td:
            old = validation.LAST_RUN
            validation.LAST_RUN = Path(td) / "last_run.json"
            try:
                status = validation.gate_status()
                self.assertFalse(status["validated"])
                self.assertIn("no validation/last_run.json", status["reason"])
            finally:
                validation.LAST_RUN = old

    def test_gate_requires_matching_profile_code_and_criteria(self):
        from melody_audit import __version__
        profile_path = default_profile_path()
        if profile_path is None:
            self.skipTest("no reference profile")
        current_profile = validation._sha256_file(profile_path)
        run = {
            "passed": True,
            "code_version": __version__,
            "profile_sha256": current_profile,
            "criteria_sha256": validation._sha256_file(validation.DEFAULT_CRITERIA),
        }
        with tempfile.TemporaryDirectory() as td:
            old = validation.LAST_RUN
            validation.LAST_RUN = Path(td) / "last_run.json"
            try:
                validation.LAST_RUN.write_text(json.dumps(run), encoding="utf-8")
                self.assertTrue(validation.gate_status()["validated"])

                stale = dict(run, profile_sha256="0" * 64)
                validation.LAST_RUN.write_text(json.dumps(stale), encoding="utf-8")
                status = validation.gate_status()
                self.assertFalse(status["validated"])
                self.assertIn("profile changed", status["reason"])
            finally:
                validation.LAST_RUN = old

    def test_analyze_marks_fit_unvalidated(self):
        from melody_audit.analyze import analyze_file
        a = analyze_file(str(LIKED[0]))
        self.assertIsNotNone(a.fit)
        self.assertFalse(a.fit["validated"])
        self.assertEqual(a.fit["status"], "UNVALIDATED")
        self.assertIn("validation", a.fit)


if __name__ == "__main__":
    unittest.main()
