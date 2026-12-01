"""Data model shared by the parser and all checks.

All times are in *beats* (quarter note = 1 beat) and stored as ``Fraction`` so
that ABC durations such as 3/16 never suffer float drift.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import List, Optional


@dataclass
class Note:
    pitch: int                    # MIDI number (C4 = 60)
    onset: Fraction               # absolute, beats
    dur: Fraction                 # beats (tied notes already merged)
    bar_start: Fraction           # absolute onset of the bar this note starts in
    bar_len: Fraction             # nominal bar length in beats at this point
    beat_unit: Fraction           # length of one "beat" in quarter notes (6/8 -> 3/2)
    section: str = ""             # normalised kind, e.g. "verse"
    section_idx: int = -1         # running index of section markers in the file
    src_line: int = 0             # 1-based line number in the ABC file
    tied: int = 1                 # how many written notes were merged into this one
    letter: str = ""              # written letter name, upper case ("E")
    accidental: int = 0           # effective accidental in semitones (-1 = flat)

    @property
    def end(self) -> Fraction:
        return self.onset + self.dur

    @property
    def offset_in_bar(self) -> Fraction:
        return self.onset - self.bar_start


@dataclass
class Rest:
    onset: Fraction
    dur: Fraction
    src_line: int = 0

    @property
    def end(self) -> Fraction:
        return self.onset + self.dur


@dataclass
class SectionMark:
    idx: int                      # running index
    label: str                    # raw text after '%'
    kind: str                     # normalised ("verse")
    instance: int                 # 1 for first verse, 2 for second, ...
    src_line: int = 0


@dataclass
class Line:
    """One sung line / phrase: a run of notes that the checks treat as a unit."""
    idx: int
    section: str
    section_idx: int
    notes: List[Note] = field(default_factory=list)
    inner_rests: List[Rest] = field(default_factory=list)   # rests between two notes of this line
    src_lines: List[int] = field(default_factory=list)

    @property
    def start(self) -> Fraction:
        return self.notes[0].onset

    @property
    def end(self) -> Fraction:
        return self.notes[-1].end


@dataclass
class Voice:
    vid: str
    name: str = ""
    notes: List[Note] = field(default_factory=list)
    rests: List[Rest] = field(default_factory=list)
    events: list = field(default_factory=list)   # Notes and Rests in time order


@dataclass
class Melody:
    path: str
    title: str
    key_text: str
    key_tonic_pc: int
    key_mode: str
    tempo_bpm: float              # quarter notes per minute
    voice: Voice                  # the analysed voice
    other_voices: List[str]
    sections: List[SectionMark]
    warnings: List[str] = field(default_factory=list)
    lines: List[Line] = field(default_factory=list)   # filled by segment.py

    @property
    def notes(self) -> List[Note]:
        return self.voice.notes

    @property
    def sec_per_beat(self) -> float:
        return 60.0 / self.tempo_bpm
