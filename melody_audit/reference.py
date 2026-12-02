"""Liked reference ranges for diagnostics.

The v2 report puts the liked range next to every value, so "this check fails on
all 16 liked scores" is visible without opening the calibration CSV.  Ranges are
built from the same profile as the score and are stored under ``checks`` in
``reference/liked_profile.json``.
"""
from __future__ import annotations

from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .checks.common import SKIPPED, WAIVED
from .scoring import default_profile_path, load_profile

# check name -> (metric key or None for a computed share, human label, unit)
CHECK_METRICS: Dict[str, tuple] = {
    "dominant note length": ("share", "share of notes", "share"),
    "length variety (entropy)": ("entropy_bits", "entropy", "bits"),
    "line-final hold": ("share_missing", "lines without a hold", "share"),
    "mixed lengths within lines": ("mean_line_dominance", "mean line dominance", "share"),
    "verse line 2 echoes line 1": ("mean_similarity", "line-2 similarity", "similarity"),
    "opening shape returns in later sections": ("__recall_share", "later sections recalled", "share"),
    "repeated motifs (with a skip or leap)": ("coverage", "motif coverage", "share"),
    "chorus sits above verse": ("lift_st", "chorus lift", "semitones"),
    "chorus at least as busy as verse": ("density_ratio", "chorus/verse density", "ratio"),
    "phrases lead in (not always on the downbeat)": ("downbeat_share", "downbeat starts", "share"),
    "longer notes on strong positions (stress proxy)": ("ratio", "on-beat/off-beat length", "ratio"),
    "target scale conformity": ("coverage", "scale coverage", "share"),
    "rests only at line ends": ("share", "lines with an inner rest", "share"),
    "phrases short enough to breathe": ("p90_line_seconds", "90th-percentile line", "s"),
    "breathing room between lines": ("__tight_share", "tight gaps", "share"),
    "singable range": ("range_st", "range", "semitones"),
    "most similar line pairs": ("mean_pairwise", "mean pairwise similarity", "similarity"),
}


def check_value(result) -> Optional[float]:
    """Extract the comparable number from a Result, or None if it has none."""
    if result is None or result.status in (SKIPPED, WAIVED):
        return None
    name = result.name
    spec = CHECK_METRICS.get(name)
    if not spec:
        return None
    key = spec[0]
    m = result.metrics
    if key == "__recall_share":
        later = m.get("later_sections") or 0
        return (m.get("recalled", 0) / later) if later else None
    if key == "__tight_share":
        gaps = m.get("gaps") or 0
        return (m.get("tight_gaps", 0) / gaps) if gaps else None
    value = m.get(key)
    return float(value) if isinstance(value, (int, float)) else None


def build_check_ranges(analyses: Sequence[Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for name, (key, label, unit) in CHECK_METRICS.items():
        vals: List[float] = []
        for a in analyses:
            v = check_value(a.by_name(name))
            if v is not None:
                vals.append(v)
        if not vals:
            continue
        out[name] = {
            "metric": key, "label": label, "unit": unit, "n": len(vals),
            "min": round(min(vals), 4), "median": round(median(vals), 4),
            "max": round(max(vals), 4),
        }
    return out


def format_range(ref: Optional[Dict[str, Any]]) -> Optional[str]:
    if not ref:
        return None
    unit = ref.get("unit", "")
    lo, hi, med = ref.get("min"), ref.get("max"), ref.get("median")
    if lo is None or hi is None:
        return None
    def fmt(x):
        if unit == "semitones":
            return f"{x:g}"
        if unit == "s":
            return f"{x:g}s"
        return f"{x:g}"
    return f"liked {fmt(lo)}-{fmt(hi)} (median {fmt(med)})"


def check_reference(profile: Optional[Dict[str, Any]], name: str) -> Optional[str]:
    if not profile:
        return None
    return format_range(profile.get("checks", {}).get(name))
