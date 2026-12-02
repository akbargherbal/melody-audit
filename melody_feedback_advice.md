# Melody feedback: what the evidence supports

**Status: no melodic-quality feature has passed the Phase 4 acceptance test.**
The validation set (same lyrics, varied ratings, more than one generator) has not
been supplied yet, so `score_validated` is `false` and the `fit` number must not
be used as a target. This file therefore contains **no instruction to change a
melody for quality**. It lists only structural constraints the tool can check,
and it says plainly which old advice was withdrawn.

---

## Structural constraints (guards, not quality evidence)

These are invariants. They do not say a melody is good; they say a revision has
not broken something the lyrics or the key depend on.

| Instruction | Check | Why it is allowed |
|---|---|---|
| Keep the target scale and its characteristic notes. | `target scale conformity`, `characteristic scale notes` (`role=guard`) | A key/mode change is a structural change, not a taste judgement. |
| Keep the balance of notes to syllables. | `notes per syllable` (`role=guard`, compare mode) | The ABC has no lyrics, so compare mode enforces no lost notes/lines instead. |
| Do not lose notes or lines when revising. | compare invariant `no lost notes`, `no lost notes in a line`, `no lost lines` | Relative to the input; the liked scores themselves are not required to be tidy. |
| Do not add rests inside a line that were not there before. | compare invariant `no new inner rests` | Relative guard; liked scores do contain inner rests, so an absolute ban would be wrong. |
| Keep the same section structure, key and tempo. | compare invariants | Structural, not aesthetic. |

These guards are enforced by `melody_audit compare`; they are not part of the
`fit` number.

---

## Measured but not validated (do not optimise)

| Signal | Status | What it may mean |
|---|---|---|
| `fit_score` (repeat/step resemblance to the liked envelope) | **UNVALIDATED** | May measure resemblance to the liked set, or a generator fingerprint. It cannot rank two liked scores. |
| Downbeat starts, short mid-line rests, line-end rest/hold | info only | These separate the liked set from the weak set, but the mediocre set sits at the same extreme as the weak set, so they cannot grade quality. |
| Density, dominant length share, length entropy, leap ratio | info only | Directions are unstable across definitions or across the three tiers. |
| `flatness_score` | deprecated | Retained for one release; it counts only the one replicated check and is not a quality grade. |

The three-tier medians (liked / mediocre / weak) are a sanity check, not an
acceptance test. The held-out set is five scores and is confounded by generator.

---

## Advice withdrawn until validated

These instructions were in the old advice file. The liked scores themselves
contradict them, so they are removed:

- ~~Hold the final note of every line.~~ Liked line-final hold ranges from 0.07
  to 0.83; 16/16 liked scores fail the old absolute check.
- ~~Rests only at line ends.~~ 16/16 liked scores have inner rests of at least
  0.5 beat, and 16/16 have tight line-to-line gaps.
- ~~Start line 2 with the shape of line 1.~~ 15/16 liked scores fail that check.
- ~~Bring the opening shape back in later sections.~~ 13/16 liked scores fail
  that check.
- ~~Replace scale runs with a leaping motif.~~ 15/16 liked scores are only
  `WARN` and 1 is `FAIL`; the check does not distinguish quality.

They may return only if the Phase 4 acceptance test supports them.

---

## Suggested instruction for the generator

> Revise the melody without changing the target scale, its characteristic notes,
> the number of notes or lines, the section structure, key or tempo. Do not add
> rests inside a line that were not there before. Do not optimise the tool's
> `fit` number: it is unvalidated and may reward a generator fingerprint. Change
> note choices for musical reasons, then re-run `melody_audit compare` and check
> that every relative invariant still passes.

This instruction cites only guards and relative invariants. No quality feature
has passed validation, so no quality instruction is given.

---

## Limits

- Plain notation does not capture ornaments, timbre, phrasing or subtle pitch
  bends; listen as well as measure.
- The liked set is 16 scores from unrelated sources. Its envelope is wide, and a
  band cannot say what is better inside it.
- The weak set is two lyrics from one generator. It is a sanity check, not a
  fitting set.
- Only a same-lyric, varied-rating set with more than one generator can promote
  a melodic feature. Until then, the honest output is guards plus diagnostics,
  with no quality score.
