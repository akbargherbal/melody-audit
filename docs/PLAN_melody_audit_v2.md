# melody_audit v2: fix plan

Status: implementation in progress. Based on the v1 feedback, the repo at `1e6a0a7`, the 22 ABC scores (16 liked, 6 weak) and the 22 reports you supplied.

## Implementation status (updated 2026-12-02)

- [x] **Phase 0 — freeze the evidence.** `calibration/`, `calibrate.py --csv`, `tests/test_reference.py`.
- [x] **Phase 1 — triage.** Roles, liked ranges in reports, CI pass-rate test, recalibrated preserve limits.
- [x] **Phase 2 — candidate features.** `melody_audit/features.py`, robustness tests, frozen liked/weak envelopes, `docs/FEATURE_TRIAGE.md`.
- [ ] **Phase 2 leftover — segmentation sensitivity.** The reference table's sensitivity to `segmentation.mode` / `line_break_beats` is still untested (see section 7).
- [x] **Phase 3 — scoring.** `melody_audit/scoring.py`, LOO envelope, `fit_score`, `profile` CLI, deprecated flatness.
- [ ] **Phase 4 — validation and acceptance test.** Harness, fixed criteria and gate are done. The rated same-lyric data is **not supplied**, so the acceptance test has not run and `score_validated` remains `false`.
- [x] **Phase 5 — relative constraints and advice.** Relative compare invariants and evidence-only advice are done; no unvalidated quality instruction remains.
- [ ] **Remaining before a quality score can ship:** collect the Phase 4 data, run the acceptance test, then promote features/weights only if it passes.

## 0. Verification and headline findings

- **The repo reproduces your reports exactly.** I regenerated all 22 reports from the ABC files with `1e6a0a7`; every flatness score and every status count matches. So the feedback describes this code, not a different version.
- **Every number in the v1 feedback checks out.** Five checks fail on 15 to 16 of 16 liked scores. The overall score runs backwards (AUC for "liked scores higher than weak" = **0.06**; 0.5 would be chance, 1.0 perfect).
- **Pruning alone does not fix it.** If I drop the four weakness checks that fail on liked scores and change nothing else, the direction stays wrong: liked 0.50 to 1.00 (median 0.82), weak 0.83 to 1.00 (median 0.96), AUC **0.15**. The surviving checks (dominant length, entropy, mixed lengths, chorus checks) all reward the weak generator's tidiness. New measurements are required, not only deletions.
- **The weak set cannot be used to set weights.** Its six scores come from two lyrics and one generator, and they are near-copies within each lyric: pitch-sequence similarity is 0.53 to 0.98 inside the triples `a01`-`a03` and `a04`-`a06`, against 0.18 to 0.38 across them. It is effectively two melodies. (The other 21 scores are all distinct, at most 0.37 similar.) Everything inside it is near-identical (repeat ratio 0.016 to 0.061 across all six). Any feature that separates it perfectly is as likely to be a generator fingerprint as a quality signal.
- **Provenance: v1 was fitted to 5 scores, and its directions do not replicate.** The advice document and the thresholds were built on `selected_scores` (2 good, 3 mediocre). On those 5 the v1 score ranks correctly (good 0.55 and 0.65; mediocre 0.40, 0.30, 0.55). On the larger sets it runs backwards (liked 16 vs weak 6: AUC 0.06; pooled good 18 vs lower 9: AUC 0.31). Dominant length and entropy point the "right" way on the 5 and the "wrong" way on the 22. That is what a rule fitted to n=5 looks like.
- **Rating order is liked/good > mediocre > weak, and v1 gets the second half backwards.** Every weak score outranks every mediocre score on v1 flatness, dominant share and entropy (AUC 0.00 for mediocre > weak). Only repeat ratio and step ratio order all three tiers (section 3b).
- **The candidate features replicate on the 5, which the features were never fitted to** (section 3a). That is encouraging but thin: 2 vs 3 scores.
- **A pitfall I hit while checking.** My first "rest ratio" separated the groups perfectly (AUC 1.00). It was an artifact: liked scores have long intro and interlude rests. Measured properly (rests inside the sounding span, excluding rests of 2 beats or more), total inner-rest time is the same in both groups (median 0.12 of sounding time). Likewise, "notes per beat" flips sign depending on whether tempo and interludes are normalised. Every new metric needs a written definition and a robustness check before it counts (Phase 2).

