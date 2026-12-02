"""Console, Markdown and JSON reports."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence

from .analyze import Analysis
from .checks.common import FAIL, INFO, PASS, SKIPPED, WAIVED, WARN
from .reference import check_reference
from .scoring import load_profile

_GROUP_ORDER = ["RHYTHM", "MOTIF", "CONTRAST", "PHRASING", "PRESERVE"]
_STATUS_ORDER = {FAIL: 0, WARN: 1, WAIVED: 2, SKIPPED: 3, INFO: 4, PASS: 5}

_LEGEND = (
    "  how to read this: PASS = no shortcoming, WARN = borderline, FAIL = shortcoming present.\n"
    "  role=score checks (the legacy scored weakness checks) feed the flatness number\n"
    "  (PASS 1, WARN 0.5, FAIL 0; higher is better).\n"
    "  role=guard checks are hard invariants, role=info checks are diagnostics and never score.\n"
    "  fit = resemblance to the liked envelope; it is UNVALIDATED until Phase 4 passes.\n"
    "  preserve checks are hard constraints and are reported separately from flatness."
)


@lru_cache(maxsize=1)
def _profile() -> Optional[Dict[str, Any]]:
    return load_profile()


def _flatness_text(a: Analysis) -> str:
    b = a.flatness_breakdown()
    if b["value"] is None:
        return "flatness n/a (no role=score checks applied; deprecated)"
    return (f"flatness {b['value']:.2f} / 1.00 (deprecated; "
            f"{b['points']:.1f} of {b['checks']} role=score checks)")


def _fit_text(a: Analysis) -> str:
    if a.fit is None:
        return "fit n/a (no reference profile); score_validated: false"
    status = "VALIDATED" if a.fit.get("validated") else "UNVALIDATED"
    loo = " leave-one-out" if a.fit.get("leave_one_out") else ""
    return (f"fit {a.fit['fit_score']:.2f} / 1.00 [{status}{loo}] "
            f"(resemblance to liked; not a quality grade); "
            f"score_validated: {str(bool(a.fit.get('validated'))).lower()}")


def _header(a: Analysis) -> str:
    m = a.melody
    origin = {"declared": "from K:", "inferred": f"inferred; K: says {m.key_text}",
              "given": "given"}[a.scale.origin]
    return (f"{m.path}\n"
            f"  scale {a.scale.name} ({origin}) | {len(m.notes)} notes | {len(m.lines)} lines | "
            f"tempo {m.tempo_bpm:g} bpm | voice {m.voice.vid}\n"
            f"  {_flatness_text(a)}\n"
            f"  {_fit_text(a)}")


def _ref_suffix(name: str) -> str:
    text = check_reference(_profile(), name)
    return f"  [{text}]" if text else ""


def format_console(a: Analysis, detail: bool = False, legend: bool = True) -> str:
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
            out.append(f"    {r.status:<7} {r.name:<42} {r.summary}{_ref_suffix(r.name)}")
            if detail:
                for line in r.detail:
                    out.append(f"            - {line}")
    c = a.counts()
    cc = a.counts(role="guard")
    out.append("")
    out.append(f"  checks: {c[PASS]} PASS, {c[WARN]} WARN, {c[FAIL]} FAIL, "
               f"{c[WAIVED]} WAIVED, {c[SKIPPED]} SKIPPED, {c[INFO]} INFO")
    out.append(f"  guards: {cc[PASS]} PASS, {cc[WARN]} WARN, {cc[FAIL]} FAIL")
    if legend:
        out.append("")
        out.append(_LEGEND)
    return "\n".join(out)


def format_console_many(analyses: Sequence[Analysis], detail: bool = False) -> str:
    body = [format_console(a, detail=detail, legend=False) for a in analyses]
    return "\n\n".join(body) + "\n\n" + _LEGEND


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|")


def format_markdown(analyses: Sequence[Analysis], detail: bool = False) -> str:
    out: List[str] = ["# Melody audit", ""]
    for a in analyses:
        m = a.melody
        origin = {"declared": "from K:", "inferred": f"inferred; K: says {m.key_text}",
                  "given": "given"}[a.scale.origin]
        out.append(f"## {m.path}")
        out.append("")
        out.append(f"- Scale: **{a.scale.name}** ({origin})")
        out.append(f"- Notes: {len(m.notes)}; lines: {len(m.lines)}; tempo: {m.tempo_bpm:g} bpm; "
                   f"voice: {m.voice.vid}")
        b = a.flatness_breakdown()
        if b["value"] is None:
            out.append("- Flatness: **n/a** (no scored weakness checks applied; deprecated)")
        else:
            out.append(
                f"- Flatness: **{b['value']:.2f} / 1.00** (deprecated; higher is better) — "
                f"{b['pass']} pass, {b['warn']} borderline, {b['fail']} fail "
                f"across {b['checks']} scored weakness checks. "
                f"PASS=1, WARN=0.5, FAIL=0; preserve checks are separate.")
        if a.fit is None:
            out.append("- Fit: **n/a** (no reference profile); `score_validated: false`")
        else:
            status = "VALIDATED" if a.fit.get("validated") else "UNVALIDATED"
            out.append(f"- Fit: **{a.fit['fit_score']:.2f} / 1.00** [{status}] — resemblance "
                       f"to the liked envelope, not a quality grade; "
                       f"`score_validated: {str(bool(a.fit.get('validated'))).lower()}`")
        if m.warnings:
            out.append("- Warnings: " + "; ".join(m.warnings))
        out.append("")
        out.append("| Group | Status | Role | Check | Result | Liked range |")
        out.append("|---|---|---|---|---|---|")
        for r in a.results:
            ref = check_reference(_profile(), r.name) or ""
            out.append(f"| {r.group} | {r.status} | {r.role} | {_md_escape(r.name)} | "
                       f"{_md_escape(r.summary)} | {_md_escape(ref)} |")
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
    out.append("**How to read the numbers.** `PASS` = no shortcoming, `WARN` = borderline, "
               "`FAIL` = shortcoming present. Flatness is the share of scored weakness checks "
               "passed (`PASS`=1, `WARN`=0.5, `FAIL`=0); **higher is better**, and `1.00` means "
               "every scored check passed. It is deprecated in v2. `fit` measures resemblance "
               "to the liked envelope and is **UNVALIDATED** until the Phase 4 acceptance test "
               "passes; do not optimise it. Preserve checks are hard constraints and are listed "
               "separately from flatness.")
    out.append("")
    out.append("The **Liked range** column is the min-max and median over the 16 liked "
               "calibration scores; a value far outside it is a warning, not a grade.")
    out.append("")
    out.append("Structural faults only. Plain notation does not capture ornaments or pitch bends; "
               "listen as well.")
    return "\n".join(out)


def analyses_to_dict(analyses: Sequence[Analysis],
                     errors: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    data: Dict[str, Any] = {"tool": "melody_audit", "version": 1,
                            "analyses": [a.to_dict() for a in analyses]}
    if errors:
        data["errors"] = list(errors)
    return data


def format_json(analyses: Sequence[Analysis], errors: Optional[Sequence[str]] = None) -> str:
    return json.dumps(analyses_to_dict(analyses, errors), indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# comparison
# ---------------------------------------------------------------------------

def format_comparison(cmp, detail: bool = False) -> str:  # noqa: A002 - small CLI object
    b, a = cmp.before, cmp.after
    out = [f"before: {b.melody.path}", f"after:  {a.melody.path}", ""]
    fb, fa = b.flatness(), a.flatness()
    out.append(f"  flatness  {('n/a' if fb is None else f'{fb:.2f}')} -> "
               f"{('n/a' if fa is None else f'{fa:.2f}')}"
               + ("" if fb is None or fa is None else f"  (delta {fa - fb:+.2f}; higher is better)"))
    out.append("  flatness = deprecated pass rate over the role=score checks (PASS=1, WARN=0.5, "
               "FAIL=0); preserve constraints are listed below.")
    ffb = None if b.fit is None else b.fit.get("fit_score")
    ffa = None if a.fit is None else a.fit.get("fit_score")
    out.append(f"  fit       {('n/a' if ffb is None else f'{ffb:.2f}')} -> "
               f"{('n/a' if ffa is None else f'{ffa:.2f}')}"
               + ("" if ffb is None or ffa is None else f"  (delta {ffa - ffb:+.2f})")
               + "  [UNVALIDATED: resemblance, not quality]")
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
                   + ("" if fb is None or fa is None
                      else f"; flatness {fa - fb:+.2f} (higher is better)"))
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
        "flatness_higher_is_better": True,
        "flatness_deprecated": True,
        "fit_delta": (None if cmp.before.fit is None or cmp.after.fit is None
                      else cmp.after.fit["fit_score"] - cmp.before.fit["fit_score"]),
        "score_validated": bool(cmp.after.fit and cmp.after.fit.get("validated")),
    }


def format_comparison_json(cmp) -> str:  # noqa: A002
    return json.dumps(comparison_to_dict(cmp), indent=2, ensure_ascii=False)
