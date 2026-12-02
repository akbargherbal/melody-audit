"""Phase 4 validation harness and the ``score_validated`` gate.

The acceptance test is fixed in ``validation/criteria.json`` before any results
are seen.  A passing run writes ``validation/last_run.json`` with the data hash,
profile hash, code version, criteria hash and results.  The gate flips only when
that file exists, says ``passed``, and matches the current profile, code and
criteria.

There is no cryptographic secret here: ``signature`` is a SHA-256 integrity
checksum over the run payload, not an authentication token.  Do not treat it as
proof that a human collected the data.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import __version__
from .config import load_config
from .scoring import default_profile_path, load_profile

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CRITERIA = ROOT / "validation" / "criteria.json"
DEFAULT_LABELS = ROOT / "validation" / "labels.csv"
LAST_RUN = ROOT / "validation" / "last_run.json"


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> Optional[str]:
    try:
        return _sha256_bytes(path.read_bytes())
    except OSError:
        return None


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _percentile(values: Sequence[float], q: float) -> float:
    s = sorted(values)
    if not s:
        return 0.0
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def load_criteria(path: Optional[str] = None) -> Dict[str, Any]:
    p = Path(path) if path else DEFAULT_CRITERIA
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_labels(path: Optional[str] = None) -> List[Dict[str, Any]]:
    p = Path(path) if path else DEFAULT_LABELS
    base = p.parent
    rows: List[Dict[str, Any]] = []
    with open(p, "r", encoding="utf-8", newline="") as fh:
        for raw in csv.DictReader(fh):
            if not raw or not (raw.get("file") or "").strip():
                continue
            rating = (raw.get("rating") or "").strip()
            if rating == "":
                continue
            file = (raw.get("file") or "").strip()
            candidates = [Path(file), base / file, Path.cwd() / file]
            resolved = next((c for c in candidates if c.is_file()), None)
            rows.append({
                "file": str(resolved) if resolved else file,
                "exists": resolved is not None,
                "lyric_id": (raw.get("lyric_id") or "").strip() or file,
                "generator": (raw.get("generator") or "").strip(),
                "rating": float(rating),
            })
    return rows


# ---------------------------------------------------------------------------
# concordance
# ---------------------------------------------------------------------------

def _pairs(rows: Sequence[Dict[str, Any]], gap: float) -> Tuple[float, int]:
    """(concordant score, pair count) for one lyric."""
    score = 0.0
    pairs = 0
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            if abs(a["rating"] - b["rating"]) < gap:
                continue
            pairs += 1
            da = a["fit"] - b["fit"]
            dr = a["rating"] - b["rating"]
            if da == 0:
                score += 0.5
            elif da * dr > 0:
                score += 1.0
    return score, pairs


def _group(rows: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["lyric_id"], []).append(r)
    return out


def pooled_concordance(rows: Sequence[Dict[str, Any]], gap: float) -> Tuple[float, int]:
    score = pairs = 0
    for lyric_rows in _group(rows).values():
        s, p = _pairs(lyric_rows, gap)
        score += s
        pairs += p
    return (score / pairs if pairs else 0.0), pairs


def bootstrap_ci(rows: Sequence[Dict[str, Any]], gap: float, iterations: int,
                 seed: int) -> Tuple[Optional[float], Optional[float]]:
    """Cluster bootstrap: resample runs within each lyric."""
    groups = _group(rows)
    rng = random.Random(seed)
    values: List[float] = []
    for _ in range(max(1, iterations)):
        score = pairs = 0
        for lyric_rows in groups.values():
            sample = [lyric_rows[rng.randrange(len(lyric_rows))]
                      for _ in range(len(lyric_rows))]
            s, p = _pairs(sample, gap)
            score += s
            pairs += p
        if pairs:
            values.append(score / pairs)
    if not values:
        return None, None
    return _percentile(values, 0.025), _percentile(values, 0.975)


def permutation_p(rows: Sequence[Dict[str, Any]], gap: float, observed: float,
                  iterations: int, seed: int) -> Optional[float]:
    """Shuffle ratings within each lyric; p = share of permuted >= observed."""
    groups = _group(rows)
    rng = random.Random(seed + 1)
    if not groups:
        return None
    count = 0
    for _ in range(max(1, iterations)):
        shuffled: List[Dict[str, Any]] = []
        for lyric_rows in groups.values():
            ratings = [r["rating"] for r in lyric_rows]
            rng.shuffle(ratings)
            for r, rating in zip(lyric_rows, ratings):
                shuffled.append({**r, "rating": rating})
        value, pairs = pooled_concordance(shuffled, gap)
        if pairs and value >= observed:
            count += 1
    return (count + 1) / (max(1, iterations) + 1)


def _lyric_report(rows: Sequence[Dict[str, Any]], criteria: Dict[str, Any]) -> List[Dict[str, Any]]:
    gap = float(criteria.get("rating_pair_gap", 2))
    high = float(criteria.get("high_rating", 8))
    low = float(criteria.get("low_rating", 5))
    out: List[Dict[str, Any]] = []
    for lyric_id, lyric_rows in sorted(_group(rows).items()):
        score, pairs = _pairs(lyric_rows, gap)
        conc = score / pairs if pairs else None
        highs = [r["fit"] for r in lyric_rows if r["rating"] >= high]
        lows = [r["fit"] for r in lyric_rows if r["rating"] <= low]
        high_low = (mean(highs) > mean(lows)) if highs and lows else None
        out.append({
            "lyric_id": lyric_id,
            "runs": len(lyric_rows),
            "pairs": pairs,
            "concordance": None if conc is None else round(conc, 4),
            "mean_fit_high": round(mean(highs), 4) if highs else None,
            "mean_fit_low": round(mean(lows), 4) if lows else None,
            "high_above_low": high_low,
            "generators": sorted({r["generator"] for r in lyric_rows if r["generator"]}),
        })
    return out


def _evaluate(rows: Sequence[Dict[str, Any]], criteria: Dict[str, Any],
              seed_offset: int = 0) -> Dict[str, Any]:
    gap = float(criteria.get("rating_pair_gap", 2))
    conc, pairs = pooled_concordance(rows, gap)
    lo, hi = bootstrap_ci(rows, gap, int(criteria.get("bootstrap_iterations", 2000)),
                          int(criteria.get("bootstrap_seed", 20261202)) + seed_offset)
    p = permutation_p(rows, gap, conc, int(criteria.get("permutation_iterations", 10000)),
                      int(criteria.get("bootstrap_seed", 20261202)) + seed_offset)
    lyrics = _lyric_report(rows, criteria)
    lyric_ok = all((l["concordance"] is not None and
                    l["concordance"] >= float(criteria.get("min_lyric_concordance", 0.50)))
                   for l in lyrics) if lyrics else False
    high_low_ok = all(l["high_above_low"] is True for l in lyrics) if lyrics else False
    checks = {
        "pooled_concordance": conc >= float(criteria.get("min_pooled_concordance", 0.70)),
        "ci_lower_above_chance": lo is not None and lo > float(criteria.get("min_ci_lower", 0.50)),
        "every_lyric_at_least_min": lyric_ok,
        "high_rating_above_low_every_lyric": high_low_ok,
        "permutation_p": p is not None and p < float(criteria.get("permutation_alpha", 0.05)),
        "enough_pairs": pairs >= int(criteria.get("min_pairs", 30)),
    }
    return {
        "rows": len(rows),
        "lyrics": len(lyrics),
        "pairs": pairs,
        "pooled_concordance": round(conc, 4),
        "bootstrap_95": [None if lo is None else round(lo, 4),
                         None if hi is None else round(hi, 4)],
        "permutation_p": None if p is None else round(p, 6),
        "per_lyric": lyrics,
        "checks": checks,
        "passed": all(checks.values()),
    }


def run_validation(labels_path: Optional[str] = None, criteria_path: Optional[str] = None,
                   holdout: Optional[str] = None, cfg: Optional[Dict[str, Any]] = None,
                   voice: Optional[str] = None, scale_spec: Optional[str] = None,
                   profile: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Score every labelled file and run the fixed acceptance test."""
    from .analyze import analyze_file

    cfg = cfg or load_config()
    criteria = load_criteria(criteria_path)
    labels = load_labels(labels_path)
    missing = [r["file"] for r in labels if not r["exists"]]
    if missing:
        raise FileNotFoundError("labels point at missing files: " + ", ".join(missing))
    if not labels:
        raise ValueError("no rated rows in labels file (rating column is blank or absent)")

    profile = profile if profile is not None else load_profile()
    rows: List[Dict[str, Any]] = []
    for r in labels:
        a = analyze_file(r["file"], cfg=cfg, voice=voice, scale_spec=scale_spec, profile=profile)
        if a.fit is None:
            raise ValueError("no reference profile; build one with 'melody_audit profile'")
        rows.append({**r, "fit": float(a.fit["fit_score"])})

    lyric_ids = sorted({r["lyric_id"] for r in rows})
    holdout = holdout or criteria.get("holdout_lyric") or (lyric_ids[-1] if lyric_ids else None)
    dev_rows = [r for r in rows if r["lyric_id"] != holdout]
    test_rows = [r for r in rows if r["lyric_id"] == holdout]
    if not test_rows:
        raise ValueError(f"holdout lyric {holdout!r} has no rows")
    if len(dev_rows) == 0:
        raise ValueError("holdout leaves no development rows")

    dev = _evaluate(dev_rows, criteria, seed_offset=0)
    held = _evaluate(test_rows, criteria, seed_offset=1000)
    all_rows = _evaluate(rows, criteria, seed_offset=2000)

    minimum_lyrics = int(criteria.get("min_lyrics", 4))
    minimum_runs = int(criteria.get("min_runs_per_lyric", 6))
    data_ok = (len(lyric_ids) >= minimum_lyrics and
               all(sum(1 for r in rows if r["lyric_id"] == lid) >= minimum_runs
                   for lid in lyric_ids))
    passed = bool(dev["passed"] and held["passed"] and data_ok)

    labels_path_obj = Path(labels_path) if labels_path else DEFAULT_LABELS
    criteria_path_obj = Path(criteria_path) if criteria_path else DEFAULT_CRITERIA
    profile_path = default_profile_path()
    payload = {
        "tool": "melody_audit",
        "code_version": __version__,
        "passed": passed,
        "score_validated": passed,
        "data": str(labels_path_obj),
        "data_sha256": _sha256_file(labels_path_obj),
        "criteria": str(criteria_path_obj),
        "criteria_sha256": _sha256_file(criteria_path_obj),
        "profile": str(profile_path) if profile_path else None,
        "profile_sha256": _sha256_file(profile_path) if profile_path else None,
        "holdout_lyric": holdout,
        "data_requirements": {"min_lyrics": minimum_lyrics,
                              "min_runs_per_lyric": minimum_runs,
                              "ok": data_ok},
        "dev": dev,
        "holdout": held,
        "all": all_rows,
        "criteria_values": criteria,
    }
    payload["signature"] = _sha256_bytes(_canonical(payload))
    return payload


