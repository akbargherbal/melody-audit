"""'No memorable recurring idea' checks.

All melodic shapes are compared as sequences of *scale-step intervals* in the target
scale (so a shape moved up a third still matches), never as absolute pitches.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..model import Line, Melody
from ..theory import Scale
from .common import (FAIL, INFO, MOTIF, PASS, WARN, Result, mean, pct, similarity, skipped)

Interval = int


def steps_of(line: Line, scale: Scale) -> List[int]:
    return [scale.step_index(n.pitch) for n in line.notes]


def intervals_of(line: Line, scale: Scale) -> List[Interval]:
    s = steps_of(line, scale)
    return [b - a for a, b in zip(s, s[1:])]


def has_leap(ints: Sequence[Interval], leap_min: int) -> bool:
    return any(abs(i) >= leap_min for i in ints)


def has_scale_run(ints: Sequence[Interval], min_notes: int) -> bool:
    """>= min_notes consecutive notes moving by exactly one scale step in one direction."""
    need = min_notes - 1
    run, prev = 0, 0
    for i in ints:
        if i in (1, -1) and (i == prev or prev == 0):
            run += 1
        elif i in (1, -1):
            run = 1
        else:
            run = 0
        prev = i if i in (1, -1) else 0
        if run >= need:
            return True
    return False


def shape_text(ints: Sequence[Interval]) -> str:
    return " ".join(f"{i:+d}" for i in ints)


def _windows(lines: List[Line], scale: Scale, n_notes: int):
    for ln in lines:
        ints = intervals_of(ln, scale)
        w = n_notes - 1
        for k in range(0, len(ints) - w + 1):
            yield ln.idx, k, tuple(ints[k:k + w])


# ---------------------------------------------------------------------------
def check_motif(mel: Melody, scale: Scale, cfg: Dict[str, Any]) -> List[Result]:
    c = cfg["motif"]
    cc = cfg["contrast"]
    lines = mel.lines
    out: List[Result] = []
    if not lines:
        return [skipped(MOTIF, "motif", "no sung lines")]

    # ---- 1. second line of each verse repeats the first (last note free) ----
    verse_kinds = set(cc["verse_kinds"])
    by_section: Dict[int, List[Line]] = defaultdict(list)
    for ln in lines:
        if ln.section in verse_kinds:
            by_section[ln.section_idx].append(ln)
    sims, rsims, rows = [], [], []
    for sidx in sorted(by_section):
        ls = by_section[sidx]
        if len(ls) < 2:
            continue
        a, b = intervals_of(ls[0], scale)[:-1], intervals_of(ls[1], scale)[:-1]
        s = similarity(a, b)
        da = [float(n.dur) for n in ls[0].notes[:-1]]
        db = [float(n.dur) for n in ls[1].notes[:-1]]
        r = similarity(da, db)
        sims.append(s)
        rsims.append(r)
        rows.append(f"verse #{mel.sections[sidx].instance}: line 2 vs line 1 pitch-shape similarity "
                    f"{s:.2f}, rhythm similarity {r:.2f}"
                    + ("  (identical apart from the last note)" if s == 1.0 else ""))
    if sims:
        m = mean(sims)
        st = PASS if m >= c["second_line_pass"] else WARN if m >= c["second_line_warn"] else FAIL
        out.append(Result(
            MOTIF, "verse line 2 echoes line 1", st,
            f"mean similarity {m:.2f} over {len(sims)} verse(s) "
            f"(pass >={c['second_line_pass']}, warn >={c['second_line_warn']}; last note ignored)",
            {"mean_similarity": round(m, 3), "per_verse": [round(x, 3) for x in sims],
             "rhythm_similarity": [round(x, 3) for x in rsims]}, rows))
    else:
        out.append(skipped(MOTIF, "verse line 2 echoes line 1", "no verse section with two or more lines"))

    # ---- 2. the opening shape returns at the start of later sections --------
    first_by_section: Dict[int, Line] = {}
    for ln in lines:
        first_by_section.setdefault(ln.section_idx, ln)
    olen = c["section_open_len_intervals"]
    sec_order = sorted(first_by_section)
    main_idx = next((s for s in sec_order if first_by_section[s].section in verse_kinds), sec_order[0])
    main_open = intervals_of(first_by_section[main_idx], scale)[:olen]
    later = [s for s in sec_order if s > main_idx and len(first_by_section[s].notes) > olen]
    if len(main_open) == olen and later:
        hits, any_hits, rows = 0, 0, []
        seen: List[Tuple[int, ...]] = [tuple(main_open)]
        for s in later:
            op = intervals_of(first_by_section[s], scale)[:olen]
            sim = similarity(main_open, op)
            ok = sim >= c["section_open_match"]
            ok_any = any(similarity(list(p), op) >= c["section_open_match"] for p in seen)
            seen.append(tuple(op))
            hits += ok
            any_hits += ok_any
            rows.append(f"{mel.sections[s].label} #{mel.sections[s].instance}: opening {shape_text(op)}  "
                        f"vs main {shape_text(main_open)}  sim {sim:.2f}" + ("  <- recalled" if ok else ""))
        share = hits / len(later)
        st = PASS if share >= c["section_recall_pass"] else WARN if share >= c["section_recall_warn"] else FAIL
        out.append(Result(
            MOTIF, "opening shape returns in later sections", st,
            f"{hits}/{len(later)} later sections open with the main shape "
            f"({any_hits}/{len(later)} repeat the opening of some earlier section)",
            {"recalled": hits, "later_sections": len(later), "recalled_any_earlier": any_hits,
             "main_opening": main_open}, rows))
    else:
        out.append(skipped(MOTIF, "opening shape returns in later sections", "fewer than two sections with melody"))

    # ---- 3. repeated, non-trivial motifs ------------------------------------
    n_notes = c["motif_len_notes"]
    occ: Dict[Tuple[int, ...], List[Tuple[int, int]]] = defaultdict(list)
    for li, k, w in _windows(lines, scale, n_notes):
        occ[w].append((li, k))
    total_notes = sum(len(l.notes) for l in lines)
    covered = set()
    repeated = []
    for w, where in occ.items():
        if len(where) >= c["min_repeats"] and has_leap(w, 2):      # needs at least one skip
            repeated.append((len(where), w))
            for li, k in where:
                for j in range(k, k + n_notes):
                    covered.add((li, j))
    cov = len(covered) / total_notes if total_notes else 0.0
    repeated.sort(key=lambda t: (-t[0], t[1]))
    st = PASS if cov >= c["repeat_coverage_pass"] else WARN if cov >= c["repeat_coverage_warn"] else FAIL
    out.append(Result(
        MOTIF, "repeated motifs (with a skip or leap)", st,
        f"{pct(cov)} of notes sit in a {n_notes}-note shape that recurs and is not purely stepwise "
        f"({len(repeated)} such shapes; pass >={pct(c['repeat_coverage_pass'])}, warn >={pct(c['repeat_coverage_warn'])})",
        {"coverage": round(cov, 3), "distinct_repeated_shapes": len(repeated)},
        [f"{cnt}x  {shape_text(w)}" for cnt, w in repeated[:5]]))

    # ---- 4. what is the hook, and is it a plain scale run? -------------------
    hl = c["hook_len_notes"]
    hook_occ: Dict[Tuple[int, ...], List[Tuple[int, int]]] = defaultdict(list)
    for li, k, w in _windows(lines, scale, hl):
        hook_occ[w].append((li, k))
    hook, hook_n, how = None, 0, ""
    if hook_occ:
        best = max(hook_occ.items(), key=lambda kv: (len(kv[1]), -kv[1][0][0], -kv[1][0][1]))
        hook, hook_n = best[0], len(best[1])
        how = f"most repeated {hl}-note shape ({hook_n}x)"
    if hook is not None and hook_n < c["min_repeats"]:
        chorus = next((l for l in lines if l.section in set(cc["chorus_kinds"])), lines[0])
        ints = intervals_of(chorus, scale)[: hl - 1]
        hook, hook_n, how = tuple(ints), 1, "no shape repeats; using the opening of the first chorus line"
    if hook is None:
        out.append(skipped(MOTIF, "hook is not a plain scale run", "lines too short for a motif"))
    else:
        run = has_scale_run(hook, c["scale_run_min_notes"])
        leap = has_leap(hook, c["leap_min_steps"])
        if leap and not run:
            st = PASS
        elif run and not leap:
            st = FAIL
        else:
            st = WARN
        what = ("a plain scale run" if run and not leap else
                "stepwise/repeated notes with no leap" if not leap else
                "contains a leap")
        out.append(Result(
            MOTIF, "hook has a leap, is not a scale run", st,
            f"hook = {how}: {shape_text(hook)}  ->  {what}"
            + ("" if hook_n >= c["min_repeats"] else "; it does not recur"),
            {"hook_shape": list(hook), "occurrences": hook_n, "scale_run": run, "has_leap": leap,
             "leap_min_steps": c["leap_min_steps"]}))

    # ---- info: which lines echo which -----------------------------------------
    if len(lines) >= 3:
        seqs = [intervals_of(l, scale) for l in lines]
        best_pairs = []
        for i in range(len(lines)):
            for j in range(i + 1, len(lines)):
                best_pairs.append((similarity(seqs[i], seqs[j]), i, j))
        best_pairs.sort(reverse=True)
        top = best_pairs[:3]
        out.append(Result(
            MOTIF, "most similar line pairs", INFO,
            "highest whole-line similarity: " + ", ".join(f"{s:.2f} (lines {i + 1}&{j + 1})" for s, i, j in top),
            {"top_pairs": [{"sim": round(s, 3), "lines": [i + 1, j + 1]} for s, i, j in top],
             "mean_pairwise": round(mean([p[0] for p in best_pairs]), 3)}, kind="optional"))
    return out
