"""CI gate from Phase 1: a scored check must be passable by liked scores.

This operationalises "test every check on rated scores before it counts".  It is
deliberately about the liked set only: the weak set is a sanity check, not a
target.  A check that fails on half the liked set, or that almost nobody passes,
carries no information and must not be scored.
"""
from __future__ import annotations

import unittest
from collections import Counter
from pathlib import Path

from melody_audit.analyze import analyze_file
from melody_audit.config import load_config
from melody_audit.checks.common import FAIL, PASS

ROOT = Path(__file__).resolve().parents[1]
CFG = load_config()


def _analyses(group: str):
    return [analyze_file(str(p), cfg=CFG)
            for p in sorted((ROOT / "calibration" / group).glob("*.abc"))]


class ScoreCheckPassRateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.liked = _analyses("liked")
        cls.weak = _analyses("weak")

    def _counts(self, analyses, name):
        c = Counter()
        for a in analyses:
            r = a.by_name(name)
            self.assertIsNotNone(r, f"missing check {name}")
            c[r.status] += 1
        return c

    def test_no_score_check_fails_half_the_liked_set(self):
        names = sorted({r.name for a in self.liked for r in a.results if r.role == "score"})
        self.assertTrue(names, "no role=score checks configured")
        for name in names:
            c = self._counts(self.liked, name)
            n = sum(c.values())
            fail_share = c[FAIL] / n
            pass_share = c[PASS] / n
            with self.subTest(check=name):
                self.assertLess(fail_share, 0.50,
                                f"{name}: FAIL on {c[FAIL]}/{n} liked scores (>=50%)")
                self.assertGreaterEqual(pass_share, 0.25,
                                        f"{name}: PASS on {c[PASS]}/{n} liked scores (<25%)")

    def test_score_checks_do_not_reward_tidiness(self):
        """R3: a scored check must not pass more weak scores than liked scores."""
        names = sorted({r.name for a in self.liked for r in a.results if r.role == "score"})
        for name in names:
            lc, wc = self._counts(self.liked, name), self._counts(self.weak, name)
            ln, wn = sum(lc.values()), sum(wc.values())
            with self.subTest(check=name):
                self.assertGreaterEqual(lc[PASS] / ln, wc[PASS] / wn,
                                        f"{name}: weak passes more often than liked")

    def test_flatness_counts_only_score_roles(self):
        for a in self.liked:
            b = a.flatness_breakdown()
            scored = [r for r in a.results if r.role == "score"]
            self.assertEqual(b["checks"], len(scored))
            self.assertEqual(b["checks"], b["pass"] + b["warn"] + b["fail"])


if __name__ == "__main__":
    unittest.main()
