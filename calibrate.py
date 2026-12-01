#!/usr/bin/env python3
"""Print the raw metrics for a set of ABC files, for threshold calibration.

Usage:
    python calibrate.py samples/selected_scores/*.abc
    python calibrate.py samples/ --csv > metrics.csv

The point is to look at the distribution on melodies you consider good and bad,
then move the thresholds in ``config.yaml`` into the gap.  The tool deliberately
does not guess a "quality score" from unlabelled data.
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys
from typing import Dict, List

from melody_audit.analyze import Analysis, analyze_file
from melody_audit.config import load_config

FIELDS = [
    "file", "notes", "lines", "flatness",
    "dominant_share", "entropy_bits", "final_hold_missing",
    "second_line_similarity", "section_recall", "repeat_coverage",
    "range_st", "pitch_lift_st", "density_ratio",
    "inner_rest_share", "max_line_seconds", "max_line_notes",
]


def collect(a: Analysis) -> Dict[str, object]:
    row: Dict[str, object] = {
        "file": os.path.basename(a.melody.path),
        "notes": len(a.melody.notes),
        "lines": len(a.melody.lines),
        "flatness": None if a.flatness() is None else round(a.flatness(), 3),
    }
    mapping = {
        "dominant note length": ("share", "dominant_share"),
        "length variety (entropy)": ("entropy_bits", "entropy_bits"),
        "line-final hold": ("share_missing", "final_hold_missing"),
        "verse line 2 echoes line 1": ("mean_similarity", "second_line_similarity"),
        "opening shape returns in later sections": (None, "section_recall"),
        "repeated motifs (with a skip or leap)": ("coverage", "repeat_coverage"),
        "singable range": ("range_st", "range_st"),
        "chorus sits above verse": ("lift_st", "pitch_lift_st"),
        "chorus at least as busy as verse": ("density_ratio", "density_ratio"),
        "rests only at line ends": ("share", "inner_rest_share"),
        "phrases short enough to breathe": ("max_line_seconds", "max_line_seconds"),
    }
    for name, (key, out) in mapping.items():
        r = a.by_name(name)
        if r is None:
            row[out] = None
        elif key is None:
            later = r.metrics.get("later_sections") or 0
            row[out] = round(r.metrics.get("recalled", 0) / later, 3) if later else None
        else:
            row[out] = r.metrics.get(key)
    # second field from the breathability check
    r = a.by_name("phrases short enough to breathe")
    row["max_line_notes"] = None if r is None else r.metrics.get("max_line_notes")
    return row


def expand(paths: List[str]) -> List[str]:
    out: List[str] = []
    for p in paths:
        if os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, "*.abc"))))
        else:
            out.append(p)
    return out


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="+", help="ABC files or directories")
    ap.add_argument("--config", metavar="PATH", help="YAML threshold overrides")
    ap.add_argument("--csv", action="store_true", help="CSV instead of an aligned table")
    ap.add_argument("--voice", metavar="NAME")
    ap.add_argument("--scale", metavar="SPEC")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    rows = []
    for path in expand(args.paths):
        try:
            rows.append(collect(analyze_file(path, cfg=cfg, voice=args.voice, scale_spec=args.scale)))
        except Exception as exc:  # noqa: BLE001
            print(f"error: {path}: {exc}", file=sys.stderr)
    if not rows:
        return 2

    if args.csv:
        w = csv.DictWriter(sys.stdout, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
        return 0

    widths = {f: max(len(f), *(len(str(r.get(f, ""))) for r in rows)) for f in FIELDS}
    print("  ".join(f.ljust(widths[f]) for f in FIELDS))
    print("  ".join("-" * widths[f] for f in FIELDS))
    for r in rows:
        print("  ".join(str(r.get(f, "")).ljust(widths[f]) for f in FIELDS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
