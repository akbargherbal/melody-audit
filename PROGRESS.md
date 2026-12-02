# melody_audit v2 progress

Resume from this file and `git log` alone. The working branch is `v2-fixes`
(branched from the plan/scores commit on `main`; `1e6a0a7` plus the plan and the
22 scores). Never commit to `main` directly and never force-push.

## Status

| Phase | State | Commit |
|---|---|---|
| 0. Freeze the evidence | **done** | pending |
| 1. Triage | **in progress** | pending |
| 2. Candidate features | mostly done (module + reference table); robustness tests next | pending |
| 3. Scoring | core done (`scoring.py`, `profile` CLI, `fit_score` in JSON/report); Phase 3 gate checks next | pending |
| 4. Validation set + acceptance test | blocked on data (no same-lyric rating set supplied); harness/criteria next | pending |
| 5. Relative constraints + advice | not started | pending |

## Decisions so far

- **Labels confirmed by the user:** `samples/selected_scores/score_2039129288.abc`
  and `score_323232323.abc` are `good`; the other three are `mediocre`. This
  matches the plan and `calibration/labels.csv`.
- **Calibration layout:** `calibration/liked/` (16), `calibration/weak/` (6),
  `calibration/selected/good/` (2), `calibration/selected/mediocre/` (3).
  `calibration/labels.csv` is the frozen label table.
- **Features live in `melody_audit/features.py`** and were introduced in Phase 0
  because `calibrate.py --csv` must emit them. Definitions, span, units and edge
  cases are in the docstrings. The values reproduce the plan's section 3 tables.
- **Only `repeated motifs (with a skip or leap)` is `role=score`.** It is the
  only existing check whose direction replicates on all three tiers (16/0/0
  liked, 3/2/1 weak). Everything retired/quarantined is `role=info`; scale,
  characteristic notes and notes-per-syllable are `role=guard`. This keeps the
  legacy flatness number (deprecated) from rewarding tidiness.
- **Score design:** robust median + `1.4826*MAD` envelope per feature, LOO for
  reference files, two-sigma one-sided band, soft-capped excess
  `raw/(3+raw)`, `fit_score = 1 - mean(family excess)`. Only the
  `pitch_motion` family (repeat + step) is scored today; the one-sided flags
  (downbeat start, short rests, line-end behaviour) are diagnostics because
  they do not grade mediocre vs weak (section 3b). This preserves the
  three-tier ordering: liked median 1.00, mediocre 0.38, weak 0.26.
- **Recalibrated limits:** phrases short enough uses the 90th-percentile line
  (warn >9.1 s / >24 notes, fail >14.0 s / >30 notes); singable range warns
  above 30 st and fails above 34 st (liked 19-30, median 24).
- **`fit_score` is `UNVALIDATED`.** Every report/JSON prints
  `score_validated: false`; the Phase 4 gate flips it only with a matching
  `validation/last_run.json`.

## Next exact step

1. Run `python -m unittest discover -s tests` (currently 80 tests: 76 baseline +
   4 reference tests).
2. Add `tests/test_features.py` (two definitions per candidate, sign stability)
   and `tests/test_reference_pass_rates.py` (score check fails <50% liked /
   passes >25% liked).
3. Commit and push Phase 0+1+2 checkpoint.
4. Implement `validate` and `validation/criteria.json`; then Phase 5 relative
   compare constraints and advice rewrite.

## Blocked on the user

- Phase 4 needs a same-lyric rating set (`validation/labels.csv` with
  `file,lyric_id,generator,rating`), at least 4 lyrics x 6 runs with a spread of
  ratings and more than one generator. Without it the acceptance test cannot run
  and `score_validated` must stay `false`.
