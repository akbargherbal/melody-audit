# melody_audit

A dependency-light command-line tool that measures the structural shortcomings
described in [`melody_feedback_advice.md`](melody_feedback_advice.md) and
checks that a revision preserved the things that must not change.

It reads **ABC notation only**.  There is no MIDI or MusicXML loader, no
`music21`, and no required third-party package.  `PyYAML` is used only when you
pass `--config`.

The four weaknesses it looks for:

1. **Rhythm is too uniform** — one note length dominates, line endings are not
   held, lines move at a single pace.
2. **No memorable recurring idea** — verse line 2 does not echo line 1, the
   opening shape does not return, repeated shapes contain no leap, or the hook
   is a plain scale run.
3. **Verse and chorus feel the same** — the chorus is not higher and not at
   least as busy as the verse (waived when the range is already very wide).
4. **Phrases begin too stiffly** — most lines start exactly on a bar downbeat.

It also runs the **preserve** constraints from the advice document: target
scale, characteristic scale notes, rests only at line ends, phrases short
enough to breathe, breathing room between lines, and the note/syllable balance.

## Install and run

From this directory:

```bash
python -m melody_audit analyze song.abc
python -m melody_audit analyze samples/selected_scores/*.abc --detail
python -m melody_audit analyze song.abc --json
python -m melody_audit analyze song.abc --markdown > report.md
python -m melody_audit lines song.abc          # inspect the inferred phrases
python -m melody_audit config > config.yaml    # print the defaults
```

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

Each check returns one of:

| Status | Meaning |
|---|---|
| `PASS` | the metric is in the healthy band |
| `WARN` | borderline; the advice applies but it is not the worst case |
| `FAIL` | the shortcoming is present |
| `WAIVED` | the rule does not apply (for example, do not raise the chorus when the range is already very wide) |
| `SKIPPED` | the input lacks what the check needs (for example, no lyrics) |
| `INFO` | diagnostic detail, not a grade |

The **flatness score** is a **pass rate, not a "how flat" measure**: higher is
better.  It is the share of scored weakness checks that pass, counting `PASS`
as 1, `WARN` as 0.5, `FAIL` as 0:

```
flatness = (PASS + 0.5 × WARN) / (PASS + WARN + FAIL)
```

So `0.65` means about two thirds of the scored weakness checks pass, `1.00`
means every one passes, and `0.00` means every one fails.  The report prints the
raw points and denominator too, for example:

```
flatness 0.65 / 1.00 (higher is better; 6.5 of 10 scored weakness checks)
```

`SKIPPED`, `WAIVED` and `INFO` checks are left out of the denominator, so the
number is a rate rather than a raw count.  It is deliberately a summary of
detectable faults, not a claim about how the melody sounds.

Preserve checks are reported separately and are **not** part of the flatness
number.  A `FAIL` there means the melody (or the revision) breaks a hard
constraint, so a score can have high flatness and still fail preserve.

Exit codes:

* `analyze`: `0` when no check at the chosen `--fail-on` level fires (default
  `fail`), `1` when one does, `2` on a usage, path or parse error (even if other files in the
  batch were analysed).
* `compare`: `0` when the preserve invariants hold and the revision did not
  regress, `1` when it is invalid or regressed, `2` on a usage or parse error.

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

* **singable range** — overall range; warn above 18 semitones, fail above 24.
  When the range is very wide, the report tells the generator to lower the peak
  instead of climbing further.
* **chorus sits above verse** — mean pitch difference; pass ≥ +2 semitones,
  warn ≥ +1, waived when the range is already very wide.
* **chorus at least as busy as verse** — notes per beat of sung time; pass
  ratio ≥ 1.0, warn ≥ 0.90.

### Phrasing (`phrasing`)

* **phrases lead in** — share of lines whose first note is exactly on a bar
  downbeat; warn at ≥ 80%.  Starts up to one beat before the next downbeat
  count as pickups.

### Preserve (`preserve`)

* **target scale conformity** — pass ≥ 95%, warn ≥ 90%.
* **characteristic scale notes** — the degree that defines the mode must appear
  (for example E♭ in D phrygian, B♭ in D aeolian).
* **rests only at line ends** — no rest of ≥ 0.5 beat inside a line; warn when
  > 5% of lines have one, fail when > 25%.
* **phrases short enough to breathe** — warn above 8 seconds or 24 notes, fail
  above 10 seconds or 30 notes.
* **breathing room between lines** — a gap of < 0.25 beat between lines; fail
  when > 25% of gaps are tight.
* **notes per syllable** — `SKIPPED` without lyrics.  Compare mode checks the
  same constraint through the note count per line.

## Compare mode

```bash
python -m melody_audit compare before.abc after.abc
python -m melody_audit compare before.abc after.abc --json
```

Compare mode runs the full report on both versions and adds preserve
invariants:

* the same number of notes in total and in every line,
* the same number of lines,
* the same target scale (and no drop in scale coverage),
* the same section structure,
* the same key signature and tempo (warn-only).

The revision is analysed with the **original's** line boundaries, so holding a
final note into the closing rest cannot silently merge two lines and make the
revision look better.  If the note count changed, the revision is segmented on
its own and the mismatch is reported.

The comparison fails (`exit 1`) when an invariant breaks or when a constraint
that passed before now fails.  A pre-existing constraint failure is reported
but does not make the revision invalid.  Use `--allow-regression` when you only
want the invariants to gate the exit code.

## Calibration

`calibrate.py` prints the raw metrics for a set of files, either as an aligned
table or as CSV:

```bash
python calibrate.py samples/selected_scores
python calibrate.py samples/ --csv > metrics.csv
```

The thresholds in `config.yaml` were chosen to separate the five bundled
samples, which show a clear ordering:

| Score | Flatness (higher is better) | Main findings |
|---|---|---|
| `score_2039129288` | 0.65 | mixed rhythm, but weak line endings, no recurring idea, inner rests |
| `score_323232323` | 0.55 | mixed rhythm, weak line endings, no recurring idea |
| `score_99988988999` | 0.55 | inner rests in 23/24 lines, weak line endings, no recurring idea |
| `score_33323432333` | 0.40 | 74% one note length, plain scale-run hook, 27-semitone range |
| `score_77898789877` | 0.30 | 77% one note length, no line-final holds, plain scale-run hook |

Use your own labelled set to move the bands into the gap between "good" and
"flat".  Do not treat the flatness score as an absolute grade: it is a pass
rate over the detectable checks, and a higher number means fewer of the
shortcomings in `melody_feedback_advice.md` are present.

## Limits

* It measures structural faults, not whether the melody sounds good.  Listen as
  well.
* Line segmentation is inferred.  `lines` and `--detail` make it auditable; if
  a score uses a different layout convention, switch `segmentation.mode`.
* Motif similarity is heuristic: "the same idea" has no hard definition.
* Stress alignment uses a metric proxy because the ABC files have no lyrics.
  With lyrics, the note/syllable constraint is enforced by compare mode's
  per-line note counts, not by real syllable stress.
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
    config.py         # defaults and YAML overrides
    analyze.py        # run all checks, flatness score
    paths.py          # path normalisation, directory/wildcard expansion
    compare.py        # revision invariants
    report.py         # console / Markdown / JSON
    cli.py            # argparse entry point
    checks/
      common.py       # Result type, bands, entropy, similarity
      rhythm.py
      motif.py
      contrast.py
      phrasing.py
      preserve.py
  tests/              # unittest suite
  samples/
    selected_scores/  # the five ABC scores used for calibration
  melody_feedback_advice.md
  calibrate.py
  config.yaml
```
