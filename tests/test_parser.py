"""Parser tests: timing, ties, keys, accidentals, rests, sections, voices."""
from __future__ import annotations

import unittest
from fractions import Fraction

from melody_audit.abc_parse import parse_abc_text, parse_key


def abc(body: str, *, meter: str = "4/4", unit: str = "1/4", key: str = "C") -> str:
    return (f"X:1\nT:Test\nM:{meter}\nL:{unit}\nQ:1/4=100\n"
            f"V: Vocal\nK:{key}\nV: Vocal\n{body}")


class ParseKeyTests(unittest.TestCase):
    def test_minor_key_display_and_signature(self):
        tonic, mode, sig, disp = parse_key("Dm")
        self.assertEqual((tonic, mode), (2, "aeolian"))
        self.assertEqual(disp, "D aeolian")
        self.assertEqual(sig, {"B": -1})

    def test_flat_minor_signature(self):
        _, mode, sig, disp = parse_key("Gm")
        self.assertEqual(mode, "aeolian")
        self.assertEqual(disp, "G aeolian")
        self.assertEqual(sig, {"B": -1, "E": -1})

    def test_major_signature(self):
        _, mode, sig, disp = parse_key("D")
        self.assertEqual((mode, disp), ("ionian", "D"))
        self.assertEqual(sig, {"F": 1, "C": 1})

    def test_explicit_mode(self):
        tonic, mode, _, disp = parse_key("F# dorian")
        self.assertEqual((tonic, mode, disp), (6, "dorian", "F# dorian"))


class TimingTests(unittest.TestCase):
    def test_tie_across_barline_merges(self):
        m = parse_abc_text(abc("C4-|C4|"))
        self.assertEqual(len(m.notes), 1)
        n = m.notes[0]
        self.assertEqual(n.pitch, 60)
        self.assertEqual(n.dur, Fraction(8))
        self.assertEqual(n.tied, 2)
        self.assertEqual(n.onset, 0)

    def test_z_rest_counts_bars(self):
        m = parse_abc_text(abc("Z2|C4|"))
        self.assertEqual(len(m.notes), 1)
        self.assertEqual(m.notes[0].onset, Fraction(8))
        self.assertEqual(m.voice.rests[0].dur, Fraction(8))

    def test_meter_change_updates_bar_length(self):
        m = parse_abc_text(abc("C4|\nM:3/4\nC3|"))
        self.assertEqual(m.notes[0].bar_len, Fraction(4))
        self.assertEqual(m.notes[1].bar_len, Fraction(3))
        self.assertEqual(m.notes[1].onset, Fraction(4))

    def test_compound_meter_beat_unit(self):
        m = parse_abc_text(abc("C6|", meter="6/8", unit="1/8"))
        self.assertEqual(m.notes[0].bar_len, Fraction(3))
        self.assertEqual(m.notes[0].beat_unit, Fraction(3, 2))


class PitchTests(unittest.TestCase):
    def test_key_signature_applies(self):
        m = parse_abc_text(abc("F4|", key="G"))
        self.assertEqual(m.notes[0].pitch, 66)          # F#4

    def test_flat_key_signature(self):
        m = parse_abc_text(abc("B4 E4|", key="Bb"))
        self.assertEqual([n.pitch for n in m.notes], [70, 63])   # Bb4, Eb4

    def test_accidental_lasts_until_barline(self):
        m = parse_abc_text(abc("^F2 F2|F2|"))
        self.assertEqual([n.pitch for n in m.notes], [66, 66, 65])

    def test_explicit_natural(self):
        m = parse_abc_text(abc("^F2 =F2|", key="G"))
        self.assertEqual([n.pitch for n in m.notes], [66, 65])

    def test_octave_markers(self):
        m = parse_abc_text(abc("C, C c c'|"))
        self.assertEqual([n.pitch for n in m.notes], [48, 60, 72, 84])


class StructureTests(unittest.TestCase):
    def test_sections_and_instances(self):
        m = parse_abc_text(abc("% verse\nC4|\n% chorus\nD4|\n% verse\nE4|\n"))
        self.assertEqual([(s.kind, s.instance) for s in m.sections],
                         [("verse", 1), ("chorus", 1), ("verse", 2)])
        self.assertEqual([n.section for n in m.notes], ["verse", "chorus", "verse"])

    def test_voice_selection(self):
        text = ("X:1\nM:4/4\nL:1/4\nQ:1/4=100\n"
                "V: Vocal name=\"Vocal Melody\"\nV: Ins name=\"Inst\"\nK:C\n"
                "% verse\nV: Vocal\nC4|\nV: Ins\nE4|\n")
        m = parse_abc_text(text)
        self.assertEqual(m.voice.vid, "Vocal")
        self.assertEqual([n.pitch for n in m.notes], [60])
        self.assertIn("Ins", m.other_voices)

    def test_unknown_character_is_warned_not_fatal(self):
        m = parse_abc_text(abc("C4| @ D4|"))
        self.assertEqual(len(m.notes), 2)
        self.assertTrue(any("ignored character" in w for w in m.warnings))


if __name__ == "__main__":
    unittest.main()
