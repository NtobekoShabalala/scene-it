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

---

### 2026-11-28 — Video DCT-hash baseline alongside audio (experiment 2)

Change: added the video path:
- **Front end:** 72-px-high frames with aspect kept, replacing the 64×36 stretch.
- **Hash:** Zauner (2010) DCT perceptual hash per frame, flat frames skipped.
- **Crops:** 5 portrait 9:16 window hashes per index frame.
- **Index:** multi-index-hashing SQLite index (4 × 16-bit bands, probe radius 2).
- **Matching:** paired-bin offset voting.

Audio is unchanged. All constants are placeholders and nothing was tuned:
`HAMMING_MAX = 10`, `FLAT_VARIANCE_MAX = 25`, `WINDOW_COUNT = 5`,
`VIDEO_CONFIDENCE_THRESHOLD = 0.1`, `CONFIDENCE_THRESHOLD = 0.005`.

Commands:
- `.venv/bin/python scripts/build_video_index.py`
- `.venv/bin/sceneit evaluate --split dev --seed 1234`

Seed: 1234

Data: real, split == dev, same 387 queries as experiment 1. 315 positive and 72 negative. Audio n excludes the 45 the_immigrant clips. Video n includes them: every clip has video.

Per-query rows: `reports/2026-11-28_1832_dev_queries.csv`. The CSV now has one block of columns per path: `audio_*`, `video_*`.

Audio check: per clip, the audio film, start and confidence are identical to experiment 1 for 387/387 clips. The recall column and failure table are identical too. Only latency differs.

Recall. Fused is not built yet.

| distortion | audio n | audio recall [95% CI] | video n | video recall [95% CI] | fused |
|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | n/a |
| crop916c | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | n/a |
| crop916o | 30 | 1.000 [0.886–1.000] | 35 | 0.257 [0.142–0.421] | n/a |
| grade | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | n/a |
| resound | 30 | 0.000 [0.000–0.114] | 35 | 1.000 [0.901–1.000] | n/a |
| speed125 | 30 | 0.000 [0.000–0.114] | 35 | 1.000 [0.901–1.000] | n/a |
| speed125p | 30 | 0.300 [0.167–0.479] | 35 | 1.000 [0.901–1.000] | n/a |
| **stacked:** crop916c+speed125p | 30 | 0.300 [0.167–0.479] | 35 | 0.943 [0.814–0.984] | n/a |
| **stacked:** crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | 35 | 0.314 [0.186–0.480] | n/a |
| all | 270 | 0.511 [0.452–0.570] | 315 | 0.835 [0.790–0.872] | n/a |

Video failure rates and start error. Audio is unchanged from experiment 1.

| distortion | wrong-film [95% CI] (n) | false-accept [95% CI] (n) | mean \|start err\| (s) |
|---|---|---|---|
| clean | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.076 |
| crop916c | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.060 |
| crop916o | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 82.823 |
| grade | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.076 |
| resound | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.076 |
| speed125 | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.732 |
| speed125p | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.732 |
| **stacked:** crop916c+speed125p | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.891 |
| **stacked:** crop916o+grade+resound | 0.000 [0.000–0.099] (35) | 0.125 [0.022–0.471] (8) | 1.869 |
| all | 0.000 [0.000–0.012] (315) | 0.014 [0.002–0.075] (72) | 3.257 |

Cost on M1 8 GB:

| | audio | video |
|---|---|---|
| index size (MB) | 236.0 | 25.1 |
| median query latency (ms) | 373.2 | 284.6 |
| index build | (exp. 1) | 72.2 s wall, 125 MB peak RSS |

Audio latency was 292.8 ms in experiment 1; each clip is now also decoded for video, so the machine was busier.

Video index build: 28 488 frames and 167 187 hashes (full frames plus windows). 402 flat frames were skipped:

| film | frames | hashes | flat frames skipped | time (s) |
|---|---|---|---|---|
| big_buck_bunny | 3173 | 18877 | 23 | 17.1 |
| cosmos_laundromat | 3653 | 19397 | 229 | 16.8 |
| tears_of_steel | 3671 | 21572 | 60 | 5.0 |
| felix_busts_a_bubble | 2446 | 14543 | 20 | 3.2 |
| one_week | 6684 | 39838 | 40 | 7.5 |
| the_immigrant | 7205 | 43152 | 13 | 11.0 |
| the_skeleton_dance | 1656 | 9808 | 17 | 11.7 |

Confidence spread (from the CSV, for the threshold step), video path:

| query orientation | max negative | max wrong-film candidate | min correct (≥ 0.1) |
|---|---|---|---|
| landscape | 0.025 | none | 0.100 |
| portrait | 0.140 | 0.080 | 0.100 |

The median correct confidence is 0.918.

Verdict:

