"""'Rhythm is too uniform' checks."""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
from typing import Any, Dict, List

from ..model import Melody
from .common import (FAIL, INFO, PASS, RHYTHM, WARN, Result, band_high_bad, entropy_bits, mean,
                     median, pct, skipped)


def _modal_share(durs) -> float:
    c = Counter(durs)
    return max(c.values()) / sum(c.values()) if c else 0.0


def check_rhythm(mel: Melody, cfg: Dict[str, Any]) -> List[Result]:
    c = cfg["rhythm"]
    notes = mel.notes
    lines = mel.lines
    out: List[Result] = []
    if not notes:
        return [skipped(RHYTHM, "rhythm", "no notes in the analysed voice")]

    # ---- 1. one length dominates the whole melody -------------------------
    durs = [n.dur for n in notes]
    cnt = Counter(durs)
    modal_dur, modal_n = cnt.most_common(1)[0]
    share = modal_n / len(durs)
    st = band_high_bad(share, c["dominant_share_warn"], c["dominant_share_fail"])
    hist = ", ".join(f"{float(d):g}b x{k}" for d, k in sorted(cnt.items()))
    out.append(Result(
        RHYTHM, "dominant note length", st,
        f"{pct(share)} of notes are {float(modal_dur):g} beat(s) long "
        f"(warn >{pct(c['dominant_share_warn'])}, fail >{pct(c['dominant_share_fail'])})",
        {"share": round(share, 3), "modal_beats": float(modal_dur), "distinct_lengths": len(cnt)},
        [f"length histogram: {hist}"]))

    # ---- 2. entropy of the length histogram --------------------------------
    h = entropy_bits(durs)
    if h < c["entropy_fail_bits"]:
        st = FAIL
    elif h < c["entropy_warn_bits"]:
        st = WARN
    else:
        st = PASS
    out.append(Result(
        RHYTHM, "length variety (entropy)", st,
        f"{h:.2f} bits across {len(cnt)} distinct lengths "
        f"(warn <{c['entropy_warn_bits']}, fail <{c['entropy_fail_bits']})",
        {"entropy_bits": round(h, 3), "distinct_lengths": len(cnt)}))

    # ---- 3. last note of each line is held ---------------------------------
    need = Fraction(c["final_hold_ratio"]).limit_denominator(100)
    weak: List[int] = []
    ratios: List[float] = []
    for ln in lines:
        body = [n.dur for n in ln.notes[:-1]]
        if not body:
            continue
        med = median([float(x) for x in body])
        ratio = float(ln.notes[-1].dur) / med if med else 0.0
        ratios.append(ratio)
        if ratio < float(need):
            weak.append(ln.idx)
    n_eval = len(ratios)
    if n_eval == 0:
        out.append(skipped(RHYTHM, "line-final hold",
                           "no line has two or more notes to compare"))
    else:
        miss = len(weak) / n_eval
        st = band_high_bad(miss, c["final_hold_missing_warn"], c["final_hold_missing_fail"])
        detail = []
        for ln in lines:
            if ln.idx in weak:
                body = [float(n.dur) for n in ln.notes[:-1]]
                r = float(ln.notes[-1].dur) / median(body)
                detail.append(f"line {ln.idx + 1} ({ln.section}, ABC line {ln.src_lines[-1]}): "
                              f"final note {float(ln.notes[-1].dur):g}b vs line median "
                              f"{median(body):g}b  (ratio {r:.2f})")
        out.append(Result(
            RHYTHM, "line-final hold", st,
            f"{len(weak)}/{n_eval} lines end without a held note "
            f"(last note < {c['final_hold_ratio']}x the line's median; median ratio {median(ratios):.2f})",
            {"lines_without_hold": len(weak), "lines": n_eval, "share_missing": round(miss, 3),
             "median_ratio": round(median(ratios), 3), "weak_lines": [i + 1 for i in weak]},
            detail))

    # ---- 4. lines that move at a single pace --------------------------------
    single: List[int] = []
    shares: List[float] = []
    for ln in lines:
        s = _modal_share([n.dur for n in ln.notes])
        shares.append(s)
        if s >= c["line_single_pace_share"]:
            single.append(ln.idx)
    frac = len(single) / len(lines) if lines else 0.0
    st = band_high_bad(frac, c["single_pace_lines_warn"], c["single_pace_lines_fail"])
    out.append(Result(
        RHYTHM, "mixed lengths within lines", st,
        f"{len(single)}/{len(lines)} lines are >= {pct(c['line_single_pace_share'])} one note length "
        f"(mean per-line dominance {pct(mean(shares))})",
        {"single_pace_lines": len(single), "lines": len(lines), "mean_line_dominance": round(mean(shares), 3)},
        [f"line {i + 1}" for i in single][:20]))

    # ---- 5. long notes on stressed syllables --------------------------------
    # The ABC files carry no lyrics, so real syllable stress is unavailable.
    # Proxy: in sung English, stressed syllables fall on the beat, so notes that start on a beat
    # should be longer than notes between beats.
    on, off = [], []
    for n in notes:
        pos = n.offset_in_bar / n.beat_unit
        (on if pos.denominator == 1 else off).append(float(n.dur))
    if on and off:
        ratio = mean(on) / mean(off)
        st = WARN if ratio < c["metric_ratio_warn"] else PASS
        out.append(Result(
            RHYTHM, "longer notes on strong positions (stress proxy)", st,
            f"notes on a beat average {mean(on):.2f}b, off the beat {mean(off):.2f}b "
            f"(ratio {ratio:.2f}, warn <{c['metric_ratio_warn']}); no lyrics, so real stress is not measured",
            {"on_beat_mean": round(mean(on), 3), "off_beat_mean": round(mean(off), 3),
             "ratio": round(ratio, 3), "on_beat_notes": len(on), "off_beat_notes": len(off)},
            kind="optional"))
    else:
        out.append(skipped(RHYTHM, "longer notes on strong positions (stress proxy)",
                           "all notes on one metric level", kind="optional"))
    return out
