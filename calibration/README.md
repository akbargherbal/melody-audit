# Calibration evidence (v2)

This directory freezes the evidence the v2 plan was written against. Do not edit
the ABC files or the labels to make a metric look better; add a new, independent
set instead.

## Groups

| Directory | `tier` | Files | Independent units | Use |
|---|---|---|---|---|
| `liked/` | `liked` | 16 | 16 unrelated scores | Retire checks and define the reference envelope. |
| `weak/` | `weak` | 6 | about 2 lyrics, 1 generator | Sanity check only. Never fit weights on it. |
| `selected/good/` | `good` | 2 | 2 | Held-out direction check. |
| `selected/mediocre/` | `mediocre` | 3 | 3 | Held-out direction check. |

`selected/good/` is exactly `score_2039129288.abc` and `score_323232323.abc`.
The other three `selected_scores` are `mediocre`. This is the label the user
confirmed and the one the v1 report used.

## Why the weak set cannot set weights

`weak/a01`-`a03` are near-copies of one lyric and `weak/a04`-`a06` are near-copies
of a second lyric, all from one generator. The effective sample size is about
two, not six. A feature that separates these six perfectly is as likely to be a
generator fingerprint as a quality signal. Only the Phase 4 same-lyric rating set
can settle that.

## Labels

`labels.csv` uses:

```
file,tier,lyric_id,generator,rating,source,note
```

`rating` is blank for the 22 calibration scores because no numeric ratings were
supplied. Phase 4 uses a separate `validation/labels.csv` with numeric ratings.
`lyric_id` is a placeholder for the liked and selected files (each is treated as
its own lyric); it is meaningful for the weak near-copy groups.