## 1. What the evidence can and cannot support

| Question | Can this data answer it? | Why |
|---|---|---|
| Does check X describe what you like? | **Yes, reliably** | 16 liked scores from unrelated sources. A check that fails nearly all of them is wrong regardless of the weak set. |
| Which features distinguish liked from weak? | **Hypotheses only** | The weak set has 2 lyrics and 1 generator, so its effective sample size is about 2. |
| Do the candidate features hold on a third group? | **Weakly** | `selected_scores` (2 good, 3 mediocre) is a small independent check. A perfect 2-vs-3 split happens by chance 1 time in 10 per feature, so it is suggestive, not significant. |
| Which features make a score better? | **No** | No rating variation inside the liked set (all 8 or higher) and none inside the weak set. This needs a same-lyric, varied-rating set (Phase 4). |

The plan follows from this split. The liked set is used to **retire** checks and to define the reference range. The weak set is used only as a sanity check. Weights come only from the validation set.

## 2. Triage of the existing checks

Counts are PASS/WARN/FAIL (other statuses noted). Rules, applied mechanically:

- **R1.** FAIL on at least 50% of liked scores: retire.
- **R2.** PASS on under 25% of liked scores: retire or recalibrate (a check nobody passes carries no information).
- **R3.** Direction: if the weak set passes more than the liked set, the check rewards tidiness. Quarantine it (report as info, not scored) until Phase 4 shows otherwise.

| Check | Liked | Weak | Rule | Disposition |
|---|---|---|---|---|
| dominant note length | 6/5/5 | 6/0/0 | R3 | **Quarantine.** Liked share is 0.48 to 0.74 (median 0.65); the fail threshold (0.70) sits inside the liked range. |
| length variety (entropy) | 8/8/0 | 6/0/0 | R3 | **Quarantine.** Entropy is higher in weak (median 1.83 bits) than liked (1.29). |
| line-final hold | 0/0/16 | 3/0/3 | R1, R2 | **Retire.** Liked scores end only 6% to 66% of lines on a held note (by the 1.5x-median rule). |
| mixed lengths within lines | 12/4/0 | 6/0/0 | R3 | **Quarantine.** Non-discriminating. |
| verse line 2 echoes line 1 | 0/1/15 | 0/0/6 | R1, R2 | **Retire.** Fails everywhere; costs every file the same. |
| opening shape returns | 1/2/13 | 2/3/1 | R1, R2 | **Retire.** Weak passes more. |
| repeated motifs with a leap | 16/0/0 | 3/2/1 | none | **Keep as candidate.** The only existing scored check where the direction is right. |
| hook has a leap, not a scale run | 0/15/1 | 0/4/2 | R2 | **Retire.** Never passes; adds a constant 0.5 to every file. |
| chorus above verse | 10/0/0, 6 waived | 6/0/0 | R3 | **Info.** |
| chorus at least as busy | 6/7/3 | 6/0/0 | R3 | **Info.** |
| phrases lead in (optional) | 10/6/0 | 0/6/0 | none | **Promote** to a continuous feature (see 3). |
| longer notes on strong positions (optional) | 16/0/0 | 4/2/0 | none | **Info.** |
| PRESERVE: scale conformity, characteristic notes | 16/0/0 | 6/0/0 | none | **Keep as guards** (compare mode). |
| PRESERVE: rests only at line ends | 0/0/16 | 6/0/0 | R1, R2 | **Retire the absolute rule.** In liked scores, 34% to 97% of lines have a rest of 0.5 beat or more inside them. Replace with a relative guard (no new rests vs the input). |
| PRESERVE: breathing room between lines | 0/0/16 | 4/2/0 | R1, R2 | **Same as above.** Liked scores flow line into line (gap 0). |
| PRESERVE: phrases short enough to breathe | 1/10/5 | 4/2/0 | R2 | **Recalibrate.** It uses the single *longest* line (liked 6.8 to 13.6 s vs a warn threshold of 8 s); use a robust statistic (median or 90th percentile of line length) calibrated on liked. |
| PRESERVE: singable range | 0/9/7 | 0/6/0 | R2 | **Recalibrate.** Liked range is 19 to 30 semitones (median 24); the threshold (wide 18, extreme 24) sits below it. |
| PRESERVE: notes per syllable | skipped 16 | skipped 6 | n/a | Never runs on a standalone ABC (no lyrics). Keep only as a compare-mode guard, or accept a syllable-count input. |

