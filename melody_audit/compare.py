"""Compare a revised melody with the original it was derived from.

The checks themselves are run on both versions.  On top of that, compare mode
enforces the "what to preserve" invariants that a revision must not break:

* the same number of notes in total and in every line (the syllable fit),
* the same number of lines (one phrase per lyric line),
* the same target scale (no drifting into another mode),
* the same section structure.

The revision is segmented with the **original's** line boundaries, so holding a
final note into the closing rest cannot silently merge two lines and make the
revision look better.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .abc_parse import parse_abc_file
from .analyze import Analysis, analyze_melody, resolve_scale
from .checks.common import FAIL, PASS, PRESERVE, WARN, Result, skipped
from .config import load_config
from .model import Melody
from .scoring import load_profile, score_analysis
from .segment import line_ranges


@dataclass
class Comparison:
    before: Analysis
    after: Analysis
    invariants: List[Result] = field(default_factory=list)
    used_fixed: bool = True
    allow_regression: bool = False

    # ---- outcome ---------------------------------------------------------
    @property
    def constraint_regressions(self) -> List[Result]:
        """Constraint checks that fail after the revision but did not fail before."""
        before_by = {r.name: r.status for r in self.before.results if r.kind == "constraint"}
        return [r for r in self.after.results
                if r.kind == "constraint" and r.status == FAIL
                and before_by.get(r.name) != FAIL]

    @property
    def preexisting_constraint_fails(self) -> List[Result]:
        before_by = {r.name: r.status for r in self.before.results if r.kind == "constraint"}
        return [r for r in self.after.results
                if r.kind == "constraint" and r.status == FAIL
                and before_by.get(r.name) == FAIL]

    @property
    def invalid(self) -> bool:
        if any(r.status == FAIL for r in self.invariants):
            return True
        return bool(self.constraint_regressions)

    @property
    def regressed(self) -> bool:
        if self.allow_regression:
            return False
        fb, fa = self.before.flatness(), self.after.flatness()
        if fb is not None and fa is not None and fa < fb - 1e-9:
            return True
        # A trade-off that keeps the aggregate flat but turns a passing check into
        # a failing one is still a regression in that area.
        before_by = {r.name: r.status for r in self.before.results if r.kind == "weakness"}
        rank = {PASS: 0, WARN: 1, FAIL: 2}
        for r in self.after.results:
            if r.kind != "weakness":
                continue
            old = before_by.get(r.name)
            if old in rank and r.status in rank and rank[r.status] > rank[old]:
                return True
        return False

    def to_dict(self) -> Dict[str, Any]:
        from .report import comparison_to_dict
        return comparison_to_dict(self)


def _section_shape(mel: Melody) -> List[Tuple[str, int]]:
    return [(s.kind, s.instance) for s in mel.sections]


def _line_counts(analysis: Analysis) -> List[int]:
    return [len(l.notes) for l in analysis.melody.lines]


def _invariant(name: str, ok: bool, summary: str, detail: Optional[List[str]] = None,
               warn_only: bool = False) -> Result:
    status = PASS if ok else (WARN if warn_only else FAIL)
    return Result("COMPARE", name, status, summary, {}, detail or [], kind="constraint")


def _check_invariants(before: Analysis, after: Analysis, cfg: Dict[str, Any],
                      scale_spec: Optional[str]) -> List[Result]:
    out: List[Result] = []
    bm, am = before.melody, after.melody

    # ---- note count (total and per line) ---------------------------------
    nb, na = len(bm.notes), len(am.notes)
    out.append(_invariant(
        "same number of notes", nb == na,
        f"{nb} -> {na} notes (the syllable fit depends on this)"))

    cb, ca = _line_counts(before), _line_counts(after)
    if len(cb) == len(ca):
        bad = [(i + 1, x, y) for i, (x, y) in enumerate(zip(cb, ca)) if x != y]
        out.append(_invariant(
            "same notes in every line", not bad,
            f"{len(bad)}/{len(cb)} lines changed their note count",
            [f"line {i}: {x} -> {y} notes" for i, x, y in bad]))
    else:
        out.append(_invariant(
            "same notes in every line", False,
            f"line counts differ: {len(cb)} -> {len(ca)} lines",
            [f"before: {cb}", f"after:  {ca}"]))

    # ---- line count -------------------------------------------------------
    out.append(_invariant(
        "same number of lines", len(cb) == len(ca),
        f"{len(cb)} -> {len(ca)} lines (one phrase per lyric line)"))

    # ---- scale ------------------------------------------------------------
    inferred_after, cover = resolve_scale(am, cfg, scale_spec)
    same_scale = inferred_after.name == before.scale.name
    outside_before = sum(1 for n in bm.notes if not before.scale.contains(n.pitch))
    outside_after = sum(1 for n in am.notes if not before.scale.contains(n.pitch))
    cov_before = 1 - outside_before / nb if nb else 1.0
    cov_after = 1 - outside_after / na if na else 1.0
    out.append(_invariant(
        "same target scale", same_scale and cov_after >= cov_before - 1e-9,
        f"target {before.scale.name}; after fits {inferred_after.name}; "
        f"coverage {cov_before:.0%} -> {cov_after:.0%}",
        [f"{outside_after} notes outside the target scale after the revision"]
        if outside_after else []))

    # ---- section structure ------------------------------------------------
    sb, sa = _section_shape(bm), _section_shape(am)
    out.append(_invariant(
        "same section structure", sb == sa,
        f"{len(sb)} -> {len(sa)} section markers"
        + ("" if sb == sa else f" (before {sb}, after {sa})")))

    # ---- key and tempo (warn only) ---------------------------------------
    out.append(_invariant(
        "same key signature", bm.key_text == am.key_text,
        f"{bm.key_text} -> {am.key_text}", warn_only=True))
    out.append(_invariant(
        "same tempo", abs(bm.tempo_bpm - am.tempo_bpm) < 1e-6,
        f"{bm.tempo_bpm:g} -> {am.tempo_bpm:g} bpm", warn_only=True))
    return out


def compare_files(before_path: str, after_path: str,
                  cfg: Optional[Dict[str, Any]] = None,
                  voice: Optional[str] = None,
                  scale_spec: Optional[str] = None,
                  allow_regression: bool = False,
                  auto_after: bool = False) -> Comparison:
    cfg = cfg or load_config()
    bm = parse_abc_file(before_path, voice=voice)
    am = parse_abc_file(after_path, voice=voice)
    profile = load_profile()
    before = analyze_melody(bm, cfg, scale_spec, profile=profile)
    if profile:
        before.fit = score_analysis(before, profile, path=before_path)

    ranges = line_ranges(bm)
    used_fixed = (not auto_after) and len(bm.notes) == len(am.notes)
    if used_fixed:
        after = analyze_melody(am, cfg, scale_spec, scale=before.scale, fixed_ranges=ranges,
                               profile=profile)
    else:
        after = analyze_melody(am, cfg, scale_spec, scale=before.scale, profile=profile)
    if profile:
        after.fit = score_analysis(after, profile, path=after_path)

    inv = _check_invariants(before, after, cfg, scale_spec)
    return Comparison(before=before, after=after, invariants=inv,
                      used_fixed=used_fixed, allow_regression=allow_regression)
