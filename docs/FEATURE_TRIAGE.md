# Candidate feature triage (v2 Phase 2)

Definitions live in `melody_audit/features.py`; values are reproducible with

```bash
python calibrate.py calibration/liked calibration/weak --labels calibration/labels.csv --csv
```

The weak set is two lyrics from one generator (effective n ≈ 2). It is a sanity
check, not a fitting set. Directions were fixed from liked-16 vs weak-6 and then
checked on the held-out `selected` 2 good vs 3 mediocre scores. AUC is
P(first group higher); for a "lower is better" feature the expected AUC is
reported as 1.00 when the first group is lower.

| Feature | Liked median | Weak median | Expected direction | AUC liked vs weak | Good / mediocre / weak medians | Disposition | Reason |
|---|---:|---:|---|---:|---|---|---|
| `repeat_ratio` | 0.338 | 0.027 | higher | 1.00 | 0.401 / 0.157 / 0.027 | **score** | Passes all three inclusion rules; orders all three tiers (good>mediocre 1.00, mediocre>weak 0.89). |
| `step_ratio` | 0.497 | 0.862 | lower | 1.00 | 0.464 / 0.770 / 0.862 | **score, same family** | Passes, but correlation with repeat ratio inside liked is −0.88. Count once as the `pitch_motion` family. |
| `downbeat_start_share` | 0.749 | 1.000 | lower | 1.00 | 0.411 / 1.000 / 1.000 | **info, one-sided flag** | Sign replicates, but mediocre and weak are both exactly 1.00. Detects "always on the downbeat", a style, not a degree. |
| `short_mid_line_rests` | 0.087 | 0.000 | higher | 1.00 | 0.065 / 0.000 / 0.000 | **info, one-sided flag** | Same pattern: separates liked from the rest, cannot grade mediocre vs weak. |
| `line_end_rest_or_hold` | 0.383 | 0.964 | lower | 1.00 | 0.768 / 0.958 / 0.964 | **info, one-sided flag** | Same pattern; describes the weak generator's full-rest endings. |
| `notes_per_second` | 2.58 | 2.21 | higher | 0.99 | 2.57 / 2.40 / 2.21 | **info** | Monotone, but the sign flips when interlude rests are included (AUC 0.17). Fails the two-definition robustness rule. |
| `dominant_length_share` | 0.647 | 0.387 | (v1: lower) | 0.00 | 0.560 / 0.738 / 0.387 | **dropped from score, info** | Liked is higher than weak, opposite to v1, but mediocre (0.738) is above liked (0.560). Fails the three-tier rule; a sign that flips is not a signal. |
| `leap_ratio` | 0.054 | 0.040 | higher | 0.73 | 0.047 / 0.045 / 0.040 | **info** | Weak separation; not enough to score. |
| `length_entropy` | 1.291 | 1.828 | (v1: higher) | 0.05 | 1.215 / 1.019 / 1.828 | **dropped from score, info** | v1 rewarded higher entropy, but liked is lower than weak and mediocre is lowest. Three-tier ordering fails. |

## Excluded by definition

| Feature | Why excluded |
|---|---|
| `range_semitones` | Register tracks key and generator; kept only as a guard/diagnostic. |
| `mean_pitch` | Register tracks key and generator, not melody quality. |
| `notes_per_beat` | Tempo-confounded; the same melody at a different tempo changes the value. |

## Inclusion rules (pre-registered before validation)

1. Liked values span a non-degenerate band.
2. The metric survives at least two reasonable definitions without changing sign.
3. The sign replicates across at least two independent comparisons.
4. Direction must be confirmed on the within-lyric validation set (Phase 4).
5. No feature enters the score on fewer than about 15 reference scores.

Only `repeat_ratio` and `step_ratio` pass rules 1-3 today. They are one family,
so the current `fit_score` has one family with weight 1.0. The flags are reported
but do not change the number; `score_validated` stays `false` until Phase 4.
