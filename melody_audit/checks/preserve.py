"""'What to preserve': constraints a melody (and any revision of it) must keep."""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

from ..model import Melody
from ..theory import Scale, pc_name
from .common import (FAIL, PASS, PRESERVE, WARN, Result, band_high_bad, pct, percentile, skipped)


def scale_coverage(mel: Melody, scale: Scale) -> float:
    notes = mel.notes
    return sum(1 for n in notes if scale.contains(n.pitch)) / len(notes) if notes else 0.0


def check_preserve(mel: Melody, scale: Scale, cfg: Dict[str, Any], cover_by_mode: Dict[str, float]) -> List[Result]:
    c, sc = cfg["preserve"], cfg["scale"]
    out: List[Result] = []
    notes = mel.notes
    if not notes:
        return [skipped(PRESERVE, "preserve", "no notes", kind="constraint")]

    # ---- target scale ----------------------------------------------------------
    cov = scale_coverage(mel, scale)
    if cov >= sc["min_coverage_pass"]:
        st = PASS
    elif cov >= sc["min_coverage_warn"]:
        st = WARN
    else:
        st = FAIL
    outside = Counter(pc_name(n.pitch) for n in notes if not scale.contains(n.pitch))
    declared = f"{mel.key_text}"
    origin = {"declared": "from K:", "inferred": f"inferred; K: says {declared}", "given": "given on the command line"}[scale.origin]
    det = []
    if outside:
        det.append("notes outside the scale: " + ", ".join(f"{k} x{v}" for k, v in outside.most_common()))
    if cover_by_mode:
        top = sorted(cover_by_mode.items(), key=lambda kv: -kv[1])[:4]
        det.append("coverage by mode on this tonic: " + ", ".join(f"{m} {pct(v)}" for m, v in top))
    out.append(Result(
        PRESERVE, "target scale conformity", st,
        f"{pct(cov)} of notes are in {scale.name} ({origin}); pass >={pct(sc['min_coverage_pass'])}",
        {"scale": scale.name, "scale_origin": scale.origin, "coverage": round(cov, 4),
         "outside": dict(outside)}, det, kind="constraint"))

    # ---- characteristic notes ----------------------------------------------------
    want = scale.characteristic_pcs
    if not want:
        out.append(Result(PRESERVE, "characteristic scale notes", PASS,
                          f"{scale.mode} has no characteristic degree to demand", {}, kind="constraint"))
    else:
        present = {pc for pc in want if any(n.pitch % 12 == pc for n in notes)}
        missing = [pc for pc in want if pc not in present]
        counts = {pc_name(pc): sum(1 for n in notes if n.pitch % 12 == pc) for pc in want}
        out.append(Result(
            PRESERVE, "characteristic scale notes", FAIL if missing else PASS,
            ("missing " + ", ".join(pc_name(pc) for pc in missing) if missing else
             "uses " + ", ".join(f"{k} x{v}" for k, v in counts.items())) + f" (defining {scale.name})",
            {"counts": counts, "missing": [pc_name(pc) for pc in missing]}, kind="constraint"))

    # ---- rests only at line ends -----------------------------------------------------
    thr = c["inner_rest_flag_beats"]
    bad, rows, longest = [], [], 0.0
    for ln in mel.lines:
        rs = [r for r in ln.inner_rests if float(r.dur) >= thr]
        if rs:
            bad.append(ln.idx)
            longest = max(longest, max(float(r.dur) for r in rs))
            rows.append(f"line {ln.idx + 1} ({ln.section}, ABC line {ln.src_lines[0]}): "
                        + ", ".join(f"{float(r.dur):g}b rest" for r in rs) + " inside the line")
    frac = len(bad) / len(mel.lines) if mel.lines else 0.0
    st = band_high_bad(frac, c["inner_rest_lines_warn"], c["inner_rest_lines_fail"])
    out.append(Result(
        PRESERVE, "rests only at line ends", st,
        f"{len(bad)}/{len(mel.lines)} lines have a rest of >= {thr:g} beat in the middle "
        f"(longest {longest:g}b)",
        {"lines_with_inner_rest": len(bad), "lines": len(mel.lines), "share": round(frac, 3),
         "lines_idx": [i + 1 for i in bad]}, rows, kind="constraint"))

    # ---- phrases short enough to breathe -------------------------------------------------
    secs = [float(ln.end - ln.start) * mel.sec_per_beat for ln in mel.lines]
    cnts = [len(ln.notes) for ln in mel.lines]
    p90_s, p90_n = percentile(secs, 0.9), percentile(cnts, 0.9)
    mx_s, mx_n = max(secs), max(cnts)
    if p90_s > c["max_line_seconds_fail"] or p90_n > c["max_line_notes_fail"]:
        st = FAIL
    elif p90_s > c["max_line_seconds_warn"] or p90_n > c["max_line_notes_warn"]:
        st = WARN
    else:
        st = PASS
    long_ids = [ln.idx + 1 for ln, s, k in zip(mel.lines, secs, cnts)
                if s > c["max_line_seconds_warn"] or k > c["max_line_notes_warn"]]
    out.append(Result(
        PRESERVE, "phrases short enough to breathe", st,
        f"90th-percentile line {p90_s:.1f}s / {p90_n:.0f} notes "
        f"(longest {mx_s:.1f}s / {mx_n}; warn >{c['max_line_seconds_warn']}s or "
        f">{c['max_line_notes_warn']} notes)",
        {"p90_line_seconds": round(p90_s, 2), "p90_line_notes": round(p90_n, 2),
         "max_line_seconds": round(mx_s, 2), "max_line_notes": mx_n, "long_lines": long_ids},
        [f"line {i}" for i in long_ids[:15]], kind="constraint"))

    # ---- room to breathe between lines ----------------------------------------------------
    gaps, tight = [], []
    for a, b in zip(mel.lines, mel.lines[1:]):
        g = float(b.start - a.end)
        gaps.append(g)
        if g < c["min_line_gap_beats"]:
            tight.append((a.idx + 1, g))
    frac = len(tight) / len(gaps) if gaps else 0.0
    st = band_high_bad(frac, 0.0, 0.25)
    out.append(Result(
        PRESERVE, "breathing room between lines", st,
        f"{len(tight)}/{len(gaps)} line ends are followed by < {c['min_line_gap_beats']:g} beat of rest",
        {"tight_gaps": len(tight), "gaps": len(gaps), "min_gap_beats": round(min(gaps), 3) if gaps else None},
        [f"line {i} -> next: gap {g:g}b" for i, g in tight[:15]], kind="constraint"))

    # ---- note/syllable balance --------------------------------------------------------------
    out.append(skipped(PRESERVE, "notes per syllable", "the ABC has no lyrics; compare mode checks that "
                       "every line keeps its note count, which is the same constraint", kind="constraint"))
    return out