The video path covers what audio cannot. It gets 35/35 on resound, on speed125 and speed125p, and on every the_immigrant clip. Speed is not handled, yet speed clips still match on video. Their first frames line up with the source, and the paired-bin vote collects enough of them; the start error grows to about 0.7 s.

Centred 9:16 crops match 35/35 through the windows. Off-centre crops do not: 9/35 alone, and 11/35 stacked with grade and resound. The off-centre offsets in the manifest (e.g. x845 of 1920) mostly fall between two of the 5 windows, and a 40-px window shifted by half a window step shares too little with the crop.

Landscape queries are well separated: negatives reach 0.025, correct matches start at 0.100. Portrait queries are not. One negative reached 0.14 (caminandes_llamigos crop916o+grade+resound → one_week), which is the only false accept. Correct off-centre matches sit between 0.10 and 0.20, so a single threshold cannot separate portrait matches from noise.

Combined with audio, every distortion type now has at least one path above 0.3 recall. Fusion is still to be built.

Does not show: fusion; test-split numbers; whether more windows or a sliding window fixes off-centre crops; whether `HAMMING_MAX = 10` is a good radius.

Failures:
- crop916o video 26/35 missed; crop916o+grade+resound 24/35 missed.
- One video false accept (n = 72).
- **Start error on correct matches:** "correct" means right film only, and several off-centre matches had the right film at the wrong time. one_week_311.5s crop916o came back 743.9 s off at confidence 0.14, which is why that row's mean start error is 82.8 s.
- The weakest correct video match equals the threshold (0.100).

---

### 2026-11-28 — Definition change: located recall (experiment 2 re-scored)

**Definition change, not a result. No algorithm changed and nothing was queried again.**

Change: `sceneit evaluate` now reports two recalls per path.
- **Film recall** (the `results` table): unchanged. The right film, accepted, at any start.
- **Located recall** (new `located` table): film recall plus |start error| ≤ `START_TOLERANCE_S = 2.0` s.

Why 2.0 s: close enough to find the scene. It was chosen before looking at per-clip start errors (see docs/notes.md, Counting rules).

Other report changes:
- A `false_accept_by_orientation` table splits false accepts by landscape and portrait queries (portrait = clip width < height).
- Wrong-film, false-accept and mean start error are defined as before. Start error is still averaged over film-correct matches.

Command: `.venv/bin/python scripts/rescore_queries.py --csv reports/2026-11-28_1832_dev_queries.csv`

Seed: 1234 (of the original run)

Data: experiment 2's saved per-query CSV (video index `data/video_index.db`, 5 windows), split == dev, 387 queries.

Check: the re-scored `results`, `audio_failures` and `video_failures` tables are identical, line for line, to experiment 2's printed report.

Experiment 2 re-scored, located recall:

| distortion | audio n | audio located [95% CI] | video n | video located [95% CI] | video film recall (exp. 2) |
|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 |
| crop916c | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 |
| crop916o | 30 | 1.000 [0.886–1.000] | 35 | 0.229 [0.121–0.390] | 0.257 |
| grade | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 |
| resound | 30 | 0.000 [0.000–0.114] | 35 | 1.000 [0.901–1.000] | 1.000 |
| speed125 | 30 | 0.000 [0.000–0.114] | 35 | 1.000 [0.901–1.000] | 1.000 |
| speed125p | 30 | 0.300 [0.167–0.479] | 35 | 1.000 [0.901–1.000] | 1.000 |
| **stacked:** crop916c+speed125p | 30 | 0.300 [0.167–0.479] | 35 | 0.943 [0.814–0.984] | 0.943 |
| **stacked:** crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | 35 | 0.257 [0.142–0.421] | 0.314 |
| all | 270 | 0.511 [0.452–0.570] | 315 | 0.825 [0.780–0.863] | 0.835 |

Audio located recall equals audio film recall in every row.

Experiment 2 false accepts by query orientation:

| orientation | audio [95% CI] (n) | video [95% CI] (n) |
|---|---|---|
| landscape | 0.000 [0.000–0.088] (40) | 0.000 [0.000–0.088] (40) |
| portrait | 0.000 [0.000–0.107] (32) | 0.031 [0.006–0.157] (32) |

Verdict: the new rule only bites on off-centre crops. 3 of the 20 film-correct off-centre video matches (crop916o and the stacked type together) were more than 2 s off. Experiments 2 and 3 are compared under this definition from here on.

---

### 2026-11-28 — Dense portrait windows, stride 4 px (experiment 3)

Change (algorithm): `WINDOW_COUNT = 5` evenly spaced windows → `WINDOW_STRIDE_PX = 4`. That is one 40-px 9:16 window every 4 px on the 72-px frame, the last one flush right: 15–34 windows per frame depending on film width.

