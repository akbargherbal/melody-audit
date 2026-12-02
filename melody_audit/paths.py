"""Path handling for the command line: normalisation and ABC file discovery.

Windows shells (PowerShell, cmd) do not expand wildcards, and they hand paths to
Python exactly as typed, e.g. ``.\\local_workspace\\`` -- a *directory* with a
trailing backslash.  Opening that as a file fails with a confusing
``[Errno 2] No such file or directory``.  This module turns whatever the user
typed (files, directories, wildcards, either slash style) into a clean list of
files to analyse.
"""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

ABC_SUFFIXES = (".abc",)
_GLOB_CHARS = set("*?[")


@dataclass(frozen=True)
class InputFile:
    """A file to process, plus its location relative to the directory it came from.

    ``rel`` is what lets ``--out-dir`` mirror a directory tree without
    name collisions.
    """
    path: Path
    rel: Path


def normalize_user_path(spec: str) -> str:
    """Clean up a path exactly as the user typed it.

    * strips whitespace and one layer of matching quotes;
    * expands a leading ``~``;
    * on POSIX, converts Windows-style backslashes to ``/`` -- but only when the
      literal string does not already exist (a backslash is legal in POSIX names).

    On Windows nothing needs converting: both slash styles work there.
    """
    s = spec.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip()
    s = os.path.expanduser(s)
    if os.sep == "/" and "\\" in s and not os.path.exists(s):
        s = s.replace("\\", "/")
    return s


def _is_abc(p: Path) -> bool:
    return p.suffix.lower() in ABC_SUFFIXES


def _scan_dir(directory: Path, recursive: bool) -> List[InputFile]:
    it = directory.rglob("*") if recursive else directory.glob("*")
    found = [p for p in it if p.is_file() and _is_abc(p)]
    found.sort(key=lambda p: [part.casefold() for part in p.relative_to(directory).parts])
    return [InputFile(p, p.relative_to(directory)) for p in found]


def _has_glob(s: str) -> bool:
    return any(c in s for c in _GLOB_CHARS)


def collect_abc_files(specs: Sequence[str], recursive: bool = False) -> Tuple[List[InputFile], List[str]]:
    """Expand files, directories and wildcards into a de-duplicated file list.

    Returns ``(files, problems)``.  Problems are human-readable strings (missing
    path, directory with no ``.abc`` files, ...); they do not stop the other
    inputs from being processed.
    """
    files: List[InputFile] = []
    problems: List[str] = []
    seen = set()

    def add(items: Iterable[InputFile]) -> None:
        for item in items:
            key = os.path.normcase(os.path.abspath(item.path))
            if key not in seen:
                seen.add(key)
                files.append(item)

    for spec in specs:
        s = normalize_user_path(spec)
        p = Path(s)
        if p.is_dir():
            found = _scan_dir(p, recursive)
            if not found:
                hint = "" if recursive else " (use --recursive to include sub-directories)"
                problems.append(f"{spec}: no .abc files found{hint}")
            add(found)
        elif p.is_file():
            add([InputFile(p, Path(p.name))])
        elif _has_glob(s):
            matches = sorted(glob.glob(s, recursive=recursive), key=lambda m: m.casefold())
            expanded: List[InputFile] = []
            for m in matches:
                mp = Path(m)
                if mp.is_dir():
                    expanded += _scan_dir(mp, recursive)
                elif mp.is_file():
                    expanded.append(InputFile(mp, Path(mp.name)))
            if not expanded:
                problems.append(f"{spec}: pattern matched no files")
            add(expanded)
        else:
            problems.append(f"{spec}: no such file or directory")
    return files, problems


def unique_report_path(out_dir: Path, rel: Path, suffix: str, taken: set) -> Path:
    """Report path for ``rel`` inside ``out_dir`` (mirrors sub-folders, never collides)."""
    base = rel.with_suffix("")
    candidate = out_dir / (str(base) + suffix)
    n = 2
    while os.path.normcase(str(candidate)) in taken:
        candidate = out_dir / f"{base}_{n}{suffix}"
        n += 1
    taken.add(os.path.normcase(str(candidate)))
    return candidate


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text, creating parent folders; always ends with a newline."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")
