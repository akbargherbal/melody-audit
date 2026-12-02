"""Build a liked reference envelope and score a melody against it.

The v2 score is deliberately not a "quality" number.  It measures **resemblance
to the liked set** and is marked ``UNVALIDATED`` until the Phase 4 acceptance
test passes.  Two rules keep it honest:

* Leave-one-out: a file that is part of the reference set is scored against a
  profile built without it, so the tool cannot trivially score its own evidence
  high.
* Only validated families are scored.  In the current evidence only the
  repeat/step family passed all three inclusion rules; the one-sided flags
  (downbeat starts, short rests, line-end behaviour) are reported but do not
  change the number.

The envelope is robust: median and ``1.4826 * MAD`` per feature, with a floor
for degenerate spreads.  A feature contributes only when it is beyond the
two-sigma band, and the excess is soft-capped so very poor scores are still
ranked against each other instead of all tying at zero.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .features import FEATURES, FeatureSpec, feature_values

PROFILE_VERSION = 2
BAND_SIGMA = 2.0
SOFT_CAP = 3.0
DEFAULT_SCORED_FAMILIES = ("pitch_motion",)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _median_abs_deviation(values: Sequence[float], m: float) -> float:
    return median([abs(v - m) for v in values]) if values else 0.0


def _percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    return float(s[lo] + (s[hi] - s[lo]) * (pos - lo))


def _feature_stats(values: Sequence[float], spec: FeatureSpec) -> Dict[str, Any]:
    m = float(median(values)) if values else 0.0
    mad = _median_abs_deviation(values, m)
    spread = max(1.4826 * mad, spec.floor)
    return {
        "label": spec.label,
        "unit": spec.unit,
        "direction": spec.direction,
        "family": spec.family,
        "role": spec.role,
        "floor": spec.floor,
        "definition": spec.definition,
        "n": len(values),
        "median": round(m, 6),
        "mad": round(mad, 6),
        "spread": round(spread, 6),
        "min": round(min(values), 6) if values else None,
        "p10": round(_percentile(values, 0.10), 6) if values else None,
        "p90": round(_percentile(values, 0.90), 6) if values else None,
        "max": round(max(values), 6) if values else None,
    }


def build_profile(records: Sequence[Dict[str, Any]], *, source: str = "",
                  validated: bool = False,
                  check_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Build a profile from ``{"file", "sha256", "features"}`` records."""
    if not records:
        raise ValueError("cannot build a profile from zero files")
    features: Dict[str, Any] = {}
    for key, spec in FEATURES.items():
        values = [float(r["features"][key]) for r in records if key in r["features"]]
        features[key] = _feature_stats(values, spec)
    families = sorted({s.family for s in FEATURES.values() if s.role == "score"})
    return {
        "version": PROFILE_VERSION,
        "created_from": source,
        "validated": bool(validated),
        "status": "VALIDATED" if validated else "UNVALIDATED",
        "n_files": len(records),
        "band_sigma": BAND_SIGMA,
        "soft_cap": SOFT_CAP,
        "scored_families": families,
        "family_weights": {f: 1.0 / len(families) for f in families} if families else {},
        "features": features,
        "checks": check_ranges or {},
        "reference_values": sorted(records, key=lambda r: r.get("file", "")),
    }


