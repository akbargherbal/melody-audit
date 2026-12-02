# Phase 4 validation set

No rated same-lyric set has been supplied yet.  `labels.csv` is a header-only
template, so `python -m melody_audit validate validation/labels.csv` exits with
"no rated rows".  The acceptance gate therefore stays closed:
`score_validated: false` in every report.

## Collect

At least **4 lyrics x 6 runs** (24 scores), with a spread of ratings inside each
lyric.  Record ratings **before** running the tool and do not edit them
afterwards.  Use more than one generator; if everything shares one generator the
test cannot tell a quality signal from a generator fingerprint.

```
file,lyric_id,generator,rating
runs/lyric-a-gen1-run1.abc,lyric-a,gen1,8
runs/lyric-a-gen1-run2.abc,lyric-a,gen1,5
...
```

`file` is relative to this directory (or the current directory).  `rating` is
numeric (for example 1-10).  One lyric is held out; the criteria are applied to
the development lyrics and to the held-out lyric separately.

## Run

```bash
python -m melody_audit validate validation/labels.csv
python -m melody_audit validate validation/labels.csv --holdout lyric-d --json
```

The pass criteria are fixed in `criteria.json` and must not be edited after
seeing results.  A passing run writes `validation/last_run.json` with the data
hash, profile hash, code version, criteria hash and results.  The report's
`score_validated` flag flips only while that file matches the current profile,
code and criteria.

## What the test measures

Within each lyric, form pairs of runs whose ratings differ by at least 2.
Concordance is the share of pairs where the higher-rated run also has the higher
`fit_score`.  Pool across lyrics, bootstrap by resampling runs within lyric, and
permutation-test by shuffling ratings within lyric.  `fit_score` is a
resemblance-to-liked number, not a quality grade; this test is the only evidence
that can promote it.