Net effect: of the 10 weakness checks (9 or 10 scored per file, since one is waived on some), 4 are retired, 5 become info, and 1 is kept as a candidate. The v1 score is effectively replaced.

## 3. Candidate features to test

Measured on the 22 scores (vocal voice, all intervals in semitones). "AUC" is P(liked > weak): 1.00 means liked always higher, 0.00 means always lower. Treat all of it as hypothesis (see section 1).

| Candidate | Definition | Liked min/median/max | Weak min/median/max | AUC | Notes |
|---|---|---|---|---|---|
| repeat ratio | share of consecutive notes with interval 0 | 0.31 / 0.34 / 0.43 | 0.02 / 0.03 / 0.06 | 1.00 | Liked scores are syllabic and repeat pitches heavily. |
| step ratio | share of intervals of 1 to 2 semitones | 0.39 / 0.50 / 0.57 | 0.82 / 0.86 / 0.90 | 0.00 | Correlation with repeat ratio inside liked is -0.88: **one family, not two features.** |
| downbeat-start share | share of lines whose first note is on a bar downbeat | 0.42 / 0.75 / 0.97 | 1.00 x6 | 0.00 | Most robust and most interpretable. Move out of "optional". |
| short mid-line rests | rests under 1 beat inside the sounding span, per note | 0.05 / 0.09 / 0.13 | 0 x6 | 1.00 | Weak generator has none. |
| dominant length share | share of the modal duration | 0.48 / 0.65 / 0.74 | 0.31 / 0.39 / 0.44 | 1.00 | Direction is **opposite** to the v1 check. |
| notes per second (sounding span) | notes / seconds, excluding rests of 2 beats or more | 2.25 / 2.58 / 2.85 | 2.20 / 2.21 / 2.33 | 0.99 | Narrow margin; flips sign if interludes are included (AUC 0.17). Fragile. |
| line ends in rest or hold | share of lines ending in a rest or a held note | 0.06 / 0.35 / 0.83 | 0.93 / 0.96 / 1.00 | 0.00 | Describes the weak generator (every phrase ends in a full rest). |
| leap ratio (5 semitones or more) | share of such intervals | 0.03 / 0.05 / 0.07 | 0.02 / 0.04 / 0.04 | 0.73 | Weak. |
| mean pitch / range / notes per beat | | | | n/a | **Excluded.** Register and tempo track key and generator, not melody (notes per beat is tempo-confounded). |

Inclusion rules, written down before any validation run (pre-registration):

1. Liked values must span a non-degenerate band (not constant).
2. The metric must survive at least two reasonable definitions without changing sign.
3. The sign must replicate across at least two independent comparisons (for example liked-16 vs weak-6 and good-2 vs mediocre-3). A sign that flips fails this rule; dominant share and entropy fail it today.
4. The direction must be confirmed on the within-lyric validation set (Phase 4). Until then it is info, not scored.
5. No feature enters the score on fewer than about 15 scores in its reference set. v1 was fitted to 5.

### 3a. Held-out check on the original 5 scores

