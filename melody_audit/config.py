"""Default thresholds. Every number a check uses lives here (and in config.yaml,
which is just this dict in YAML form so it can be edited and passed with --config)."""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional

DEFAULTS: Dict[str, Any] = {
    "segmentation": {
        "mode": "auto",              # auto | rest | line | fixed
        "line_break_beats": 1.0,     # a rest this long can end a line / split a long one
        "min_line_notes": 6,         # shorter continuation chunks are merged into a neighbour
        "max_line_notes": 24,        # longer chunks are split at their strongest boundaries
    },
    "scale": {
        "infer": True,               # pick the best-fitting mode on the K: tonic
        "infer_margin": 0.01,        # a mode must beat the declared one by this share of notes
        "min_coverage_pass": 0.95,
        "min_coverage_warn": 0.90,
    },
    "rhythm": {
        "dominant_share_warn": 0.60,   # share of notes having the most common length
        "dominant_share_fail": 0.70,
        "entropy_warn_bits": 1.30,     # Shannon entropy of the note-length histogram
        "entropy_fail_bits": 1.00,
        "final_hold_ratio": 1.5,       # last note >= this x line's median note length
        "final_hold_missing_warn": 0.10,   # share of lines that fail the hold test
        "final_hold_missing_fail": 0.30,
        "line_single_pace_share": 0.80,    # a line is "single pace" if one length covers this much of it
        "single_pace_lines_warn": 0.25,
        "single_pace_lines_fail": 0.50,
        "metric_ratio_warn": 1.05,     # mean length on-beat / off-beat (stress proxy)
    },
    "motif": {
        "motif_len_notes": 5,          # notes in a motif window (4 intervals)
        "min_repeats": 2,
        "hook_len_notes": 5,
        "leap_min_steps": 3,           # scale steps; 3 = a fourth or more
        "scale_run_min_notes": 4,
        "second_line_pass": 0.90,      # similarity of verse line 2 to line 1 (last note free)
        "second_line_warn": 0.60,
        "section_open_len_intervals": 4,
        "section_open_match": 0.75,
        "section_recall_pass": 0.50,   # share of later sections that reuse the main opening
        "section_recall_warn": 0.25,
        "repeat_coverage_pass": 0.30,  # share of notes inside repeated non-trivial motifs
        "repeat_coverage_warn": 0.15,
    },
    "contrast": {
        "verse_kinds": ["verse"],
        "chorus_kinds": ["chorus"],
        "min_pitch_lift_st": 2.0,      # chorus mean pitch minus verse mean pitch
        "warn_pitch_lift_st": 1.0,
        "min_density_ratio": 1.0,      # chorus notes/beat divided by verse notes/beat
        "warn_density_ratio": 0.90,
        "wide_range_st": 30,          # liked range is 19-30 st (median 24); warn above the liked max
        "extreme_range_st": 34,       # fail only beyond the liked distribution + margin
        "comfortable_peak_midi": None, # optional: singer's top note (MIDI); None = not checked
    },
    "phrasing": {
        "stiff_share_warn": 0.80,      # share of lines starting exactly on a bar downbeat
        "pickup_max_beats": 1.0,       # a start this close before a downbeat counts as a pickup
    },
    "preserve": {
        "inner_rest_flag_beats": 0.5,  # a rest this long inside a line breaks "rests only at line ends"
        "inner_rest_lines_warn": 0.05,
        "inner_rest_lines_fail": 0.25,
        "max_line_seconds_warn": 9.1,  # liked 90th-percentile line length
        "max_line_seconds_fail": 14.0, # beyond the longest liked line (13.6 s)
        "max_line_notes_warn": 24,     # liked 90th-percentile line note count
        "max_line_notes_fail": 30,     # beyond the longest liked line (29 notes)
        "min_line_gap_beats": 0.25,    # room to breathe between two lines of one section
    },
    "compare": {
        "timeline_tolerance_beats": 0.0,
    },
    "roles": {
        # Checks that count toward the legacy flatness number.  Only the one
        # existing check whose direction replicates on all three tiers survives.
        "score_checks": [
            "repeated motifs (with a skip or leap)",
        ],
        # Hard invariants.  In v2 these are enforced in compare mode; they are
        # not part of any quality score.
        "guard_checks": [
            "target scale conformity",
            "characteristic scale notes",
            "notes per syllable",
        ],
    },
}


def deep_update(base: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in new.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_update(base[k], v)
        else:
            base[k] = v
    return base


def load_config(path: Optional[str] = None) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULTS)
    if path:
        import yaml  # imported lazily: only needed for --config
        with open(path, "r", encoding="utf-8") as fh:
            user = yaml.safe_load(fh) or {}
        unknown = set(user) - set(cfg)
        if unknown:
            raise ValueError(f"unknown config sections: {sorted(unknown)}")
        deep_update(cfg, user)
    return cfg
