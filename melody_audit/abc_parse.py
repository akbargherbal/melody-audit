"""A small, dependency-free ABC parser.

It understands the subset of ABC 2.1 that melody generators emit, and it is
strict about the things the checks depend on:

* exact (Fraction) timing, per voice, with mid-score ``M:`` and ``L:`` changes
* key-signature accidentals plus the "accidental lasts until the barline" rule
* ties (also across barlines and across ``V:`` switches) merged into one note
* ``Z`` multi-measure rests measured in the *current* meter
* section markers written as full-line ``% verse`` comments
* several voices; only one (the vocal) is returned as the analysed melody

Anything it cannot interpret is recorded in ``Melody.warnings`` instead of being
silently dropped.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from .model import Melody, Note, Rest, SectionMark, Voice

LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# circle-of-fifths position of a major key's tonic (naturals only)
_FIFTHS = {"C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F": -1}
_MODE_OFFSET = {
    "ionian": 0, "major": 0, "maj": 0, "": 0,
    "mixolydian": -1, "mix": -1,
    "dorian": -2, "dor": -2,
    "aeolian": -3, "minor": -3, "min": -3, "m": -3, "aeo": -3,
    "phrygian": -4, "phr": -4,
    "locrian": -5, "loc": -5,
    "lydian": 1, "lyd": 1,
}
_SHARP_ORDER = "FCGDAEB"
_FLAT_ORDER = "BEADGCF"
_MODE_CANON = {
    "": "ionian", "maj": "ionian", "major": "ionian", "ionian": "ionian",
    "m": "aeolian", "min": "aeolian", "minor": "aeolian", "aeolian": "aeolian", "aeo": "aeolian",
    "dor": "dorian", "dorian": "dorian",
    "phr": "phrygian", "phrygian": "phrygian",
    "lyd": "lydian", "lydian": "lydian",
    "mix": "mixolydian", "mixolydian": "mixolydian",
    "loc": "locrian", "locrian": "locrian",
}


class AbcParseError(Exception):
    pass


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def parse_fraction(text: str) -> Fraction:
    text = text.strip()
    if "/" in text:
        a, b = text.split("/", 1)
        return Fraction(int(a), int(b))
    return Fraction(int(text))


def parse_key(text: str) -> Tuple[int, str, Dict[str, int], str]:
    """Return (tonic pitch class, canonical mode, {letter: accidental}, display)."""
    raw = text.strip()
    m = re.match(r"^([A-Ga-g])([#b]?)\s*([A-Za-z]*)", raw)
    if not m or raw.lower().startswith("none"):
        return 0, "ionian", {}, "C"
    letter = m.group(1).upper()
    acc = {"#": 1, "b": -1, "": 0}[m.group(2)]
    mode_txt = m.group(3).lower()
    mode = _MODE_CANON.get(mode_txt)
    if mode is None:
        # forms such as "Dmin", "Gmaj" are handled above; "Dmixolydian" too
        mode = next((v for k, v in _MODE_CANON.items() if k and mode_txt.startswith(k)), "ionian")
    fifths = _FIFTHS[letter] + 7 * acc + _MODE_OFFSET[mode]
    sig: Dict[str, int] = {}
    if fifths > 0:
        for l in _SHARP_ORDER[: min(fifths, 7)]:
            sig[l] = 1
    elif fifths < 0:
        for l in _FLAT_ORDER[: min(-fifths, 7)]:
            sig[l] = -1
    tonic_pc = (LETTER_PC[letter] + acc) % 12
    acc_txt = {1: "#", -1: "b", 0: ""}[acc]
    disp = letter + acc_txt + ("" if mode == "ionian" else " " + mode)
    return tonic_pc, mode, sig, disp


def parse_tempo(text: str) -> Optional[float]:
    """'1/4=80' -> 80 quarter-notes/min; '3/8=60' -> 90; '80' -> 80."""
    t = re.sub(r'"[^"]*"', "", text).strip()
    m = re.search(r"(\d+/\d+)\s*=\s*(\d+(?:\.\d+)?)", t)
    if m:
        unit = parse_fraction(m.group(1))
        return float(m.group(2)) * float(unit * 4)
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    return float(m.group(1)) if m else None


def meter_info(text: str) -> Tuple[Fraction, Fraction]:
    """Return (bar length in beats, beat length in quarter notes)."""
    t = text.strip()
    if t in ("C", ""):
        return Fraction(4), Fraction(1)
    if t == "C|":
        return Fraction(4), Fraction(1)
    m = re.match(r"^(\d+)\s*/\s*(\d+)", t)
    if not m:
        return Fraction(4), Fraction(1)
    num, den = int(m.group(1)), int(m.group(2))
    bar_quarters = Fraction(num * 4, den)
    # compound meters (6/8, 9/8, 12/8) are felt in dotted beats
    if den == 8 and num % 3 == 0 and num >= 6:
        return bar_quarters, Fraction(3, 2)
    return bar_quarters, Fraction(1)


_SECTION_DIGITS = re.compile(r"[\d#:]+")


def normalise_section(label: str) -> str:
    return re.sub(r"\s+", " ", _SECTION_DIGITS.sub("", label.lower())).strip(" -_")


# --------------------------------------------------------------------------
# voice state
# --------------------------------------------------------------------------

class _VoiceState:
    def __init__(self, vid: str, meter: str, unit_len: Fraction):
        self.vid = vid
        self.t = Fraction(0)
        self.bar_start = Fraction(0)
        self.meter_text = meter
        self.bar_len, self.beat_unit = meter_info(meter)
        self.unit_len = unit_len                     # L: as a fraction of a whole note
        self.bar_acc: Dict[Tuple[str, int], int] = {}
        self.pending_tie: Optional[Note] = None
        self.voice = Voice(vid=vid)

    def set_meter(self, text: str, auto_unit: bool = False):
        self.meter_text = text
        self.bar_len, self.beat_unit = meter_info(text)

    def unit_beats(self) -> Fraction:                 # one L: unit measured in beats
        return self.unit_len * 4


# --------------------------------------------------------------------------
# tokenising a music line
# --------------------------------------------------------------------------
_NOTE_RE = re.compile(
    r"(?P<acc>\^\^|__|\^|_|=)?(?P<let>[A-Ga-g])(?P<oct>[',]*)(?P<len>\d*(?:/\d*)?)"
)
_LEN_RE = re.compile(r"(\d*)(/*)(\d*)")
_REST_RE = re.compile(r"(?P<kind>[zxZX])(?P<len>\d*(?:/\d*)?)")
_INLINE_FIELD_RE = re.compile(r"\[([A-Za-z]):([^\]]*)\]")
_TUPLET_RE = re.compile(r"\((\d)(?::(\d)?)?(?::(\d)?)?")
_DECORATION_CHARS = set(".~HLMOPSTuvJRQ")   # single-letter decorations / roll etc.


def _length_multiplier(txt: str) -> Fraction:
    """Parse '', '2', '/2', '/', '3/2', '//' into a multiplier."""
    if not txt:
        return Fraction(1)
    if "/" not in txt:
        return Fraction(int(txt))
    num_s, rest = txt.split("/", 1)
    num = int(num_s) if num_s else 1
    if rest == "":
        # one or more trailing slashes
        slashes = 1 + (len(txt) - len(txt.rstrip("/")) - 1)
        return Fraction(num, 2 ** slashes)
    if set(rest) == {"/"}:
        return Fraction(num, 2 ** (1 + len(rest)))
    return Fraction(num, int(rest))


class AbcParser:
    def __init__(self, text: str, path: str = "<string>", voice: Optional[str] = None):
        self.text = text
        self.path = path
        self.voice_pref = voice
        self.warnings: List[str] = []

    # ------------------------------------------------------------------
    def parse(self) -> Melody:
        header: Dict[str, str] = {}
        voice_defs: Dict[str, str] = {}      # id -> name
        voice_order: List[str] = []
        states: Dict[str, _VoiceState] = {}
        sections: List[SectionMark] = []
        kind_count: Dict[str, int] = {}
        cur_section = ("", -1)
        in_body = False
        key_sig: Dict[str, int] = {}
        tonic_pc, mode, key_disp = 0, "ionian", "C"
        default_meter = "4/4"
        default_unit = Fraction(1, 8)
        tempo = None
        title = ""
        cur: Optional[_VoiceState] = None

        for lineno, raw in enumerate(self.text.splitlines(), start=1):
            line = raw.rstrip()
            stripped = line.strip()
            if not stripped:
                continue

            # ---- directives & comments ------------------------------------
            if stripped.startswith("%%"):
                continue
            if stripped.startswith("%"):
                label = stripped.lstrip("%").strip()
                if in_body and label:
                    kind = normalise_section(label)
                    kind_count[kind] = kind_count.get(kind, 0) + 1
                    mark = SectionMark(len(sections), label, kind, kind_count[kind], lineno)
                    sections.append(mark)
                    cur_section = (kind, mark.idx)
                continue

            # ---- information fields ---------------------------------------
            fm = re.match(r"^([A-Za-z]):\s*(.*)$", stripped)
            if fm and not (in_body and stripped.startswith("w:")):
                fld, val = fm.group(1), fm.group(2)
                val = val.split("%")[0].strip()
                if fld == "w" or fld == "W":
                    continue
                if not in_body:
                    if fld == "X":
                        continue
                    if fld == "T":
                        title = title or val
                    elif fld == "M":
                        default_meter = val
                    elif fld == "L":
                        default_unit = parse_fraction(val)
                    elif fld == "Q":
                        tempo = parse_tempo(val) or tempo
                    elif fld == "V":
                        vid, name = self._parse_voice_def(val)
                        voice_defs[vid] = name
                        if vid not in voice_order:
                            voice_order.append(vid)
                    elif fld == "K":
                        tonic_pc, mode, key_sig, key_disp = parse_key(val)
                        in_body = True
                        header["K"] = val
                    continue
                # in body
                if fld == "V":
                    vid, name = self._parse_voice_def(val)
                    if vid not in states:
                        states[vid] = _VoiceState(vid, default_meter, default_unit)
                        states[vid].voice.name = voice_defs.get(vid, name)
                        if vid not in voice_order:
                            voice_order.append(vid)
                    cur = states[vid]
                elif fld == "M" and cur is not None:
                    cur.set_meter(val)
                elif fld == "L" and cur is not None:
                    cur.unit_len = parse_fraction(val)
                elif fld == "Q":
                    tempo = parse_tempo(val) or tempo
                elif fld == "K":
                    tonic_pc, mode, key_sig, key_disp = parse_key(val)
                continue

            # ---- music line -----------------------------------------------
            if not in_body:
                continue
            if cur is None:                      # single-voice file without V:
                states["1"] = _VoiceState("1", default_meter, default_unit)
                voice_order.append("1")
                cur = states["1"]
            self._parse_music_line(line, lineno, cur, key_sig, cur_section)

        if not states:
            raise AbcParseError(f"{self.path}: no music found")
        if tempo is None:
            tempo = 120.0
            self.warnings.append("no Q: field; assuming 120 quarter-notes/min")

        vid = self._pick_voice(states, voice_defs, voice_order)
        st = states[vid]
        # a dangling tie at the end of the voice is simply dropped
        v = st.voice
        v.events.sort(key=lambda e: (e.onset, 0 if isinstance(e, Rest) else 1))
        return Melody(
            path=self.path, title=title, key_text=key_disp, key_tonic_pc=tonic_pc,
            key_mode=mode, tempo_bpm=tempo, voice=v,
            other_voices=[x for x in voice_order if x != vid],
            sections=sections, warnings=self.warnings,
        )

    # ------------------------------------------------------------------
    @staticmethod
    def _parse_voice_def(val: str) -> Tuple[str, str]:
        parts = val.split(None, 1)
        vid = parts[0] if parts else "1"
        name = ""
        if len(parts) > 1:
            m = re.search(r'name="([^"]*)"', parts[1])
            name = m.group(1) if m else ""
        return vid, name

    def _pick_voice(self, states, voice_defs, order) -> str:
        if self.voice_pref:
            for vid in order:
                if vid == self.voice_pref or voice_defs.get(vid, "").lower() == self.voice_pref.lower():
                    return vid
            raise AbcParseError(f"{self.path}: voice {self.voice_pref!r} not found (have {order})")
        for vid in order:
            label = f"{vid} {voice_defs.get(vid, '')}".lower()
            if "vocal" in label or "voice" in label or "melody" in label and "ins" not in label:
                if vid in states:
                    return vid
        for vid in order:
            if vid in states:
                return vid
        raise AbcParseError(f"{self.path}: no voice with music")

    # ------------------------------------------------------------------
    def _warn(self, lineno: int, msg: str):
        w = f"line {lineno}: {msg}"
        if w not in self.warnings and len(self.warnings) < 50:
            self.warnings.append(w)

    def _parse_music_line(self, line: str, lineno: int, st: _VoiceState,
                          key_sig: Dict[str, int], section: Tuple[str, int]):
        # strip trailing comment (not inside quotes)
        line = self._strip_comment(line)
        i, n = 0, len(line)
        tuplet_left, tuplet_ratio = 0, Fraction(1)
        broken: Optional[str] = None            # pending '>' or '<' to apply to next note
        prev_note: Optional[Note] = None
        while i < n:
            c = line[i]
            if c in " \t\\":
                i += 1
                continue
            if c == '"':                        # chord symbol / annotation
                j = line.find('"', i + 1)
                i = n if j < 0 else j + 1
                continue
            if c == "!":                        # !decoration!
                j = line.find("!", i + 1)
                i = n if j < 0 else j + 1
                continue
            if c == "+":
                j = line.find("+", i + 1)
                i = n if j < 0 else j + 1
                continue
            if c == "{":                        # grace notes: zero duration, ignored
                j = line.find("}", i + 1)
                i = n if j < 0 else j + 1
                continue
            if c == "[":
                fm = _INLINE_FIELD_RE.match(line, i)
                if fm:
                    self._inline_field(fm.group(1), fm.group(2), st)
                    i = fm.end()
                    continue
                if i + 1 < n and line[i + 1] in "|]:":      # '[|' bar style
                    i += 2
                    self._barline(st)
                    continue
                if i + 1 < n and line[i + 1].isdigit():     # '[1' volta
                    i += 2
                    continue
                j = line.find("]", i + 1)
                if j < 0:
                    self._warn(lineno, "unterminated chord")
                    i += 1
                    continue
                inner = line[i + 1: j]
                lm = _LEN_RE.match(line, j + 1)
                lentxt = line[j + 1: lm.end()] if lm else ""
                i = lm.end() if lm else j + 1
                pitches = []
                first_len = Fraction(1)
                first = True
                for nm in _NOTE_RE.finditer(inner):
                    pitches.append(self._pitch(nm, st, key_sig))
                    if first and nm.group("len"):
                        first_len = _length_multiplier(nm.group("len"))
                    first = False
                if not pitches:
                    continue
                self._warn(lineno, "chord inside melody voice; keeping the top note")
                top = max(pitches, key=lambda p: p[0])
                dur = st.unit_beats() * first_len * _length_multiplier(lentxt)
                prev_note = self._emit_note(st, top, dur, lineno, section, line, i)
                i = self._after_note_tie(line, i, st, prev_note)
                continue
            if c == "(":
                tm = _TUPLET_RE.match(line, i)
                if tm and tm.group(1):
                    p = int(tm.group(1))
                    q = int(tm.group(2)) if tm.group(2) else {2: 3, 3: 2, 4: 3, 5: 2, 6: 2, 7: 2, 8: 3, 9: 2}.get(p, 2)
                    r = int(tm.group(3)) if tm.group(3) else p
                    tuplet_left, tuplet_ratio = r, Fraction(q, p)
                    i = tm.end()
                else:
                    i += 1                      # slur start
                continue
            if c == ")":
                i += 1
                continue
            if c == "|" or c == ":":
                # bar line variants: | || |] |: :| :: |1
                j = i
                while j < n and line[j] in "|:]":
                    j += 1
                self._barline(st)
                i = j
                if i < n and line[i].isdigit():
                    i += 1
                continue
            if c == "]":
                i += 1
                continue
            if c in "<>":
                k = i
                while k < n and line[k] == c:
                    k += 1
                broken = c * (k - i)
                i = k
                continue
            if c == "&":
                i += 1
                continue
            if c in _DECORATION_CHARS and not _NOTE_RE.match(line, i):
                i += 1
                continue
            # rest?
            rm = _REST_RE.match(line, i)
            if rm and c in "zxZX":
                kind = rm.group("kind")
                mult = _length_multiplier(rm.group("len"))
                if kind in "ZX":
                    dur = st.bar_len * mult
                else:
                    dur = st.unit_beats() * mult
                if tuplet_left > 0 and kind in "zx":
                    dur *= tuplet_ratio
                    tuplet_left -= 1
                dur = self._apply_broken(dur, broken, prev_note, is_second=True) if broken else dur
                broken = None
                self._emit_rest(st, dur, lineno)
                if kind in "ZX":
                    st.bar_start = st.t         # whole bars end on a barline
                i = rm.end()
                continue
            nm = _NOTE_RE.match(line, i)
            if nm:
                pitch = self._pitch(nm, st, key_sig)
                dur = st.unit_beats() * _length_multiplier(nm.group("len"))
                if tuplet_left > 0:
                    dur *= tuplet_ratio
                    tuplet_left -= 1
                if broken:
                    dur = self._apply_broken(dur, broken, prev_note, is_second=True)
                    broken = None
                i = nm.end()
                # peek: is this note followed by a broken-rhythm marker?
                k = i
                while k < n and line[k] in " \t":
                    k += 1
                if k < n and line[k] in "<>":
                    kk = k
                    while kk < n and line[kk] == line[k]:
                        kk += 1
                    dots = kk - k
                    if line[k] == ">":
                        dur = dur * (2 - Fraction(1, 2 ** dots))
                    else:
                        dur = dur * Fraction(1, 2 ** dots)
                note = self._emit_note(st, pitch, dur, lineno, section, line, i)
                prev_note = note
                i = self._after_note_tie(line, i, st, note)
                continue
            self._warn(lineno, f"ignored character {c!r}")
            i += 1

    # ------------------------------------------------------------------
    @staticmethod
    def _strip_comment(line: str) -> str:
        inq = False
        for idx, ch in enumerate(line):
            if ch == '"':
                inq = not inq
            elif ch == "%" and not inq:
                return line[:idx]
        return line

    @staticmethod
    def _apply_broken(dur: Fraction, marker: str, prev: Optional[Note], is_second: bool) -> Fraction:
        dots = len(marker)
        if marker[0] == ">":
            return dur * Fraction(1, 2 ** dots)
        return dur * (2 - Fraction(1, 2 ** dots))

    def _inline_field(self, fld: str, val: str, st: _VoiceState):
        if fld == "M":
            st.set_meter(val.strip())
        elif fld == "L":
            st.unit_len = parse_fraction(val.strip())

    def _barline(self, st: _VoiceState):
        st.bar_start = st.t
        st.bar_acc.clear()

    def _pitch(self, nm: "re.Match", st: _VoiceState, key_sig: Dict[str, int]):
        letter_raw = nm.group("let")
        letter = letter_raw.upper()
        octave = 4 if letter_raw.isupper() else 5
        for ch in nm.group("oct"):
            octave += 1 if ch == "'" else -1
        acc_txt = nm.group("acc")
        key = (letter, octave)
        if acc_txt:
            acc = {"^^": 2, "^": 1, "=": 0, "_": -1, "__": -2}[acc_txt]
            st.bar_acc[key] = acc
        elif key in st.bar_acc:
            acc = st.bar_acc[key]
        else:
            acc = key_sig.get(letter, 0)
        midi = 12 * (octave + 1) + LETTER_PC[letter] + acc
        return midi, letter, acc

    def _emit_rest(self, st: _VoiceState, dur: Fraction, lineno: int):
        r = Rest(onset=st.t, dur=dur, src_line=lineno)
        st.voice.rests.append(r)
        st.voice.events.append(r)
        st.t += dur
        # a rest breaks any pending tie
        st.pending_tie = None

    def _emit_note(self, st: _VoiceState, pitch, dur: Fraction, lineno: int,
                   section: Tuple[str, int], line: str, pos: int) -> Note:
        midi, letter, acc = pitch
        # tie continuation?
        pt = st.pending_tie
        if pt is not None and pt.pitch == midi:
            pt.dur += dur
            pt.tied += 1
            st.t += dur
            return pt
        st.pending_tie = None
        note = Note(
            pitch=midi, onset=st.t, dur=dur, bar_start=st.bar_start, bar_len=st.bar_len,
            beat_unit=st.beat_unit, section=section[0], section_idx=section[1],
            src_line=lineno, letter=letter, accidental=acc,
        )
        st.voice.notes.append(note)
        st.voice.events.append(note)
        st.t += dur
        return note

    def _after_note_tie(self, line: str, i: int, st: _VoiceState, note: Note) -> int:
        j = i
        while j < len(line) and line[j] in " \t":
            j += 1
        if j < len(line) and line[j] == "-":
            st.pending_tie = note
            return j + 1
        st.pending_tie = None
        return i


def parse_abc_file(path: str, voice: Optional[str] = None) -> Melody:
    with open(path, "r", encoding="utf-8-sig") as fh:
        text = fh.read()
    return AbcParser(text, path=path, voice=voice).parse()


def parse_abc_text(text: str, voice: Optional[str] = None, path: str = "<string>") -> Melody:
    return AbcParser(text, path=path, voice=voice).parse()