Directions were fixed from liked-16 vs weak-6, then applied to the original 2 good vs 3 mediocre. "AUC" is P(good > mediocre) in the direction expected, 6 pairs in total.

| Feature | Expected | Good (2) | Mediocre (3) | Held-out AUC |
|---|---|---|---|---|
| repeat ratio | higher | 0.40, 0.40 | 0.04, 0.16, 0.17 | **1.00** |
| step ratio | lower | 0.46, 0.46 | 0.89, 0.77, 0.69 | **1.00** |
| downbeat-start share | lower | 0.36, 0.46 | 1.00 x3 | **1.00** |
| line ends in rest or hold | lower | 0.92, 0.62 | 0.96, 0.96, 1.00 | **1.00** |
| short mid-line rests per note | higher | 0.09, 0.04 | 0.00, 0.00, 0.06 | 0.83 |
| notes per second | higher | 2.35, 2.80 | 2.40, 2.31, 2.57 | 0.67 (no signal) |

The v1 variety checks behave differently: dominant share (lower = better) scores 0.83 on the 5 but 0.00 on liked-16 vs weak-6, and entropy (higher = better) scores 1.00 on the 5 but 0.05 on the larger comparison. **A sign that flips between independent groups is not a signal.** The mediocre scores sit between the groups on repeat ratio (0.04 to 0.17, against liked 0.31 to 0.43 and weak 0.02 to 0.06), which hints the features are graded rather than binary. Two scores cannot confirm that.

Preliminary envelope score (section 4) with a profile from the liked 16 only, features repeat/step, downbeat share and short rests: liked-16 leave-one-out 0.55 to 1.00; weak 0.33 on all six; held-out good 0.68 and 0.89; held-out mediocre 0.33, 0.33 and 0.74. Held-out AUC is **0.83** (one pair in six wrong: the third mediocre score outscores one good). This is not the acceptance test; it only shows the approach is not obviously broken.

### 3b. Three-tier ordering: liked/good (18) > mediocre (3) > weak (6)

AUC is the share of pairs ordered as expected for each tier pair; 1.00 is perfect and 0.50 is chance. Mediocre-vs-weak is only half independent: the weak set was used to find the features, the mediocre set was not.

| Feature (expected direction) | Good > mediocre | Mediocre > weak | Good > weak | Medians good / mediocre / weak |
|---|---|---|---|---|
| repeat ratio (higher) | 1.00 | 0.89 | 1.00 | 0.34 / 0.16 / 0.03 |
| step ratio (lower) | 1.00 | 0.78 | 1.00 | 0.49 / 0.77 / 0.86 |
| notes per second (higher) | 0.74 | 0.94 | 0.99 | 2.58 / 2.40 / 2.21 |
| short mid-line rests (higher) | 0.94 | 0.67 | 1.00 | 0.09 / 0.00 / 0.00 |
| line ends in rest or hold (lower) | 1.00 | 0.61 | 1.00 | 0.39 / 0.96 / 0.96 |
| downbeat-start share (lower) | 1.00 | 0.50 | 1.00 | 0.72 / 1.00 / 1.00 |
| dominant share (v1: lower) | 0.76 | **0.00** | **0.00** | 0.63 / 0.74 / 0.39 |
| entropy (v1: higher) | 0.98 | **0.00** | 0.05 | 1.27 / 1.02 / 1.83 |
| v1 flatness (higher) | 0.79 | **0.00** | 0.07 | 0.55 / 0.40 / 0.70 |

What this means for the inclusion rules in section 3:

- **Pass (sign replicates, all three tiers ordered):** repeat ratio and step ratio. They are one family (-0.88 correlation inside liked), so they count once.
- **Replicate the sign but do not grade:** downbeat share, line-end behaviour and short rests all separate liked from the rest, but mediocre and weak are indistinguishable (downbeat share is 1.00 in both). They detect "always on the downbeat" or "always ends in a rest", a style, not a degree. Use them as one-sided flags, not as graded features.
- **Monotone but fragile:** notes per second orders all three tiers, yet its sign flipped when I changed the definition (section 0). Keep it as info until it passes rule 2.
- **Fail:** dominant share, entropy and v1 flatness rank mediocre below weak. Drop them from the score.

