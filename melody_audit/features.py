"""Candidate melodic features for melody_audit v2.

Every feature is measured on the analysed vocal voice.  Intervals are
**semitones** between consecutive sounding notes.  Durations are converted to
**seconds** with the score's ``Q:`` tempo; the model stores beats internally.

The definitions below are deliberately explicit.  Section 0 of the v2 plan
records a "rest ratio" that separated the groups perfectly only because liked
scores have long intro/interlude rests.  A feature without a written span is a
trap, so each function documents:

* the span it measures (whole voice, sounding span, or line-internal),
* the unit (semitones, seconds, share, notes/second),
* the edge case (too few notes, no lines, no rests).

The primary definition is the one named in the plan (section 3).  Alternative
definitions exist only for the robustness test in ``tests/test_features.py``;
they must not change the sign of a real signal.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence

from .checks.common import entropy_bits
from .model import Line, Melody, Note, Rest

# A rest this long (in beats) is an interlude, not a breath inside the melody.
INTERLUDE_BEATS = 2.0
# A rest this long (in beats) at the end of a line counts as "ends in a rest".
LINE_END_REST_BEATS = Fraction(1, 2)
# A final note this many times the line's median duration counts as "held".
HELD_NOTE_RATIO = 1.5
# A short mid-line rest is strictly shorter than this many beats.
SHORT_REST_BEATS = Fraction(1)


@dataclass(frozen=True)
class FeatureSpec:
    """Static metadata used by the profile, the score and the report."""

    key: str
    label: str
    unit: str
    direction: str          # "higher" | "lower" | "none"
    family: str
    role: str               # "score" | "flag" | "info"
    floor: float            # minimum robust spread, in the feature's unit
    definition: str


# The candidate set from section 3 of the plan.  ``role`` is deliberately
# conservative: only repeat/step passed all three inclusion rules in section 3b,
# so only that family is scored today.  The one-sided flags are diagnostics
# until Phase 4 shows they grade quality rather than generator style.
FEATURES: Dict[str, FeatureSpec] = {
    "repeat_ratio": FeatureSpec(
        "repeat_ratio", "repeat ratio", "share of intervals",
        "higher", "pitch_motion", "score", 0.02,
        "Share of consecutive-note intervals equal to 0 semitones, over all "
        "notes in the vocal voice in time order."),
    "step_ratio": FeatureSpec(
        "step_ratio", "step ratio", "share of intervals",
        "lower", "pitch_motion", "score", 0.02,
        "Share of consecutive-note intervals whose absolute size is 1 or 2 "
        "semitones, over all notes in the vocal voice in time order."),
    "downbeat_start_share": FeatureSpec(
        "downbeat_start_share", "downbeat-start share", "share of lines",
        "lower", "line_start", "flag", 0.02,
        "Share of inferred lines whose first note starts exactly on a bar "
        "downbeat (offset_in_bar == 0)."),
    "short_mid_line_rests": FeatureSpec(
        "short_mid_line_rests", "short mid-line rests", "rests per note",
        "higher", "mid_rests", "flag", 0.01,
        "Rests strictly shorter than 1 beat whose onset and end lie inside the "
        "sounding span (first note onset to last note end), divided by the "
        "number of notes.  Long intro/interlude rests are excluded by the span "
        "and by the <1 beat limit."),
    "line_end_rest_or_hold": FeatureSpec(
        "line_end_rest_or_hold", "line ends in rest or hold", "share of lines",
        "lower", "line_end", "flag", 0.02,
        "Share of lines whose last note is held (>= 1.5x the median duration of "
        "the other notes in the line), or that are followed by a rest of at "
        "least 0.5 beat before the next line (or the end of the melody)."),
    "notes_per_second": FeatureSpec(
        "notes_per_second", "notes per second", "notes/second",
        "higher", "density", "info", 0.05,
        "Notes divided by sounding seconds.  Sounding seconds are the span from "
        "the first note onset to the last note end, minus rests of 2 beats or "
        "more (interludes).  Tempo comes from Q:."),
    "dominant_length_share": FeatureSpec(
        "dominant_length_share", "dominant length share", "share of notes",
        "none", "rhythm_variety", "info", 0.02,
        "Share of notes having the single most common written duration.  The "
        "v1 check treated a high share as bad; the v2 data reverses that, so "
        "the feature is information only."),
    "leap_ratio": FeatureSpec(
        "leap_ratio", "leap ratio", "share of intervals",
        "higher", "leaps", "info", 0.01,
        "Share of consecutive-note intervals of 5 semitones or more, over all "
        "notes in the vocal voice in time order."),
    "length_entropy": FeatureSpec(
        "length_entropy", "length entropy", "bits",
        "none", "rhythm_variety", "info", 0.05,
        "Shannon entropy in bits of the note-duration histogram over the whole "
        "vocal voice."),
}


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _notes(mel: Melody) -> List[Note]:
    return list(mel.notes)


def _intervals(notes: Sequence[Note], *, within_lines: bool = False,
               lines: Optional[Sequence[Line]] = None) -> List[int]:
    """Semitone intervals between consecutive notes.

    ``within_lines=False`` (primary): all notes in the voice, in time order.
    ``within_lines=True`` (alternative): only pairs inside the same inferred
    line, so the jump between two lines is not counted.
    """
    if within_lines:
        out: List[int] = []
        for ln in lines or []:
            for a, b in zip(ln.notes, ln.notes[1:]):
                out.append(b.pitch - a.pitch)
        return out
    return [b.pitch - a.pitch for a, b in zip(notes, notes[1:])]


def _share(values: Sequence[int], predicate) -> float:
    return sum(1 for v in values if predicate(v)) / len(values) if values else 0.0


def _sounding_span(mel: Melody) -> tuple[Fraction, Fraction]:
    notes = _notes(mel)
    if not notes:
        return Fraction(0), Fraction(0)
    return notes[0].onset, notes[-1].end


def _rests_in_span(mel: Melody) -> List[Rest]:
    start, end = _sounding_span(mel)
    return [r for r in mel.voice.rests if r.onset >= start and r.end <= end]


# ---------------------------------------------------------------------------
# primary definitions
# ---------------------------------------------------------------------------

def repeat_ratio(mel: Melody, *, within_lines: bool = False) -> float:
    """Share of consecutive-note intervals equal to 0 semitones.

    Span: the whole vocal voice in time order (primary) or only pairs inside a
    line (alternative).  Unit: share of intervals.  Edge case: fewer than two
    notes has no intervals and returns 0.0.
    """
    ints = _intervals(_notes(mel), within_lines=within_lines, lines=mel.lines)
    return _share(ints, lambda i: i == 0)


def step_ratio(mel: Melody, *, within_lines: bool = False) -> float:
    """Share of consecutive-note intervals of 1 or 2 semitones (absolute).

    Span and edge case as :func:`repeat_ratio`.  Unit: share of intervals.
    """
    ints = _intervals(_notes(mel), within_lines=within_lines, lines=mel.lines)
    return _share(ints, lambda i: 1 <= abs(i) <= 2)


def leap_ratio(mel: Melody, *, within_lines: bool = False, min_semitones: int = 5) -> float:
    """Share of consecutive-note intervals of at least ``min_semitones``.

    Span and edge case as :func:`repeat_ratio`.  Unit: share of intervals.
    """
    ints = _intervals(_notes(mel), within_lines=within_lines, lines=mel.lines)
    return _share(ints, lambda i: abs(i) >= min_semitones)


def downbeat_start_share(mel: Melody, *, tolerance_beats: float = 0.0) -> float:
    """Share of inferred lines whose first note starts on a bar downbeat.

    Span: every inferred line.  Unit: share of lines.  ``tolerance_beats`` > 0
    treats a start just after the downbeat as a downbeat (alternative
    definition).  Edge case: no lines returns 0.0.
    """
    lines = mel.lines
    if not lines:
        return 0.0
    tol = Fraction(tolerance_beats).limit_denominator(64)
    hits = sum(1 for ln in lines if ln.notes[0].offset_in_bar <= tol)
    return hits / len(lines)


def dominant_length_share(mel: Melody, *, top_n: int = 1) -> float:
    """Share of notes having the most common written duration.

    Span: every note in the vocal voice.  Unit: share of notes.  ``top_n`` > 1
    is the alternative definition (share covered by the ``top_n`` lengths).
    Edge case: no notes returns 0.0.
    """
    durs = [n.dur for n in _notes(mel)]
    if not durs:
        return 0.0
    counts = Counter(durs)
    return sum(n for _, n in counts.most_common(top_n)) / len(durs)


def length_entropy(mel: Melody) -> float:
    """Shannon entropy of the note-duration histogram, in bits.

    Span: every note in the vocal voice.  Unit: bits.  Edge case: no notes
    returns 0.0.
    """
    return entropy_bits([n.dur for n in _notes(mel)])


def short_mid_line_rests(mel: Melody, *, inner_only: bool = False) -> float:
    """Rests shorter than one beat inside the sounding span, per note.

    Primary span: the whole sounding span, from the first note onset to the last
    note end, including short rests between lines.  Alternative
    ``inner_only=True``: only rests the segmenter placed inside a line.
    Unit: rests per note.  Rests of 1 beat or more (and therefore every
    interlude) are excluded.  Edge case: no notes returns 0.0.
    """
    notes = _notes(mel)
    if not notes:
        return 0.0
    if inner_only:
        rests = [r for ln in mel.lines for r in ln.inner_rests]
    else:
        rests = _rests_in_span(mel)
    short = [r for r in rests if Fraction(0) < r.dur < SHORT_REST_BEATS]
    return len(short) / len(notes)


def notes_per_second(mel: Melody, *, exclude_all_rests: bool = False) -> float:
    """Notes per second of sounding time.

    Primary denominator: the span from first note onset to last note end, minus
    rests of 2 beats or more (interludes).  Alternative
    ``exclude_all_rests=True``: sum of note durations only.  Unit:
    notes/second.  Edge case: a non-positive denominator returns 0.0.
    """
    notes = _notes(mel)
    if not notes:
        return 0.0
    sec = mel.sec_per_beat
    if exclude_all_rests:
        sounding_beats = sum(float(n.dur) for n in notes)
    else:
        start, end = _sounding_span(mel)
        long_rests = sum(float(r.dur) for r in _rests_in_span(mel)
                         if float(r.dur) >= INTERLUDE_BEATS)
        sounding_beats = float(end - start) - long_rests
    if sounding_beats <= 0:
        return 0.0
    return len(notes) / (sounding_beats * sec)


def line_end_rest_or_hold(mel: Melody, *, include_hold: bool = True) -> float:
    """Share of lines that end in a rest or a held note.

    For each line: held means the last note is >= 1.5x the median duration of
    the other notes in that line; rest means a rest of at least 0.5 beat starts
    at or after the line end and finishes before the next line (or the end of
    the melody), or the gap to the next line is at least 0.5 beat.  The
    alternative ``include_hold=False`` counts rests/gaps only.  Unit: share of
    lines.  Edge case: no lines returns 0.0.
    """
    lines = mel.lines
    if not lines:
        return 0.0
    start, end = _sounding_span(mel)
    flags: List[bool] = []
    for i, ln in enumerate(lines):
        body = [float(n.dur) for n in ln.notes[:-1]]
        held = False
        if include_hold and body:
            held = float(ln.notes[-1].dur) >= HELD_NOTE_RATIO * median(body)
        nxt = lines[i + 1].start if i + 1 < len(lines) else end
        gap = nxt - ln.end
        rest = any(r.onset >= ln.end and r.end <= nxt and r.dur >= LINE_END_REST_BEATS
                   for r in mel.voice.rests)
        flags.append(bool(held or rest or gap >= LINE_END_REST_BEATS))
    return sum(flags) / len(flags)


# ---------------------------------------------------------------------------
# excluded features (kept for the calibration CSV, never scored)
# ---------------------------------------------------------------------------

def range_semitones(mel: Melody) -> float:
    """Highest minus lowest pitch in semitones.  Register, not melody quality."""
    notes = _notes(mel)
    return float(max(n.pitch for n in notes) - min(n.pitch for n in notes)) if notes else 0.0


def mean_pitch(mel: Melody) -> float:
    """Mean MIDI pitch.  Register tracks key and generator, not melody quality."""
    notes = _notes(mel)
    return sum(n.pitch for n in notes) / len(notes) if notes else 0.0


def notes_per_beat(mel: Melody) -> float:
    """Notes per beat of sounding time (tempo-confounded; excluded)."""
    notes = _notes(mel)
    if not notes:
        return 0.0
    start, end = _sounding_span(mel)
    beats = float(end - start)
    return len(notes) / beats if beats > 0 else 0.0


# ---------------------------------------------------------------------------
# aggregate
# ---------------------------------------------------------------------------

PRIMARY = {key: spec for key, spec in FEATURES.items()}

EXCLUDED = {
    "range_semitones": ("range in semitones", "register; key- and generator-confounded"),
    "mean_pitch": ("mean MIDI pitch", "register; key- and generator-confounded"),
    "notes_per_beat": ("notes per beat", "tempo-confounded"),
}


def feature_values(mel: Melody) -> Dict[str, float]:
    """All candidate feature values for one melody, rounded for JSON."""
    raw = {
        "repeat_ratio": repeat_ratio(mel),
        "step_ratio": step_ratio(mel),
        "downbeat_start_share": downbeat_start_share(mel),
        "short_mid_line_rests": short_mid_line_rests(mel),
        "line_end_rest_or_hold": line_end_rest_or_hold(mel),
        "notes_per_second": notes_per_second(mel),
        "dominant_length_share": dominant_length_share(mel),
        "leap_ratio": leap_ratio(mel),
        "length_entropy": length_entropy(mel),
    }
    return {k: round(float(v), 6) for k, v in raw.items()}


def excluded_values(mel: Melody) -> Dict[str, float]:
    """Values kept out of the score, emitted for calibration transparency."""
    return {
        "range_semitones": round(range_semitones(mel), 6),
        "mean_pitch": round(mean_pitch(mel), 6),
        "notes_per_beat": round(notes_per_beat(mel), 6),
    }


def feature_table() -> List[Dict[str, str]]:
    """Human-readable metadata, in report order."""
    return [
        {"key": s.key, "label": s.label, "unit": s.unit, "direction": s.direction,
         "family": s.family, "role": s.role, "definition": s.definition}
        for s in FEATURES.values()
    ]
