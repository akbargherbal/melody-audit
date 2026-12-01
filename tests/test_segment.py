"""Segmentation tests: physical lines, continuations, long lines, fixed mode."""
from __future__ import annotations

import unittest

from melody_audit.abc_parse import parse_abc_text
from melody_audit.segment import line_ranges, segment


def abc(body: str, *, meter: str = "4/4", unit: str = "1/8") -> str:
    return (f"X:1\nT:Test\nM:{meter}\nL:{unit}\nQ:1/4=100\n"
            f"V: Vocal\nK:C\nV: Vocal\n{body}")


class AutoSegmentationTests(unittest.TestCase):
    def test_one_line_per_physical_line(self):
        m = parse_abc_text(abc("CDEFGABc|\nCDEFGABc|\n"))
        lines = segment(m)
        self.assertEqual([len(l.notes) for l in lines], [8, 8])
        self.assertEqual([l.src_lines for l in lines], [[9], [10]])

    def test_short_continuation_merges_into_previous(self):
        m = parse_abc_text(abc("CDEFGABc|\nV: Ins\nZ|\nV: Vocal\nD2|\n"))
        lines = segment(m)
        self.assertEqual(len(lines), 1)
        self.assertEqual(len(lines[0].notes), 9)
        self.assertEqual(lines[0].src_lines, [9, 13])

    def test_short_continuation_does_not_cross_sections(self):
        m = parse_abc_text(abc("% verse\nCDEFGABc|\n% chorus\nD2|\n"))
        lines = segment(m)
        self.assertEqual(len(lines), 2)
        self.assertEqual([l.section for l in lines], ["verse", "chorus"])

    def test_overlong_physical_line_splits_at_rest(self):
        m = parse_abc_text(abc("CDEFGABcCDEFGABc|z4|CDEFGABcCDEFGABc|\n"))
        lines = segment(m, max_line_notes=24)
        self.assertEqual(len(lines), 2)
        self.assertEqual([len(l.notes) for l in lines], [16, 16])
        self.assertTrue(all(len(l.notes) <= 24 for l in lines))

    def test_short_physical_line_stays_a_line_after_a_long_rest(self):
        m = parse_abc_text(abc("CDEF|\nz8|\nCDEFGABc|\n"))
        lines = segment(m)
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines[0].notes), 4)

    def test_fixed_ranges_reproduce_lines(self):
        m = parse_abc_text(abc("CDEFGABc|\nCDEFGABc|\n"))
        first = segment(m)
        ranges = line_ranges(m)
        second = segment(m, mode="fixed", fixed_ranges=ranges)
        self.assertEqual([len(l.notes) for l in first], [len(l.notes) for l in second])
        self.assertEqual([l.src_lines for l in first], [l.src_lines for l in second])

    def test_rest_mode_cuts_at_every_long_rest(self):
        m = parse_abc_text(abc("CDEFGABc|z4|CDEFGABc|\n"))
        lines = segment(m, mode="rest", line_break_beats=1.0)
        self.assertEqual(len(lines), 2)
        self.assertEqual([len(l.notes) for l in lines], [8, 8])


if __name__ == "__main__":
    unittest.main()
