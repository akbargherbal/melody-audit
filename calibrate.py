#!/usr/bin/env python3
"""Print raw check metrics and candidate features for threshold calibration.

Usage:
    python calibrate.py calibration/liked calibration/weak --labels calibration/labels.csv
    python calibrate.py calibration/ --csv > metrics.csv

The point is to look at the distribution on melodies you consider good and bad,
then move the thresholds in ``config.yaml`` into the gap.  The tool deliberately
does not guess a "quality score" from unlabelled data.

``--csv`` emits **every** check metric (prefixed ``check.``) plus every candidate
feature from :mod:`melody_audit.features` (prefixed ``feature.``) and the
excluded register/tempo features (prefixed ``excluded.``).  That is the one
command that reproduces the v2 plan's section 2 and section 3 tables.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

from melody_audit.analyze import Analysis, analyze_file
from melody_audit.config import load_config
from melody_audit.features import EXCLUDED, FEATURES, excluded_values, feature_values

# Curated columns for the aligned table (the CSV has everything).
FIELDS = [
    "file", "tier", "notes", "lines", "flatness",
    "dominant_share", "entropy_bits", "final_hold_missing",
    "second_line_similarity", "section_recall", "repeat_coverage",
    "range_st", "pitch_lift_st", "density_ratio",
    "inner_rest_share", "p90_line_seconds", "p90_line_notes", "max_line_seconds", "max_line_notes",
    "repeat_ratio", "step_ratio", "downbeat_start_share",
    "short_mid_line_rests", "line_end_rest_or_hold", "notes_per_second",
]

BASE_FIELDS = ["file", "notes", "lines", "flatness"]
LABEL_FIELDS = ["tier", "lyric_id", "generator", "rating", "source", "note"]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def _load_labels(path: Optional[str]) -> Dict[str, Dict[str, str]]:
    if not path:
        return {}
    with open(path, "r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return {os.path.basename(r["file"]): r for r in rows}


def collect(a: Analysis, label: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "file": os.path.basename(a.melody.path),
        "notes": len(a.melody.notes),
        "lines": len(a.melody.lines),
        "flatness": None if a.flatness() is None else round(a.flatness(), 3),
    }
    if label:
        for key in LABEL_FIELDS:
            row[key] = label.get(key, "")

    # ---- curated check metrics (kept for the readable table) ---------------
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
        "phrases short enough to breathe": ("p90_line_seconds", "p90_line_seconds"),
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
    r = a.by_name("phrases short enough to breathe")
    row["p90_line_notes"] = None if r is None else r.metrics.get("p90_line_notes")
    row["max_line_notes"] = None if r is None else r.metrics.get("max_line_notes")

    # ---- every check metric ------------------------------------------------
    for result in a.results:
        prefix = f"check.{_slug(result.name)}"
        row[f"{prefix}.status"] = result.status
        row[f"{prefix}.role"] = result.role
        for key, value in result.metrics.items():
            row[f"{prefix}.{_slug(key)}"] = _csv_value(value)

    # ---- candidate features ------------------------------------------------
    for key, value in feature_values(a.melody).items():
        row[key] = value
        row[f"feature.{key}"] = value
    for key, value in excluded_values(a.melody).items():
        row[f"excluded.{key}"] = value
    return row


def expand(paths: List[str]) -> List[str]:
    out: List[str] = []
    for p in paths:
        if os.path.isdir(p):
            out.extend(sorted(glob.glob(os.path.join(p, "*.abc"))))
            out.extend(sorted(glob.glob(os.path.join(p, "*", "*.abc"))))
        else:
            out.append(p)
    # de-duplicate while keeping order
    seen = set()
    unique = []
    for p in out:
        ap = os.path.abspath(p)
        if ap not in seen:
            seen.add(ap)
            unique.append(p)
    return unique


def _fieldnames(rows: List[Dict[str, Any]]) -> List[str]:
    preferred = BASE_FIELDS + LABEL_FIELDS
    keys = set()
    for row in rows:
        keys.update(row)
    extras = sorted(k for k in keys if k not in preferred)
    return [k for k in preferred if k in keys] + extras


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="+", help="ABC files or directories")
    ap.add_argument("--config", metavar="PATH", help="YAML threshold overrides")
    ap.add_argument("--labels", metavar="PATH", help="labels.csv with file,tier,...")
    ap.add_argument("--csv", action="store_true", help="full CSV instead of an aligned table")
    ap.add_argument("--voice", metavar="NAME")
    ap.add_argument("--scale", metavar="SPEC")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    labels = _load_labels(args.labels)
    rows = []
    for path in expand(args.paths):
        try:
            a = analyze_file(path, cfg=cfg, voice=args.voice, scale_spec=args.scale)
            rows.append(collect(a, labels.get(os.path.basename(path))))
        except Exception as exc:  # noqa: BLE001
            print(f"error: {path}: {exc}", file=sys.stderr)
    if not rows:
        return 2

    if args.csv:
        fields = _fieldnames(rows)
        try:
            w = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        except BrokenPipeError:
            # `| head` closes the pipe; exit quietly instead of a traceback.
            try:
                sys.stdout.close()
            except OSError:
                pass
            return 0
        return 0

    fields = [f for f in FIELDS if any(f in r for r in rows)]
    widths = {f: max(len(f), *(len(str(r.get(f, ""))) for r in rows)) for f in fields}
    try:
        print("  ".join(f.ljust(widths[f]) for f in fields))
        print("  ".join("-" * widths[f] for f in fields))
        for r in rows:
            print("  ".join(str(r.get(f, "")).ljust(widths[f]) for f in fields))
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except OSError:
            pass
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