Sample-size caveat: three mediocre scores are at most three lyrics, and the weak six are two lyrics, so these orderings have few independent units. They are the best evidence available, not a validation.

**Design flaw found in the preview envelope score.** A two-sided band on downbeat share treats 1.00 as normal, because the liked maximum is 0.97 and the band is wide, so the timing family never penalised the mediocre scores. The envelope variants gave:

| Variant | Good > mediocre | Mediocre > weak | Note |
|---|---|---|---|
| band 2 sigma, cap 1 | 0.94 | 0.67 | All weak scores tie at 0.33 (cap saturates), so gradation is lost |
| band 2 sigma, cap 3 | 0.94 | 0.75 | Gradation kept |
| band 1 sigma, cap 3 | 0.98 | 0.83 | Penalises downbeat share of 1.00 |

I tried three variants after seeing the data, so treat the best one as exploratory, not tuned. The lesson is structural, and section 4 is changed to match: once a direction is validated, use a one-sided penalty (or a saturation threshold) instead of a symmetric band, and use a soft cap so bad scores are still ranked against each other.

## 4. Scoring redesign

**Problems being fixed:** equal-weight PASS/WARN/FAIL binning, constants that cost every file the same, correlated checks double-counted, thresholds copied from the advice document.

**Structure.** Every result gets one of three roles, stored on the result (`role`), instead of the current `kind` plus "optional" flag:

| Role | Counts toward score | Purpose |
|---|---|---|
| `score` | yes | A validated feature. |
| `guard` | no | Hard invariants for compare mode (scale, note count, line count, no new rests). |
| `info` | no | Diagnostics, shown with the liked reference range next to the value. |

**Baseline score: distance from the liked envelope** (a baseline, not the final model; see section 7).

1. Reference profile: for each `score` feature, median `m` and robust spread `s = max(1.4826 * MAD, floor)` over the liked set. Stored in `reference/liked_profile.json`.
2. Per file: `z = (x - m) / s`. Until a feature's direction is validated, `excess = max(0, |z| - 2)` (two-sided). For features whose direction replicates (repeat/step first), use a one-sided excess in the bad direction only, and a soft cap (for example capped at 3, or a saturating transform) so that very poor scores are still ranked against each other. A hard cap at 1 tied all six weak scores in the preview.
3. Family-level weighting (so correlated features do not stack): repeat/step = one family, line-start timing, mid-line rests, density.
4. Score = `1 - sum(w_family * excess_family)` with equal family weights until Phase 4 supplies evidence.
5. **Leave-one-out for the liked files.** A liked file must be scored against a profile built without it, or the tool trivially scores its own reference set high.
6. **Calibration rule (the formal version of "keep a check only if liked scores pass it"):** each scored feature must put at least 90% of liked scores inside the band, evaluated with leave-one-out.

**What this score means.** It measures resemblance to the scores you liked, not quality. It cannot rank two liked scores against each other. It must be validated (Phase 4), and in the meantime it carries a visible `UNVALIDATED` flag. It should be used as a tripwire against regression, not as an optimisation target: an agent that hill-climbs toward the median will homogenise the output. The band (not a point target) and the cap limit that.

**Replace the binned `flatness` number.** Keep `flatness_score` in JSON for one release, marked deprecated, and add `fit_score` plus the per-feature `z` values, so the size of each gap is retained.

## 5. Validation harness and acceptance test

### Data to collect

A same-lyric rating set, `validation/labels.csv`:

```
file,lyric_id,generator,rating
```

- At least **4 lyrics x 6 runs each** (24 scores), with a spread of ratings per lyric.
- Ratings recorded **before** running the tool, and not edited afterwards.
- Include a `generator` column. If everything shares one generator, the test cannot detect a generator fingerprint, so say so in the report.
- Hold out at least one lyric (all runs) as a test lyric. Derive and weight on the others; never look at the held-out lyric while tuning.

