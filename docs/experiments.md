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

---

### 2026-11-28 — First audio-only evaluation on distorted dev clips

Change: first measured run. `sceneit evaluate` added; audio fingerprint as of
commit 4823eb4 (Wang 2003, exact offset voting, placeholder constants).
`CONFIDENCE_THRESHOLD = 0.005` unchanged (placeholder, not yet set from data).
Command: `.venv/bin/sceneit evaluate --split dev --seed 1234`
Seed: 1234
Data: real, split == dev. 7 indexed films, 2 negative films
(caminandes_llamigos, gertie_the_dinosaur). 387 queries: 315 positive
(270 audio-eligible, 45 the_immigrant clips counted as audio n = 0), 72 negative.
9 distortion types, 10 s clips. Per-query rows: `reports/2026-11-28_dev_queries.csv`.

Recall (audio path). Video and fused paths not built yet.

| distortion | n | audio recall [95% CI] | video | fused | mean \|start err\| (s) |
|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | n/a | n/a | 0.008 |
| crop916c | 30 | 1.000 [0.886–1.000] | n/a | n/a | 0.008 |
| crop916o | 30 | 1.000 [0.886–1.000] | n/a | n/a | 0.008 |
| grade | 30 | 1.000 [0.886–1.000] | n/a | n/a | 0.008 |
| resound | 30 | 0.000 [0.000–0.114] | n/a | n/a | n/a |
| speed125 | 30 | 0.000 [0.000–0.114] | n/a | n/a | n/a |
| speed125p | 30 | 0.300 [0.167–0.479] | n/a | n/a | 1.104 |
| **stacked:** crop916c+speed125p | 30 | 0.300 [0.167–0.479] | n/a | n/a | 1.104 |
| **stacked:** crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | n/a | n/a | n/a |
| all | 270 | 0.511 [0.452–0.570] | n/a | n/a | 0.151 |

Failure rates (audio path), same for every distortion row:

| distortion | wrong-film [95% CI] | n | false-accept [95% CI] | n |
|---|---|---|---|---|
| each single / stacked type | 0.000 [0.000–0.114] | 30 | 0.000 [0.000–0.324] | 8 |
| all | 0.000 [0.000–0.014] | 270 | 0.000 [0.000–0.051] | 72 |

Index: 236.0 MB (`data/audio_index.db`, 7 films). Query latency: median
292.8 ms per clip (decode + fingerprint + SQLite lookup), M1 8 GB.

Confidence spread (from the CSV, for the threshold step): negatives max 0.00124
(median 0.00068); wrong-film candidates on positives max 0.00118; correct
matches min 0.00578 (median 0.432).

Verdict: the audio slice is solid on edits that leave the soundtrack alone
(clean, both crops, grade): 30/30 each, start error one STFT hop (8 ms), no
wrong-film and no false accept. It cannot match anything with a replaced
soundtrack (resound, crop916o+grade+resound: 0/30), as expected; that is the
video path's job. Speed changes are the real weakness: tape-speed speed125
gets 0/30 (pitch shifts, so every frequency-bin hash changes), and
pitch-preserving speed125p gets 9/30 with 1.1 s start error, because offset
voting assumes 1× time. The 9 hits come from cosmos_laundromat, felix,
one_week and the_skeleton_dance; on each the crop variant hits the same clips
(crop does not touch audio). The threshold of 0.005 sits between negatives
(≤ 0.0013) and the weakest correct match (0.0058), but that margin is thin and
comes from 72 negatives only; false-accept's upper bound is still 5.1%
overall, 32% per row.
Does not show: anything about video or fusion; test-split numbers; whether
0.005 holds with more negatives.
Failures: resound 0/30, speed125 0/30, speed125p 21/30 missed. The weakest
correct match is only 1.16× the threshold.
