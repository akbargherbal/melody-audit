# melody_audit v2 progress

Resume from this file and `git log` alone. The working branch is `v2-fixes`
(branched from the plan/scores commit on `main`; `1e6a0a7` plus the plan and the
22 scores). Never commit to `main` directly and never force-push.

## Status

| Phase | State | Commit |
|---|---|---|
| 0. Freeze the evidence | **done** | `0203bea` |
| 1. Triage | **done** | this commit |
| 2. Candidate features | **done except segmentation sensitivity** (module, reference table, robustness tests, triage note) | `8f59288` |
| 3. Scoring | **done** (`scoring.py`, `profile` CLI, LOO, `fit_score` in reports/JSON) | `090d850` |
| 4. Validation set + acceptance test | **harness done; acceptance blocked on data** (`validate`, fixed criteria, gate; `labels.csv` is header-only) | `090d850`, `1859f79` |
| 5. Relative constraints + advice | **done** (relative compare invariants, absolute preserve rules demoted, advice rewritten) | `090d850` |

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
  `score_validated: false`; `analyze._apply_gate` reads
  `validation/last_run.json` and flips the flag only while the profile hash,
  code version and criteria hash all match.
- **Compare is relative.** `no lost notes`, `no lost notes in a line`,
  `no lost lines`, `no new inner rests`, `same target scale`, section/key/tempo
  are the invariants. Absolute preserve rules (`rests only at line ends`,
  `breathing room`, `line-final hold`) are diagnostics, because the liked
  scores break them. `regressed` is now driven by a lower `fit_score` (tripwire)
  or a worse `role=score` check, not by deprecated flatness.
- **Advice is deliberately empty of quality instructions.** No melodic feature
  passed Phase 4, so `melody_feedback_advice.md` lists only guards and relative
  invariants and explicitly withdraws the old absolute advice.

## Next exact step

1. Plan checkboxes are updated in `docs/PLAN_melody_audit_v2.md`; merge
   `v2-fixes` into `main` after the full suite passes.
2. Remaining non-blocked work: test the reference table's sensitivity to the
   segmentation settings (`segmentation.mode`, `line_break_beats`,
   `max_line_notes`).
3. Wait for the user's same-lyric rating set, then fill `validation/labels.csv`
   and run `python -m melody_audit validate validation/labels.csv --write`.
   Only a passing run may promote a feature or change the advice.

## Blocked on the user

- Phase 4 needs a same-lyric rating set (`validation/labels.csv` with
  `file,lyric_id,generator,rating`), at least 4 lyrics x 6 runs with a spread of
  ratings and more than one generator. Without it the acceptance test cannot run
  and `score_validated` must stay `false`.