Everything else is unchanged from experiment 2:
- **Query code and thresholds:** `HAMMING_MAX = 10`, `FLAT_VARIANCE_MAX = 25`, `VIDEO_CONFIDENCE_THRESHOLD = 0.1`, `CONFIDENCE_THRESHOLD = 0.005`.
- **Counting:** located recall as defined in the entry above.

Nothing was tuned.

Commands:
- `.venv/bin/python scripts/build_video_index.py --db data/video_index_stride4.db`
- `.venv/bin/sceneit evaluate --split dev --seed 1234 --video-db data/video_index_stride4.db`

Seed: 1234

Index files:
- **Experiment 3** used `data/video_index_stride4.db` (new).
- **Experiment 2** used `data/video_index.db` (5 windows). It is kept unchanged, so both can be re-run.
- **Audio:** both used `data/audio_index.db`.

Data: real, split == dev, 387 queries (315 positive, 72 negative; 215 landscape, 172 portrait).

Per-query rows: `reports/2026-11-28_1911_dev_queries.csv`. This CSV adds a `portrait` column.

Audio check: per clip, the audio film, start and confidence are identical to experiment 2 for 387/387 clips, and therefore to experiment 1.

Video recall, experiment 2 (re-scored) → experiment 3. The audio column is unchanged (see experiment 1).

| distortion | n | film recall exp 2 | film recall exp 3 [95% CI] | located exp 2 | located exp 3 [95% CI] |
|---|---|---|---|---|---|
| clean | 35 | 1.000 | 1.000 [0.901–1.000] | 1.000 | 1.000 [0.901–1.000] |
| crop916c | 35 | 1.000 | 1.000 [0.901–1.000] | 1.000 | 1.000 [0.901–1.000] |
| crop916o | 35 | 0.257 | **1.000** [0.901–1.000] | 0.229 | **1.000** [0.901–1.000] |
| grade | 35 | 1.000 | 1.000 [0.901–1.000] | 1.000 | 1.000 [0.901–1.000] |
| resound | 35 | 1.000 | 1.000 [0.901–1.000] | 1.000 | 1.000 [0.901–1.000] |
| speed125 | 35 | 1.000 | 1.000 [0.901–1.000] | 1.000 | 1.000 [0.901–1.000] |
| speed125p | 35 | 1.000 | 1.000 [0.901–1.000] | 1.000 | 1.000 [0.901–1.000] |
| **stacked:** crop916c+speed125p | 35 | 0.943 | 0.943 [0.814–0.984] | 0.943 | **0.886** [0.740–0.955] |
| **stacked:** crop916o+grade+resound | 35 | 0.314 | **1.000** [0.901–1.000] | 0.257 | **1.000** [0.901–1.000] |
| all | 315 | 0.835 | 0.994 [0.977–0.998] | 0.825 | 0.987 [0.968–0.995] |

Audio, unchanged: film recall = located recall in every row, 0.511 [0.452–0.570] overall, n = 270. Fused: n/a.

Video failures, experiment 3:

| distortion | wrong-film [95% CI] (n) | false-accept [95% CI] (n) | mean \|start err\| (s), exp 2 → exp 3 |
|---|---|---|---|
| clean | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.076 → 0.076 |
| crop916c | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.060 → 0.092 |
| crop916o | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 82.823 → 0.074 |
| grade | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.076 → 0.076 |
| resound | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.076 → 0.076 |
| speed125 | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.732 → 0.732 |
| speed125p | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.732 → 0.732 |
| **stacked:** crop916c+speed125p | 0.000 [0.000–0.099] (35) | 0.000 [0.000–0.324] (8) | 0.891 → 3.663 |
| **stacked:** crop916o+grade+resound | 0.000 [0.000–0.099] (35) | 0.125 [0.022–0.471] (8) | 1.869 → 0.053 |
| all | 0.000 [0.000–0.012] (315) | 0.014 [0.002–0.075] (72) | 3.257 → 0.600 |

False accepts by query orientation (audio: 0 in every cell for both experiments):

| orientation | video exp 2 [95% CI] (n) | video exp 3 [95% CI] (n) |
|---|---|---|
| landscape | 0.000 [0.000–0.088] (40) | 0.000 [0.000–0.088] (40) |
| portrait | 0.031 [0.006–0.157] (32) | 0.031 [0.006–0.157] (32) |

Both experiments have one false accept, from the same clip: caminandes_llamigos_96.0s crop916o+grade+resound. In exp 2 it matched one_week at 0.14; in exp 3 it matches big_buck_bunny at 0.16.

Cost on M1 8 GB:

