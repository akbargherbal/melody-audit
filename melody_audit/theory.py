"""Scales, modes, scale-step mapping and scale inference."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
_NAME_TO_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# semitones above the tonic
MODES: Dict[str, Tuple[int, ...]] = {
    "ionian":           (0, 2, 4, 5, 7, 9, 11),
    "dorian":           (0, 2, 3, 5, 7, 9, 10),
    "phrygian":         (0, 1, 3, 5, 7, 8, 10),
    "lydian":           (0, 2, 4, 6, 7, 9, 11),
    "mixolydian":       (0, 2, 4, 5, 7, 9, 10),
    "aeolian":          (0, 2, 3, 5, 7, 8, 10),
    "locrian":          (0, 1, 3, 5, 6, 8, 10),
    "harmonic minor":   (0, 2, 3, 5, 7, 8, 11),
    "melodic minor":    (0, 2, 3, 5, 7, 9, 11),
    "major pentatonic": (0, 2, 4, 7, 9),
    "minor pentatonic": (0, 3, 5, 7, 10),
}
# "characteristic" notes: the degrees that distinguish a mode from its neighbours
# (semitones above the tonic).  Major has none worth demanding.
CHARACTERISTIC: Dict[str, Tuple[int, ...]] = {
    "ionian": (), "aeolian": (8,), "dorian": (9,), "phrygian": (1,), "lydian": (6,),
    "mixolydian": (10,), "locrian": (1, 6), "harmonic minor": (11,), "melodic minor": (9, 11),
    "major pentatonic": (), "minor pentatonic": (),
}
ALIASES = {
    "major": "ionian", "maj": "ionian", "ionian": "ionian",
    "minor": "aeolian", "min": "aeolian", "m": "aeolian", "natural minor": "aeolian", "aeolian": "aeolian",
    "dorian": "dorian", "dor": "dorian", "phrygian": "phrygian", "phr": "phrygian",
    "lydian": "lydian", "lyd": "lydian", "mixolydian": "mixolydian", "mix": "mixolydian",
    "locrian": "locrian", "loc": "locrian",
    "harmonic minor": "harmonic minor", "melodic minor": "melodic minor",
    "major pentatonic": "major pentatonic", "minor pentatonic": "minor pentatonic",
    "pentatonic": "major pentatonic",
}
# order used to break ties between modes that explain the notes equally well
SIMPLICITY = ["aeolian", "ionian", "dorian", "mixolydian", "phrygian", "lydian", "locrian",
              "harmonic minor", "melodic minor", "minor pentatonic", "major pentatonic"]


def pc_name(pc: int) -> str:
    return NOTE_NAMES[pc % 12]


def parse_scale_spec(spec: str) -> Tuple[int, str]:
    """'D phrygian' / 'Bb major' / 'F# minor pentatonic' -> (tonic pc, mode)."""
    m = re.match(r"^\s*([A-Ga-g])([#b]?)\s*(.*)$", spec)
    if not m:
        raise ValueError(f"cannot read scale {spec!r}; use e.g. 'D phrygian'")
    pc = (_NAME_TO_PC[m.group(1).upper()] + {"#": 1, "b": -1, "": 0}[m.group(2)]) % 12
    mode_txt = m.group(3).strip().lower() or "major"
    mode = ALIASES.get(mode_txt)
    if mode is None:
        raise ValueError(f"unknown mode {mode_txt!r}; choose from {sorted(set(ALIASES.values()))}")
    return pc, mode


@dataclass
class Scale:
    tonic_pc: int
    mode: str
    origin: str = "declared"        # "declared" | "inferred" | "given"

    @property
    def degrees(self) -> Tuple[int, ...]:
        return MODES[self.mode]

    @property
    def pcs(self) -> frozenset:
        return frozenset((self.tonic_pc + d) % 12 for d in self.degrees)

    @property
    def characteristic_pcs(self) -> List[int]:
        return [(self.tonic_pc + d) % 12 for d in CHARACTERISTIC[self.mode]]

    @property
    def name(self) -> str:
        return f"{pc_name(self.tonic_pc)} {self.mode}"

    def contains(self, midi: int) -> bool:
        return midi % 12 in self.pcs

    def step_index(self, midi: int) -> int:
        """Position of a pitch on the scale ladder (octave*len + degree).
        Out-of-scale pitches snap to the nearest scale tone (ties go down)."""
        k = len(self.degrees)
        rel = midi - self.tonic_pc
        octave, pc = divmod(rel, 12)
        cands = [(abs(pc - d), d, i) for i, d in enumerate(self.degrees)]
        cands.append((abs(pc - 12), 12, k))          # next octave's tonic
        cands.append((abs(pc + 12 - self.degrees[-1] - 0), self.degrees[-1] - 12, -1))
        best = min(cands, key=lambda c: (c[0], c[1]))
        return octave * k + best[2]


def infer_scale(notes_pitches: Sequence[int], declared_tonic_pc: int, declared_mode: str,
                margin: float = 0.01, candidates: Optional[Sequence[str]] = None) -> Tuple[Scale, Dict[str, float]]:
    """Pick the mode (on the declared tonic) that explains the most notes.

    A mode other than the declared one must beat it by ``margin`` (fraction of notes)
    to be chosen, so a few stray accidentals do not rewrite the target scale."""
    if not notes_pitches:
        return Scale(declared_tonic_pc, declared_mode, "declared"), {}
    cands = list(candidates or [m for m in MODES if "pentatonic" not in m])
    cover: Dict[str, float] = {}
    for mode in cands:
        pcs = {(declared_tonic_pc + d) % 12 for d in MODES[mode]}
        cover[mode] = sum(1 for p in notes_pitches if p % 12 in pcs) / len(notes_pitches)
    base = cover.get(declared_mode, 0.0)
    best_mode = declared_mode if declared_mode in cover else cands[0]
    best_cov = cover.get(best_mode, 0.0)
    order = sorted(cands, key=lambda m: SIMPLICITY.index(m) if m in SIMPLICITY else 99)
    for mode in order:
        if cover[mode] > best_cov + margin:
            best_mode, best_cov = mode, cover[mode]
    origin = "declared" if best_mode == declared_mode else "inferred"
    return Scale(declared_tonic_pc, best_mode, origin), cover