def write_last_run(report: Dict[str, Any], path: Optional[str] = None) -> Path:
    out = Path(path) if path else LAST_RUN
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    return out


def gate_status(profile: Optional[Dict[str, Any]] = None,
                profile_path: Optional[str] = None) -> Dict[str, Any]:
    """Is the current code/profile/criteria covered by a passing validation run?"""
    if profile is None:
        profile = load_profile()
    if not profile:
        return {"validated": False, "reason": "no reference profile"}
    last = Path(LAST_RUN)
    if not last.is_file():
        return {"validated": False, "reason": "no validation/last_run.json"}
    try:
        run = json.loads(last.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"validated": False, "reason": f"cannot read last_run.json: {exc}"}
    if not run.get("passed"):
        return {"validated": False, "reason": "last validation run did not pass"}
    current_profile = _sha256_file(Path(profile_path)) if profile_path else _sha256_file(default_profile_path()) if default_profile_path() else None
    if run.get("profile_sha256") != current_profile:
        return {"validated": False, "reason": "profile changed since the validation run"}
    if run.get("code_version") != __version__:
        return {"validated": False, "reason": "code version changed since the validation run"}
    criteria_path = Path(run.get("criteria") or DEFAULT_CRITERIA)
    if run.get("criteria_sha256") != _sha256_file(criteria_path):
        return {"validated": False, "reason": "criteria changed since the validation run"}
    return {"validated": True, "reason": "validation/last_run.json matches the current profile, code and criteria",
            "run": run}
