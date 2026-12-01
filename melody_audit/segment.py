"""Split the analysed voice into sung lines.

ABC has no notion of a "lyric line" unless ``w:`` lines are present.  In the
scores this tool was built for, the generator writes **one lyric line per
physical ABC text line** and uses ``V:`` switches, ``M:`` stubs and ``Z`` rests
to interleave the accompaniment.  That layout is therefore the primary signal:

``auto`` (default)
    1. *Chunks*: maximal runs of notes written on the same ABC text line.
    2. *Continuations*: a chunk shorter than ``min_line_notes`` is merged into
       an adjacent chunk of the same section when the rest between them is
       short (``< line_break_beats``).  The previous neighbour wins when both
       are equally close.  This rejoins the one-bar tails that a ``V:`` switch
       or a meter stub cuts off a phrase, without glueing an intro fragment to
       a distant verse.
    3. *Long chunks*: a chunk longer than ``max_line_notes`` is split at the
       longest internal rests (``>= line_break_beats``) and at text-line
       changes, keeping every piece between ``min_line_notes`` and
       ``max_line_notes`` where possible.
    4. A line never straddles a section marker.

    Rests shorter than ``line_break_beats`` never split a line: they are
    reported as mid-line rests by the "rests only at line ends" check.

``rest``
    Pure rest rule: every rest ``>= line_break_beats`` (and every section
    change) ends a line.  Useful for scores that do not follow the one-line-
    per-text-line convention.

``fixed``
    Re-use boundaries computed on another melody (compare mode); lines are
    given as note-index ranges.  This makes a revision immune to its own edits:
    holding a last note into the closing rest cannot merge two lines.

``line``
    One line per physical ABC text line, no merging or splitting (debugging).
"""
from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
from typing import List, Optional, Sequence, Tuple

from .model import Line, Melody, Note


def _physical_chunks(notes: Sequence[Note]) -> List[List[Note]]:
    out: List[List[Note]] = []
    for n in notes:
        if out and out[-1][-1].src_line == n.src_line:
            out[-1].append(n)
        else:
            out.append([n])
    return out


def _gap(a: List[Note], b: List[Note]) -> Fraction:
    return b[0].onset - a[-1].end


def _same_section(a: List[Note], b: List[Note]) -> bool:
    return a[0].section_idx == b[0].section_idx


def _merge_fragments(chunks: List[List[Note]], min_notes: int, brk: Fraction) -> List[List[Note]]:
    """Rejoin short continuation chunks with a neighbour in the same section."""
    chunks = [list(c) for c in chunks]
    changed = True
    while changed and len(chunks) > 1:
        changed = False
        for i, ch in enumerate(chunks):
            if len(ch) >= min_notes:
                continue
            prev = chunks[i - 1] if i > 0 else None
            nxt = chunks[i + 1] if i + 1 < len(chunks) else None
            target: Optional[int] = None
            if prev is not None and _same_section(prev, ch) and _gap(prev, ch) < brk:
                target = i - 1
            elif nxt is not None and _same_section(ch, nxt) and _gap(ch, nxt) < brk:
                target = i + 1
            elif prev is not None and _same_section(prev, ch) and _gap(prev, ch) <= 2 * brk:
                target = i - 1
            elif nxt is not None and _same_section(ch, nxt) and _gap(ch, nxt) <= 2 * brk:
                target = i + 1
            if target is None:
                continue
            if target < i:
                chunks[target] = chunks[target] + ch
            else:
                chunks[target] = ch + chunks[target]
            del chunks[i]
            changed = True
            break
    return chunks


def _split_sections(chunk: List[Note]) -> List[List[Note]]:
    runs: List[List[Note]] = []
    for n in chunk:
        if runs and runs[-1][-1].section_idx == n.section_idx:
            runs[-1].append(n)
        else:
            runs.append([n])
    return runs


def _split_long(chunk: List[Note], min_notes: int, max_notes: int, brk: Fraction) -> List[List[Note]]:
    """Split an over-long chunk at its strongest internal boundaries."""
    if len(chunk) <= max_notes:
        return [chunk]
    # Candidate boundaries: a real rest, or the join between two text lines.
    cand = [i for i in range(1, len(chunk))
            if chunk[i].onset - chunk[i - 1].end >= brk
            or chunk[i].src_line != chunk[i - 1].src_line]
    if not cand:
        return [chunk]
    n = len(chunk)

    @lru_cache(maxsize=None)
    def best(i: int):
        """(pieces, -total_gap, cuts) for chunk[i:] or None."""
        if n - i <= max_notes and (n - i >= min_notes or i == 0):
            return (1, 0.0, (n,))
        res = None
        for j in cand:
            if j <= i:
                continue
            size = j - i
            if size > max_notes:
                break
            if size < min_notes:
                continue
            sub = best(j)
            if sub is None:
                continue
            g = float(chunk[j].onset - chunk[j - 1].end)
            cur = (sub[0] + 1, sub[1] - g, (j,) + sub[2])
            if res is None or cur[:2] < res[:2]:
                res = cur
        return res

    r = best(0)
    if r is None:
        return [chunk]
    bounds = (0,) + r[2]
    return [chunk[bounds[k]:bounds[k + 1]] for k in range(len(bounds) - 1)]


def _build_lines(melody: Melody, groups: List[List[Note]]) -> List[Line]:
    lines: List[Line] = []
    for idx, g in enumerate(groups):
        if not g:
            continue
        sec, sec_idx = g[0].section, g[0].section_idx
        line = Line(idx=len(lines), section=sec, section_idx=sec_idx, notes=list(g),
                    src_lines=sorted({n.src_line for n in g}))
        a, b = g[0].onset, g[-1].end
        line.inner_rests = [r for r in melody.voice.rests if r.onset >= a and r.end <= b]
        lines.append(line)
    return lines


def segment(melody: Melody, mode: str = "auto", line_break_beats: float = 1.0,
            min_line_notes: int = 6,
            fixed_ranges: Optional[Sequence[Tuple[int, int]]] = None,
            max_line_notes: int = 24) -> List[Line]:
    notes = melody.notes
    if not notes:
        melody.lines = []
        return []
    brk = Fraction(line_break_beats).limit_denominator(64)

    if mode == "fixed":
        if fixed_ranges is None:
            raise ValueError("fixed mode needs fixed_ranges")
        groups = [list(notes[a:b]) for a, b in fixed_ranges]
    elif mode == "rest":
        groups, cur = [], [notes[0]]
        for prev, n in zip(notes, notes[1:]):
            if n.onset - prev.end >= brk or n.section_idx != prev.section_idx:
                groups.append(cur)
                cur = []
            cur.append(n)
        groups.append(cur)
    elif mode == "line":
        groups = _physical_chunks(notes)
    elif mode == "auto":
        chunks = _merge_fragments(_physical_chunks(notes), min_line_notes, brk)
        groups = []
        for ch in chunks:
            for run in _split_sections(ch):
                groups.extend(_split_long(run, min_line_notes, max_line_notes, brk))
    else:
        raise ValueError(f"unknown line mode {mode!r}")

    melody.lines = _build_lines(melody, groups)
    return melody.lines


def line_ranges(melody: Melody) -> List[Tuple[int, int]]:
    """Note-index ranges of the current lines (for ``fixed`` mode on a revision)."""
    index = {id(n): i for i, n in enumerate(melody.notes)}
    return [(index[id(l.notes[0])], index[id(l.notes[-1])] + 1) for l in melody.lines]
