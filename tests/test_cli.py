"""CLI smoke tests."""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest

from melody_audit.cli import main


def abc(body: str) -> str:
    return ("X:1\nT:Test\nM:4/4\nL:1/8\nQ:1/4=100\n"
            "V: Vocal\nK:C\nV: Vocal\n" + body)


class CliTests(unittest.TestCase):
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

    def invoke(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_analyze_json_and_exit_code(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        code, out, _ = self.invoke(["analyze", path, "--json"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(len(data["analyses"]), 1)
        self.assertIsNotNone(data["analyses"][0]["flatness_score"])

    def test_fail_on_none(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        code, _, _ = self.invoke(["analyze", path, "--fail-on", "none"])
        self.assertEqual(code, 0)

    def test_compare_identical(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        code, out, _ = self.invoke(["compare", path, path])
        self.assertEqual(code, 0)
        self.assertIn("RESULT: OK", out)

    def test_compare_detects_deleted_note(self):
        before = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        after = self.write(abc("% verse\nCDEFGAB|\nCDEFGABc|\n"))
        code, out, _ = self.invoke(["compare", before, after])
        self.assertEqual(code, 1)
        self.assertIn("INVALID", out)

    def test_lines_command(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        code, out, _ = self.invoke(["lines", path])
        self.assertEqual(code, 0)
        self.assertIn("line   1", out)

    def test_config_command(self):
        code, out, _ = self.invoke(["config"])
        self.assertEqual(code, 0)
        self.assertIn("segmentation:", out)

    def test_profile_command_writes_a_profile(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        liked = str(root / "calibration" / "liked")
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "profile.json")
            code, _, err = self.invoke(["profile", liked, "-o", out])
            self.assertEqual(code, 0)
            self.assertTrue(os.path.isfile(out))
            data = json.loads(Path(out).read_text(encoding="utf-8"))
            self.assertEqual(data["n_files"], 16)
            self.assertFalse(data["validated"])
            self.assertIn("wrote profile", err)

    def test_validate_without_ratings_exits_2(self):
        code, _, err = self.invoke(["validate"])
        self.assertEqual(code, 2)
        self.assertIn("no rated rows", err)

    def test_no_command_prints_help(self):
        code, out, _ = self.invoke([])
        self.assertEqual(code, 2)
        self.assertIn("usage:", out)

    def test_bad_file(self):
        code, _, err = self.invoke(["analyze", "/no/such/file.abc"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_bad_config(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        code, _, err = self.invoke(["analyze", path, "--config", "/no/such/config.yaml"])
        self.assertEqual(code, 2)
        self.assertIn("cannot load config", err)

    def test_unknown_scale(self):
        path = self.write(abc("% verse\nCDEFGABc|\nCDEFGABc|\n"))
        code, _, err = self.invoke(["analyze", path, "--scale", "D bogus"])
        self.assertEqual(code, 2)
        self.assertIn("unknown mode", err)


if __name__ == "__main__":
    unittest.main()
