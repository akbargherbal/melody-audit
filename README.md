# melody_audit

A dependency-light command-line tool that reports structural checks on ABC
melodies and enforces **relative** invariants when you compare a revision with
its original.

It reads **ABC notation only**.  There is no MIDI or MusicXML loader, no
`music21`, and no required third-party package.  `PyYAML` is used only when you
pass `--config`.

The v2 release separates three things that v1 mixed together:

* **guards** — structural invariants (target scale, characteristic notes,
  note/syllable balance).  They do not claim the melody is good.
* **diagnostics** — the old weakness checks plus candidate features.  They are
  reported, and most are now `info`, because the calibration data showed they do
  not separate good from mediocre.
* **a resemblance score** — `fit`, built from the liked reference envelope.  It
  is **UNVALIDATED** until the Phase 4 acceptance test passes, so do not
  optimise it.

`flatness_score` is deprecated and kept for one release.  It now counts only
the one check whose direction replicated on all three calibration tiers
(`repeated motifs (with a skip or leap)`), so it is not a quality grade.

## Install and run

From this directory:

```bash
python -m melody_audit analyze song.abc
python -m melody_audit analyze samples/selected_scores/*.abc --detail
python -m melody_audit analyze song.abc --json
python -m melody_audit analyze song.abc --markdown > report.md
python -m melody_audit lines song.abc          # inspect the inferred phrases
python -m melody_audit config > config.yaml    # print the defaults
python -m melody_audit profile calibration/liked -o reference/liked_profile.json
python -m melody_audit validate validation/labels.csv --write
```

`profile` rebuilds the liked reference envelope.  `validate` runs the fixed
acceptance test; without a filled `validation/labels.csv` it exits `2` and the
`score_validated` flag stays `false`.


### Whole directories and report files