### Procedure

Implemented as `python -m melody_audit validate labels.csv`:

1. Score every file (liked files with leave-one-out profile).
2. Within each lyric, form pairs whose rating differs by at least 2. Concordance = share of pairs where the higher-rated score also has the higher fit.
3. Pool across lyrics. Bootstrap by resampling runs within lyric to get a 95% interval.
4. Permutation test: shuffle ratings within lyric 10,000 times; report p.

### Pass criteria (fixed in advance)

- Pooled concordance **at least 0.70** and the 95% interval's lower bound **above 0.50**.
- No lyric with concordance below 0.50.
- On every lyric, mean fit of runs rated 8 or higher exceeds mean fit of runs rated 5 or lower.
- Permutation p below 0.05.
- At least 30 comparable pairs (at 0.70 and n=30 the lower bound is about 0.54; fewer pairs cannot meet the interval criterion).
- Same criteria on the held-out lyric.

### Gate

Until the acceptance test passes, every report prints `score_validated: false` and the agent skill is told to use guards and diagnostics only, not to optimise the number. A passing run writes a signed `validation/last_run.json` (data hash, config hash, results); the flag flips only when it matches the current code and config.

## 6. Work plan

Sizes: S under half a day, M about a day, L multi-day.

### Housekeeping: commit and push after every phase

The session can end at its token limit without warning, and anything not pushed is lost. These rules apply to every phase.

- [x] **Verify push access first.** The working branch is `v2-fixes`. It was branched from `cf732cc` (the plan + 22 scores), not `1e6a0a7`, because the plan and score data are required. Push access was verified.
- [x] **Commit and push at the end of each phase.** Phase 0-1 and Phase 2-5 checkpoints were pushed; the full suite passes.
- [x] **One commit per phase minimum.** Phase 0/1 landed together; Phases 2-5 landed as one checkpoint plus follow-ups. Each phase is named in the history.
- [ ] **Checkpoint mid-phase for large phases.** No separate WIP commits were made; Phases 2-5 were pushed as one checkpoint.
- [x] **Keep `PROGRESS.md`.** It is updated in the repository and records the blocked Phase 4.
- [x] **Never force-push or rewrite history; never commit to `main` directly.** All v2 work was committed on `v2-fixes`; `main` is merged only after review.
- [x] **Commit the data and fixtures.** `calibration/`, `validation/labels.csv` (header-only template), and `reference/liked_profile.json` are committed.
- [x] **Before ending a session, commit and push.** The working tree is clean and `v2-fixes` is pushed.

### Phase 0: freeze the evidence (S)

- [x] Add `calibration/` with the 22 ABC scores plus the original 5 (`selected_scores`: 2 good, 3 mediocre) and a `labels` file (liked, good, mediocre, weak; lyric and generator where known). Keep the 5 as the held-out group when choosing features; do not use them to tune thresholds.
- [x] Upgrade `calibrate.py` to emit every check metric plus the candidate features as CSV.
- [x] Add `tests/test_reference.py` with the current reference table, so any later change that alters it is deliberate. Include the three-tier sanity check as a non-gating regression test: median fit of liked/good must exceed mediocre, which must exceed weak.
- [x] **Done when:** one command reproduces the tables in sections 2 and 3. `python calibrate.py calibration/liked calibration/weak --labels calibration/labels.csv --csv` does this.

### Phase 1: triage (M)

- [x] Add `role` to `checks/common.py::Result` (`score`, `guard`, `info`). Make `Analysis.flatness_breakdown` in `analyze.py` count only `score` results.
- [x] Move each check per the section 2 table (`checks/rhythm.py`, `motif.py`, `contrast.py`, `phrasing.py`, `preserve.py`); list the roles in `config.yaml` (`score_checks`).
- [x] Show the liked range beside every value in the report (`report.py`), so "fails on all liked scores" is visible at a glance.
- [x] Add a CI test (`tests/test_reference_pass_rates.py`): fail the build if any `score` check fails on at least 50% of the liked set or passes under 25%. This operationalises "test every check on rated scores before it counts".
- [x] Recalibrate "phrases short enough" and "singable range" from the liked distribution (robust statistic, not max).
- [x] **Done when:** the CI rule passes, and the retired checks no longer appear in the total.

