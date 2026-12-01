"""'Verse and chorus feel the same' checks."""
from __future__ import annotations

from typing import Any, Dict, List

from ..model import Line, Melody
from .common import (CONTRAST, FAIL, INFO, PASS, WAIVED, WARN, Result, mean, pct, skipped)
from ..theory import NOTE_NAMES


def midi_name(p: int) -> str:
    return f"{NOTE_NAMES[p % 12]}{p // 12 - 1}"


def _sec_stats(lines: List[Line]):
    notes = [n for l in lines for n in l.notes]
    span = sum(float(l.end - l.start) for l in lines)
    return {
        "lines": len(lines),
        "notes": len(notes),
        "mean_pitch": mean([n.pitch for n in notes]),
        "peak": max(n.pitch for n in notes),
        "notes_per_line": len(notes) / len(lines),
        "density": len(notes) / span if span else 0.0,       # notes per beat of sung time
    }


def check_contrast(mel: Melody, cfg: Dict[str, Any]) -> List[Result]:
    c = cfg["contrast"]
    out: List[Result] = []
    notes = mel.notes
    if not notes:
        return [skipped(CONTRAST, "contrast", "no notes")]
    lo, hi = min(n.pitch for n in notes), max(n.pitch for n in notes)
    rng = hi - lo
    wide = rng > c["wide_range_st"]

    verse = [l for l in mel.lines if l.section in set(c["verse_kinds"])]
    chorus = [l for l in mel.lines if l.section in set(c["chorus_kinds"])]

    # ---- range / peak (also decides whether "raise the chorus" still applies) ----
    if rng > c["extreme_range_st"]:
        st = FAIL
    elif wide:
        st = WARN
    else:
        st = PASS
    det = [f"lowest {midi_name(lo)}, highest {midi_name(hi)}"]
    if chorus and verse:
        vs, cs = _sec_stats(verse), _sec_stats(chorus)
        det.append(f"peak in verses {midi_name(vs['peak'])}, in choruses {midi_name(cs['peak'])}")
    peak_limit = c.get("comfortable_peak_midi")
    if peak_limit is not None and hi > peak_limit:
        st = FAIL if st == PASS else st
        det.append(f"peak {midi_name(hi)} is above the configured comfortable top {midi_name(int(peak_limit))}")
    advice = ("" if st == PASS else
              "; the range is already very wide: do not climb further, lower the highest peak slightly")
    out.append(Result(
        CONTRAST, "singable range", st,
        f"range {rng} semitones ({midi_name(lo)}-{midi_name(hi)}); warn >{c['wide_range_st']}, "
        f"fail >{c['extreme_range_st']}{advice}",
        {"range_st": rng, "low": lo, "high": hi, "very_wide": wide}, det, kind="constraint"))

    if not verse or not chorus:
        miss = "verse" if not verse else "chorus"
        why = f"no {miss} section found (sections: {sorted({l.section for l in mel.lines})})"
        out.append(skipped(CONTRAST, "chorus sits above verse", why))
        out.append(skipped(CONTRAST, "chorus at least as busy as verse", why))
        return out

    vs, cs = _sec_stats(verse), _sec_stats(chorus)

    # ---- chorus higher than verse -------------------------------------------
    lift = cs["mean_pitch"] - vs["mean_pitch"]
    if lift >= c["min_pitch_lift_st"]:
        st, note = PASS, ""
    elif wide:
        st, note = WAIVED, " - waived because the range is already very wide (see 'singable range')"
    elif lift >= c["warn_pitch_lift_st"]:
        st, note = WARN, ""
    else:
        st, note = FAIL, ""
    out.append(Result(
        CONTRAST, "chorus sits above verse", st,
        f"chorus mean pitch is {lift:+.1f} semitones vs verse (need >= +{c['min_pitch_lift_st']}){note}",
        {"lift_st": round(lift, 2), "verse_mean_pitch": round(vs["mean_pitch"], 2),
         "chorus_mean_pitch": round(cs["mean_pitch"], 2), "verse_peak": vs["peak"], "chorus_peak": cs["peak"]}))

    # ---- chorus at least as busy ----------------------------------------------
    ratio = cs["density"] / vs["density"] if vs["density"] else 0.0
    if ratio >= c["min_density_ratio"]:
        st = PASS
    elif ratio >= c["warn_density_ratio"]:
        st = WARN
    else:
        st = FAIL
    out.append(Result(
        CONTRAST, "chorus at least as busy as verse", st,
        f"chorus {cs['density']:.2f} notes/beat vs verse {vs['density']:.2f} (ratio {ratio:.2f}, "
        f"need >= {c['min_density_ratio']}); notes per line {cs['notes_per_line']:.1f} vs {vs['notes_per_line']:.1f}",
        {"density_ratio": round(ratio, 3), "chorus_density": round(cs["density"], 3),
         "verse_density": round(vs["density"], 3), "chorus_notes_per_line": round(cs["notes_per_line"], 2),
         "verse_notes_per_line": round(vs["notes_per_line"], 2)}))
    return out
