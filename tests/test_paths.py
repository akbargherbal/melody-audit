"""Directory, wildcard and Windows-path handling."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from melody_audit.cli import main
from melody_audit.paths import collect_abc_files, normalize_user_path

GOOD = ("X:1\nT:Test\nM:4/4\nL:1/8\nQ:1/4=100\nV: Vocal\nK:C\nV: Vocal\n"
        "% verse\nCDEFGABc|\nCDEFGABc|\n")


class PathTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.ws = self.root / "local_workspace"
        (self.ws / "sub").mkdir(parents=True)
        for rel in ("b.abc", "A.ABC", "sub/c.abc"):
            (self.ws / rel).write_text(GOOD, encoding="utf-8")
        (self.ws / "notes.txt").write_text("not music", encoding="utf-8")
        self._cwd = os.getcwd()
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(self._cwd)
        shutil.rmtree(self.root, ignore_errors=True)

    def invoke(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    # -- normalisation -------------------------------------------------------------
    def test_windows_style_path_with_trailing_backslash(self):
        files, problems = collect_abc_files([".\\local_workspace\\"])
        self.assertEqual(problems, [])
        self.assertEqual([f.path.name for f in files], ["A.ABC", "b.abc"])

    def test_nested_backslashes(self):
        files, _ = collect_abc_files(["local_workspace\\sub\\c.abc"])
        self.assertEqual(len(files), 1)

    def test_quotes_are_stripped(self):
        self.assertEqual(normalize_user_path('"local_workspace"'), "local_workspace")

    def test_existing_posix_name_with_backslash_is_left_alone(self):
        if os.sep != "/":
            self.skipTest("POSIX only")
        weird = self.root / "we\\ird.abc"
        weird.write_text(GOOD, encoding="utf-8")
        self.assertEqual(normalize_user_path(str(weird)), str(weird))

    # -- discovery -----------------------------------------------------------------
    def test_directory_is_not_recursive_by_default(self):
        files, _ = collect_abc_files(["local_workspace"])
        self.assertEqual(len(files), 2)

    def test_recursive(self):
        files, _ = collect_abc_files(["local_workspace"], recursive=True)
        self.assertEqual(len(files), 3)

    def test_wildcard_and_dedupe(self):
        files, _ = collect_abc_files(["local_workspace/*.abc", "local_workspace"])
        self.assertEqual(len(files), 2)

    def test_problems_are_reported(self):
        (self.root / "empty").mkdir()
        _, problems = collect_abc_files(["empty", "missing.abc", "local_workspace/*.zzz"])
        self.assertEqual(len(problems), 3)

    # -- CLI -----------------------------------------------------------------------
    def test_cli_directory_json(self):
        code, out, _ = self.invoke(["analyze", ".\\local_workspace\\", "--json", "--fail-on", "none"])
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(out)["analyses"]), 2)

    def test_cli_output_file_inferred_from_extension(self):
        code, out, _ = self.invoke(["analyze", "local_workspace", "-r", "-o", "out/all.json",
                                    "--fail-on", "none"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        data = json.loads((self.root / "out" / "all.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["analyses"]), 3)

    def test_cli_out_dir_mirrors_tree(self):
        code, _, _ = self.invoke(["analyze", "local_workspace", "-r", "--json",
                                  "--out-dir", "reports", "--fail-on", "none"])
        self.assertEqual(code, 0)
        names = sorted(p.relative_to(self.root / "reports").as_posix()
                       for p in (self.root / "reports").rglob("*.json"))
        self.assertEqual(names, ["A.json", "_summary.json", "b.json", "sub/c.json"])

    def test_cli_out_dir_markdown(self):
        self.invoke(["analyze", "local_workspace", "--markdown", "--out-dir", "md",
                     "--fail-on", "none"])
        self.assertTrue((self.root / "md" / "b.md").is_file())

    def test_bad_file_does_not_stop_the_batch(self):
        (self.ws / "bad.abc").write_text("garbage\n", encoding="utf-8")
        code, out, err = self.invoke(["analyze", "local_workspace", "--json"])
        self.assertEqual(code, 2)
        data = json.loads(out)
        self.assertEqual(len(data["analyses"]), 2)
        self.assertEqual(len(data["errors"]), 1)
        self.assertIn("bad.abc", err)

    def test_compare_rejects_directory(self):
        code, _, err = self.invoke(["compare", "local_workspace", "local_workspace"])
        self.assertEqual(code, 2)
        self.assertIn("is a directory", err)

    def test_utf8_bom_file(self):
        (self.ws / "bom.abc").write_bytes(b"\xef\xbb\xbf" + GOOD.encode("utf-8"))
        code, _, _ = self.invoke(["analyze", "local_workspace/bom.abc", "--fail-on", "none"])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
