# Experiments

One entry per experiment, newest last. An experiment that is not logged here did
not happen (AGENTS.md).

Every entry has: date, what changed, the exact command, the seed, the metrics
table and a verdict. Tune on `split == dev` only; `test` numbers appear only at
milestones and are never used to choose anything.

## Metrics table format

One row per distortion type, and stacked distortions (`crop916+speed125`) get
their own rows, separate from the single distortions. Audio-only, video-only and
fused paths are three separate columns, never merged into one headline number.

Every proportion carries the number of queries it was computed from (`n`) and a
Wilson 95% interval. A proportion without `n` is not a result.

| distortion | path | n | recall | recall 95% CI | mean \|start err\| (s) | wrong-film | wrong-film 95% CI | index (MB) | query (ms) |
|---|---|---|---|---|---|---|---|---|---|
| — | — | — | — | — | — | — | — | — | — |

Any result produced on synthetic clips must be labelled
**"plumbing validation on synthetic data"** in its entry and is not evidence of
accuracy on real films.

---

## Format of an entry

```
### YYYY-MM-DD — short title

Change: what was different from the previous entry.
Command: the exact command, including --seed.
Seed: 1234
Data: synthetic / real, split == dev / test, number of films and clips.
Label: plumbing validation on synthetic data   (omit only for real footage)

<metrics table>

Verdict: what it demonstrates, and what it does not.
Failures: what broke, kept even when unflattering.
```