def build_profile_from_paths(paths: Sequence[str], *, cfg: Optional[Dict[str, Any]] = None,
                             source: str = "", validated: bool = False,
                             check_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Analyse ABC files and build a profile from their candidate features."""
    from .analyze import analyze_file

    analyses = [analyze_file(path, cfg=cfg) for path in paths]
    return build_profile_from_analyses(analyses, source=source or (paths[0] if paths else ""),
                                       validated=validated, check_ranges=check_ranges)


def build_profile_from_analyses(analyses: Sequence[Any], *, source: str = "",
                                validated: bool = False,
                                check_ranges: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Build a profile from already-analysed melodies."""
    if check_ranges is None:
        from .reference import build_check_ranges
        check_ranges = build_check_ranges(analyses)
    records = []
    for a in analyses:
        path = a.melody.path
        records.append({
            "file": os.path.basename(path),
            "path": path,
            "sha256": _sha256_file(path),
            "features": feature_values(a.melody),
        })
    return build_profile(records, source=source, validated=validated,
                         check_ranges=check_ranges)


def _profile_without(profile: Dict[str, Any], sha: str) -> Dict[str, Any]:
    """Recompute the envelope without the record matching ``sha`` (LOO)."""
    refs = [r for r in profile.get("reference_values", []) if r.get("sha256") != sha]
    if len(refs) == len(profile.get("reference_values", [])) or not refs:
        return profile
    records = [{"file": r.get("file", ""), "sha256": r.get("sha256", ""),
                "features": r["features"]} for r in refs]
    out = build_profile(records, source=profile.get("created_from", ""),
                        validated=profile.get("validated", False),
                        check_ranges=profile.get("checks", {}))
    # Preserve any profile-level metadata the caller set.
    out["leave_one_out"] = True
    out["excluded_sha256"] = sha
    return out


def _sign(direction: str) -> int:
    """Multiplier that turns z into 'higher means worse'."""
    if direction == "higher":      # higher is better, so low values are bad
        return -1
    if direction == "lower":       # lower is better, so high values are bad
        return 1
    return 0


def score_features(values: Dict[str, float], profile: Dict[str, Any], *,
                   sha256: Optional[str] = None) -> Dict[str, Any]:
    """Score one feature vector against a profile.

    ``sha256`` of a reference file triggers leave-one-out scoring.  The return
    value is JSON-serialisable and contains the per-feature z, signed z, excess
    and band flag, plus the family aggregation and the final ``fit_score``.
    """
    effective = _profile_without(profile, sha256) if sha256 else profile
    band = float(effective.get("band_sigma", BAND_SIGMA))
    cap = float(effective.get("soft_cap", SOFT_CAP))
    scored_families = set(effective.get("scored_families", DEFAULT_SCORED_FAMILIES))
    weights = effective.get("family_weights", {})
    if not weights:
        weights = {f: 1.0 / len(scored_families) for f in scored_families} if scored_families else {}

    per_feature: Dict[str, Any] = {}
    family_values: Dict[str, List[float]] = {}
    flags: Dict[str, bool] = {}
    inside: Dict[str, bool] = {}
    for key, spec in FEATURES.items():
        stat = effective.get("features", {}).get(key)
        if not stat:
            continue
        x = float(values.get(key, 0.0))
        m = float(stat["median"])
        s = max(float(stat["spread"]), 1e-9)
        z = (x - m) / s
        sgn = _sign(spec.direction)
        z_bad = z * sgn if sgn else z
        raw = max(0.0, z_bad - band) if sgn else 0.0
        excess = raw / (cap + raw) if raw > 0 else 0.0
        flag = bool(sgn and z_bad > band)
        per_feature[key] = {
            "value": round(x, 6),
            "median": m,
            "spread": s,
            "z": round(z, 4),
            "z_bad": round(z_bad, 4) if sgn else None,
            "raw_excess": round(raw, 4),
            "excess": round(excess, 6),
            "inside_band": not flag,
            "role": spec.role,
            "direction": spec.direction,
            "family": spec.family,
            "unit": spec.unit,
            "reference": {"min": stat.get("min"), "p10": stat.get("p10"),
                          "median": stat.get("median"), "p90": stat.get("p90"),
                          "max": stat.get("max")},
        }
        inside[key] = not flag
        if spec.role == "flag":
            flags[key] = flag
        if spec.role == "score" and spec.family in scored_families:
            family_values.setdefault(spec.family, []).append(excess)

    families: Dict[str, Any] = {}
    penalty = 0.0
    for fam, vals in family_values.items():
        ex = sum(vals) / len(vals) if vals else 0.0
        w = float(weights.get(fam, 0.0))
        families[fam] = {"excess": round(ex, 6), "weight": round(w, 6),
                         "features": [k for k, s in FEATURES.items()
                                      if s.family == fam and s.role == "score"]}
        penalty += w * ex

    fit = max(0.0, min(1.0, 1.0 - penalty))
    return {
        "fit_score": round(fit, 6),
        "validated": bool(effective.get("validated", False)),
        "status": "VALIDATED" if effective.get("validated", False) else "UNVALIDATED",
        "leave_one_out": bool(effective.get("leave_one_out", False)),
        "band_sigma": band,
        "soft_cap": cap,
        "features": per_feature,
        "families": families,
        "flags": flags,
        "inside_band": inside,
        "scored_families": sorted(scored_families),
    }


def _candidate_paths() -> List[Path]:
    here = Path(__file__).resolve()
    return [
        Path(os.environ.get("MELODY_AUDIT_PROFILE", "")) if os.environ.get("MELODY_AUDIT_PROFILE") else None,
        Path.cwd() / "reference" / "liked_profile.json",
        here.parent / "data" / "liked_profile.json",
        here.parents[1] / "reference" / "liked_profile.json",
    ]


def default_profile_path() -> Optional[Path]:
    for p in _candidate_paths():
        if p and p.is_file():
            return p
    return None


def load_profile(path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    p = Path(path) if path else default_profile_path()
    if not p or not p.is_file():
        return None
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def save_profile(profile: Dict[str, Any], path: str) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(profile, fh, indent=2, ensure_ascii=False, sort_keys=False)
        fh.write("\n")


def score_analysis(analysis, profile: Optional[Dict[str, Any]], *,
                   path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Convenience wrapper: score an :class:`Analysis` with a profile."""
    if not profile:
        return None
    values = feature_values(analysis.melody)
    sha = None
    if path:
        try:
            sha = _sha256_file(path)
        except OSError:
            sha = None
    return score_features(values, profile, sha256=sha)
