"""Run every check on one melody and collect the results."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .abc_parse import parse_abc_file
from .checks.common import FAIL, INFO, PASS, SKIPPED, WAIVED, WARN, Result
from .checks.contrast import check_contrast
from .checks.motif import check_motif
from .checks.phrasing import check_phrasing
from .checks.preserve import check_preserve
from .checks.rhythm import check_rhythm
from .config import load_config
from .model import Melody
from .segment import segment
from .theory import Scale, infer_scale, parse_scale_spec


@dataclass
class Analysis:
    melody: Melody
    scale: Scale
    cover_by_mode: Dict[str, float]
    results: List[Result]
    cfg: Dict[str, Any]

    # ---- summaries -----------------------------------------------------------------
    def flatness_breakdown(self) -> Dict[str, Any]:
        """The scored weakness checks behind the flatness number.

        Flatness is a **pass rate**, not a "how flat" measure: higher is better.
        PASS counts 1, WARN 0.5, FAIL 0.  Optional, skipped and waived checks are
        excluded from the denominator, and the preserve/constraint checks are not
        part of this number.
        """
        counts = {PASS: 0, WARN: 0, FAIL: 0}
        n = 0
        for r in self.results:
            if r.kind != "weakness" or r.status in (SKIPPED, WAIVED, INFO):
                continue
            n += 1
            counts[r.status] = counts.get(r.status, 0) + 1
        points = counts[PASS] + 0.5 * counts[WARN]
        return {
            "value": points / n if n else None,
            "points": points,
            "checks": n,
            "pass": counts[PASS],
            "warn": counts[WARN],
            "fail": counts[FAIL],
            "higher_is_better": True,
            "definition": "share of scored weakness checks passed: PASS=1, WARN=0.5, FAIL=0",
        }

    def flatness(self) -> Optional[float]:
        """Share of applicable weakness checks passed (PASS=1, WARN=0.5, FAIL=0).

        Higher is better; 1.0 means every scored weakness check passed.
        """
        return self.flatness_breakdown()["value"]

    def counts(self, kind: Optional[str] = None) -> Dict[str, int]:
        c = {PASS: 0, WARN: 0, FAIL: 0, SKIPPED: 0, WAIVED: 0, INFO: 0}
        for r in self.results:
            if kind is None or r.kind == kind:
                c[r.status] += 1
        return c

    def by_name(self, name: str) -> Optional[Result]:
        return next((r for r in self.results if r.name == name), None)

    def to_dict(self) -> Dict[str, Any]:
        m = self.melody
        return {
            "file": m.path, "key_declared": m.key_text, "tempo_bpm": m.tempo_bpm,
            "voice": m.voice.vid, "notes": len(m.notes), "lines": len(m.lines),
            "scale": {"name": self.scale.name, "origin": self.scale.origin},
            "flatness_score": self.flatness(),
            "flatness": self.flatness_breakdown(),
            "counts": self.counts(), "constraint_counts": self.counts("constraint"),
            "warnings": m.warnings, "results": [r.to_dict() for r in self.results],
        }


def resolve_scale(mel: Melody, cfg: Dict[str, Any], scale_spec: Optional[str]) -> Tuple[Scale, Dict[str, float]]:
    pitches = [n.pitch for n in mel.notes]
    if scale_spec:
        tonic, mode = parse_scale_spec(scale_spec)
        _, cover = infer_scale(pitches, tonic, mode, cfg["scale"]["infer_margin"])
        return Scale(tonic, mode, "given"), cover
    if cfg["scale"]["infer"]:
        return infer_scale(pitches, mel.key_tonic_pc, mel.key_mode, cfg["scale"]["infer_margin"])
    sc, cover = infer_scale(pitches, mel.key_tonic_pc, mel.key_mode, 1.0)
    return sc, cover


def run_checks(mel: Melody, scale: Scale, cover: Dict[str, float], cfg: Dict[str, Any]) -> List[Result]:
    results: List[Result] = []
    results += check_rhythm(mel, cfg)
    results += check_motif(mel, scale, cfg)
    results += check_contrast(mel, cfg)
    results += check_phrasing(mel, cfg)
    results += check_preserve(mel, scale, cfg, cover)
    return results


def analyze_file(path: str, cfg: Optional[Dict[str, Any]] = None, voice: Optional[str] = None,
                 scale_spec: Optional[str] = None) -> Analysis:
    cfg = cfg or load_config()
    mel = parse_abc_file(path, voice=voice)
    return analyze_melody(mel, cfg, scale_spec)


def analyze_melody(mel: Melody, cfg: Dict[str, Any], scale_spec: Optional[str] = None,
                   scale: Optional[Scale] = None, fixed_ranges=None) -> Analysis:
    s = cfg["segmentation"]
    if fixed_ranges is not None:
        segment(mel, "fixed", s["line_break_beats"], s["min_line_notes"],
                fixed_ranges, s["max_line_notes"])
    else:
        segment(mel, s["mode"], s["line_break_beats"], s["min_line_notes"],
                max_line_notes=s["max_line_notes"])
    if scale is None:
        scale, cover = resolve_scale(mel, cfg, scale_spec)
    else:
        _, cover = infer_scale([n.pitch for n in mel.notes], scale.tonic_pc, scale.mode, 1.0)
    return Analysis(mel, scale, cover, run_checks(mel, scale, cover, cfg), cfg)