`analyze` accepts files, **directories** and wildcards, with either slash style
(so PowerShell/cmd paths such as `.\local_workspace\` just work):

```bash
python -m melody_audit analyze .\local_workspace\ --json                 # every *.abc in the folder
python -m melody_audit analyze .\local_workspace\ -r --json              # ...including sub-folders
python -m melody_audit analyze "songs\*.abc" --markdown                   # wildcards (PowerShell/cmd don't expand them)

# write reports to disk instead of stdout
python -m melody_audit analyze .\local_workspace\ -o report.json         # one combined file (.json/.md picks the format)
python -m melody_audit analyze .\local_workspace\ -r --markdown -o audit.md
python -m melody_audit analyze .\local_workspace\ -r --json --out-dir reports
```

| Option | Effect |
|---|---|
| `-r`, `--recursive` | descend into sub-directories of a directory argument |
| `-o FILE`, `--output FILE` | one combined report in `FILE`; format from `--json`/`--markdown`, else from the `.json`/`.md` extension |
| `--out-dir DIR` | one report per input file (sub-folders mirrored) plus a combined `_summary.*` |

`-o` and `--out-dir` can be combined.  A file that cannot be parsed does **not**
stop the batch: the rest are still analysed, the failures are listed on stderr
(and under an `"errors"` key in JSON / a section in Markdown), and the exit code
is `2`.  UTF-8 files with a BOM are accepted.

A bare file name is treated as `analyze`:

```bash
python -m melody_audit song.abc
```

To install the `melody-audit` command:

```bash
pip install -e .
melody-audit analyze song.abc
```

Python 3.9+ is enough.  The test suite uses only `unittest`:

```bash
python -m unittest discover -v
```

## What the report means

Each check has a **role** and a status:

| Role | Meaning |
|---|---|
| `score` | the one legacy check that still feeds deprecated flatness |
| `guard` | a structural invariant (scale, characteristic notes, syllables) |
| `info` | a diagnostic; it never changes the score |

Statuses are `PASS`, `WARN`, `FAIL`, `WAIVED`, `SKIPPED` and `INFO`.

### Fit (v2)

`fit` is a resemblance-to-liked number in `[0, 1]`, built from the 16 liked
scores:

* each scored feature gets a robust median and `1.4826 * MAD` envelope;
* liked files are scored **leave-one-out**, so the tool cannot trivially score
  its own reference set high;
* a one-sided two-sigma band and a soft cap keep very poor scores ranked against
  each other instead of tying at zero;
* `fit = 1 - mean(family excess)`; only the repeat/step `pitch_motion` family is
  scored today.

Every report prints `score_validated: false` until `validation/last_run.json`
matches the current profile, code version and criteria.  **`fit` is not a
quality grade** and cannot rank two liked scores.

### Flatness (deprecated)

The old pass rate is still printed for one release:

```
flatness = (PASS + 0.5 × WARN) / (PASS + WARN + FAIL)
```

It counts only `role=score` checks, so with one scored check it is either `1.00`
or `0.50`.  Preserve checks are reported separately and are not part of it.


Exit codes:

* `analyze`: `0` when no check at the chosen `--fail-on` level fires (default
  `fail`), `1` when one does, `2` on a usage, path or parse error (even if other files in the
  batch were analysed).
* `compare`: `0` when the relative invariants hold and the revision did not
  move away from the liked envelope, `1` when an invariant breaks or `fit`
  regresses, `2` on a usage or parse error.

## How lines are found

ABC has no lyric-line marker unless `w:` lines are present, and the generated
scores this tool targets do not use them.  The default `auto` mode uses the
score's layout plus rests:

1. **Physical lines.**  Notes written on the same ABC text line form a chunk.
   In these scores the generator writes one lyric line per text line.
2. **Continuations.**  A chunk shorter than `min_line_notes` (6) is merged into
   an adjacent chunk of the same section when the rest between them is shorter
   than `line_break_beats` (1 beat).  This rejoins the one-bar tail that a `V:`
   switch or a meter stub cuts off a phrase.
3. **Long chunks.**  A chunk longer than `max_line_notes` (24) is split at its
   strongest internal boundaries (rests of at least `line_break_beats`, then
   text-line changes), keeping pieces between 6 and 24 notes where possible.
4. **Sections.**  A line never straddles a `% verse` / `% chorus` marker.

Shorter rests never split a line; they are reported by the "rests only at line
ends" check.  This matters for scores that end every bar with a one-beat rest:
cutting at every such rest would turn a four-bar lyric line into four
three-note fragments.

Other modes:

```bash
--config config.yaml   # set segmentation.mode to "rest", "line" or "auto"
```

* `rest` — every rest of at least `line_break_beats` ends a line (and so does
  a section change).  Use this when the score does not follow the one-line-per-
  text-line convention.
* `line` — one line per physical ABC text line, no merging or splitting.
* `fixed` — internal, used by compare mode: re-use note-index ranges computed
  on another melody.

`python -m melody_audit lines song.abc` prints the result, including the source
ABC lines and any mid-line rests, so the heuristic is auditable.

## Scale handling

The parser reads the ABC key signature and its accidentals, including the
"accidental lasts until the barline" rule.  The checks then choose a target
scale on the declared tonic:

* By default (`scale.infer: true`) the tool tests the common modes on that
  tonic and picks the one that explains the most notes, provided it beats the
  declared mode by `infer_margin` (1% of notes).  The report says
  `D phrygian (inferred; K: says D aeolian)` in that case.
* `--scale "D phrygian"` forces a scale and reports it as `given`.
* `scale.infer: false` keeps the declared mode.

This is why the three `K:Dm` samples are reported as D phrygian: they use E♭
heavily, which the declared D aeolian signature does not contain.

## Checks and thresholds

All thresholds live in `melody_audit/config.py` and in `config.yaml`.  Pass
`--config` to override a subset; unknown sections are rejected.

### Rhythm (`rhythm`)

| Check | Metric | Bands |
|---|---|---|
| dominant note length | share of notes with the modal duration | warn > 60%, fail > 70% |
| length variety | Shannon entropy of the duration histogram | warn < 1.30 bits, fail < 1.00 |
| line-final hold | last note ÷ median of the line's other notes | a line fails below 1.5×; warn when > 10% of lines fail, fail when > 30% |
| mixed lengths within lines | share of lines where one length covers ≥ 80% | warn > 25% of lines, fail > 50% |
| longer notes on strong positions | mean duration on a beat ÷ off a beat | warn < 1.05 (no lyrics, so this is only a proxy) |

### Motif (`motif`)

Shapes are compared as **scale-step intervals**, so a shape moved up a third
still matches.  The checks are:

* **verse line 2 echoes line 1** — edit similarity of the interval sequences
  excluding the last note; pass ≥ 0.90, warn ≥ 0.60.
* **opening shape returns** — the first four intervals of the first verse line
  versus the opening of each later section; a section recalls it at similarity
  ≥ 0.75.  Pass when ≥ 50% of later sections recall it, warn ≥ 25%.
* **repeated motifs** — five-note windows that recur at least twice and contain
  a skip; pass when ≥ 30% of notes are covered, warn ≥ 15%.
* **hook has a leap, is not a scale run** — the most repeated five-note shape.
  A plain scale run (four consecutive ±1 steps in one direction) fails; a shape
  with a leap of at least three scale steps passes.
* **most similar line pairs** — an `INFO` line for orientation.

### Contrast (`contrast`)

* **singable range** — overall range; warn above 30 semitones, fail above 34.
  Liked scores span 19-30 (median 24).  When the range is very wide, the report
  tells the generator to lower the peak instead of climbing further.
* **chorus sits above verse** — mean pitch difference; pass ≥ +2 semitones,
  warn ≥ +1, waived when the range is already very wide.
* **chorus at least as busy as verse** — notes per beat of sung time; pass
  ratio ≥ 1.0, warn ≥ 0.90.

### Phrasing (`phrasing`)

* **phrases lead in** — share of lines whose first note is exactly on a bar
  downbeat; warn at ≥ 80%.  Starts up to one beat before the next downbeat
  count as pickups.

### Preserve and relative guards (`preserve`)

The absolute preserve rules below are **diagnostics only** in v2, because the
liked calibration scores break them.  They are still reported so you can see
them, but they do not gate anything:

* **rests only at line ends** — informational; 16/16 liked scores have inner
  rests of at least 0.5 beat.
* **breathing room between lines** — informational; 16/16 liked scores flow line
  into line.
* **line-final hold** — informational; liked line-final hold ranges from 0.07 to
  0.83.
* **phrases short enough to breathe** — warn when the 90th-percentile line is
  above 9.1 s or 24 notes, fail above 14.0 s or 30 notes.
* **target scale conformity** — pass ≥ 95%, warn ≥ 90% (`role=guard`).
* **characteristic scale notes** — the degree that defines the mode must appear
  (`role=guard`).
* **notes per syllable** — `SKIPPED` without lyrics; compare mode enforces no
  lost notes/lines instead (`role=guard`).

## Compare mode

```bash
python -m melody_audit compare before.abc after.abc
python -m melody_audit compare before.abc after.abc --json
```

Compare mode runs the full report on both versions and enforces **relative**
invariants:

* no lost notes in total, and no lost notes in any line,
* no lost lines,
* no new inner rests (a rest of at least 0.5 beat inside a line),
* the same target scale (and no drop in scale coverage),
* the same section structure,
* the same key signature and tempo (warn-only).

Adding notes or lines is allowed; losing them is not.  Absolute preserve rules
are not part of the exit code.

The revision is analysed with the **original's** line boundaries, so holding a
final note into the closing rest cannot silently merge two lines and make the
revision look better.  If the note count changed, the revision is segmented on
its own and the mismatch is reported.

The comparison fails (`exit 1`) when a relative invariant breaks, or when `fit`
drops (a regression tripwire, not a quality judgement).  Use
`--allow-regression` when you only want the invariants to gate the exit code.

## Calibration and validation

`calibrate.py` prints every check metric plus every candidate feature, either as
an aligned table or as CSV:

```bash
python calibrate.py calibration/liked calibration/weak \
  --labels calibration/labels.csv
python calibrate.py calibration/ --csv > metrics.csv
```

The evidence lives in:

* `calibration/liked/` — 16 liked scores;
* `calibration/weak/` — 6 weak scores (two lyrics, one generator: a sanity
  check, not a fitting set);
* `calibration/selected/` — 2 held-out good and 3 mediocre scores;
* `reference/liked_profile.json` — the liked envelope and check ranges;
* `docs/FEATURE_TRIAGE.md` — why each candidate is scored, info or dropped.

Do not tune on the weak set.  The only evidence that can promote a feature is
the Phase 4 same-lyric, varied-rating set in `validation/`.  Until then
`score_validated` is `false`, and `melody_feedback_advice.md` contains no
quality instructions.

The old five-sample flatness ordering is retired: it was not a quality grade,
and several of its checks fail on every liked score.

## Limits

* It measures structural faults and resemblance, not whether the melody sounds
  good.  Listen as well.
* `fit` is unvalidated and may reward a generator fingerprint.  Do not
  hill-climb toward it; the band and soft cap exist to discourage homogenising.
* Line segmentation is inferred.  `lines` and `--detail` make it auditable; if
  a score uses a different layout convention, switch `segmentation.mode`.
* Motif similarity is heuristic: "the same idea" has no hard definition.
* Stress alignment uses a metric proxy because the ABC files have no lyrics.
* Ornaments, grace notes and pitch bends are invisible to symbolic analysis.
* The scale inference chooses a mode on the declared tonic; it does not search
  for a different tonic.  Use `--scale` when the tonic itself is wrong.

## Layout

```
melody_audit/
  melody_audit/
    abc_parse.py      # dependency-free ABC subset parser
    model.py          # Note, Rest, Line, Melody
    segment.py        # physical-line / rest / fixed segmentation
    theory.py         # scales, modes, step mapping, inference
    config.py         # defaults, role lists and YAML overrides
    features.py       # candidate feature definitions
    analyze.py        # run all checks, roles, fit gate
    scoring.py        # liked profile, leave-one-out, fit_score
    reference.py      # liked check ranges for reports
    validation.py     # Phase 4 acceptance test and gate
    paths.py          # path normalisation, directory/wildcard expansion
    compare.py        # relative revision invariants
    report.py         # console / Markdown / JSON
    cli.py            # argparse entry point
    checks/
      common.py       # Result type, bands, entropy, similarity
      rhythm.py
      motif.py
      contrast.py
      phrasing.py
      preserve.py
  calibration/        # 16 liked, 6 weak, 2 good + 3 mediocre held out
  reference/          # liked_profile.json
  validation/         # criteria.json, empty labels.csv, README
  docs/               # plan and feature triage
  tests/              # unittest suite
  samples/
    selected_scores/  # the five held-out ABC scores
  melody_feedback_advice.md
  calibrate.py
  config.yaml
```

