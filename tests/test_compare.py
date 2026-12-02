"""Compare-mode tests: invariants and constraint regressions."""
from __future__ import annotations

import os
import tempfile
import unittest

from melody_audit.compare import compare_files
from melody_audit.config import load_config


def abc(body: str, *, unit: str = "1/8", key: str = "C") -> str:
    return (f"X:1\nT:Test\nM:4/4\nL:{unit}\nQ:1/4=100\n"
            f"V: Vocal\nK:{key}\nV: Vocal\n{body}")


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.paths: list[str] = []

    def tearDown(self):
        for p in self.paths:
            try:
                os.unlink(p)
            except OSError:
                pass

    def write(self, text: str) -> str:
        fh = tempfile.NamedTemporaryFile("w", suffix=".abc", delete=False)
        fh.write(text)
        fh.close()
        self.paths.append(fh.name)
        return fh.name

    def test_identical_files_are_ok(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        cmp = compare_files(path, path, load_config())
        self.assertFalse(cmp.invalid)
        self.assertFalse(cmp.regressed)
        self.assertTrue(cmp.used_fixed)
        self.assertTrue(all(r.status == "PASS" for r in cmp.invariants))

    def test_deleted_note_is_invalid(self):
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFGAB|\nCDEFGABc|\n"))
        cmp = compare_files(before, after, load_config())
        self.assertTrue(cmp.invalid)
        bad = {r.name: r.status for r in cmp.invariants}
        self.assertEqual(bad["no lost notes"], "FAIL")
        self.assertEqual(bad["no lost notes in a line"], "FAIL")

    def test_scale_drift_is_invalid(self):
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDE^FGABc|\nCDE^FGABc|\n"))
        cmp = compare_files(before, after, load_config())
        self.assertTrue(cmp.invalid)
        bad = {r.name: r.status for r in cmp.invariants}
        self.assertEqual(bad["same target scale"], "FAIL")

    def test_merged_text_lines_keep_original_phrases(self):
        # Moving two phrases onto one ABC text line does not change the music;
        # compare mode reuses the original boundaries, so the phrases survive.
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFGABcCDEFGABc|\n"))
        cmp = compare_files(before, after, load_config())
        self.assertFalse(cmp.invalid)
        self.assertEqual([len(l.notes) for l in cmp.after.melody.lines], [8, 8])

    def test_removed_line_is_invalid(self):
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFGABc|\n"))
        cmp = compare_files(before, after, load_config())
        self.assertTrue(cmp.invalid)
        bad = {r.name: r.status for r in cmp.invariants}
        self.assertEqual(bad["no lost lines"], "FAIL")

    def test_inserted_inner_rest_is_a_relative_regression(self):
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFzGABc|\nCDEFGABc|\n"))
        cmp = compare_files(before, after, load_config())
        self.assertTrue(cmp.invalid)
        self.assertTrue(any(r.name == "no new inner rests"
                            for r in cmp.constraint_regressions))

    def test_absolute_preserve_rules_are_not_gating(self):
        # Liked scores break "rests only at line ends" and "breathing room", so
        # those absolute diagnostics must not make a revision invalid.
        before = self.write(abc("% verse\nCDEFzGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFzGABc|\nCDEFGABc|\n"))
        cmp = compare_files(before, after, load_config())
        self.assertFalse(cmp.invalid)
        self.assertFalse(any(r.name == "rests only at line ends"
                             for r in cmp.constraint_regressions))

    def test_added_notes_are_not_a_loss(self):
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFGABcd|\nCDEFGABc|\n"))
        cmp = compare_files(before, after, load_config())
        bad = {r.name: r.status for r in cmp.invariants}
        self.assertEqual(bad["no lost notes"], "PASS")
        self.assertEqual(bad["no lost notes in a line"], "PASS")

    def test_allow_regression_flag(self):
        # A revision that moves away from the liked envelope should not be called
        # a regression when the caller explicitly allows it.
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        before = str(root / "calibration" / "liked" / "g01.abc")
        after = str(root / "calibration" / "weak" / "a01.abc")
        strict = compare_files(before, after, load_config())
        allowed = compare_files(before, after, load_config(), allow_regression=True)
        self.assertTrue(strict.regressed)
        self.assertFalse(allowed.regressed)


if __name__ == "__main__":
    unittest.main()
