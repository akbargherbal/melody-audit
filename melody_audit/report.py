"""Console, Markdown and JSON reports."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Sequence

from .analyze import Analysis
from .checks.common import FAIL, INFO, PASS, SKIPPED, WAIVED, WARN

_GROUP_ORDER = ["RHYTHM", "MOTIF", "CONTRAST", "PHRASING", "PRESERVE"]
_STATUS_ORDER = {FAIL: 0, WARN: 1, WAIVED: 2, SKIPPED: 3, INFO: 4, PASS: 5}


def _header(a: Analysis) -> str:
    m = a.melody
    origin = {"declared": "from K:", "inferred": f"inferred; K: says {m.key_text}",
              "given": "given"}[a.scale.origin]
    flat = a.flatness()
    flat_txt = "n/a" if flat is None else f"{flat:.2f}"
    return (f"{m.path}\n"
            f"  scale {a.scale.name} ({origin}) | {len(m.notes)} notes | {len(m.lines)} lines | "
            f"tempo {m.tempo_bpm:g} bpm | voice {m.voice.vid} | flatness {flat_txt}")


def format_console(a: Analysis, detail: bool = False) -> str:
    out = [_header(a)]
    if a.melody.warnings:
        out.append("  warnings: " + "; ".join(a.melody.warnings))
    out.append("")
    for group in _GROUP_ORDER:
        rows = [r for r in a.results if r.group == group]
        if not rows:
            continue
        out.append(f"  {group}")
        for r in rows:
            out.append(f"    {r.status:<7} {r.name:<42} {r.summary}")
            if detail:
                for line in r.detail:
                    out.append(f"            - {line}")
    c = a.counts()
    cc = a.counts("constraint")
    out.append("")
    out.append(f"  checks: {c[PASS]} PASS, {c[WARN]} WARN, {c[FAIL]} FAIL, "
               f"{c[WAIVED]} WAIVED, {c[SKIPPED]} SKIPPED, {c[INFO]} INFO")
    out.append(f"  constraints: {cc[PASS]} PASS, {cc[WARN]} WARN, {cc[FAIL]} FAIL")
    return "\n".join(out)


def format_console_many(analyses: Sequence[Analysis], detail: bool = False) -> str:
    return "\n\n".join(format_console(a, detail=detail) for a in analyses)


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|")


def format_markdown(analyses: Sequence[Analysis], detail: bool = False) -> str:
    out: List[str] = ["# Melody audit", ""]
    for a in analyses:
        m = a.melody
        origin = {"declared": "from K:", "inferred": f"inferred; K: says {m.key_text}",
                  "given": "given"}[a.scale.origin]
        flat = a.flatness()
        out.append(f"## {m.path}")
        out.append("")
        out.append(f"- Scale: **{a.scale.name}** ({origin})")
        out.append(f"- Notes: {len(m.notes)}; lines: {len(m.lines)}; tempo: {m.tempo_bpm:g} bpm; "
                   f"voice: {m.voice.vid}")
        out.append(f"- Flatness score: **{'n/a' if flat is None else f'{flat:.2f}'}**")
        if m.warnings:
            out.append("- Warnings: " + "; ".join(m.warnings))
        out.append("")
        out.append("| Group | Status | Check | Result |")
        out.append("|---|---|---|---|")
        for r in a.results:
            out.append(f"| {r.group} | {r.status} | {_md_escape(r.name)} | {_md_escape(r.summary)} |")
        out.append("")
        if detail:
            for r in a.results:
                if r.detail:
                    out.append(f"### {r.group}: {r.name}")
                    out.append("")
                    for line in r.detail:
                        out.append(f"- {line}")
                    out.append("")
    out.append("---")
    out.append("")
    out.append("Structural faults only. Plain notation does not capture ornaments or pitch bends; "
               "listen as well.")
    return "\n".join(out)


def analyses_to_dict(analyses: Sequence[Analysis]) -> Dict[str, Any]:
    return {"tool": "melody_audit", "version": 1,
            "analyses": [a.to_dict() for a in analyses]}


def format_json(analyses: Sequence[Analysis]) -> str:
    return json.dumps(analyses_to_dict(analyses), indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# comparison
# ---------------------------------------------------------------------------

def format_comparison(cmp, detail: bool = False) -> str:  # noqa: A002 - small CLI object
    b, a = cmp.before, cmp.after
    out = [f"before: {b.melody.path}", f"after:  {a.melody.path}", ""]
    fb, fa = b.flatness(), a.flatness()
    out.append(f"  flatness  {('n/a' if fb is None else f'{fb:.2f}')} -> "
               f"{('n/a' if fa is None else f'{fa:.2f}')}"
               + ("" if fb is None or fa is None else f"  (delta {fa - fb:+.2f})"))
    out.append(f"  lines     {len(b.melody.lines)} -> {len(a.melody.lines)}"
               + ("  (fixed boundaries)" if cmp.used_fixed else "  (auto boundaries)"))
    out.append("")

    before_by = {r.name: r for r in b.results}
    out.append("  check                                      before   after    change")
    for r in a.results:
        old = before_by.get(r.name)
        old_st = old.status if old else "-"
        change = ""
        if old:
            if old.status == r.status:
                change = "same"
            else:
                change = f"{old.status} -> {r.status}"
        out.append(f"  {r.name:<42} {old_st:<8} {r.status:<8} {change}")
        if detail and old:
            out.append(f"      before: {old.summary}")
            out.append(f"      after:  {r.summary}")

    if cmp.invariants:
        out.append("")
        out.append("  preserve invariants")
        for r in cmp.invariants:
            out.append(f"    {r.status:<7} {r.name:<42} {r.summary}")
            if detail:
                for line in r.detail:
                    out.append(f"            - {line}")

    if cmp.constraint_regressions:
        out.append("")
        out.append("  constraint regressions")
        for r in cmp.constraint_regressions:
            out.append(f"    {r.status:<7} {r.name:<42} {r.summary}")
    if cmp.preexisting_constraint_fails:
        out.append("")
        out.append("  note: these constraints already failed before the revision: "
                   + ", ".join(r.name for r in cmp.preexisting_constraint_fails))

    out.append("")
    if cmp.invalid:
        out.append("  RESULT: INVALID - a preserve constraint was broken or an invariant changed")
    elif cmp.regressed:
        out.append("  RESULT: REGRESSED - the revision is not measurably better than the original")
    else:
        out.append("  RESULT: OK - preserve constraints held"
                   + ("" if fb is None or fa is None else f"; flatness {fa - fb:+.2f}"))
    return "\n".join(out)


def comparison_to_dict(cmp) -> Dict[str, Any]:  # noqa: A002
    return {
        "tool": "melody_audit", "version": 1, "mode": "compare",
        "before": cmp.before.to_dict(),
        "after": cmp.after.to_dict(),
        "used_fixed_boundaries": cmp.used_fixed,
        "invariants": [r.to_dict() for r in cmp.invariants],
        "constraint_regressions": [r.to_dict() for r in cmp.constraint_regressions],
        "preexisting_constraint_fails": [r.name for r in cmp.preexisting_constraint_fails],
        "invalid": cmp.invalid,
        "regressed": cmp.regressed,
        "flatness_delta": (None if cmp.before.flatness() is None or cmp.after.flatness() is None
                           else cmp.after.flatness() - cmp.before.flatness()),
    }


def format_comparison_json(cmp) -> str:  # noqa: A002
    return json.dumps(comparison_to_dict(cmp), indent=2, ensure_ascii=False)