| | exp 2 | exp 3 |
|---|---|---|
| video index file | `data/video_index.db` | `data/video_index_stride4.db` |
| video hashes stored | 167 187 | 571 210 |
| video index size (MB) | 25.1 | 87.0 |
| video index build (s, wall) | 72.2 | 95.0 |
| build peak RSS (MB) | 125 | 126 |
| video query latency, median (ms), all | 284.6 | 727.7 |
| — landscape queries (n = 215) | 294.5 | 643.6 |
| — portrait queries (n = 172) | 282.8 | 800.2 |
| audio query latency, median (ms) | 373.2 | 366.6 |

Video confidence spread, experiment 3:

| query orientation | max negative | min correct (≥ 0.1) | median correct |
|---|---|---|---|
| landscape | 0.025 | 0.100 | 0.980 |
| portrait | 0.160 | 0.100 | 0.755 |

Verdict:

Dense windows fix off-centre crops. Video recall on crop916o goes from 9/35 to 35/35, and on crop916o+grade+resound from 11/35 to 35/35. Their start error falls from 82.8 s and 1.9 s to under 0.1 s. Overall video located recall rises from 0.825 to 0.987.

Wrong-film stays at 0/315. The video false-accept rate is unchanged at 1/72, and it is still portrait only.

The cost is a 3.5× larger video index (25 → 87 MB) and 2.6× slower video queries (285 → 728 ms median).

**Landscape queries slowed too**, although they only compare against the 28 086 full-frame hashes, which are identical in both indexes. Cause, checked with `EXPLAIN QUERY PLAN`: the band index `(band_no, band_value)` has no window information. A landscape query fetches every band match, now including 3.4× more window rows, and only then filters on `window_no`.

Does not show: whether a stride of 8 px keeps the recall at lower cost (stride not tuned); the test split; fusion.

Failures:
- **Two stacked crop916c+speed125p clips regressed from located to film-only.** felix_busts_a_bubble_402.7s now comes back 84.9 s off at confidence 0.275 (exp 2: 0.46 s at 0.700). the_skeleton_dance_30.0s now comes back 9.0 s off at 0.625 (exp 2: 1.0 s at 0.775). Sped-up clips spread their votes over many offsets, and the extra windows add near-duplicate matches at wrong offsets.
- **The portrait threshold still can't separate.** One negative reaches 0.16, while correct portrait matches start at 0.100.

---

### 2026-11-28 — Performance change: window flag in the band index

**Performance change, not an experiment result. Results are unchanged by construction and checked per clip.**

Change: `bands` gains `is_window` (0 = full frame, 1 = portrait window), and the band index becomes `(is_window, band_no, band_value)`. Before, it was `(band_no, band_value)` with `window_no` filtered after the join. A landscape lookup now never fetches window rows, and a portrait lookup never fetches full-frame rows.

`VIDEO_DB_PATH` is now `data/video_index_stride4.db`.

Index files:
- **Before the rebuild:** experiment 3's index `data/video_index_stride4.db` (with its `-wal`/`-shm` files) was **moved** to `data/video_index_stride4_exp3.db`. It was not deleted.
- **The new index** was built at `data/video_index_stride4.db`. It has the same hashes (571 210) in the new schema.
- **Old indexes are refused:** the current code refuses indexes without `is_window`. That covers experiment 2's `data/video_index.db` and the moved `_exp3` file. Re-running experiments 2–3 against them needs the code of those runs.

Commands:
- `.venv/bin/python scripts/build_video_index.py`
- `.venv/bin/sceneit evaluate --split dev --seed 1234`

Seed: 1234

Data: split == dev, 387 queries. Per-query rows: `reports/2026-11-28_2147_dev_queries.csv`. Compared against experiment 3's `reports/2026-11-28_1911_dev_queries.csv`.

Identity check:
- **Video:** per clip, film, start and confidence are identical for **387/387**.
- **Audio:** per clip, identical for 387/387.
- **Report tables:** every table (results, located, both failure tables, orientation) is identical to experiment 3's, line for line.

Before / after (M1 8 GB):

| | before (exp 3 index) | after (flagged index) |
|---|---|---|
| video query latency, median, all (n = 387) | 727.7 ms | 527.7 ms |
| — landscape queries (n = 215) | 643.6 ms | **177.8 ms** |
| — portrait queries (n = 172) | 800.2 ms | 806.0 ms |
| audio query latency, median | 366.6 ms | 363.5 ms |
| video hashes stored | 571 210 | 571 210 |
| video index size | 87.0 MB | 91.7 MB |
| video index build (wall) | 95.0 s | 110.3 s |
| build peak RSS | 126 MB | 137 MB |

Verdict: landscape queries are 3.6× faster. They are now faster than experiment 2 (294.5 ms), because they no longer see experiment 2's 5 window rows either. Portrait queries are unchanged: they still fetch all window rows, which is the intended set. The extra column costs 4.7 MB.

Single runs only: the build-time and portrait-latency differences are within run-to-run noise and are not claimed as changes.