### Phase 2: candidate features (M)

- [x] New `melody_audit/features.py` with the definitions in section 3, each with a docstring stating the exact span (sounding span, interludes excluded), units (seconds, not beats) and edge cases.
- [x] Robustness test per feature: at least two defensible definitions; sign must not change.
- [x] Port the exploration (repeat/step ratio, downbeat share, short mid-line rests, density, line-end behaviour) into tests with expected ranges on the 22 files.
- [x] **Done when:** each candidate has a note: kept, dropped or info, with the reason. See `docs/FEATURE_TRIAGE.md`.
- [ ] **Leftover from section 7:** test the reference table's sensitivity to `segmentation.mode`, `line_break_beats` and `max_line_notes`. This is not done, so the phase is not fully closed.

### Phase 3: scoring (M)

- [x] `scoring.py`: profile build, leave-one-out scoring, family weights, `fit_score` (section 4). Deprecate `flatness_score`.
- [x] New CLI: `python -m melody_audit profile calibration/liked/ -o reference/liked_profile.json`.
- [x] **Done when:** at least 90% of liked files are inside the band for each feature under leave-one-out, and the weak set falls outside the band on at least some features (sanity only, not a goal). `tests/test_scoring.py` enforces this.

### Phase 4: validation set and acceptance test (L, mostly data collection)

- [ ] Generate and rate the set (section 5). **Blocked on user data:** no same-lyric, varied-rating set has been supplied.
- [x] Implement `validate` and fix the criteria in a committed file before looking at results. `melody_audit/validation.py`, `validation/criteria.json`, header-only `validation/labels.csv`, and `tests/test_validation.py` are committed.
- [ ] Weights: only now, fit family weights on the dev lyrics (regularised; with this little data prefer equal weights or sign-only unless the evidence is clear). **Not started; cannot start without the data.**
- [ ] **Done when:** the acceptance test passes on the held-out lyric, or the report states plainly that it did not. The gate currently reports `score_validated: false`; no acceptance run has been made.

### Phase 5: constraints and advice (S to M)

- [x] Make the preserve constraints **relative**, in `compare.py`: no new inner rests, no loss of notes or lines, scale unchanged. Absolute rules go.
- [x] Rewrite `melody_feedback_advice.md` and the generator instruction from evidence. Remove, until validated: "hold the final note of every line", "rests only at line ends", "start line 2 with the shape of line 1", "bring the opening shape back". Add only features that passed Phase 4.
- [x] **Done when:** every instruction in the advice file cites a check that passed validation. No quality instruction remains; the file lists only guards and relative invariants, explicitly labelled as not validated quality evidence. Full promotion of a melodic feature is still blocked by Phase 4.

## 7. Risks and open questions

- **Generator fingerprinting.** The strongest separators (repeat ratio, step ratio, downbeat share) may identify the weak generator rather than quality. Only Phase 4 can settle it, and only if the validation set includes more than one generator.
- **Envelope limits.** The liked set is 16 scores from unrelated sources. The band is wide because the scores are diverse, and a band cannot say what is better inside it. If Phase 4 shows no signal, the right outcome is a smaller tool: guards and diagnostics, with no single score.
- **Segmentation.** Several checks depend on how lines are inferred. Sensitivity of the reference table to the segmentation settings is untested; add it to Phase 2.
- **What the rating measures.** Melody on its own, or the full rendered song? Features that matter for one may not for the other.
- **Open questions for you:** whether the 3 mediocre scores share lyrics or a generator with each other or with the weak set; numeric ratings for the weak and mediocre scores; whether the liked scores came from several generators; whether syllable counts are available so the notes-per-syllable check can run.
