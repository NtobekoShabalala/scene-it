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

---

### 2026-11-28 — Line-fit voting with a speed search, both paths (experiment 4)

Change (algorithm, query side only, no index rebuild): both paths now vote with `sceneit/voting.py`. This replaces audio's single-offset histogram `max()` and video's `paired_winner`.
- **Speed search:** for each of 71 log-spaced speeds s (0.8015–1.4892, step ratio 1.008889, 1.0 exactly on the grid), each match votes for the bin of film_time − s × query_time.
- **Bins:** `OFFSET_BIN_S = 0.2`, rounded, and scored in adjacent pairs (distinct voters).
- **Tie-break:** most votes, then lowest film_id, then speed nearest 1.0, then lowest bin.
- **Refinement:** a least-squares line fit through the winning pair. It is kept only when its slope is inside the tied span of grid steps widened by one step each side. Otherwise the result falls back to the grid speed and the bin offset.
- **Not changed:** `START_TOLERANCE_S`, `HAMMING_MAX`, both confidence thresholds and every fingerprint constant. The confidence definitions are unchanged too, but audio's winning bin is now 0.4 s wide instead of 8 ms.

Grid around 1.25: 1.2476 (k = 25) and 1.2587 (k = 26). No constant was moved to hit 1.25.

Design change during the step (agreed with the user before the run):
- **Problem:** the guard "fit within the winning grid speed's neighbours" rejected a correct fit on a short synthetic clip. A 3.5 s clip at 1.15× ties on votes from 1.045 to 1.226, the tie-break picks 1.045, and the fit gave 1.142.
- **Fix:** the guard became the tied span.

Command: `.venv/bin/sceneit evaluate --split dev --seed 1234`
Seed: 1234
Index files:
- **Video:** `data/video_index_stride4.db`, the default (performance-change build).
- **Audio:** `data/audio_index.db`.

Both are unchanged.

Data: real, split == dev, 387 queries (315 positive, 72 negative; 215 landscape, 172 portrait).

Per-query rows:
- **Before** is `reports/2026-11-28_2147_dev_queries.csv`, the performance-change run with identical tables to experiment 3.
- **After** is `reports/2026-11-28_2226_dev_queries.csv`. It adds the `<path>_speed`, `<path>_fit`, `audio_tight_inliers` and `audio_query_hashes` columns.

Recall, before → after. n is per cell: audio n = 30 per row (270 for all; the_immigrant has no audio), video n = 35 (315 for all).

| distortion | audio film recall | audio located [95% CI] | video film recall | video located [95% CI] |
|---|---|---|---|---|
| clean | 1.000 → 1.000 | 1.000 → 1.000 [0.886–1.000] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| crop916c | 1.000 → 1.000 | 1.000 → 1.000 [0.886–1.000] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| crop916o | 1.000 → 1.000 | 1.000 → 1.000 [0.886–1.000] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| grade | 1.000 → 1.000 | 1.000 → 1.000 [0.886–1.000] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| resound | 0.000 → 0.000 | 0.000 → 0.000 [0.000–0.114] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| speed125 | 0.000 → 0.000 | 0.000 → 0.000 [0.000–0.114] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| speed125p | 0.300 → **1.000** | 0.300 → **1.000** [0.886–1.000] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| crop916c+speed125p | 0.300 → **1.000** | 0.300 → **1.000** [0.886–1.000] | 0.943 → **1.000** | 0.886 → **0.971** [0.855–0.995] |
| crop916o+grade+resound | 0.000 → 0.000 | 0.000 → 0.000 [0.000–0.114] | 1.000 → 1.000 | 1.000 → 1.000 [0.901–1.000] |
| all | 0.511 → **0.667** | 0.511 → **0.667** [0.608–0.720] | 0.994 → **1.000** | 0.987 → **0.997** [0.982–0.999] |

Mean |start error| (s) over film-correct queries, before → after, and mean |speed error| after. Speed is new, so there is no before. n for speed error = film-correct queries.

| distortion | audio start | video start | audio speed err (n) | video speed err (n) |
|---|---|---|---|---|
| clean | 0.008 → 0.041 | 0.076 → 0.112 | 0.0072 (30) | 0.0044 (35) |
| crop916c | 0.008 → 0.041 | 0.092 → 0.160 | 0.0072 (30) | 0.0142 (35) |
| crop916o | 0.008 → 0.041 | 0.074 → 0.124 | 0.0072 (30) | 0.0187 (35) |
| grade | 0.008 → 0.041 | 0.076 → 0.112 | 0.0072 (30) | 0.0046 (35) |
| resound | n/a | 0.076 → 0.112 | n/a (0) | 0.0044 (35) |
| speed125 | n/a | 0.732 → 0.216 | n/a (0) | 0.0713 (35) |
| speed125p | 1.104 → 0.034 | 0.732 → 0.216 | 0.0082 (30) | 0.0713 (35) |
| crop916c+speed125p | 1.104 → 0.034 | 3.663 → 2.585 | 0.0082 (30) | 0.0564 (35) |
| crop916o+grade+resound | n/a | 0.053 → 0.125 | n/a (0) | 0.0165 (35) |
| all | 0.151 → 0.039 | 0.600 → 0.418 | 0.0075 (180) | 0.0291 (315) |

Failure rates, before → after [95% CI after]:

| | audio | video |
|---|---|---|
| wrong-film, all (n = 270 / 315) | 0.000 → **0.015** [0.006–0.037] | 0.000 → 0.000 [0.000–0.012] |
| — resound (n = 30 / 35) | 0.000 → **0.100** [0.035–0.256] | 0.000 → 0.000 |
| — crop916o+grade+resound (n = 30 / 35) | 0.000 → **0.033** [0.006–0.167] | 0.000 → 0.000 |
| false-accept, all (n = 72) | 0.000 → **0.014** [0.002–0.075] | 0.014 → 0.014 [0.002–0.075] |
| — landscape (n = 40) | 0.000 → 0.025 [0.004–0.129] | 0.000 → 0.000 [0.000–0.088] |
| — portrait (n = 32) | 0.000 → 0.000 [0.000–0.107] | 0.031 → 0.031 [0.006–0.157] |

Highest confidence among negatives (`.venv/bin/python scripts/negative_confidence.py reports/2026-11-28_2147_dev_queries.csv reports/2026-11-28_2226_dev_queries.csv`):

| measure | n | before | after |
|---|---|---|---|
| audio, pair votes / hashes | 44 | 0.0012 | **0.0061** (threshold 0.005) |
| audio, tight inliers / hashes | 44 | n/a | 0.0003 |
| video, all | 72 | 0.160 | 0.180 |
| video, landscape | 40 | 0.025 | 0.025 |
| video, portrait | 32 | 0.160 | 0.180 |

Latency and size (single run; index files unchanged):

| | before | after |
|---|---|---|
| audio query latency, median (ms) | 363.5 | **1008.3** |
| video query latency, median (ms), all | 527.7 | 554.5 |
| — landscape (n = 215) | 177.8 | 192.1 |
| — portrait (n = 172) | 806.0 | 789.0 |
| audio / video index (MB) | 236.0 / 91.7 | 236.0 / 91.7 |

Fit outcomes (positives; `fit_rejected` totals over all queries: audio 103, video 28):
- **Video:** fitted on 35/35 of clean, grade, resound, speed125 and speed125p. Fits were rejected on 7/35 crop916c+speed125p, 2/35 crop916c, 2/35 crop916o and 2/35 crop916o+grade+resound.
- **Audio:** rejected on 9/30 for each of clean, crop916c, crop916o, grade, speed125p and crop916c+speed125p; 14/30 speed125; 15/35 resound; 7/35 crop916o+grade+resound.

Verdict:

Line fitting fixes the speed-up start problem on both paths. It also brings in false matches on audio at the unchanged threshold, and it makes audio 2.8× slower.
- **Audio speed125p is the surprise:** 9/30 → 30/30, located, with start error 1.104 → 0.034 s and median estimated speed 1.2498 (range 1.204–1.270). I expected little gain here, because the hash encodes the anchor–target time gap. Those gaps evidently survive pitch-preserving 1.25× often enough, once the votes are gathered on a line instead of spread over offsets. Audio speed125 (tape speed, pitch shifted) stays at 0/30, as expected.
- **Video crop916c+speed125p** goes from 31/35 to 34/35 located. the_skeleton_dance_30.0s is fixed (9.0 s → 0.06 s off). felix_busts_a_bubble_402.7s is still 84.1 s off: right film, wrong place, with a rejected fit at grid speed 0.876. Both video speed edits improve their start error, from 0.732 to 0.216 s.

Does not show: whether a narrower audio bin, a wider guard, or an iterated fit would remove the costs below (none tried); the test split; fusion.

Failures:
- **Audio false matches at the unchanged 0.005 threshold:**
  - Wrong-film appears: 4/270, all re-soundtracked clips, confidence 0.0050–0.0069.
  - One negative is accepted: gertie_the_dinosaur_30.0s_resound at 0.0061.
  - Cause: the winning audio bin pair is now 0.4 s (50 hops) wide instead of 1 hop, and it is searched at 71 speeds, so random hits add up.
  - Tight inliers (within 8 ms of the line) separate far better: the highest negative is 0.0003, against a median of 0.41 on correct clean clips. But see the next failure.
- **Audio rejects most of its correct clean fits:**
  - 9/30 clean clips report the grid speed and a bin-rounded start instead of the fit. That is why audio clean start error rose from 0.008 to 0.041 s and speed error is 0.0072.
  - Cause, checked on big_buck_bunny_218.4s_clean: the true matches fit inside one bin pair at several speeds near 1.0. A few random hits make k = 2 (1.018) win outright by votes, so there is no tie and the span is a single step. The correct fit (slope 1.000002, start 218.443 s) then falls outside (r¹, r³) and is rejected.
  - On a fallback, tight inliers can be 0 for a correct match (min 0.0 on clean), because a line off by up to 0.1 s has no hash within 8 ms.
- **Video speed is biased toward 1.0:**
  - speed125/speed125p video fits are all accepted, but their median is 1.195 (true 1.25), and the mean speed error is 0.071.
  - Likely cause, not yet checked: the fit only sees the matches inside the winning grid speed's 0.4 s pair, and near-duplicate neighbouring frames fill that band. A fit through a band cut along the grid line returns roughly the grid line's slope.
- **Unsped video starts got slightly worse:** 0.076 → 0.112 s on clean. This is still well within `START_TOLERANCE_S`.
- **Audio latency:** 363.5 → 1008.3 ms median, from 71 `np.unique` passes over thousands of matches per clip (about 4 400 in the winning pair alone on a clean clip).

---

### 2026-11-28 — Drift and range checks plus refit (experiment 4b)

Change (algorithm, `sceneit/voting.py`, query side only), against experiment 4.
- **Checks:** the tied-span guard is replaced by two checks on every fit:
  - drift: |slope − grid speed| × q_max ≤ 2 × `OFFSET_BIN_S`;
  - range: the slope lies in [`SPEED_MIN` / r, `SPEED_MAX` · r].
- **Refit:** after an accepted first fit, the line is refitted on the winning film's matches within `REFIT_RESIDUAL_S` = 0.2 s of it. Each refit is checked the same way against the original grid speed. The loop stops when the set stops changing, after `MAX_REFITS` = 3 (a safety stop, not tuned), or when a refit fails a check.
- **CSV:** the new `<path>_refits` column; the totals gain `refit_capped`.

Nothing else changed: same thresholds (0.005 / 0.1), `HAMMING_MAX`, `START_TOLERANCE_S` and index files (`data/audio_index.db`, `data/video_index_stride4.db`).

Command: `.venv/bin/sceneit evaluate --split dev --seed 1234`
Seed: 1234
Data: real, split == dev, 387 queries (315 positive, 72 negative).
Per-query rows:
- **Before:** `reports/2026-11-28_2226_dev_queries.csv` (experiment 4).
- **After:** `reports/2026-11-28_2250_dev_queries.csv`.

Recall and located recall are **identical** to experiment 4 on every row:
- audio all: 0.667 [0.608–0.720], n = 270;
- video film recall all: 1.000 [0.988–1.000], n = 315;
- video located all: 0.997 [0.982–0.999], n = 315.

Wrong-film and false-accept are also identical on both paths: audio wrong-film 4/270, audio false-accept 1/72, video wrong-film 0/315, video false-accept 1/72.

The three things this step was meant to fix:

| | before exp 4 | exp 4 | exp 4b |
|---|---|---|---|
| rejected fits, audio / video (all 387 queries) | — | 103 / 28 | **4 / 18** |
| audio clean start error, mean (s), n = 30 | 0.008 | 0.041 | **0.007** |
| audio clean speed error, mean, n = 30 | — | 0.0072 | **0.0000** |
| video speed on 1.25× clips, median (n = 70) | — | 1.195 | 1.204 |
| video speed error on speed125 / speed125p, mean (n = 35 each) | — | 0.0713 | 0.0651 |

On clean clips the audio start now agrees with the pre-experiment-4 start within 0.005 s on every clip.

Mean |start error| (s), exp 4 → 4b:

| distortion | audio | video |
|---|---|---|
| clean / crop916c / crop916o / grade | 0.041 → 0.007 | 0.112 → 0.113, 0.160 → 0.159, 0.124 → 0.121, 0.112 → 0.113 |
| speed125p | 0.034 → 0.008 | 0.216 → 0.201 |
| speed125 | n/a | 0.216 → 0.201 |
| crop916c+speed125p | 0.034 → 0.008 | 2.585 → 2.563 |
| crop916o+grade+resound | n/a | 0.125 → 0.129 |
| all | 0.039 → **0.007** (n = 180) | 0.418 → 0.412 (n = 315) |

Mean |speed error|, exp 4 → 4b. n = film-correct queries.

| distortion | audio (n) | video (n) |
|---|---|---|
| clean | 0.0072 → 0.0000 (30) | 0.0044 → 0.0046 (35) |
| crop916c | 0.0072 → 0.0000 (30) | 0.0142 → 0.0138 (35) |
| crop916o | 0.0072 → 0.0000 (30) | 0.0187 → 0.0194 (35) |
| speed125 | n/a (0) | 0.0713 → 0.0651 (35) |
| speed125p | 0.0082 → 0.0006 (30) | 0.0713 → 0.0651 (35) |
| crop916c+speed125p | 0.0082 → 0.0006 (30) | 0.0564 → 0.0502 (35) |
| all | 0.0075 → **0.0002** (180) | 0.0291 → 0.0272 (315) |

Fit outcomes and refits, over all 387 queries that returned a film:
- **Audio:** fitted 320 (refits 0: 40, 1: 170, 2: 51, 3 = cap: 59); rejected 4.
  - Caps: 11 negatives, 15 resound, 12 crop916o+grade+resound, 9 speed125 (matches that are mostly noise), and 6 each of speed125p and crop916c+speed125p.
- **Video:** fitted 315 (refits 0: 219, 1: 25, 2: 23, 3 = cap: 48); rejected 18 (16 of them negatives); few_times 23.
  - Caps: 15 speed125, 15 speed125p, 11 crop916c+speed125p.

Highest confidence among negatives (`scripts/negative_confidence.py <exp4 csv> <4b csv>`), exp 4 → 4b:

| measure | n | exp 4 | 4b |
|---|---|---|---|
| audio pair votes / hashes | 44 | 0.0061 | 0.0061 |
| audio tight inliers / hashes | 44 | 0.0003 | **0.0012** |
| video all / landscape / portrait | 72 / 40 / 32 | 0.180 / 0.025 / 0.180 | 0.180 / 0.025 / 0.180 |

Latency (single run; medians in ms), exp 4 → 4b:
- **Audio:** 1008.3 → 997.2.
- **Video:** 554.5 → 536.3 overall; landscape 192.1 → 186.1; portrait 789.0 → 793.3.

Verdict:

The new checks fix experiment 4's audio regression and leave recall and the failure rates unchanged.
- **Audio:** rejected fits fall from 103 to 4. Clean start error is back to 0.007 s, and audio speed error is now 0.0002 across all film-correct clips.
- **Video:** the refit improves speed estimates only slightly (median 1.195 → 1.204 on 1.25× clips). 30 of those 70 clips stop at the refit cap.

Does not show: whether more refits or a different `REFIT_RESIDUAL_S` would remove the video speed bias (neither is tuned); the test split.

Failures:
- **The video speed bias remains.** Mean error on speed125/speed125p is 0.065.
  - 14 of the 70 sped-up queries (7 source segments × 2 variants) report 0.998–1.138. Three of the segments start at 30.0 s (big_buck_bunny, tears_of_steel, one_week). The other four are cosmos_laundromat 265.6 s, the_immigrant 1248.6 s, and the_skeleton_dance 88.1 s and 262.3 s.
  - Likely cause, not checked: near-static footage, which matches equally well at any speed, so the tie-break toward 1.0 wins.
  - The other 56 have a median of 1.219: the band bias that the capped refit only partly removes.
- **Tight inliers on negatives rose:** 0.0003 → 0.0012. Refitting onto random matches lines them up a little better. That is still well under the 0.005 threshold, but it narrows the margin 4c will rely on.
- **Not fixed:** felix_busts_a_bubble_402.7s_crop916c+speed125p is still 84 s off. Its fit is now accepted at 0.849 with 0 refits, and it is still the wrong place in the right film.
- **Audio false matches are unchanged** (4 wrong-film, 1 false accept); 4c addresses the confidence.

---

### 2026-11-28 — Audio confidence from tight inliers (experiment 4c)

Change (confidence definition, audio only), against experiment 4b.
- **New definition:** audio confidence = tight inliers ÷ query hashes, where a tight inlier is a query hash with a match within one hop (8 ms, `TIGHT_INLIER_TOLERANCE_S`) of the final fitted line.
- **Before:** confidence was winning-pair votes ÷ query hashes. The pair votes are now written as `audio_pair_votes`.

Unchanged:
- the winner (still chosen by pair votes), the line, refits, video confidence;
- both thresholds (audio 0.005, video 0.1);
- `HAMMING_MAX`, `START_TOLERANCE_S`, the index files.

Nothing tuned.

Command: `.venv/bin/sceneit evaluate --split dev --seed 1234`
Seed: 1234
Data: real, split == dev, 387 queries (315 positive, 72 negative).
Per-query rows:
- **Before:** `reports/2026-11-28_2250_dev_queries.csv` (4b).
- **After:** `reports/2026-11-28_2306_dev_queries.csv`.

Checks on the CSVs:
- Every field except `audio_confidence` is identical to 4b on all 387 rows (film, start, speed, fit, refits, tight inliers, hashes, all video fields).
- `audio_confidence` = `audio_tight_inliers / audio_query_hashes` on every row.
- `audio_pair_votes / audio_query_hashes` equals 4b's `audio_confidence` on every row.

Recall and located recall are unchanged on every row:
- audio all: 0.667 [0.608–0.720], n = 270;
- video film recall all: 1.000 [0.988–1.000], n = 315;
- video located all: 0.997 [0.982–0.999], n = 315.

Video failure rates are unchanged.

Audio failures, 4b → 4c:

| | n | 4b | 4c [95% CI] |
|---|---|---|---|
| wrong-film, all | 270 | 0.015 (4) | **0.000** [0.000–0.014] |
| — resound | 30 | 0.100 (3) | 0.000 [0.000–0.114] |
| — crop916o+grade+resound | 30 | 0.033 (1) | 0.000 [0.000–0.114] |
| false-accept, all | 72 | 0.014 (1) | **0.000** [0.000–0.051] |
| — landscape | 40 | 0.025 | 0.000 [0.000–0.088] |
| — portrait | 32 | 0.000 | 0.000 [0.000–0.107] |

The 5 former false matches now score 0.00014–0.00035, against the threshold of 0.005.

Highest audio score where the answer is noise (`scripts/negative_confidence.py <4b csv> <4c csv>`):

| measure | n | 4b | 4c |
|---|---|---|---|
| negatives, pair votes / hashes | 44 | 0.0061 | 0.0061 (old score, kept for reference) |
| negatives, confidence (now tight / hashes) | 44 | 0.0061 | **0.0012** |
| wrong film returned for a positive, confidence | 78 | — | 0.0005 |

Lowest audio confidence among film-correct clips, per distortion, 4c. Accepted means confidence ≥ 0.005. "Fallback" counts film-correct clips whose line was not a least-squares fit (rejected or few_times).

| distortion | film-correct clips | accepted | lowest conf 4c | median conf 4c | lowest conf 4b (pair votes) | on a fallback line |
|---|---|---|---|---|---|---|
| clean | 30 | 30 | 0.2918 | 0.5157 | 0.2921 | 0 |
| crop916c | 30 | 30 | 0.2918 | 0.5157 | 0.2921 | 0 |
| crop916o | 30 | 30 | 0.2918 | 0.5157 | 0.2921 | 0 |
| grade | 30 | 30 | 0.2918 | 0.5157 | 0.2921 | 0 |
| speed125p | 30 | 30 | 0.0208 | 0.0359 | 0.0337 | 0 |
| crop916c+speed125p | 30 | 30 | 0.0208 | 0.0359 | 0.0337 | 0 |
| resound | 2 | 0 | 0.0000 | 0.0002 | 0.0040 | 0 |
| speed125 | 12 | 0 | 0.0000 | 0.0001 | 0.0018 | 1 |
| crop916o+grade+resound | 8 | 0 | 0.0000 | 0.0001 | 0.0016 | 0 |

The film-correct clips under resound, speed125 and crop916o+grade+resound are chance hits on the right film: none is accepted under either definition. Overall, 1 of 202 film-correct audio clips ended on a fallback line (felix_busts_a_bubble_123.2s_speed125, rejected, confidence 0). None of the 180 accepted correct clips did.

Latency (single run): audio median 997.2 → 1009.2 ms (no algorithm change on that path; the extra work is negligible). Video 536.3 → 544.2 ms (code unchanged).

Verdict:

Tight-inlier confidence removes every audio false match at the unchanged threshold, with no loss of recall.
- **Failures:** audio wrong-film goes from 4/270 to 0/270, and false-accept from 1/72 to 0/72.
- **Margin:** the weakest accepted correct clip scores 0.0208 (speed125p). The strongest noise scores 0.0012 (negatives) and 0.0005 (wrong film), so 0.005 sits between them with a factor of about 4 on each side.
- **Compared with experiment 1:** the pair-vote score never had this margin. Its negatives reached 0.0061, while the weakest correct clip in experiment 1 scored 0.0058.

Does not show: the threshold value itself (not tuned, still the experiment-1 placeholder); the test split; fusion.

Failures: none new. Audio speed125 (0/30) and the re-soundtracked distortions (0/30) remain out of reach for audio, as before.

---

### 2026-11-29 — Performance change: pruned vote counting

**Performance change, not an experiment result. Results are unchanged by construction and checked per clip.**

Change: `sceneit/voting.py` `_winner` no longer counts distinct voters for every bin pair at every speed.
- **Raw counts first:** at each grid speed, raw matches per (film, bin) come from one `np.bincount`, and raw pair counts are raw(k) + raw(k+1).
- **Exact counts only where needed:** a pair gets an exact distinct-voter count (the previous `np.unique` method) only if its raw count is ≥ the best exact count found so far.
- **Shared bar:** the best-so-far is shared across all 71 speeds, which are visited 0, −1, 1, −2, … At each speed, the pair with the most raw matches is counted exactly first, to lift the bar.
- **Same tie-break:** the choice keeps the key (−votes, film, |k|, bin, k).
- **Why results cannot change:** a raw count is never below the distinct count. So a skipped pair can neither win nor tie. Proof in `docs/notes.md` (Line-fit voting, pruned counting).
- **Fallback:** a speed whose cells exceed `MAX_COUNT_CELLS = 2**22` (a 32 MB memory cap) is counted exactly over every pair.
- **Oracle:** `tests/voting_oracle.py` keeps the old counting, for tests only. `tests/test_voting_pruned.py` checks the pruned `_winner` and `best_line` against it on 500 seeded random match sets. The sets include ties across films, speeds and bins, duplicate voters, single-film sets, and an isolated lowest bin that wins on pair start bin − 1. A second check runs with the fallback forced.

Commands:
- `.venv/bin/sceneit evaluate --split dev --seed 1234`
- `.venv/bin/python scripts/compare_query_csvs.py reports/2026-11-28_2306_dev_queries.csv reports/2026-11-29_0439_dev_queries.csv`
- `.venv/bin/python scripts/profile_audio_query.py --split dev --seed 1234`

Seed: 1234

Data: split == dev, 387 queries.
- Per-query rows: `reports/2026-11-29_0439_dev_queries.csv`, compared against experiment 4c's `reports/2026-11-28_2306_dev_queries.csv`.
- Profile: `reports/2026-11-29_0451_audio_profile.csv`, compared against `reports/2026-11-29_0020_audio_profile.csv`.

Identity check (`scripts/compare_query_csvs.py`: every column except `*_latency_ms`, compared as text):
- **identical: 387/387, differences: 0.**
- **Audio columns covered:** film, start_s, speed, fit, refits, confidence, tight_inliers, query_hashes, pair_votes.
- **Video columns covered:** film, start_s, speed, fit, refits, confidence. Video votes have no CSV column of their own, but confidence = votes ÷ hashable frames, so it covers them.
- **Profiler:** same_result 386/386.

Before / after (M1 8 GB, `sceneit evaluate`, one run each):

| | n | before (exp 4c) | after |
|---|---|---|---|
| audio query latency, median | 387 | 1009.2 ms | **435.0 ms** |
| audio query latency, p90 | 387 | 1545.3 ms | **684.7 ms** |
| video query latency, median | 387 | 544.2 ms | 579.5 ms |
| video query latency, p90 | 387 | 861.6 ms | 964.4 ms |

Audio profile (`scripts/profile_audio_query.py`, n = 323 clips with matches):

| | before | after |
|---|---|---|
| vote stage, median | 677.9 ms | **36.6 ms** |
| vote stage, p90 | 1060.0 ms | 56.8 ms |
| vote, ms per 1 000 matched rows | 10.14 | 0.43 |
| vote share of stage time | 67.4% | 11.1% |
| all stages, median | 1010.5 ms | 343.0 ms |
| `query_index`, median (second run per clip) | 984.2 ms | 337.5 ms |

After the change, lookup is the largest stage (171 ms, 50%), then decode (85 ms, 27%, of which about 70 ms is the `has_audio` ffprobe).

Verdict: voting is 18× faster, and the median audio query is 2.3× faster (1009 → 435 ms), back near its pre-experiment-4 level (364 ms). Results are identical on every clip.

Video:
- **Not a change from pruning:** the video rise (544 → 580 ms) is not attributed to pruning. On real video matches from 38 seeded dev clips (median 564 rows, one film), `_winner` takes 5.5 ms pruned against 4.4 ms unpruned, about +1 ms per query. The rest is within single-run noise and is not claimed as a change.
- **Why pruning gains nothing here:** video match sets are small, so the fixed cost of the raw-count arrays roughly equals the sorts it saves.

Unchecked:
- **Evaluate against the profiler:** evaluate's audio median (435 ms) is about 100 ms above the profiler's `query_index` median (338 ms). Before this change the gap was 25 ms.
  - Guess: in evaluate each clip's audio query runs cold, interleaved with the video query and its separate index. In the profiler, `query_index` is the second run on each clip.
  - The gap was hidden before because voting dominated.

### 2026-11-29 — Performance change: batched lookup and shared decode in step A (B1b-prep)

**Performance change, not an experiment result. Results are unchanged by construction and checked per clip.**

Change (prepares B1b, so the search and confirm passes reuse one decode):
- **Shared decode:** `fingerprint.decode_clip_audio` decodes a query clip once (one ffmpeg pass) into `ClipAudio` (chunks, samples, whole-clip peaks). `index.query_index` = decode, then `query_decoded`.
- **Step-A hashes from the shared peaks:** `fingerprint.clip_hashes`: `compute_hashes(peaks)` for a one-chunk clip (every clip ≤ `CHUNK_SECONDS` = 30 s). This equals `_hashes_from_chunks` on that chunk (unit test; B0 checked 90/90 real clips). A longer clip uses the chunked hashing itself.
- **Batched lookup:** `index._lookup_matches` is now `lookup_hash_rows` (each distinct hash once, `WHERE hash IN (…)` in batches of 999) plus `join_rows`. Each occurrence of a repeated query hash still gets its own copy of the rows with its own voter id.
  - A test with repeated hash values checks this against the old per-hash loop, as sets of (film, query time, film time, voter).
  - `speed_search.speed_matches` uses the same `join_rows`.
- **Why results cannot change:** voters, query times and film times are the same floats; only row order differs, and `best_line` never depends on row order (sorted film_ids, `np.unique` counting, lexsorted fit).

Commands:
- `caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`
- `.venv/bin/python scripts/compare_query_csvs.py reports/2026-11-29_0901_dev_queries.csv reports/2026-11-29_0922_dev_queries.csv`

Seed: 1234

Data: split == dev, 387 queries. Before: `reports/2026-11-29_0901_dev_queries.csv` (fresh run after B1a). After: `reports/2026-11-29_0922_dev_queries.csv`.

Identity check: **identical: 387/387, differences: 0** (every column except `*_latency_ms`).

Before / after (M1 8 GB, `sceneit evaluate`, one run each):

| | n | before | after |
|---|---|---|---|
| audio query latency, median | 387 | 410.3 ms | **312.4 ms** |
| audio query latency, p90 | 387 | 551.3 ms | **427.2 ms** |
| video query latency, median | 387 | 577.5 ms | 575.1 ms |
| video query latency, p90 | 387 | 902.4 ms | 931.4 ms |

Verdict: audio median −98 ms (−24%), p90 −124 ms; results identical on every clip. Video is unchanged within single-run noise (not touched).

Not changed: `scripts/profile_audio_query.py` still copies the old per-hash lookup loop for its staged timing, so its stages no longer mirror `query_index` (its `same_result` check still works). Proposed: update it later.

### 2026-11-29 — Speed confirm pass in the audio query (experiment 5, step B1b)

Change (`sceneit/audio_query.py`, see docs/notes.md, "Speed confirm"):
- **Every audio query:** step A, then the B1a tape search (`TAPE_STEP_PCT` = 0.42130 %, 150 speeds), then confirm the top `CONFIRM_COUNT` = 3 distinct candidates.
- **Pick:** same film within ±2 grid steps of a picked one is skipped; score-0 entries are skipped; a pick at exactly 1.0 (k = 0) is not confirmed.
- **Confirm:** resample by the candidate speed, hash in full, batched lookup, `best_line`. Overall speed = actual ratio × fitted slope; confidence = tight inliers / that pass's hashes.
- **Refine:** the best confirm once, if fitted and |slope − 1| > 0.13723 % / 2.
- **Final:** highest confidence of step A and the best confirm; a tie goes to A.
- **Thresholds:** unchanged (audio 0.005).
- **Index:** unchanged (236.0 MB).

Commands:
- `caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`
- `.venv/bin/python scripts/negative_confidence.py reports/2026-11-29_0922_dev_queries.csv reports/2026-11-29_0938_dev_queries.csv`
- `.venv/bin/python scripts/speed_confirm_report.py reports/2026-11-29_0922_dev_queries.csv reports/2026-11-29_0938_dev_queries.csv`
- `.venv/bin/python scripts/compare_query_csvs.py --common-columns reports/2026-11-29_0922_dev_queries.csv reports/2026-11-29_0938_dev_queries.csv`

Seed: 1234

Data: split == dev, 387 queries. Before: `reports/2026-11-29_0922_dev_queries.csv` (B1b-prep, step A only). After: `reports/2026-11-29_0938_dev_queries.csv`.

Audio film recall and located recall per distortion (n, Wilson 95 %). Video is unchanged and not shown.

| distortion | n | film before | film after | located before | located after |
|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 1.000 [0.886–1.000] | 1.000 | 1.000 |
| crop916c | 30 | 1.000 | 1.000 | 1.000 | 1.000 |
| crop916o | 30 | 1.000 | 1.000 | 1.000 | 1.000 |
| grade | 30 | 1.000 | 1.000 | 1.000 | 1.000 |
| resound | 30 | 0.000 [0.000–0.114] | 0.000 [0.000–0.114] | 0.000 | 0.000 |
| **speed125** | 30 | **0.000 [0.000–0.114]** | **1.000 [0.886–1.000]** | **0.000** | **1.000 [0.886–1.000]** |
| speed125p | 30 | 1.000 | 1.000 | 1.000 | 1.000 |
| crop916c+speed125p | 30 | 1.000 | 1.000 | 1.000 | 1.000 |
| crop916o+grade+resound | 30 | 0.000 | 0.000 | 0.000 | 0.000 |
| all | 270 | 0.667 [0.608–0.720] | **0.778 [0.724–0.823]** | 0.667 | 0.778 [0.724–0.823] |

Single distortions improve only on speed125. The stacked rows are unchanged (crop916c+speed125p is a stretch, which step A already handles; crop916o+grade+resound has replaced audio).

speed125 detail (n = 30, all located):
- **Speed error:** median 0.013 %, max 0.030 % (evaluate's speed table: 0.0002). Step A was 17.9 % off on the 12 clips where it found the film.
- **Start error:** median 0.001 s, max 0.023 s (evaluate: mean 0.007 s).
- **Winner:** route B on 30/30; search rank 1 on 29, rank 3 on 1 (`big_buck_bunny_124.2s`, B1a's weak clip).
- **Refine:** kept on 2. On `felix_busts_a_bubble_309.6s` the first confirm was already located (start 309.537, speed 1.25024) at confidence 0.046; the refine raised it to 0.658.
- **Confidence:** lowest correct 0.2219.

Failures (audio):
- **Wrong-film:** 0/270 before and after, 0.000 [0.000–0.014].
- **False-accept:** 0/72 before and after, 0.000 [0.000–0.051].
- **Highest negative confidence (tight):** 0.0012 before and after (n = 44); the highest B confirm on a negative is 0.0004.
- **Positives with replaced audio** (resound, in catalogue): highest final confidence 0.0009.
- **Caveat:** the audio negatives are caminandes plus resound clips only. gertie_the_dinosaur's own track is digital silence, so its non-resound clips give no hashes. False-accept evidence is thin.

Lowest audio confidence of a correct-film match (before → after): clean / crop916c / crop916o / grade 0.2918 → 0.3087 (one segment, see below); speed125p and crop916c+speed125p 0.0208 → 0.0208; speed125 none above 0 (12 film-correct at 0.0000) → 0.2219.

Changed clips (audio film, start or speed): **116/387**.
- **30:** speed125, miss → located.
- **4:** `cosmos_laundromat_383.3s` clean/crop916c/crop916o/grade, located → located.
  - B won at search rank 5 with refine kept: confidence 0.2918 → 0.3087, start 383.334 → 383.333, speed 0.99993 → 1.00002.
  - The candidate was near 1.0 and its refine resampled by a ratio just off 1/1. That gave 4 558 against A's 4 303 tight inliers on almost the same hash count (14 766 against 14 748).
- **82:** below-threshold guesses that changed but kept their outcome: misses stay misses, true rejects stay true rejects, ineligible (the_immigrant resound) stays ineligible.

Route and refine (`speed_confirm_report.py`):
- **B wins:** speed125 34/34 including its 4 negatives (30/30 in catalogue); clean, crop and grade 5/34 each (the 4 negatives + cosmos 383.3); resound 30/43 and crop916o+grade+resound 30/43 (all below threshold); speed125p 1/34.
- **Refine ran:** 33/34 clean clips and speed125p, 6/34 speed125. On clean clips the best confirm is usually a wrong-speed candidate whose fit leaves |slope − 1| large, so the refine runs on noise. It cost latency and changed only below-threshold guesses.
- **Refine kept and helped** (kept, the clip became located or its speed error fell): speed125 2, and 1 per clean variant (cosmos 383.3).
  - On speed125, both clips were already located before the refine; it mainly raised confidence: felix_216.4s 0.106 → 0.726, felix_309.6s 0.046 → 0.658.
  - Speed error: 0.008 % → 0.001 % and 0.019 % → 0.017 %.

Close calls (B won, or B ≥ 0.8 × A): 146 rows, almost all noise against noise (both confidences ≤ 0.001). The ones above the threshold:

| clip | route | A tight / hashes | A conf | B tight / hashes | B conf |
|---|---|---|---|---|---|
| speed125, 30 in-catalogue clips | B | 0–6 / 7 370–13 679 | ≤ 0.0005 | 3 430–8 999 / 10 011–16 794 | 0.222–0.726 |
| cosmos_383.3s clean (×4 variants) | B | 4 303 / 14 748 | 0.2918 | 4 558 / 14 766 | 0.3087 |
| 5 clean segments (×4 variants), e.g. big_buck_bunny_406.9s | A (tie) | 6 704 / 14 163 | 0.4733 | 6 704 / 14 163 | 0.4733 |

In the tie rows the refine resampled by exactly 1/1, so B reproduced A's pass and the tie went to A. On speed125 the resampled pass has about 1.28× A's hash count, but B's tight inliers are 600–9 000× A's, so the ratio difference does not decide anything.

Latency (M1 8 GB, `sceneit evaluate`, n = 387):

| | before | after | budget |
|---|---|---|---|
| audio median | 312.4 ms | **1260.6 ms** | ≤ 2 000 ms |
| audio p90 | 427.2 ms | **1687.9 ms** | ≤ 3 000 ms |
| audio max | 3354.0 ms | 3387.5 ms | (first, cold query) |

Within budget with 3 confirms, so the 2-confirm fallback was not run.

Verdict: the confirm pass solves tape speed for audio. speed125 audio goes from 0/30 to 30/30 located, with speed within 0.03 % and start within 0.023 s. Wrong-film and false-accept stay at 0, and the noise ceiling is unchanged (0.0012, against 0.2219 for the weakest speed125 match). Cost: 4× audio latency (312 → 1261 ms median), still within budget. Every other change is a below-threshold guess, except one clean segment whose already-located result moved by 1 ms.

Not tried: skipping the search when step A is already confident, and not refining a confirm that cannot beat A. Both would cut the latency on clean clips; proposed, not built.

---

### 2026-11-29 — Data change: more negative segments (step N, no algorithm change)

Change: negative films raised to as many 10 s segments as fit, up to
`N_SEGMENTS_NEGATIVE_MAX = 20` per film (`ingest.fill_segment_starts`).
- **Rules kept:** the same 30 s margins and credits rule.
- **Placement:** new segments go between and around the existing ones, which are
  unchanged. Each is added to the gap that keeps the most free spacing (a tie goes to
  the earlier gap) and spread evenly inside it, never closer than
  `MIN_SEGMENT_GAP_SECONDS = 1.0` to a neighbour. Deterministic, with no RNG.
- **Distortions:** every new segment gets all 8, through the unchanged
  `apply_distortions.py`, which uses the per-clip RNG.
- **Matcher:** unchanged.

Command:
`.venv/bin/python scripts/build_clips.py --add-negative-segments`;
`.venv/bin/python scripts/apply_distortions.py --seed 1234`;
`caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`;
`.venv/bin/python scripts/compare_query_csvs.py --common-rows reports/2026-11-29_0938_dev_queries.csv reports/2026-11-29_1013_dev_queries.csv`;
`.venv/bin/python scripts/negative_breakdown.py reports/2026-11-29_1013_dev_queries.csv --before reports/2026-11-29_0938_dev_queries.csv`
Seed: 1234
Data: real, split == dev, 7 indexed films and 2 negative films. Queries go from 387 to
558: 315 positives and 243 negatives (72 before). Test clips were made but not queried.

| film | split | segments before | after | new clips (9 per segment) |
|---|---|---|---|---|
| caminandes_llamigos | dev | 4 | 7 | 27 |
| gertie_the_dinosaur | dev | 4 | 20 | 144 |
| elephants_dream | test | 4 | 20 | 144 |
| le_squelette_joyeux | test | 2 | 2 (no room) | 0 |

Identity:
- **Manifest:** the old manifest is a byte-exact prefix of the new one (sha256 of the
  first 756 rows' bytes is unchanged).
- **Clips:** all 756 old clip files have the same sha256.
- **Results:** `compare_query_csvs.py --common-rows` gives `identical: 387/387` and
  `only_in_after: 171`.
- **Positive rows:** recall, located recall, wrong-film, start error and speed tables
  are unchanged from experiment 5.

False accepts per film and path (default thresholds: audio 0.005, video 0.1):

| film | path | n | false-accept [95% CI] | highest confidence |
|---|---|---|---|---|
| caminandes_llamigos | audio | 63 | 0.000 [0.000–0.057] | 0.0012 |
| caminandes_llamigos | video landscape | 35 | 0.000 [0.000–0.099] | 0.025 |
| caminandes_llamigos | video portrait | 28 | 0.036 [0.006–0.177] | 0.18 |
| gertie_the_dinosaur | audio | 180 | 0.000 [0.000–0.021] | 0.0013 |
| gertie_the_dinosaur | video landscape | 100 | 0.000 [0.000–0.037] | 0.020 |
| gertie_the_dinosaur | video portrait | 80 | 0.037 [0.013–0.105] | **0.36** |
| both | audio | 243 | 0.000 [0.000–0.016] | 0.0013 |
| both | video landscape | 135 | 0.000 [0.000–0.028] | 0.025 |
| both | video portrait | 108 | 0.037 [0.014–0.091] | **0.36** |

Before this change, the combined rows were:
- audio 0/72, highest 0.0012;
- video landscape 0/40, highest 0.025;
- video portrait 1/32, 0.031 [0.006–0.157], highest 0.18.

Portrait video false accepts (4/108):

| clip | film named | confidence |
|---|---|---|
| gertie_the_dinosaur_706.9s_crop916o_x313 | tears_of_steel | 0.36 |
| caminandes_llamigos_96.0s_crop916o+grade+resound (old) | felix_busts_a_bubble | 0.18 |
| gertie_the_dinosaur_749.2s_crop916c+speed125p | one_week | 0.175 |
| gertie_the_dinosaur_749.2s_crop916c | one_week | 0.14 |

**Caveat on the audio evidence:** the audio n above counts every eligible negative.
- **140 of gertie's 180 clips** have no hashes at all, because its own track is
  digital silence. They are true rejects that test nothing.
- **What audio was actually tested on:** 103 negatives with hashes. That is
  caminandes' own audio (63 clips, 7 segments) plus 40 gertie resound clips.
- **Replacement tracks:** the 54 negative resound clips (old and new) use 10 distinct
  tracks out of 11 in `data/audio/`. The old set used 8. ZISO - dont go is not used.

  | track | clips | of which old |
  |---|---|---|
  | WEARETHEGOOD_Scootie Wop - Live in the Moment | 8 | 2 |
  | dannyminus - SIGMA FUNK | 8 | 4 |
  | Dimitrix feat. Lulabi - Ive Been Thinkin | 7 | 1 |
  | Captain Joz - Gaga | 6 | 2 |
  | Eldar Kedem - Walking Around | 5 | 1 |
  | Skygaze - Kissing the Moon | 5 | 3 |
  | Duce Williams - Disco in NYC | 4 | 0 |
  | Semo - Fireflies | 4 | 0 |
  | Sunny Fruit - Waltz | 4 | 2 |
  | Out of Flux - NIGHTRIDER | 3 | 1 |

- **So:** audio false-accept evidence is only as wide as these 10 music tracks plus one
  film's own soundtrack (caminandes, 7 segments).

Index and latency are unchanged (no index change): audio 236.0 MB, video 91.7 MB.
Medians on this run: audio 1226 ms, video 536 ms.

Verdict: a data change only; every old result is the same, clip for clip.
- **Audio** is still clear on 3× the negatives: highest 0.0013, against the weakest
  correct 0.0208.
- **Landscape video** is still clear: highest 0.025.
- **Portrait video** is not. The highest negative doubles from 0.18 to 0.36, well
  above the weakest correct off-centre matches (from about 0.10), and 4/108 portrait negatives are false accepts
  at the 0.1 placeholder. Raw portrait confidence cannot be thresholded safely; this
  is what step F0 has to measure.

Failures: the audio negative set is still narrow (see the caveat). The test-split
negatives (elephants_dream 20, le_squelette_joyeux 2) are made but not queried.

---

### 2026-11-29 — Definition change: audio with no hashes counts as n = 0

Change: a clip whose audio gives no hashes at all is no longer counted on the audio
path. It is neither a miss nor a true reject; it is "not tested", like the_immigrant,
which has no audio track.
- **Scope:** every clip, in and out of the catalogue.
- **How it is detected:** the audio query ran (it has a latency) but returned no
  result (blank `audio_confidence`). A clip with hashes but no index hits has
  confidence 0.0 and still counts.
- **Code:** `evaluate.count_untested_audio`, applied both when querying and when
  reading a CSV back, so `scripts/rescore_queries.py` re-scores older CSVs with it.
  For CSVs from before step N there is a new `--csv-rows-only` flag. Totals gain
  `audio_no_hashes: positives=<a> negatives=<b>`.
- **Query results:** none change; only what evaluate counts.

Command: `.venv/bin/python scripts/rescore_queries.py --csv reports/2026-11-29_1013_dev_queries.csv`
(and `--csv reports/2026-11-29_0938_dev_queries.csv --csv-rows-only` for the pre-N run)
Seed: 1234
Data: real, split == dev, 558 queries (the step-N run). No clip re-queried.

Rows moving out of audio n (dev):

| distortion | in catalogue | negatives | source |
|---|---|---|---|
| clean, crop916c, crop916o, grade, speed125, speed125p, crop916c+speed125p | 0 each | 20 each (140 in all) | gertie_the_dinosaur (silent track) |
| resound, crop916o+grade+resound | 0 | 0 | (replacement audio has hashes) |

Test split: not counted. There is no test-split CSV yet, and the test split is not
queried before a milestone.

Audio false-accept (positives' recall and wrong-film rows are unchanged: 0 positives
move):

| | before (n) | after (n) |
|---|---|---|
| all, step-N run | 0.000 [0.000–0.016] n=243 | **0.000 [0.000–0.036] n=103** |
| landscape / portrait | n=135 / n=108 | 0.000 [0.000–0.065] n=55 / 0.000 [0.000–0.074] n=48 |
| per single non-resound distortion | n=27 | 0.000 [0.000–0.354] n=7 |
| resound, crop916o+grade+resound | n=27 | n=27 (unchanged) |
| all, pre-N run (0938) | 0.000 [0.000–0.051] n=72 | 0.000 [0.000–0.080] n=44 |

Verdict: the audio false-accept n now counts only clips the audio path actually
tested. On dev that is 103 negatives: caminandes' own audio on 63 clips and the
40 gertie resound clips. The wider interval (upper bound 0.036, was 0.016) is the
honest one.

---

### 2026-11-29 — Experiment 6: thresholds from dev noise and audio/video fusion

Change: the first fused answer, and the first thresholds set from data. The rule was
decided before any fusion result (docs/notes.md, Fusion; steps F0–F0c measured the
signals, F1 moved them into the matcher).
- **Evidence:**
  - audio: confidence;
  - landscape video: confidence;
  - portrait video: `other_films`.
- **Line validity** is required on both paths.
- **Thresholds** are 1.5 × the highest dev noise, written by
  `scripts/set_fusion_thresholds.py` into `sceneit/fusion_thresholds.py`. They replace
  the old placeholders (audio 0.005, video 0.1):

  | path | signal | highest noise (set by) | threshold |
  |---|---|---|---|
  | audio | confidence | 0.001313 (negative gertie_410.7s_resound → the_skeleton_dance; n = 373) | 0.0019695 |
  | landscape video | confidence | 0.040 (runner-up of the_immigrant_944.0s_clean → cosmos_laundromat; n = 310) | 0.06 |
  | portrait video | other_films | 0.150 (negative gertie_749.2s_crop916c+speed125p → one_week; n = 248) | 0.225 |

- **Fusion:**
  - one path clears → its answer;
  - both clear and agree → that film, with audio's start;
  - both clear and disagree → the larger score ÷ threshold;
  - neither clears → no match.
- **Per-path columns** use the same acceptance (threshold plus line validity), so
  audio, video and fused can be compared.
- **Query results are unchanged;** only the counting changed.

Command:
`.venv/bin/python scripts/set_fusion_thresholds.py --f0c-csv reports/2026-11-29_1318_f0c_signals.csv`;
`caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`
Seed: 1234
Data: real, split == dev: 7 indexed films, 2 negative films, 558 queries (315 positive,
243 negative). Audio n excludes no-hash clips (definition change). Per-query rows:
`reports/2026-11-29_1447_dev_queries.csv` (query results identical to F1's `reports/2026-11-29_1417_dev_queries.csv`, 558/558).

Recall (film; located is identical in every cell):

| distortion | audio n | audio | video n | video | fused n | fused |
|---|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| crop916c | 30 | 1.000 | 35 | 0.886 [0.740–0.955] | 35 | 1.000 [0.901–1.000] |
| crop916o | 30 | 1.000 | 35 | 0.943 [0.814–0.984] | 35 | 1.000 [0.901–1.000] |
| grade | 30 | 1.000 | 35 | 1.000 | 35 | 1.000 |
| resound | 30 | 0.000 [0.000–0.114] | 35 | 1.000 | 35 | 1.000 |
| speed125 | 30 | 1.000 | 35 | 1.000 | 35 | 1.000 |
| speed125p | 30 | 1.000 | 35 | 1.000 | 35 | 1.000 |
| crop916c+speed125p | 30 | 1.000 | 35 | 0.829 [0.673–0.919] | 35 | 1.000 [0.901–1.000] |
| crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | 35 | 0.886 [0.740–0.955] | 35 | **0.886 [0.740–0.955]** |
| all | 270 | 0.778 [0.724–0.823] | 315 | 0.949 [0.919–0.968] | 315 | **0.987 [0.968–0.995]** |

Failures, at the new thresholds:

| | audio | video | fused |
|---|---|---|---|
| wrong-film | 0/270 [0.000–0.014] | 0/315 [0.000–0.012] | 0/315 [0.000–0.012] |
| false-accept | 0/103 [0.000–0.036] | 0/243 [0.000–0.016] | 0/243 [0.000–0.016] |
| false-accept, landscape / portrait | 0/55 / 0/48 | 0/135 / 0/108 | 0/135 / 0/108 |
| mean start error (s) | 0.007 | 0.137 | 0.038 |

The named lists `false_accepts` and `wrong_films` are empty on every path.

Fusion branches (558 queries):

| branch | n |
|---|---|
| agree | 198 |
| video only | 101 |
| audio only | 12 |
| disagree (audio / video) | 0 / 0 |
| none | 247 (all 243 negatives + 4 positives) |

- **Audio only:** portrait crops where video fell below 0.225.
- **Video only:** re-soundtracked clips, the_immigrant (no audio track) and its
  variants.

There are no disagreement cases: no query had both paths clear on different answers.

The 4 fused misses are all crop916o+grade+resound. That is portrait with no audio
support, so video's `other_films` must clear 0.225 alone. All four have a valid line
on the right film:

| clip | other_films |
|---|---|
| big_buck_bunny_218.4s (x380) | 0.16 |
| tears_of_steel_490.4s (x311) | 0.18 |
| the_immigrant_944.0s (x280) | 0.22 |
| the_skeleton_dance_262.3s (x802) | 0.16 |

Before → after (experiment 5, placeholder thresholds and no validity rule):
- video false accepts 4/243 → 0/243, all of them portrait;
- video recall 1.000 → 0.949, from portrait crops below 0.225;
- fused did not exist → 0.987.

Index: audio 236.0 MB, video 91.7 MB, unchanged. Latency medians: audio 1179 ms, video 511 ms.
Fusion adds no measurable work: per-path query cost was unchanged in F1.

Verdict:
- **Fusion does what it was set up to do:**
  - recall 311/315 located with no wrong film and no false accept on dev, with a 1.5×
    margin over every dev noise sample;
  - every distortion with an audio or landscape-video path that works is at 35/35.
- **The remaining gap is portrait video on its own,** crop916o+grade+resound:
  - 31/35 at the margin threshold;
  - the four misses score 0.16–0.22, just below 0.225.
- **What this does not show:**
  - how the thresholds behave on unseen negatives: two dev negative films, and audio
    noise from 10 music tracks plus one soundtrack;
  - test-split numbers, which are kept for the milestone.

Failures:
- The thresholds are set on the same dev noise they are judged on. The 0/243 false
  accepts are guaranteed by construction, not evidence of generalisation; only the
  test split can say how well they generalise.
- Portrait-only recall on crop916o+grade+resound is 0.886.

---

### 2026-11-29 — Data change: three more negative films (no algorithm change)

Change: three public-domain (US) features added to the catalogue as negatives
(`in_catalogue = false`); nothing is indexed. This is your decision, made before
any result on these films. Sources and PD reasons are in docs/sources.md.

| film | split | duration (s) | story end (end credits) | segments | clips (9 per segment) |
|---|---|---|---|---|---|
| night_of_the_living_dead (1968) | dev | 5753.4 | 5649.0 | 20 | 180 |
| mclintock (1963) | dev | 7602.0 | 7586.0 | 20 | 180 |
| his_girl_friday (1940) | test | 5516.5 | 5480.0 | 20 | 180 (cut, not queried) |

- **One segment rule for every negative film** (`ingest.negative_segment_starts`):
  - first, the 4 evenly spaced starts of the original rule;
  - then `fill_segment_starts` up to `N_SEGMENTS_NEGATIVE_MAX = 20`;
  - the same 30 s margins, credits rule and 1.0 s guard band.

  A fresh build (`build_clips.py` on an empty manifest) and the incremental route
  (`--add-negative-segments`) now give the same starts. A test checks this, and on
  the real data the rule reproduces the manifest's starts for all 7 negative films.
  `--add-negative-segments` asserts that a film's existing starts follow the rule.
- **Distortions:** the unchanged `apply_distortions.py --seed 1234` gives the 8
  distorted versions per segment.
- **Manifest licence:** "public domain (US)" for the three films (`build_clips.LICENCES`).
  Every other film stays "unverified".
- **End credits:** read off frames sampled every 4 s before any result. The value is
  the last sampled frame before end-credit text or "The End".
- **Opening titles:** kept under the existing rule (30 s margin only); they are hard
  noise. One segment per film lands in them, the one at 30.0 s:
  - Night of the Living Dead: titles over driving footage to 160 s. Its 30–40 s
    segment is the title shot of the road with no text on screen.
  - McLintock: animated titles to 112 s.
  - His Girl Friday: title cards and foreword to 56 s.

  Their dev scores are low: audio ≤ 0.0004, video ≤ 0.04 (landscape confidence /
  portrait `other_films`).
- **Odd but kept:** Night of the Living Dead is a 4:3 picture in a 16:9 frame, with
  about 106 px of black bars each side (ffmpeg cropdetect). The bars were not removed.
  Its pixel shape is 1280:1281, negligible. McLintock is 1920×784 (2.45:1).

Command:
`.venv/bin/python scripts/build_clips.py --add-negative-segments`;
`.venv/bin/python scripts/apply_distortions.py --seed 1234`;
`caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`;
`.venv/bin/python scripts/compare_query_csvs.py --common-rows reports/2026-11-29_1447_dev_queries.csv reports/2026-11-29_1805_dev_queries.csv`
Seed: 1234
Data: real. Manifest 1 071 → 1 611 rows. Dev queries 558 → 918: 315 positives and
603 negatives (243 before).

Identity:
- **Manifest:** the old manifest is a byte-exact prefix of the new one (sha256 of the
  first 1 071 rows' bytes is unchanged).
- **Clips:** all 1 071 old clip files have the same sha256. No old negative film got
  a new segment.
- **Results:** `identical: 558/558`, `only_in_after: 360`.

At experiment 6's thresholds (audio 0.0019695, landscape 0.06, portrait 0.225), the
360 new negatives give 0 false accepts on every path and fused. Positive results
are unchanged.

Index: unchanged (audio 236.0 MB, video 91.7 MB). Latency medians on this run:
audio 1243 ms, video 465 ms (experiment 6: 1179 / 511).

Verdict: a data change only. Every old result is the same, clip for clip, and the
dev negatives are now 4 films and 603 clips.
- **Audio** is now tested on 463 negatives (was 103). Two films' own soundtracks
  (180 + 180 clips, all with hashes) are added, and all 11 replacement tracks are now
  used (ZISO - dont go: 5 clips).

---

### 2026-11-29 — Thresholds reset with the new negatives (experiment 6b)

Change: the same rule as experiment 6 (1.5 × the highest dev noise per path and
signal, invalid lines rejected), applied to the wider noise. The matcher is unchanged.
- **`scripts/set_fusion_thresholds.py`** now takes the noise from two sources:
  - each dev negative's own result, read from an evaluate CSV (`--queries-csv`).
    It is scored by `evaluate.judged_score`, the score fusion judges: audio
    confidence; video confidence or `other_films`, by orientation; 0 for no film or
    an invalid line. A path that never saw the clip (no hashes) gives no sample.
  - in-catalogue runner-ups (P1) from `reports/2026-11-29_1318_f0c_signals.csv`. These
    are unchanged, since the catalogue is unchanged.
- **Check of the new route:** run on experiment 6's CSV (`--csv-rows-only`, 558 rows),
  it reproduces experiment 6's values exactly: the same setting clips and n (103 /
  135 / 108 negatives).
- **`scripts/negative_breakdown.py`** gains `max_score`, the highest judged score.
  `max_confidence` stays the raw confidence.

Command:
`.venv/bin/python scripts/set_fusion_thresholds.py --queries-csv reports/2026-11-29_1805_dev_queries.csv --f0c-csv reports/2026-11-29_1318_f0c_signals.csv`;
`.venv/bin/python scripts/rescore_queries.py --csv reports/2026-11-29_1805_dev_queries.csv`;
`.venv/bin/python scripts/negative_breakdown.py reports/2026-11-29_1805_dev_queries.csv --before reports/2026-11-29_1447_dev_queries.csv`
Seed: 1234
Data: real, split == dev, 918 queries (315 positive, 603 negative), re-scored
without re-querying.

Thresholds, old → new:

| path | signal | experiment 6 (set by) | 6b highest noise (set by) | n (negatives) | threshold |
|---|---|---|---|---|---|
| audio | confidence | 0.001313 (gertie_410.7s_resound → the_skeleton_dance) | **0.001435** (mclintock_7128.4s_speed125 → tears_of_steel) | 733 (463) | 0.0019695 → **0.0021525** |
| landscape video | confidence | 0.040 (runner-up of the_immigrant_944.0s_clean → cosmos_laundromat) | **0.050** (mclintock_1819.5s_speed125 → the_immigrant) | 510 (335) | 0.06 → **0.075** |
| portrait video | other_films | 0.150 (gertie_749.2s_crop916c+speed125p → one_week) | 0.150, same clip | 408 (268) | 0.225, unchanged |

- **Ties:** at landscape 0.050, mclintock_1819.5s_speed125 and _speed125p tie; the
  tie goes to the first by path. Every other version of that segment scores 0.04
  against the_immigrant. It is a scene that resembles the_immigrant on every
  version.
- **Next-highest new noise:**
  - audio: mclintock_6293.3s_speed125 0.001341;
  - portrait: mclintock_4623.1s_crop916o 0.14 → felix.
- **Old thresholds still held:** every new noise value was below experiment 6's
  threshold (audio 0.73×, landscape 0.83×, portrait 0.62×). The new noise used part
  of the 1.5 margin, never all of it.

Highest score per negative film (judged score; 0 false accepts in every cell at the
new thresholds):

| film | audio n | audio max | landscape n | landscape max | portrait n | portrait max (other_films) |
|---|---|---|---|---|---|---|
| caminandes_llamigos | 63 | 0.0012 | 35 | 0.025 | 28 | 0.06 |
| gertie_the_dinosaur | 40 | 0.0013 | 100 | 0.020 | 80 | 0.15 |
| mclintock | 180 | 0.0014 | 100 | 0.050 | 80 | 0.14 |
| night_of_the_living_dead | 180 | 0.0012 | 100 | 0.025 | 80 | 0.05 |
| all | 463 | 0.0014 | 335 | 0.050 | 268 | 0.15 |

Recall at the new thresholds (film; located is identical in every cell): every
cell is unchanged from experiment 6.

| distortion | audio n | audio | video n | video | fused n | fused |
|---|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| crop916c | 30 | 1.000 | 35 | 0.886 [0.740–0.955] | 35 | 1.000 [0.901–1.000] |
| crop916o | 30 | 1.000 | 35 | 0.943 [0.814–0.984] | 35 | 1.000 [0.901–1.000] |
| grade | 30 | 1.000 | 35 | 1.000 | 35 | 1.000 |
| resound | 30 | 0.000 [0.000–0.114] | 35 | 1.000 | 35 | 1.000 |
| speed125 | 30 | 1.000 | 35 | 1.000 | 35 | 1.000 |
| speed125p | 30 | 1.000 | 35 | 1.000 | 35 | 1.000 |
| crop916c+speed125p | 30 | 1.000 | 35 | 0.829 [0.673–0.919] | 35 | 1.000 [0.901–1.000] |
| crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | 35 | 0.886 [0.740–0.955] | 35 | 0.886 [0.740–0.955] |
| all | 270 | 0.778 [0.724–0.823] | 315 | 0.949 [0.919–0.968] | 315 | 0.987 [0.968–0.995] |

Failures:

| | audio | video | fused |
|---|---|---|---|
| wrong-film | 0/270 [0.000–0.014] | 0/315 [0.000–0.012] | 0/315 [0.000–0.012] |
| false-accept | 0/463 [0.000–0.008] | 0/603 [0.000–0.006] | 0/603 [0.000–0.006] |
| false-accept, landscape / portrait | 0/255 / 0/208 | 0/335 / 0/268 | 0/335 / 0/268 |
| mean start error (s) | 0.007 | 0.137 | 0.038 |

- **Named lists:** `false_accepts`, `wrong_films` and `fused_disagreements` are empty.
- **Branches:** agree 198, video only 101, audio only 12, disagree 0 / 0, none 607
  (all 603 negatives plus the same 4 positives).
- **Margin left to correct matches:** the weakest correct accepts are audio 0.0208
  and landscape 0.275 (experiment 6). They sit 9.7× and 3.7× above the new
  thresholds.

What changed against experiment 6:
- audio and landscape thresholds rose (×1.09, ×1.25); portrait is unchanged;
- no query changed branch or outcome;
- false-accept n: audio 103 → 463, video 243 → 603.

Verdict:
- **The rule holds on twice as many negative films:** 0/603 false accepts, and no
  positive lost.
- **This is still not evidence of generalisation.** As in experiment 6, the
  thresholds are set on the noise they are judged on, so 0 false accepts is by
  construction. What is new is that two unseen films (night_of_the_living_dead,
  mclintock) stayed below experiment 6's thresholds before the reset.
- **The rule raised the audio and landscape thresholds** because of mclintock, a
  sound film whose speed125 clips scored the highest audio noise.

Failures: the 4 portrait-only crop916o+grade+resound misses (other_films 0.16–0.22)
are unchanged. Test-split negatives (elephants_dream, le_squelette_joyeux,
his_girl_friday) are cut, not queried.

### 2026-11-29 — Performance change: film durations stored in the indexes (step F3a)

**Performance change, not an experiment result. Results are unchanged by construction and checked per clip.**

Change:
- **Durations in each index:** a new table `films(film_id TEXT PRIMARY KEY, duration_s REAL)`
  in `data/audio_index.db` and `data/video_index_stride4.db` (`sceneit/film_durations.py`,
  part of both index schemas).
  - `index.build_film_index` and `video_index.build_film_video_index` store
    `ingest.film_duration(path)` (ffprobe of the raw film, the same value as before)
    before indexing. The audio index stores the_immigrant too (no hashes).
  - Line validity (`audio_query.with_line_validity`, `video_index.result_from_lookup`)
    reads `film_seconds(conn, film_id)` from the queried index. A missing film raises
    `MissingDurationError`.
  - `ingest.indexed_film_seconds` (ffprobe of data/raw/ at query time, cached per
    process) is deleted.
- **Migration** of the existing indexes, without rebuilding them:
  `scripts/add_film_durations.py`. It backs each index up with SQLite's backup API
  into `data/backup/`, checks every table's row count against the index, and only
  then adds the table.
  - Backups: `data/backup/audio_index_2026-11-29_213222.db` (hashes 5 659 771) and
    `data/backup/video_index_stride4_2026-11-29_213222.db` (hashes 571 210, bands
    2 284 840). Both counts match the index.
  - Restore: copy the backup over the index, or run `DROP TABLE films`.
  - Stored (s): big_buck_bunny 634.6, cosmos_laundromat 730.615873,
    felix_busts_a_bubble 489.330721, one_week 1336.76, tears_of_steel 734.25,
    the_immigrant 1440.972867, the_skeleton_dance 331.289292.
- **Why results cannot change:** the same ffprobe float goes through SQLite REAL
  (an IEEE double), so the round trip is exact.

Commands:
- `caffeinate -i .venv/bin/python scripts/add_film_durations.py --db data/audio_index.db --db data/video_index_stride4.db`
- `caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`
- `.venv/bin/python scripts/compare_query_csvs.py reports/2026-11-29_1805_dev_queries.csv reports/2026-11-29_2133_dev_queries.csv`

Seed: 1234

Data: split == dev, 918 queries. Before: `reports/2026-11-29_1805_dev_queries.csv`
(experiment 6b). After: `reports/2026-11-29_2133_dev_queries.csv`.

Identity check: **identical: 918/918, differences: 0** (every column except `*_latency_ms`).

Before / after (M1 8 GB, `sceneit evaluate`, one run each):

| | n | before | after |
|---|---|---|---|
| audio query latency, median | 918 | 1242.6 ms | 1233.0 ms |
| audio query latency, p90 | 918 | 1584.3 ms | 1578.3 ms |
| video query latency, median | 918 | 465.2 ms | 454.8 ms |
| video query latency, p90 | 918 | 867.2 ms | 854.4 ms |

Also checked: one audio and one video query, with `film_duration` and
`raw_film_path` patched to raise, run to the end. So the query path does not touch
data/raw/.

Verdict:
- **Results are identical on every clip.**
- **A query no longer needs data/raw/.**
- **The latency change is within single-run noise.** The old cache probed each film
  only once per process, so the saving in a long evaluate is about 7 ffprobes. The
  gain is for single `sceneit query` runs (about 1 ffprobe per path per run) and
  for the independence from the raw films.

Not changed: evaluate still runs ffprobe on evaluation-only facts:
`source_has_audio` on the raw films (once per film), and `has_video` / `video_size`
on the clips.

### 2026-11-29 — Performance change: no ffprobe before the audio decode (step F3b)

**Performance change, not an experiment result. Results are unchanged by construction and checked per clip.**

Change: `media.audio_chunks` no longer calls `has_audio` (an ffprobe, about 70 ms
in the profile) before starting ffmpeg.
- The ffmpeg command is unchanged (`-map a:0`, mono, 16 kHz, f32le), and
  `tests/test_pipeline_identity.py` passes.
- With no audio stream, `-map a:0` matches nothing and ffmpeg exits non-zero with
  no output. Only then does the code call `has_audio`:
  - no audio stream: it yields nothing ("no audio", as before);
  - otherwise: it raises the decode error, as before.
- **Why results cannot change:**
  - a file with audio gets the same ffmpeg process and the same bytes;
  - a file without audio still yields nothing;
  - a broken file still raises.
- **Tests:**
  - a file with audio decodes with 0 ffprobe calls;
  - a no-audio file yields nothing after exactly 1 ffprobe;
  - `decode_clip_audio` returns None for it;
  - corrupt and missing files still raise.

Commands:
- `caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`
- `.venv/bin/python scripts/compare_query_csvs.py reports/2026-11-29_1805_dev_queries.csv reports/2026-11-29_2203_dev_queries.csv`
- `.venv/bin/python scripts/compare_query_csvs.py reports/2026-11-29_2133_dev_queries.csv reports/2026-11-29_2203_dev_queries.csv`

Seed: 1234

Data: split == dev, 918 queries.
- Before: `reports/2026-11-29_2133_dev_queries.csv` (F3a).
- After: `reports/2026-11-29_2203_dev_queries.csv`.

Identity check: **identical: 918/918, differences: 0**, against both F3a and
experiment 6b (`reports/2026-11-29_1805_dev_queries.csv`).

Before / after (M1 8 GB, `sceneit evaluate`, one run each):

| audio query latency | n | before (F3a) | after |
|---|---|---|---|
| all clips, median | 918 | 1233.0 ms | **1197.8 ms** |
| all clips, p90 | 918 | 1578.3 ms | **1530.8 ms** |
| clips with an audio stream, median | 883 | 1243.4 ms | **1205.2 ms** |
| the_immigrant clips, no audio stream, median | 35 | 34.6 ms | 71.7 ms |

Video median 454.8 → 449.9 ms and p90 854.4 → 856.5 ms. Video was not touched, so
this is noise.

Verdict:
- **Results are identical on every clip.**
- **Audio median −35 ms** (−38 ms on clips with audio). That is about half the
  profile's 70 ms estimate, from single runs; part of the gap may be noise.
- **The 35 no-audio clips are 37 ms slower.** They now pay for a failed ffmpeg start
  and then the probe. That trade was chosen in the plan: it is the rare case.

### 2026-11-29 — Experiment 6c: audio cascade, skip step B when step A is accepted (step F3c)

Change: in `audio_query.query_decoded_with_speed`, step A gets its line validity
first.
- **Cascade:** if step A clears the audio rule fusion applies
  (`fusion.PathAnswer.clears`: a film, a valid line, confidence ≥ the run's audio
  threshold, 0.0021525), it is returned at once. The route is `cascade`, and the
  search, confirms and refine are skipped.
- **Plumbing:** the threshold is passed from `--threshold` through
  `evaluate.run_queries` and `sceneit query`.
- **Turning it off:** `accept_threshold=None`. `measure_fusion_signals.py` uses it,
  so F0's signals stay those of the full query.
- **New `scripts/compare_decisions.py`:**
  - per clip and path (audio, video, fused): eligible, accepted, film, outcome and
    fused branch;
  - every audio start, speed or confidence change;
  - cascade skips per distortion;
  - latency median and p90.

  It re-judges both CSVs with the same thresholds.
- See docs/notes.md (Speed confirm, Cascade).

Commands:
- `caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`
- `caffeinate -i .venv/bin/python scripts/compare_decisions.py reports/2026-11-29_1805_dev_queries.csv reports/2026-11-29_2234_dev_queries.csv`

Seed: 1234

Data: split == dev, 918 queries.
- Before: `reports/2026-11-29_1805_dev_queries.csv` (experiment 6b).
- After: `reports/2026-11-29_2234_dev_queries.csv`. This run also includes F3a and
  F3b, which changed no result.

**Decisions: identical_decisions 918/918, decision_differences 0** (audio, video and
fused). Every recall, wrong-film and false-accept cell is unchanged:

| path | recall | wrong-film | false-accept |
|---|---|---|---|
| audio | 0.778 [0.724–0.823] n = 270 | 0/270 | 0/463 |
| video | 0.949 [0.919–0.968] n = 315 | 0/315 | 0/603 |
| fused | 0.987 [0.968–0.995] n = 315 | 0/315 | 0/603 |

Audio values changed on 4 clips. All 4 were accepted by step A (route `cascade`),
so changes_outside_cascade is 0:

| clip | route before → after | start_s | speed | confidence |
|---|---|---|---|---|
| cosmos_laundromat_383.3s_clean | B → cascade | 383.333 → 383.334 | 1.00002 → 0.99993 | 0.308682 → 0.291768 |
| cosmos_laundromat_383.3s_crop916c | B → cascade | same | same | same |
| cosmos_laundromat_383.3s_crop916o_x499 | B → cascade | same | same | same |
| cosmos_laundromat_383.3s_grade | B → cascade | same | same | same |

The crop and grade variants keep the clean clip's audio, so all four are one case.
Before, a confirm (refined) scored slightly higher than step A on the right film,
0.6 ms away. Mean audio start error stays 0.007 s.

How often step B was skipped (audio-queried clips with hashes):

| distortion | n | skipped step B |
|---|---|---|
| clean | 77 | 30 |
| crop916c | 77 | 30 |
| crop916o | 77 | 30 |
| grade | 77 | 30 |
| resound | 102 | 0 |
| speed125 | 77 | 0 |
| speed125p | 77 | 30 |
| crop916c+speed125p | 77 | 30 |
| crop916o+grade+resound | 102 | 0 |
| all | 743 | 180 |

All 180 skipped clips are positives. That is every audio-accepted positive except
speed125: step A cannot fit tape speed, so those 30 still need step B. No negative
and no resound clip clears step A.

Latency (M1 8 GB, `sceneit evaluate`, one run each, ms):

| audio, clips | n | before median | before p90 | after median | after p90 |
|---|---|---|---|---|---|
| all | 918 | 1242.6 | 1584.3 | **1085.0** | **1544.5** |
| skipped step B | 180 | 1251.0 | 1447.5 | **284.2** | **390.8** |
| ran step B | 563 | 1323.1 | 1627.5 | 1282.0 | 1605.8 |
| no hashes or no audio | 175 | 92.6 | 96.5 | 58.7 | 70.6 |

| video | n | before median | before p90 | after median | after p90 |
|---|---|---|---|---|---|
| all | 918 | 465.2 | 867.2 | 462.0 | 860.0 |

- The "ran step B" and "no hashes" changes come from F3a/F3b and run noise, not the
  cascade.
- Video was not touched.

Verdict:
- **Kept: decisions are identical on every dev clip.**
- **The cascade makes accepted audio queries 4.4× faster** (median 1251 → 284 ms).
- **The overall audio median falls only 13%** (1243 → 1085 ms), and p90 barely
  moves. On dev, 563 of 743 audio queries (all negatives, resound, speed125 and
  weak positives) do not clear step A and still pay for step B.
- **A product query is mostly a positive**, so the overall dev median is a
  pessimistic number for real use.
- **Remaining cost:** step B on clips that are not accepted. Proposal, not built:
  measure the refine on noise (experiment 5 saw it run 33/34 times on clean
  clips).

Unchanged rule, new consequence: the audio query now depends on the audio
threshold. Re-scoring this CSV at another audio threshold is not the same as
re-querying; a threshold change needs a fresh evaluate (docs/notes.md, Cascade).

---

### 2026-11-29 — Milestone 1: test split, pre-registered

Written and committed before the test split is queried for the first time. The
run happens once. Nothing is tuned, changed or re-run because of its results;
problems it shows go under Next in docs/status.md, and the numbers are reported
as they come.

Code under test:
- `sceneit/` as of commit `14112fe` (experiment 6c), on branch `milestone-1`.
- This entry is committed together with `scripts/milestone_report.py` and
  `tests/test_milestone_report.py`, the analysis below.
- **Pre-run check**, done just before the run and recorded with the results:
  - `git status --short` is empty;
  - `git diff 14112fe HEAD -- sceneit` is empty;
  - `git diff --name-only 14112fe HEAD -- scripts tests` lists only
    `scripts/milestone_report.py` and `tests/test_milestone_report.py`.

Settings (unchanged from experiments 6b and 6c):
- thresholds, `sceneit/fusion_thresholds.py`: audio confidence 0.0021525,
  landscape video confidence 0.075, portrait video `other_films` 0.225
  (1.5 × the highest dev noise);
- fusion rule as in docs/notes.md (Fusion); line validity required on both paths;
- audio cascade on (step B skipped when step A clears the audio threshold);
- indexes: `data/audio_index.db`, `data/video_index_stride4.db`, as used for
  experiment 6c.

Command:
- `caffeinate -i .venv/bin/sceneit evaluate --split test --milestone --seed 1234`
- then, reading the CSV only:
  `.venv/bin/python scripts/milestone_report.py <test_csv> --split test --compare reports/2026-11-29_2234_dev_queries.csv`
  and `.venv/bin/python scripts/negative_breakdown.py <test_csv>`.

Seed: 1234

Data: real, split == test, 693 queries, never queried before (no test report
exists in `reports/`).

| | films | segments | clips |
|---|---|---|---|
| positives (in catalogue) | big_buck_bunny, cosmos_laundromat, felix_busts_a_bubble, one_week, tears_of_steel, the_immigrant, the_skeleton_dance | 5 per film, 35 | 315 |
| negatives | elephants_dream | 20 | 180 |
| | his_girl_friday | 20 | 180 |
| | le_squelette_joyeux | 2 | 18 |
| | all negatives | 42 | 378 |

- Every segment has 9 versions: clean, crop916c, crop916o, grade, resound,
  speed125, speed125p, crop916c+speed125p, crop916o+grade+resound. So each
  distortion has n = 35 positives and 42 negatives.
- the_immigrant has no audio track: audio positives n ≤ 270 (35 per distortion
  less 5), fewer if any clip gives no hashes. All three negative films have audio.
- None of the three negative films was ever queried or seen in tuning.

**Effective sample size of the negatives.** The 378 negative clips are 42
source segments from 3 films, 9 versions each. Versions of one segment share
its picture or sound, so they are not independent, and a Wilson interval over
378 clips is optimistic: 0/378 gives an upper bound of 0.010, while 0/42
segments gives 0.084. False accepts are therefore reported both per clip and
per segment (a segment counts once if any of its versions is accepted), per
path and per negative film. The per-segment interval is the one to read. Three
films is also a small sample of "unseen film" behaviour; le_squelette_joyeux
adds only 2 segments.

Expectations, stated from dev (experiments 6, 6b, 6c):
- fused recall about 0.98 (dev 0.987 [0.968–0.995], n = 315);
- misses mainly crop916o+grade+resound (portrait video with no audio support;
  dev 31/35);
- audio-only and video-only recall near dev (0.778 and 0.949), with resound and
  crop916o+grade+resound at audio 0 by design;
- 0 wrong films hoped for, on every path;
- 0 false accepts hoped for, but the thresholds were set on dev noise and all
  three test negatives are unseen films, so some false accepts are possible;
- median audio latency near dev (1085 ms), video near 462 ms.

Counted as a failure worth a note (each one gets a line under Next, no fix now):
- any wrong film, on any path or fused;
- any false accept, on any path or fused;
- fused recall below 0.95;
- median audio latency above 2 s.

Reported:
- everything `sceneit evaluate` prints;
- every false accept and wrong film by clip, with both paths' film, start,
  judged score and line validity;
- per negative film and path (audio, landscape video, portrait video, fused):
  false accepts per clip and per segment with Wilson 95% intervals, and the
  highest judged score;
- fused branch counts, positives and negatives apart;
- latency median and p90 per path, and audio by route (cascade, step B ran,
  not queried);
- dev and test recall side by side per distortion, audio / video / fused.

Analysis check on dev: `milestone_report.py` run on
`reports/2026-11-29_2234_dev_queries.csv --split dev --compare` the same CSV
reproduces experiments 6b and 6c: 0 failures; false accepts 0/463 audio,
0/603 fused, 0/67 segments; branches agree 198, video only 101, audio only 12,
disagree 0 / 0, none 4 + 603; audio latency median 1085.0 ms (p90 1544.5),
video 462.0 ms (p90 860.0); every recall cell as in experiment 6b. Output
saved to `reports/2026-11-29_milestone_report_dev.txt`.

#### Results (2026-11-29, run once; not tuned on)

Pre-run check (on `664d15c`, the pre-registration commit): `git status --short`
empty; `git diff 14112fe HEAD -- sceneit` empty; `git diff --name-only 14112fe
HEAD -- scripts tests` gives only `scripts/milestone_report.py` and
`tests/test_milestone_report.py`. Passed.

Run: `caffeinate -i .venv/bin/sceneit evaluate --split test --milestone --seed 1234`,
23:23–23:40 SAST, exit 0, 693 queries.
- evaluate stdout: `reports/2026-11-29_2323_test_evaluate.txt`;
- per-query rows: `reports/2026-11-29_2323_test_queries.csv` (693 rows);
- `.venv/bin/python scripts/milestone_report.py reports/2026-11-29_2323_test_queries.csv --split test --compare reports/2026-11-29_2234_dev_queries.csv`
  → `reports/2026-11-29_2323_test_milestone_report.txt`;
- `.venv/bin/python scripts/negative_breakdown.py reports/2026-11-29_2323_test_queries.csv`
  → `reports/2026-11-29_2323_test_negative_breakdown.txt`.

Recall, dev (experiment 6c) and test side by side. Film recall and located
recall are identical in every test cell (as on dev).

| distortion | audio n | audio dev | audio test | video n | video dev | video test | fused n | fused dev | fused test |
|---|---|---|---|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] |
| crop916c | 30 | 1.000 | 1.000 | 35 | 0.886 [0.740–0.955] | 0.943 [0.814–0.984] | 35 | 1.000 | 1.000 |
| crop916o | 30 | 1.000 | 1.000 | 35 | 0.943 [0.814–0.984] | 0.943 [0.814–0.984] | 35 | 1.000 | 1.000 |
| grade | 30 | 1.000 | 1.000 | 35 | 1.000 | 1.000 | 35 | 1.000 | 1.000 |
| resound | 30 | 0.000 [0.000–0.114] | 0.000 [0.000–0.114] | 35 | 1.000 | 1.000 | 35 | 1.000 | 1.000 |
| speed125 | 30 | 1.000 [0.886–1.000] | **0.933 [0.787–0.982]** | 35 | 1.000 | 1.000 | 35 | 1.000 | 1.000 |
| speed125p | 30 | 1.000 | 1.000 | 35 | 1.000 | 1.000 | 35 | 1.000 | 1.000 |
| crop916c+speed125p | 30 | 1.000 | 1.000 | 35 | 0.829 [0.673–0.919] | 0.971 [0.855–0.995] | 35 | 1.000 | 1.000 |
| crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | 0.000 [0.000–0.114] | 35 | 0.886 [0.740–0.955] | 0.943 [0.814–0.984] | 35 | 0.886 [0.740–0.955] | 0.943 [0.814–0.984] |
| all | 270 | 0.778 [0.724–0.823] | 0.770 [0.717–0.817] | 315 | 0.949 [0.919–0.968] | 0.978 [0.955–0.989] | 315 | 0.987 [0.968–0.995] | **0.994 [0.977–0.998]** |

Failures on test (per clip; per segment below):

| | audio | video | fused |
|---|---|---|---|
| wrong-film | 0/270 [0.000–0.014] | **2/315, 0.006 [0.002–0.023]** | 0/315 [0.000–0.012] |
| false-accept | 0/378 [0.000–0.010] | 0/378 [0.000–0.010] | 0/378 [0.000–0.010] |
| false-accept, landscape / portrait | 0/210 / 0/168 | 0/210 / 0/168 | 0/210 / 0/168 |
| mean start error (s) | 0.007 | 0.154 | 0.057 |

Every false accept and wrong film, with both paths (`film@start/judged score/line`):

| outcome | path | clip | audio | video | fused branch |
|---|---|---|---|---|---|
| wrong film | video | felix_busts_a_bubble_449.3s_crop916c | felix@449.3/0.4735/valid | cosmos_laundromat@9.9/0.2700/valid | disagree_audio (fused right) |
| wrong film | video | felix_busts_a_bubble_449.3s_crop916c+speed125p | felix@449.3/0.0381/valid | cosmos_laundromat@10.3/0.3000/valid | disagree_audio (fused right) |

No false accepts on any path. The two video wrong films are one segment, both
portrait crops, with `other_films` 0.27 and 0.30 against the 0.225 threshold
(dev portrait noise max 0.15). Fusion gave audio's answer both times (score ÷
threshold: audio 220× and 17.7×, video 1.2× and 1.33×).

Negatives per film, clips and segments (any version accepted), highest judged
score:

| film | group | FA clips | FA segments | max score (threshold) |
|---|---|---|---|---|
| elephants_dream | audio | 0/180 [0.000–0.021] | 0/20 [0.000–0.161] | 0.0007 (0.0021525) |
| | video landscape | 0/100 [0.000–0.037] | 0/20 | 0.050 (0.075) |
| | video portrait | 0/80 [0.000–0.046] | 0/20 | 0.080 (0.225) |
| | fused | 0/180 | 0/20 | — |
| his_girl_friday | audio | 0/180 [0.000–0.021] | 0/20 [0.000–0.161] | 0.0010 |
| | video landscape | 0/100 | 0/20 | 0.025 |
| | video portrait | 0/80 | 0/20 | 0.040 |
| | fused | 0/180 | 0/20 | — |
| le_squelette_joyeux | audio | 0/18 [0.000–0.176] | 0/2 [0.000–0.658] | 0.0005 |
| | video landscape | 0/10 | 0/2 | 0.000 |
| | video portrait | 0/8 | 0/2 | 0.025 |
| | fused | 0/18 | 0/2 | — |
| all | audio | 0/378 [0.000–0.010] | **0/42 [0.000–0.084]** | 0.0010 (0.46× threshold) |
| | video landscape | 0/210 [0.000–0.018] | 0/42 [0.000–0.084] | 0.050 (0.67×) |
| | video portrait | 0/168 [0.000–0.022] | 0/42 [0.000–0.084] | 0.080 (0.36×) |
| | fused | 0/378 [0.000–0.010] | **0/42 [0.000–0.084]** | — |

The highest test noise sits below the highest dev noise on every path (dev:
audio 0.0014, landscape 0.050, portrait 0.15). Raw portrait confidence reaches
0.18 (elephants_dream), but the judged `other_films` is 0.08.

Fusion branches (693 queries):

| branch | positives | negatives |
|---|---|---|
| agree | 203 | 0 |
| video only | 105 | 0 |
| audio only | 3 | 0 |
| disagree, audio won | 2 | 0 |
| disagree, video won | 0 | 0 |
| none | 2 | 378 |

This is the first time the disagreement branch fired on any split; it was right
2/2.

Misses (listed for the record; not a pre-registered analysis), with both paths:
- **fused (2, both crop916o+grade+resound, as expected):**
  big_buck_bunny_265.6s (video `other_films` 0.15) and the_skeleton_dance_117.1s
  (0.17), both on the right film with a valid line, below 0.225. Audio names a
  wrong film at noise level (0.0002).
- **audio speed125 (2):** felix_busts_a_bubble_169.8s (right film and start,
  confidence 0.0016, below 0.0021525) and the_skeleton_dance_117.1s
  (cosmos_laundromat at 0.0002, noise). Both route B. Video got both.
- **video (7):** the 2 wrong films above, the 2 fused misses, and three portrait
  crops of the_skeleton_dance (117.1s crop916c 0.17, 117.1s crop916o 0.16,
  175.2s crop916o 0.10). Audio covered the three crops.

Latency (M1 8 GB, ms):

| path | group | n | median | p90 | dev median |
|---|---|---|---|---|---|
| audio | all | 693 | **1113.5** | 1457.9 | 1085.0 |
| audio | cascade (step B skipped) | 180 | 276.2 | 355.8 | 284.2 |
| audio | step B ran | 478 | 1232.6 | 1497.8 | 1282.0 |
| audio | not queried (no audio track) | 35 | 71.3 | 72.9 | 58.7 |
| video | all | 693 | 399.6 | 855.8 | 462.0 |

Index: audio 236.0 MB, video 91.7 MB (unchanged). No clip gave no hashes. Fit
rejected: audio 6, video 50; refit capped: audio 115, video 55.

Verdict against each pre-registered expectation:

| expectation | result | verdict |
|---|---|---|
| fused recall about 0.98 | 0.994 [0.977–0.998], n = 315 | met (above dev's 0.987; the intervals overlap) |
| misses mainly crop916o+grade+resound | 2 of 2 fused misses | met |
| audio and video recall near dev (0.778, 0.949) | audio 0.770, video 0.978 | met; video is higher, with overlapping intervals |
| 0 wrong films | fused 0/315, audio 0/270, **video 2/315** | **not met on video**; met on fused |
| 0 false accepts (some possible) | 0/378 clips, 0/42 segments, every path | met; per-segment upper bound 0.084 |
| audio median ≈ 1085 ms, video ≈ 462 ms | 1113.5 / 399.6 | met |

Failures worth a note (pre-registered criteria):
- **any wrong film: yes, 2 on the video path** (felix_449.3s crop916c and
  crop916c+speed125p → cosmos_laundromat, portrait `other_films` 0.27 / 0.30).
  Fused was right on both because audio was much stronger. A portrait crop with
  no audio support and this picture would be a fused wrong film.
- any false accept: none.
- fused recall below 0.95: no.
- median audio latency above 2 s: no.

What this does and does not show:
- The thresholds set on dev noise held on three unseen negative films: no false
  accept on 42 segments, and the highest test noise was below dev's on every path.
  With 42 segments from 3 films, the false-accept rate is only bounded below
  about 8% per segment.
- Portrait video can name a wrong in-catalogue film above threshold. Dev's
  portrait threshold was set from negatives and runner-ups, and no dev positive's
  own top answer was a wrong film that strong.
- Test video recall is higher than dev on portrait crops. With n = 35 per cell the
  intervals overlap, so this is not evidence of a difference.

---

### 2026-11-30 — Experiment 7: portrait video needs two film images

Change: a portrait video answer clears only if its voting frames land on at least
`MIN_FILM_IMAGES = 2` distinct film images. Film images: for each voting frame, its best
match on the line (lowest Hamming, then film frame, then window); the stored hashes of
these are joined by single linkage at `HAMMING_MAX`; the count is the number of clusters
(Task 1b-measure's `film_frame_clusters`). Principle: one still picture matched over
and over is one piece of evidence, not many. The 2 comes from the principle; nothing is
tuned. Landscape: counted and reported, not applied. Matching, thresholds and the fusion
branches are unchanged.

Seen before the run: the rule was proposed after looking at these same dev passes
(531/547 stand-in wrong samples caught), so dev confirms the implementation, not that
the rule generalises. No test report or clip and no real-world clip is opened.

Command: `caffeinate -i .venv/bin/sceneit evaluate --split dev --seed 1234`; then
`scripts/compare_decisions.py reports/2026-11-30_0951_dev_queries.csv <after_csv>`;
`scripts/compare_query_csvs.py --common-columns` on the same pair;
`scripts/check_film_images.py`; `scripts/check_query_clip.py <after_csv> --seed 1234`.
Seed: 1234. Data: real, split == dev, 918 queries (315 positive, 603 negative).

Expectations:
- portrait right answers losing "clears": 1 (one_week_30.0s crop916o, 1 film image,
  other_films 0.931). Audio clears it (0.722), so fused stays right with the same start;
  its branch goes agree → audio_only. Video-only fused answers lost: 0/46.
- decisions identical 917/918; 2 differences, both this clip (video, fused branch);
- video recall: crop916o 33/35 → 32/35 = 0.914 [0.776–0.970]; all 299/315 → 298/315 =
  0.946 [0.915–0.966]; every other video cell and every audio cell unchanged;
- fused recall unchanged, 311/315 = 0.987 [0.968–0.995];
- branches: agree 198 → 197, audio only 12 → 13, video only 101, none 607, disagree 0;
- wrong film and false accept: 0 on every path, as before. Dev has no portrait wrong
  winner, so this is no evidence that the rule prevents one. The rule can only remove
  video answers. On fused it could change the film only in a `disagree_video` case
  (audio's own cleared answer would then be reported); dev has none;
- per-clip values in every column both CSVs have: identical 918/918 except latency;
- identity: `video_film_images` equals `film_frame_clusters` on every dev portrait P0,
  346 with a film (62 of the 408 name none: blank on both sides);
- landscape (information only): 175 right P0, 27 wrong P0 (all negatives; no positive has
  a wrong landscape P0). No expectation stated;
- video latency: about unchanged (median 462 ms, p90 860 ms in 6c), no extra SQL.

Everything above was written before the run. A result that differs is reported as it
comes, and nothing is tuned to it.

#### Results (2026-11-30, one run)

Run: `reports/2026-11-30_1040_dev_queries.csv`, exit 0; evaluate stdout in
`reports/2026-11-30_1040_dev_evaluate.txt`, the checks below in
`reports/2026-11-30_1040_film_images.txt`:
`.venv/bin/python scripts/check_film_images.py --queries-csv reports/2026-11-30_1040_dev_queries.csv --signals-csv reports/2026-11-30_0128_portrait_signals.csv`.

Recall (film; located is identical in every cell). "Before" is
`reports/2026-11-30_0951_dev_queries.csv`.

| distortion | audio n | audio | video n | video before | video | fused n | fused |
|---|---|---|---|---|---|---|---|
| clean | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| crop916c | 30 | 1.000 [0.886–1.000] | 35 | 0.886 [0.740–0.955] | 0.886 [0.740–0.955] | 35 | 1.000 [0.901–1.000] |
| crop916o | 30 | 1.000 [0.886–1.000] | 35 | 0.943 [0.814–0.984] | **0.914 [0.776–0.970]** | 35 | 1.000 [0.901–1.000] |
| grade | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| resound | 30 | 0.000 [0.000–0.114] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| speed125 | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| speed125p | 30 | 1.000 [0.886–1.000] | 35 | 1.000 [0.901–1.000] | 1.000 [0.901–1.000] | 35 | 1.000 [0.901–1.000] |
| crop916c+speed125p | 30 | 1.000 [0.886–1.000] | 35 | 0.829 [0.673–0.919] | 0.829 [0.673–0.919] | 35 | 1.000 [0.901–1.000] |
| crop916o+grade+resound | 30 | 0.000 [0.000–0.114] | 35 | 0.886 [0.740–0.955] | 0.886 [0.740–0.955] | 35 | 0.886 [0.740–0.955] |
| all | 270 | 0.778 [0.724–0.823] | 315 | 0.949 [0.919–0.968] | **0.946 [0.915–0.966]** | 315 | 0.987 [0.968–0.995] |

| | audio | video | fused |
|---|---|---|---|
| wrong-film | 0/270 [0.000–0.014] | 0/315 [0.000–0.012] | 0/315 [0.000–0.012] |
| false-accept | 0/463 [0.000–0.008] | 0/603 [0.000–0.006] | 0/603 [0.000–0.006] |
| false-accept, landscape / portrait | 0/255 / 0/208 | 0/335 / 0/268 | 0/335 / 0/268 |
| mean start error (s) | 0.007 | 0.137 | 0.038 |

Every decision that changed (`identical_decisions: 917/918`):

| clip | path | before | after | reason |
|---|---|---|---|---|
| one_week_30.0s_crop916o_x23 | video | located, one_week | miss | 1 film image (other_films 0.931, line valid); the opening is a held-still shot |
| same clip | fused | located, one_week, agree | located, one_week, audio_only | audio clears on its own (0.722); same start, 30.000 s |

- **Branches:** agree 197, audio only 13, video only 101, none 607, disagree 0 / 0.
- **Values:** identical 918/918 in every column both CSVs have, except latency
  (`compare_query_csvs.py --common-columns`). 0 audio value changes.
- **Identity with 1b-measure:** 408/408 portrait clips (346/346 with a film, 62 blank on
  both sides).
- **query_clip against evaluate:** `check_query_clip.py` 20/20.
- **Latency** (M1 8 GB, ms, before → after): video median 450.0 → 451.0, p90 851.9 → 853.0;
  audio median 1079.5 → 1083.9, p90 1528.5 → 1531.1. Index unchanged: audio 236.0 MB,
  video 91.7 MB.

Landscape `film_images`, P0 whatever its score (information only, rule not applied):

| group | n | min | median | max | 1 film image |
|---|---|---|---|---|---|
| right | 175 | 1 | 6 | 42 | 10/175, 0.057 [0.031–0.102] |
| wrong (all negatives) | 27 | 1 | 1 | 1 | 27/27, 1.000 [0.875–1.000] |

- The 10 right answers are 2 segments, 5 versions each: tears_of_steel_30.0s and
  the_skeleton_dance_88.1s, confidence 0.975–1.000. Audio clears 8 of them. The 2 resound
  versions are answered by video alone, so this rule on landscape would cost 2 fused
  answers on dev.
- The 27 wrong answers are 7 segments, all at confidence ≤ 0.05, already below the 0.075
  threshold: on dev the rule would reject nothing that is accepted today.

Verdict:
- **Every expectation was met.** The rule is implemented as measured, and its dev cost is
  one portrait video answer that audio also gives. Fused recall is unchanged.
- **Not shown:** that it prevents a wrong film. Dev has no portrait wrong answer above the
  threshold, so 0 wrong films before and after is no evidence. The support is the
  531/547 stand-in wrong samples of Task 1b-measure, seen before the rule was written.
- **Known cost outside dev's reach:** a held-still portrait clip without usable audio
  becomes "no match", and in a disagreement that video would have won, audio's answer is
  given instead (docs/notes.md, Fusion). The real-world set's held-still clips (its
  content column) will be the first independent look.

Failures: none against the expectations. The 4 fused misses (crop916o+grade+resound,
other_films 0.16–0.22) are unchanged.

---

### 2026-11-30 — Definition change: fused decision without the source-audio gate

**Definition change, not a result. No matching, threshold or fusion rule changed and
nothing was queried again.**

Change: evaluate's fused decision now uses the audio path exactly as `query_clip` (the
app) does. Before, evaluate left audio out of fusion when the SOURCE film has no audio
track (the_immigrant). The app cannot know the source film, so it fuses whatever audio
the clip has, for example replaced music. The real-world set has re-soundtracked
the_immigrant clips (R3, R5), so the evaluation must judge what the app does.
- **Audio-only column:** rule unchanged. Clips whose source film has no audio track, and
  clips whose audio gives no hashes, are audio n = 0.
- **Code:** one shared path, `query.fuse_results`, used by `query.build_answer` and
  `evaluate.fused_answer`. `query.path_answer` no longer reads `PathResult.eligible`;
  `fusion.NO_ANSWER` is deleted.
- **Re-scoring the test CSV** is allowed: a definition change, and nothing is tuned.

Seen before the re-score (not blind, on test as well as dev): while planning, the saved
audio scores of the_immigrant clips were read. Audio threshold 0.0021525.

| CSV | the_immigrant clips | audio named a film | highest audio score |
|---|---|---|---|
| `2026-11-30_1040_dev` (exp 7) | 45 | 10 | 0.000407 |
| `2026-11-29_2234_dev` (exp 6c) | 45 | 10 | 0.000407 |
| `2026-11-29_2323_test` (Milestone 1) | 45 | 10 | 0.000630 |

Command, per CSV (`--split test` for the last), before the edit (code of 24f9eef) and
after it: `.venv/bin/python scripts/rescore_queries.py --csv <csv> --split <split> --seed 1234`
and `.venv/bin/python scripts/dump_decisions.py <csv> --split <split>`; then `diff`.
Seed: 1234. Data: real, saved CSVs only.

Expectation: 0 fused decisions move in all three CSVs; every output is text-identical
before and after.

Everything above was written before the rule was edited.

#### Results (2026-11-30)

Before: `reports/2026-11-30_1130_d1_before_<csv>_{rescore,decisions}.txt` (old rule, saved
before the edit). After: `reports/2026-11-30_1130_d1_after_...` (same names).

**Fused decisions that moved: 0 in every CSV.** All six `diff`s are empty (rescore report
and per-clip decisions, three CSVs).

| CSV | clips | fused decisions moved | untested-audio clips that named a film (now fused) | highest audio score |
|---|---|---|---|---|
| 1040 dev | 918 | 0 | 10 | 0.000407 |
| 2234 dev | 918 | 0 | 10 | 0.000407 |
| 2323 test | 693 | 0 | 10 | 0.000630 |

Fused, all rows (located equals film recall):

| CSV | fused n | recall before | recall after | wrong-film before | wrong-film after | false-accept n | false-accept before | false-accept after |
|---|---|---|---|---|---|---|---|---|
| 1040 dev | 315 | 0.987 [0.968–0.995] | 0.987 [0.968–0.995] | 0/315 [0.000–0.012] | 0/315 [0.000–0.012] | 603 | 0/603 [0.000–0.006] | 0/603 [0.000–0.006] |
| 2234 dev | 315 | 0.987 [0.968–0.995] | 0.987 [0.968–0.995] | 0/315 [0.000–0.012] | 0/315 [0.000–0.012] | 603 | 0/603 [0.000–0.006] | 0/603 [0.000–0.006] |
| 2323 test | 315 | 0.994 [0.977–0.998] | 0.994 [0.977–0.998] | 0/315 [0.000–0.012] | 0/315 [0.000–0.012] | 378 | 0/378 [0.000–0.010] | 0/378 [0.000–0.010] |

Audio and video columns: unchanged in every cell, audio n still 270 (45 the_immigrant
clips out). The fusion branches are unchanged too.

- **Check that the diff can see the rule:** one throwaway run on the 1040 dev CSV with
  the audio threshold set to 0.00001 (not a result, not saved). The 10 clips: old code
  video_only 9, none 1; new code disagree_audio 9, audio_only 1.
- **Tests:** 846 passed. The test that documented the gate now asserts no difference;
  paths with no result are tested against the old gate's decision.

Verdict:
- The logged results of experiments 6c and 7 and Milestone 1 stand, under a definition
  that matches the app. Every expectation was met; it was not blind.
- **Not shown:** that the new rule is safe on re-soundtracked clips of a film without
  audio. Only 10 such clips per split exist, all scoring below a third of the audio
  threshold. If replaced music did match an indexed film, the fused answer could now be
  a wrong film, as it would be in the app. The real-world set's R3 and R5 clips are the
  first look at that.
- **2234 and 2323 have no `video_film_images`:** they are judged without the
  two-film-images rule, before and after.
- **Still different from query_clip, by input checking only:** query_clip rejects a clip
  with no video stream, outside 3–30 s, or too small; evaluate counts what it is given.

Failures: none. Proposal, not built: the audio threshold's noise set leaves these clips
out, as before. Their scores are below the 0.001435 that set it, so it would not move.

### 2026-12-03 — Real-world set: script-made edits, pre-registered

Written and committed before any real-world clip is queried. The run happens once.
Nothing is tuned, changed or re-run because of its results; problems go under Next in
docs/status.md, and the numbers are reported as they come. Afterwards the set is spent.

Code under test:
- `sceneit/` at the commit of this entry ("Pre-register the real-world evaluation"), with
  `sceneit/realworld.py` (the real-world reader and the seal check, moved from
  `scripts/check_realworld_set.py`), `sceneit evaluate --split realworld --sealed`, the
  manifest's speed in `ManifestRow.speed`, four label columns in the CSV,
  `scripts/realworld_report.py` and tests. Matching, thresholds and fusion are those of
  experiment 7 + D-1: `git diff 114c746 HEAD -- sceneit` shows only the RW-3 `clip_rng`
  move and this task's reader, CSV columns, speed field and CLI flag.
- **Pre-run check**, done just before the run and recorded with the results:
  - `git status --short` is empty;
  - `git diff --name-only 114c746 HEAD -- sceneit` lists only `cli.py`, `distort.py`,
    `evaluate.py`, `manifest.py`, `realworld.py` and `seeding.py`;
  - `shasum -a 256 -c docs/realworld_checksums.txt` gives 74 OK (evaluate checks the same
    before it queries, and refuses on any difference);
  - no `reports/*_realworld_queries.csv` and no `reports/*_realworld_evaluate.txt` exist
    (nobody has queried the set; evaluate also refuses if such a CSV exists).
- **Crash rule:** if the run stops before the queries CSV is written (a code fault, not a
  result), only the fault is fixed. The fault is recorded here with its traceback, and
  the run is started again. Nobody looks at partial output in between. The crashed run's
  files are named here, and the re-run's pre-run check expects only those. Once the CSV
  exists, the set is spent.

Checks done before this commit (dev only; no real-world clip queried):
- **Counting unchanged:** `scripts/rescore_queries.py --csv
  reports/2026-11-30_1040_dev_queries.csv` prints byte-identical output before and after
  this task's code.
- **Rule off = the code before experiment 7:** `scripts/dump_decisions.py
  reports/2026-11-30_0951_dev_queries.csv` (a run of the code before experiment 7; its
  CSV has no film-image count) and `scripts/dump_decisions.py
  reports/2026-11-30_1040_dev_queries.csv --without-film-images` differ only in the
  `queries_csv:` line. All 918 decisions are identical
  (`reports/2026-12-03_rw4_dev_decisions_0951.txt`,
  `reports/2026-12-03_rw4_dev_decisions_1040_rule_off.txt`).
  - Why it must hold: experiment 7 left every matcher value identical (918/918). It
    added only `images_ok` to the portrait answer. With no count,
    `fusion.enough_film_images` returns True, which is the answer before experiment 7.
  - So one query run gives both "rule on" and "rule off".
- **Analysis check:** `scripts/realworld_report.py reports/2026-11-30_1040_dev_queries.csv
  --split dev` reproduces experiment 7 (`reports/2026-12-03_realworld_report_dev_check.txt`):
  - video 298/315 rule on, 299/315 off; fused 311/315 both;
  - one change: one_week_30.0s_crop916o_x23 video located → miss (cost), fused branch
    agree → audio_only;
  - 0 failures.

Settings: unchanged from experiment 7 and D-1.
- Thresholds: audio 0.0021525, landscape 0.075, portrait other_films 0.225;
  `MIN_FILM_IMAGES = 2` for portrait.
- Audio cascade on.
- Indexes: `data/audio_index.db`, `data/video_index_stride4.db`.

Command:
- `caffeinate -i .venv/bin/sceneit evaluate --split realworld --sealed --seed 1234 >
  reports/<stamp>_realworld_evaluate.txt 2> reports/<stamp>_realworld_stderr.txt`
  (stderr: progress, and the traceback if it crashes);
- then, from the CSV only:
  `.venv/bin/python scripts/realworld_report.py <realworld_csv> --split realworld`.
  "Rule off" is the same CSV re-scored with film images ignored
  (`evaluate.without_film_images`).

Seed: 1234

Data: real, split == realworld, 72 clips, never queried.
- 56 positives: 7 catalogue films × R1–R8.
- 16 negatives: the felix_cat group (3 episodes, 8 clips) and nosferatu (8 clips),
  never indexed and never queried.
- Each clip is its own source span, so per clip = per segment. Clips of one film are
  still not independent, so false accepts are also given per negative group.
- Audio n: R2, R8 (muted, no audio stream) and the_immigrant's rows are n = 0.
  R3/R5 are counted (expected 0, as dev `resound`).

Honest notes:
- **Script-made edits by the same project** that wrote the matcher: weaker evidence than
  hand edits. The generator does not import the matcher's distortion code, but the same
  people know what the matcher handles.
- **Timing:**
  - The record (docs/status.md, the task brief) is that the plan and the R2/R8 picks
    were fixed before experiment 7 was designed:
    - `plan.csv` with its 54 seeded starts was last written 2026-11-30 08:41;
    - the 18 hand-picked R2/R8 scenes have contact sheets in `reports/realworld_picks/`,
      dated 2026-11-30 09:24–09:26;
    - experiment 7's run is `reports/2026-11-30_1040_dev_queries.csv`.
  - Git times that morning are out of order (0f5705e, dated 10:36, is the parent of
    24f9eef, dated 09:19), so they cannot confirm the order.
  - The picks deliberately target what Tasks 1a-frames and 1b-measure found to give
    wrong portrait votes: title cards, held-still, plain and dark frames
    (docs/real_world_set.md).
  - The clips were generated and frozen on 2026-12-03 (fa544f6), after experiment 7
    and D-1.
- **n is small:** 7 positives per recipe (7/7 = [0.646–1.000], 5/7 = [0.359–0.918]).
  - 16 negatives: 0/16 bounds the false-accept rate only below 0.194;
    per group, 0/8 only below 0.324.
  - A recipe difference of one or two clips is noise.
- **Clip lengths differ from dev** (10 s): R1–R5 and R7 are 8.1–27.2 s, R6 6.7–12.5 s,
  R8 3.0–5.0 s (plan.csv).
- **Encoding:** portrait clips are 1080×1920 (the crop is scaled up); landscape clips are
  fitted into 1920×1080. All are re-encoded H.264 at CRF 23–28, AAC sound.
- **New edits, no dev analogue:** pan, blurred-fit frame, strong grades, captions and
  watermark, speeds 0.8/0.9/1.1/1.5, and music from silent-film scores.

Expectations (from dev, experiment 7):
- audio 1.000 on every distortion that keeps the sound, 210/210;
- landscape video 175/175; portrait video 123/140 = 0.879;
- resound audio 0/60;
- 0 wrong films and 0 false accepts on every path.

Ranges are counts of positives; the totals row is the sum of the rows:

| recipe | audio (n) | video (n = 7) | fused (n = 7) | why |
|---|---|---|---|---|
| R1 pan, sound kept | 5–6 (6) | 4–7 | 6–7 | sound untouched (dev 1.000); each frame is still a 9:16 window, dev static crops 0.88–0.91; the_immigrant rests on video |
| R2 muted portrait, hard | n = 0 | 1–5 | 1–5 | title cards, plain, dark and one held-still: low-texture pictures; held-still and static cards may fall to the two-film-images rule |
| R3 portrait + music | 0 (6) | 4–7 | 4–7 | dev crop916o+grade+resound 31/35 = 0.886; music from unindexed scores should match nothing |
| R4 blurred fit, sound kept | 5–6 (6) | 0–2 | 5–6 | no index window holds a shrunk whole frame over a blur; fused = audio; the_immigrant R4 (title card, no sound) expected a miss |
| R5 strong grade + music | 0 (6) | 5–7 | 5–7 | the hash uses luma ordering; sepia and teal-orange keep luma, high contrast keeps its order; night darkens, and felix's R5 is a title card under night (most at risk). Dev grade 35/35 |
| R6 speeds 0.8–1.5 | 3–6 (6) | 4–7 | 6–7 | speeds other than 1.25 are untested on both paths; 0.8 and 1.5 sit on the search range's edges (`SPEED_MIN/MAX`); tape speeds rely on step B, stretch on step A |
| R7 captions + watermark | 5–6 (6) | 4–7 | 6–7 | sound untouched; text bands change the coarse luma picture somewhat (dev grade 35/35 as the nearest) |
| R8 3–5 s muted, hard | n = 0 | 0–3 | 0–3 | short (15–25 frames at 5 fps), hard content, mostly static: the rule should turn some into "no match" |
| all positives | 18–24 of 36 | 22–45 of 56 | 33–49 of 56 (0.59–0.88) | sums of the rows above |

- **Wrong films and false accepts:** 0 hoped for on every path.
  - The riskiest clips are:
    - portrait felix_cat negatives (same series as felix_busts_a_bubble, where most
      wrong dev votes landed);
    - portrait clips without audio (R2, R3, R8);
    - R3/R5 music matching an indexed film. Under D-1 such a match would reach the fused
      answer, the_immigrant R3/R5 included.
- **Rule on vs off:** off can only add video answers.
  - Expected cost: 0–4 right portrait answers, most likely in R2/R8 (held-still and
    static cards). Fused loses them only where no audio clears (R2, R3, R8,
    the_immigrant R1).
  - Caught: 0–2 portrait wrong films or false accepts. Dev never had one, so any catch is
    the first evidence.
- **Latency:** clips are longer and larger than dev.
  - Audio median 1.0–2.0 s (dev 1084 ms).
  - Video median 0.4–1.5 s (dev 451 ms).

Counted as a failure worth a note (each gets a line under Next, no fix now):
- any fused wrong film;
- any false accept, on any path or fused;
- fused recall below 0.60: fewer than 34 of 56 (0.60 × 56 = 33.6). This is near the
  bottom of the expected range, 33/56 = 0.589;
- any recipe at fused 0/7;
- audio recall below 16/18 on R1, R4 and R7 together:
  - these are the 18 clips that keep the film's sound at speed 1 (the_immigrant out);
  - dev found every such clip, 210/210 (Wilson lower bound 0.982), so more than two
    misses in 18 is a clear drop;
  - this floor is stricter than the table's lowest sum for these rows (15), which
    allows one miss per recipe;
- median audio latency above 3 s.

Reported:
- everything `sceneit evaluate` prints;
- everything `scripts/realworld_report.py` prints:
  - recall and located recall by recipe, content and film/group;
  - wrong films per film;
  - rule on vs off, with every changed clip;
  - every failure (rule on and off) and every fused miss, with both paths;
  - false accepts per negative group;
  - fusion branches and latency.

#### Results (2026-12-03, run once; not tuned on)

Pre-run check (2026-12-03 11:44:59, on `0730bc9`, the pre-registration commit):
- `git status --short` empty;
- `git diff --name-only 114c746 HEAD -- sceneit` gives exactly `cli.py`, `distort.py`,
  `evaluate.py`, `manifest.py`, `realworld.py`, `seeding.py`;
- `shasum -a 256 -c docs/realworld_checksums.txt`: 74 OK, 0 not OK;
- no `reports/*_realworld_queries.csv`, no `reports/*_realworld_evaluate.txt`.

Passed.

Run: `caffeinate -i .venv/bin/sceneit evaluate --split realworld --sealed --seed 1234`,
11:45–11:47, exit 0, 72 queries. No crash, so the crash rule was not used.
- evaluate stdout: `reports/2026-12-03_1145_realworld_evaluate.txt`;
- stderr (progress lines only): `reports/2026-12-03_1145_realworld_stderr.txt`;
- per-query rows: `reports/2026-12-03_1145_realworld_queries.csv` (72 rows);
- `.venv/bin/python scripts/realworld_report.py reports/2026-12-03_1145_realworld_queries.csv --split realworld`
  → `reports/2026-12-03_1145_realworld_report.txt`.

Recall per recipe, rule on, with the pre-registered range under each cell. Located recall
equals film recall in every cell of every table (recipe, content, film).

| recipe | audio | expected | video (n = 7) | expected | fused (n = 7) | expected |
|---|---|---|---|---|---|---|
| R1 pan, sound kept | 6/6 1.000 [0.610–1.000] | 5–6 | 7/7 1.000 [0.646–1.000] | 4–7 | 7/7 1.000 [0.646–1.000] | 6–7 |
| R2 muted portrait, hard | n = 0 | n = 0 | 5/7 0.714 [0.359–0.918] | 1–5 | 5/7 0.714 [0.359–0.918] | 1–5 |
| R3 portrait + music | 0/6 0.000 [0.000–0.390] | 0 | 6/7 0.857 [0.487–0.974] | 4–7 | 6/7 0.857 [0.487–0.974] | 4–7 |
| R4 blurred fit, sound kept | 6/6 1.000 [0.610–1.000] | 5–6 | 0/7 0.000 [0.000–0.354] | 0–2 | 6/7 0.857 [0.487–0.974] | 5–6 |
| R5 strong grade + music | 0/6 0.000 [0.000–0.390] | 0 | 7/7 1.000 [0.646–1.000] | 5–7 | 7/7 1.000 [0.646–1.000] | 5–7 |
| R6 speeds 0.8–1.5 | 6/6 1.000 [0.610–1.000] | 3–6 | 7/7 1.000 [0.646–1.000] | 4–7 | 7/7 1.000 [0.646–1.000] | 6–7 |
| R7 captions + watermark | 6/6 1.000 [0.610–1.000] | 5–6 | 7/7 1.000 [0.646–1.000] | 4–7 | 7/7 1.000 [0.646–1.000] | 6–7 |
| R8 3–5 s muted, hard | n = 0 | n = 0 | 3/7 0.429 [0.158–0.750] | 0–3 | 3/7 0.429 [0.158–0.750] | 0–3 |
| all | 24/36 0.667 [0.503–0.798] | 18–24 | 42/56 0.750 [0.623–0.845] | 22–45 | 48/56 **0.857 [0.743–0.926]** | 33–49 |

By content (rule on):

| content | audio | video | fused |
|---|---|---|---|
| dark | 0/2 0.000 [0.000–0.658] | 4/4 1.000 [0.510–1.000] | 4/4 1.000 [0.510–1.000] |
| held_still | n = 0 | 1/4 0.250 [0.046–0.699] | 1/4 0.250 [0.046–0.699] |
| normal | 21/29 0.724 [0.543–0.853] | 25/32 0.781 [0.612–0.890] | 31/32 0.969 [0.843–0.994] |
| plain | 2/3 0.667 [0.208–0.939] | 5/6 0.833 [0.436–0.970] | 5/6 0.833 [0.436–0.970] |
| title_card | 1/2 0.500 [0.095–0.905] | 7/10 0.700 [0.397–0.892] | 7/10 0.700 [0.397–0.892] |

The audio misses under dark, normal and title_card are the R3/R5 music clips, which are
expected to miss.

By film (rule on). Each film's two audio misses are its R3 and R5 music clips:

| film | audio | video | fused |
|---|---|---|---|
| big_buck_bunny | 4/6 0.667 [0.300–0.903] | 5/8 0.625 [0.306–0.863] | 6/8 0.750 [0.409–0.929] |
| cosmos_laundromat | 4/6 | 7/8 0.875 [0.529–0.978] | 8/8 1.000 [0.676–1.000] |
| felix_busts_a_bubble | 4/6 | 6/8 0.750 [0.409–0.929] | 7/8 0.875 [0.529–0.978] |
| one_week | 4/6 | 5/8 0.625 [0.306–0.863] | 6/8 0.750 [0.409–0.929] |
| tears_of_steel | 4/6 | 6/8 0.750 | 7/8 0.875 |
| the_immigrant | n = 0 | 6/8 0.750 | 6/8 0.750 |
| the_skeleton_dance | 4/6 | 7/8 0.875 | 8/8 1.000 |

Wrong films and false accepts (rule on):
- **wrong films: audio 1/36 = 0.028 [0.005–0.142]**, video 0/56, fused 0/56 [0.000–0.064].
  The one is one_week_R5.
  - Its replacement music is felix_cat_two_lip_time 188.1 s + 18.2 s: a negative Felix
    episode, never indexed.
  - Audio named the indexed felix_busts_a_bubble @107.9, confidence 0.00956, 4.4× the audio
    threshold.
  - Landscape video named one_week @352.9, confidence 0.978, 13.0× the landscape threshold.
    Fusion took the larger ratio (`disagree_video`), so the fused answer is right.
- **false accepts: 0 on every path**, fused 0/16 = 0.000 [0.000–0.194]; audio 0/12, video
  landscape 0/6, video portrait 0/10. Per group:
  - felix_cat: 0/8 fused [0.000–0.324]. Highest judged scores: audio 0.0003, landscape
    0.0217, **portrait 0.3162**. That portrait score is above the 0.225 threshold; only the
    two-film-images rule stopped it (see below).
  - nosferatu: 0/8 fused [0.000–0.324]. Highest: audio 0.0003, landscape 0.0000,
    portrait 0.0253.

Rule on vs off (the same CSV; off = film images ignored):

| | rule on | rule off |
|---|---|---|
| video recall | 42/56 0.750 [0.623–0.845] | 47/56 0.839 [0.722–0.913] |
| fused recall | 48/56 0.857 [0.743–0.926] | 53/56 0.946 [0.854–0.982] |
| fused wrong films | 0/56 | 0/56 |
| fused false accepts | 0/16 | 1/16 |

Every changed clip. Video and fused change together on each; audio never changes. All
these clips are muted portrait clips with 1 film image:

| clip | content | rule on | rule off | other_films | kind |
|---|---|---|---|---|---|
| big_buck_bunny_R8 | held_still | miss | located | 1.0000 | cost |
| tears_of_steel_R8 | held_still | miss | located | 1.0000 | cost |
| felix_busts_a_bubble_R8 | plain | miss | located | 0.7530 | cost |
| one_week_R8 | title_card | miss | correct, start 6.4 s off | 0.6000 | cost |
| the_immigrant_R2 | held_still | miss | located | 0.9898 | cost |
| felix_cat_in_the_swim_R2 (negative) | held_still | true reject | **false accept**, the_immigrant @591.0 | 0.3162 | caught |

By recipe, the cost is R8 4/7 and R2 1/7. By content, held_still is 1/4 with the rule
on and 4/4 off.

Fusion branches. Rule on: audio_only 6, video_only 23, agree 18, disagree_audio 0,
disagree_video 1, none 8 positives + 16 negatives. Rule off: video_only 28 positives
+ 1 negative, none 3 + 15; the rest are unchanged.

Every fused miss (rule on), with both paths:

| clip | audio | video (score / film images) | why |
|---|---|---|---|
| big_buck_bunny_R8, tears_of_steel_R8, felix_busts_a_bubble_R8, one_week_R8, the_immigrant_R2 | muted | right film, 1 film image | the rule (table above) |
| big_buck_bunny_R3 | music, 0.0003 (below threshold) | big_buck_bunny @291.8 (true 291.8), other_films 0.1667 / 7 | portrait score below 0.225 |
| one_week_R2 | muted | one_week @73.1 (true 71.5), other_films 0.1961 / 1 | portrait score below 0.225 (and the rule) |
| the_immigrant_R4 | no sound | the_immigrant @41.0, 0.0208 / 1 | blurred fit, as expected |

Start error (film-correct, mean): audio 0.008 s, video 0.117 s, fused 0.058 s; R8 video
0.324 s. Speed error (mean): R6 audio 0.0001 (n = 6), video 0.0157 (n = 7); R8 video
0.0709 (n = 3).

Latency (median / p90 ms):
- audio, all 72: 433.1 / 2227.9, by route:
  - cascade (n = 20): 310.2 / 514.0;
  - step B ran (n = 30): 1589.7 / 2912.0;
  - not queried (no audio stream, n = 22): 75.8 / 82.3;
- video: 691.0 / 1576.5.

Index: audio 236.0 MB, video 91.7 MB (unchanged). Audio gave no hashes for 12 positives
and 4 negatives: the muted R2/R8 clips of films with sound, which count as audio n = 0.
Fit rejected: audio 0, video 8. Refit capped: audio 13, video 5.

Verdict against each pre-registered expectation:

| expectation | result | verdict |
|---|---|---|
| per-recipe ranges (24 cells) | all 24 inside; of the 20 cells with a range (4 are fixed: n = 0 or 0), 17 at its top; below the top: R3 video and fused 6 of 4–7, R4 video 0 of 0–2 | met; the ranges were cautious |
| totals: audio 18–24 of 36, video 22–45, fused 33–49 of 56 | 24, 42, 48 | met |
| 0 wrong films on every path | audio 1/36 (one_week_R5); video 0/56; fused 0/56 | **not met on audio**; met on video and fused |
| 0 false accepts on every path | 0/16 fused, 0 on every path | met with the rule; without it, 1 |
| rule cost 0–4 right portrait answers | 5 (four R8, one R2) | **not met** (one more) |
| rule caught 0–2 | 1 (felix_cat_in_the_swim_R2) | met; the first catch outside dev |
| audio median 1.0–2.0 s | 433 ms | **not met (faster)**: 22 of 72 clips have no audio stream (76 ms); clips with sound take 310 ms (cascade) or 1590 ms (step B) |
| video median 0.4–1.5 s | 691 ms | met |

Failures worth a note (pre-registered criteria): none triggered.
- any fused wrong film: no (0/56).
- any false accept, any path or fused: no.
- fused recall below 0.60: no (0.857).
- any recipe at fused 0/7: no (lowest R8, 3/7).
- audio below 16/18 on R1, R4, R7: no (18/18).
- median audio latency above 3 s: no (433 ms).

Beyond the criteria, two things the run shows (proposals in docs/status.md, Next; none
built):
- **Music from a film outside the catalogue can name a film inside it.** felix_cat
  episode music named felix_busts_a_bubble at 4.4× the audio threshold.
  - The fused answer was right only because the clip's landscape video was stronger.
    The same music under a portrait clip with weak video would give a fused wrong film.
  - In effect, this is an audio false accept for the felix_cat source. The negative
    counts cannot show it, because the music sits under a positive clip.
  - A shared score between the Felix episodes is a possible cause; it was not checked.
- **The two-film-images rule cost 5 right answers and stopped 1 false accept.**
  - All 6 changed clips are muted portrait clips of one still picture. The video path
    cannot tell a still picture of the right film from one of another film.
  - Without audio, nothing else separates them.

What this does and does not show:
- Script-made edits of the catalogue films are found: fused 0.857 [0.743–0.926].
  Every recipe whose clips keep sound or moving picture is 6/7 or 7/7. The misses are
  muted still or low-texture portrait clips, one blurred fit without sound, and one
  portrait clip with music.
- Speeds 0.8–1.5 (R6) were found on both paths (6/6 audio, 7/7 video), though only 7
  clips; the search-range edges held here.
- With 7 clips per recipe and 16 negatives, no recipe difference of one or two clips
  means anything. A false-accept rate of up to 0.194 per clip is consistent with 0/16.
- These are edits made by this project's own script, not hand edits. The set is now
  spent.

### 2026-12-22 — Task MS-1: clips that cut between several scenes (measure only)

Change: none to `sceneit/`. New practice set (`data/multiscene/`, dev only) and
measurement scripts. Question: can evidence pooled over a film's lines name the film of
an edit, and can an edit be told from a single scene? Method: docs/notes.md, "Pooled
evidence over several scenes".

Practice set: `scripts/make_multiscene_clips.py`, seed 1234. 348 clips, 10-15 s, 665 MB:
- one film: 210 = 7 films × 1, 2, 3, 4, 6 scenes × portrait, landscape × original,
  replaced, muted sound;
- two films: 42 = 7 pairs × 3 layouts × 2 orientations, sound rotating;
- dev negatives: 96 = 4 films × 2, 3, 4, 6 scenes × 2 orientations × 3 sounds;
- half of every multi-scene group follows film order, half is shuffled;
- every scene is at least 10 s from every test segment and real-world clip. Their times
  were read from the manifests; the clips were never opened.

Also measured: all 918 dev clips (315 single-scene positives, 603 negatives).

Commands:
`scripts/measure_multiscene.py --clips multiscene` and `--clips dev`; then
`scripts/multiscene_report.py --multiscene <stem> --dev <stem> --dev-csv
reports/2026-12-11_1006_dev_queries.csv`. Seed: 1234.

Expectations, from an exploratory run elsewhere (given with the task):
- picture-only portrait edits: 8/30 right today, 29/30 pooled at 0.225;
- highest wrong film, portrait: 0.22 (gertie_706.9s crop916o);
- today's start lies inside a shown scene for 19/59 named edits;
- check: the first line taken equals today's saved answer on all 918 dev clips.

Known before the full run, from pilots of the script on 14 clips: gertie_706.9s crop916o
pools to 0.22 with one film image and one clip image; repeated music gives a second real
sound line inside single-scene clips (tears_of_steel, felix). The stricter "another
scene" test was added because of the second point.

Everything above was written before the results were opened. No threshold is chosen here.

#### Results (2026-12-22)

Files: `reports/2026-12-22_0912_ms1_multiscene_*.csv`,
`reports/2026-12-22_ms1_dev_part1..6_*.csv` (dev run in six parts, `--part k/6 --out`),
full tables in `reports/2026-12-22_ms1_report.txt`. Wilson 95% intervals throughout.

Checks: the first line taken equals today's saved answer on 918/918 dev clips, picture and
sound. Judged from one line per channel, the film is today's on 1259/1266 clips; the 7
others are portrait clips whose first line rests on 1 film image and whose pooled frames
rest on 8-20.

Added after seeing part of the results: the matcher that pools only the portrait picture,
the noise after the image rule, the one-line check, and the table of the whole proposed
rule. The definitions of evidence, of another scene and of a right time were not changed.

**Today's matcher on the practice set**

| clips | right film | wrong film | start outside every shown scene (0.2 s) | same (2 s) |
|---|---|---|---|---|
| 1 scene | 42/42 = 1.000 [0.916-1.000] | 0/42 [0.000-0.084] | 2/42 | 0/42 |
| edits, all | 146/168 = 0.869 [0.810-0.912] | 0/168 [0.000-0.022] | 111/146 = 0.760 [0.685-0.822] | 79/146 = 0.541 [0.460-0.620] |
| 2 scenes | 42/42 = 1.000 [0.916-1.000] | 0/42 | 28/42 | 15/42 |
| 3 scenes | 40/42 = 0.952 [0.842-0.987] | 0/42 | 24/40 | 16/40 |
| 4 scenes | 36/42 = 0.857 [0.722-0.933] | 0/42 | 32/36 | 27/36 |
| 6 scenes | 28/42 = 0.667 [0.516-0.790] | 0/42 | 27/28 | 21/28 |
| landscape | 84/84 = 1.000 [0.956-1.000] | 0/84 | 67/84 | 49/84 |
| portrait | 62/84 = 0.738 [0.635-0.820] | 0/84 | 44/62 | 30/62 |
| film order | 74/84 = 0.881 [0.795-0.934] | 0/84 | 56/74 | 39/74 |
| shuffled | 72/84 = 0.857 [0.767-0.916] | 0/84 | 55/72 | 40/72 |

False accepts on negative edits: 0/96 [0.000-0.038].

**Pooled scores, right film against the highest wrong film**

| channel | clips | n | lowest right | median right | highest wrong | right above every wrong |
|---|---|---|---|---|---|---|
| portrait picture | edits | 84 | 0.389 | 0.711 | 0.540 | 79/84 = 0.940 [0.868-0.974] |
| portrait picture | single | 161 | 0.100 | 0.817 | 0.540 | 123/161 = 0.764 [0.693-0.823] |
| landscape picture | edits | 84 | 0.446 | 0.985 | 0.056 | 84/84 = 1.000 [0.956-1.000] |
| landscape picture | single | 196 | 0.275 | 1.000 | 0.056 | 196/196 = 1.000 [0.981-1.000] |
| sound | edits | 48 | 0.0542 | 0.2846 | 0.0029 | 48/48 = 1.000 [0.926-1.000] |
| sound | single | 222 | 0.0213 | 0.3972 | 0.0029 | 222/222 = 1.000 [0.983-1.000] |

- The 0.540 is gertie_749.2s crop916c named one_week: one still card matched to one still
  card at seven slightly different timings, which pooling adds up. Today it scores 0.10.
- **Validity made no difference to the highest wrong scores:** they are the same with the
  own-span, stretched and whole-clip checks. The own-span check cannot reject a line.
- **Pooling sound adds only noise.** Every sound query hits the 8-line cap. Wrong films at
  today's threshold: 0/957 with up to 4 lines, 3/957 with 6, 9/957 with 8. Sound already
  names 48/48 edits from one line.

**Two-film-images rule on the pooled frames** (portrait answers at or above 0.225)

| pooled answer | n | 1 film image | 1 clip image |
|---|---|---|---|
| right, single scene | 157 | 1/157 = 0.006 [0.001-0.035] | 5/157 = 0.032 [0.014-0.072] |
| right, edit or two films | 105 | 1/105 = 0.010 [0.002-0.052] | 1/105 = 0.010 [0.002-0.052] |
| wrong (negatives) | 4 | 4/4 = 1.000 [0.510-1.000] | 4/4 |
| wrong (true film hidden) | 1 | 1/1 | 1/1 |

gertie_706.9s crop916o: 0.120 + 0.100 = 0.220, 33 frames, 1 film image, 1 clip image. The
clip-side count caught nothing the film side missed and cost 4 more right answers. After
the film-side rule the highest wrong score is 0.1895 (felix 2s portrait original, true
film hidden, named one_week); 1.5 × that is 0.284.

**One scene or an edit** (clips where the film is named; over all clips the counts are the
same with one more single-scene clip, 357)

| flag | agreed definition: single flagged | edit not flagged | with "another moment too": single flagged | edit not flagged |
|---|---|---|---|---|
| picture, 2 frames | 42/356 = 0.118 [0.088-0.156] | 1/168 = 0.006 [0.001-0.033] | 9/356 = 0.025 [0.013-0.047] | 5/168 = 0.030 [0.013-0.068] |
| picture, 5 frames | 10/356 = 0.028 [0.015-0.051] | 5/168 = 0.030 [0.013-0.068] | 3/356 = 0.008 [0.003-0.024] | 10/168 = 0.060 [0.033-0.106] |
| picture, 8 frames | 1/356 = 0.003 [0.000-0.016] | 30/168 = 0.179 [0.128-0.243] | 0/356 [0.000-0.011] | 37/168 = 0.220 [0.164-0.289] |
| sound, 1 × threshold | 7/222 = 0.032 [0.015-0.064] | 0/48 [0.000-0.074] | 0/222 [0.000-0.017] | 0/48 [0.000-0.074] |
| either, 3 frames or 1 × | 34/356 = 0.096 [0.069-0.130] | 2/168 = 0.012 [0.003-0.042] | 5/356 = 0.014 [0.006-0.032] | 6/168 = 0.036 [0.016-0.076] |
| either, 5 frames or 1 × | 17/356 = 0.048 [0.030-0.075] | 4/168 = 0.024 [0.009-0.060] | 3/356 = 0.008 [0.003-0.024] | 8/168 = 0.048 [0.024-0.091] |

With the stricter definition, at 2 frames or 1 × the audio threshold (9/356 and 4/168):
- single-scene clips flagged, by edit: crop916c 2/35, crop916c+speed125p 2/35,
  crop916o+grade+resound 3/34, 1-scene practice clips 2/42; clean, crop916o, grade,
  resound, speed125 and speed125p 0/35 each. By film: felix 4/51, cosmos 2/51, one_week,
  the_immigrant and the_skeleton_dance 1/51 each, big_buck_bunny 0/51, tears_of_steel 0/50;
- edits not flagged: the_skeleton_dance 3, felix 1. Both reuse animation; in one,
  a single line takes 59 of the 70 frames, across both scenes. Film order 2/84, shuffled 2/84.

**What a user would see** (portrait and landscape by sound type: the report file)

| clips | matcher | right time | several scenes | misleading time | wrong film | no match |
|---|---|---|---|---|---|---|
| edits, n = 168 | today | 67 = 0.399 [0.328-0.474] | 0 | 79 = 0.470 [0.396-0.546] | 0 | 22 = 0.131 [0.088-0.190] |
| | all pooled, today's thresholds | 3 | 164 = 0.976 [0.940-0.991] | 1 | 0 | 0 |
| | all pooled, 1.5 × noise | 2 | 118 = 0.702 [0.629-0.766] | 1 | 0 | 47 = 0.280 [0.217-0.352] |
| | portrait picture pooled | 3 | 164 = 0.976 [0.940-0.991] | 1 | 0 | 0 |
| single scene, n = 357 | today | 353 = 0.989 [0.972-0.996] | 0 | 0 | 0 | 4 |
| | all pooled, today's thresholds | 347 = 0.972 [0.949-0.985] | 9 = 0.025 [0.013-0.047] | 0 | 0 | 1 |
| | all pooled, 1.5 × noise | 319 = 0.894 [0.857-0.921] | 5 | 0 | 0 | 33 = 0.092 [0.067-0.127] |
| | portrait picture pooled | 347 = 0.972 [0.949-0.985] | 9 = 0.025 [0.013-0.047] | 0 | 0 | 1 |
| negatives, n = 699 | today | - | - | - | 0 [0.000-0.005] | 699 |
| | all pooled, today's thresholds | - | - | - | 5 = 0.007 [0.003-0.017] | 694 |
| | all pooled, 1.5 × noise | - | - | - | 0 [0.000-0.005] | 699 |
| | portrait picture pooled | - | - | - | 0 [0.000-0.005] | 699 |

"Several scenes" here: 2 frames or 1 × the audio threshold, stricter definition; an
illustration, not a choice. 1.5 × noise is portrait 0.810, landscape 0.0845, sound 0.0043.
All 5 false accepts come from pooled sound.

**Two-film clips** (n = 42): today names one of the two films in 37 = 0.881 [0.750-0.948],
pooled in 42 = 1.000 [0.916-1.000]; never a third film. Both films clear their thresholds
in 29/42 = 0.690 [0.540-0.809]: landscape of one shape 11/12, with black bars 5/9, portrait
13/21. A second film reaches at most 0.44 × its threshold in 168 one-film edits and 0.41 ×
in 357 single-scene clips.

**The proposed rule as a whole** (portrait picture pooled; flag = another scene, or a second
film that clears). At 0.225 with 2 / 3 / 5 frames: edits shown as several scenes 164 / 162 /
160 of 168; single-scene clips keeping their right time 347 / 351 / 353 of 357; two-film
clips flagged 37/42 = 0.881 [0.750-0.948]; negatives accepted 0/699. At 0.284: edits the
same, single-scene one fewer each, two-film clips 35/42, negatives 0/699.

**Expectations**

| expectation | here | verdict |
|---|---|---|
| picture-only portrait today 8/30 | 22/32 = 0.688 [0.514-0.820]; by scenes 2, 3, 4, 6: 8/8, 8/8, 5/8, 1/8 | **not met**; it depends on the number of scenes |
| pooled at 0.225: 29/30 | 32/32 = 1.000 [0.893-1.000] | met |
| highest wrong film 0.22, gertie_706.9s | 0.540, gertie_749.2s crop916c; 0.1895 after the image rule | **not met**; the 0.22 case reproduces exactly |
| start inside a shown scene 19/59 = 0.322 | 35/146 = 0.240 [0.178-0.315] (0.2 s); 67/146 = 0.459 [0.380-0.540] (2 s) | direction confirmed |
| first line equals today's answer | 918/918 | met |

Cost: finding every picture line instead of one takes a median 44 ms instead of 9 ms (n = 9
portrait edits). Whole-query times were not reliable: the machine was short of memory.
Index unchanged: audio 236.0 MB, video 91.7 MB.

Limits: every number is dev, and the stricter flag was designed on dev clips. Clips of one
film share footage (the_skeleton_dance has 33 s in all), and the 699 negatives come from 4
films, so the intervals are too narrow. Not covered: sped-up edits, crossfades, music under
the original sound.

Verdict: pooling the portrait picture finds the edits today's matcher misses, at no
false accept here, provided the two-film-images rule applies to the pooled frames. Pooling
sound does harm. An edit can be told from a single scene with a few percent of error each
way. No threshold chosen; nothing in `sceneit/` changed.

### 2026-12-22 — Task MS-2: the multi-scene rule in the matcher

Change: MS-1's proposed rule, built into `sceneit/`. Method: docs/notes.md, "Several
scenes".
- Portrait picture: a film's lines are added up; the two-film-images rule counts the images
  of all of them. Landscape picture, sound and fusion are unchanged.
- Portrait threshold: 0.225 → 0.284246575342 = 1.5 × 0.1895, the highest added-up
  wrong-film score that passes the image rule (felix_busts_a_bubble_2s_portrait_original
  with its own film hidden, named one_week; n = 40 answers that pass the image rule).
  Generated by `scripts/set_fusion_thresholds.py`. Audio 0.0021525 and landscape 0.075 stay.
- `several_scenes` in the fused answer. When it is true, every start and speed is null.
- A second scene needs 3 picture frames, or the audio threshold.
- Queries CSVs gain `several_scenes`, `audio_lines` and `video_lines`. A CSV without them is
  judged by the old rule: one line per path, portrait 0.225 (`evaluate.csv_rule`).

Commands:
`scripts/check_multiscene_rule.py --multiscene reports/2026-12-22_0912_ms1_multiscene --dev
reports/2026-12-22_ms1_dev_part1 … part6`;
`scripts/compare_decisions.py reports/2026-12-11_1006_dev_queries.csv <new dev CSV>`.
Seed: 1234. Data: real, dev only: 918 dev clips and 348 practice clips. No test or
real-world clip was opened.

Expectations, from MS-1's saved lines at 0.284 and 3 frames: every decision the same;
edits flagged 162/168; single scenes with the right time 350/357; two-film clips flagged
35/42; outside clips accepted 0/699.

#### Results (2026-12-22)

Files: `reports/2026-12-22_1255_dev_queries.csv`,
`reports/2026-12-22_1255_multiscene_queries.csv`. Full report: `data/ms2_report.md`.

**Against MS-1's rule: 1266/1266 decisions the same** (film and flag). Wilson 95%
intervals:

| clips | n | right time | several scenes | misleading time | wrong film | no match |
|---|---|---|---|---|---|---|
| edits | 168 | 5 = 0.030 [0.013-0.068] | 162 = 0.964 [0.924-0.984] | 1 = 0.006 [0.001-0.033] | 0 [0.000-0.022] | 0 [0.000-0.022] |
| single scenes | 357 | 350 = 0.980 [0.960-0.990] | 5 = 0.014 [0.006-0.032] | 0 [0.000-0.011] | 0 [0.000-0.011] | 2 = 0.006 [0.002-0.020] |
| two films | 42 | 4 = 0.095 [0.038-0.221] | 35 = 0.833 [0.694-0.917] | 2 = 0.048 [0.013-0.158] | 0 [0.000-0.084] | 1 = 0.024 [0.004-0.123] |
| outside clips | 699 | - | - | - | 0 [0.000-0.005] accepted | 699 |

The start differs by more than 1 ms on 9 clips with the same film. All 9 are answered by the cascade: the matcher stops after the normal-speed
sound pass, while MS-1 measured every pass. Five differ by about 1 ms (cosmos_laundromat_383.3s ×
4, cosmos_laundromat_1s_portrait_original). Four are flagged edits, whose start is hidden.

**All dev clips against today's matcher** (before: `reports/2026-12-11_1006_dev_queries.csv`
at 0.225; after: at 0.284). 905/918 clips are identical on every path. Every group without a
crop is unchanged. Fused:

| edit type | n | right film before | right film after | right time before | right time after | flagged after |
|---|---|---|---|---|---|---|
| crop916c | 35 | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 34 = 0.971 [0.855-0.995] | 1 = 0.029 [0.005-0.145] |
| crop916o | 35 | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 0 [0.000-0.099] |
| crop916c+speed125p | 35 | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 35 = 1.000 [0.901-1.000] | 34 = 0.971 [0.855-0.995] | 1 = 0.029 [0.005-0.145] |
| crop916o+grade+resound | 35 | 31 = 0.886 [0.740-0.955] | 33 = 0.943 [0.814-0.984] | 31 = 0.886 [0.740-0.955] | 32 = 0.914 [0.776-0.970] | 1 = 0.029 [0.005-0.145] |
| each of the 5 others | 35 | 35 = 1.000 [0.901-1.000] | same | same | same | 0 [0.000-0.099] |
| all | 315 | 311 = 0.987 [0.968-0.995] | 313 = 0.994 [0.977-0.998] | 311 = 0.987 [0.968-0.995] | 310 = 0.984 [0.963-0.993] | 3 = 0.010 [0.003-0.028] |

| path, all dev | n | right film before | right film after | right time after | flagged after | wrong film | false accept |
|---|---|---|---|---|---|---|---|
| audio | 270 | 210 = 0.778 [0.724-0.823] | 210 = 0.778 [0.724-0.823] | 208 = 0.770 [0.717-0.817] | 2 = 0.007 [0.002-0.027] | 0 [0.000-0.014] | 0/463 [0.000-0.008] |
| video | 315 | 298 = 0.946 [0.915-0.966] | 307 = 0.975 [0.951-0.987] | 304 = 0.965 [0.939-0.980] | 3 = 0.010 [0.003-0.028] | 0 [0.000-0.012] | 0/603 [0.000-0.006] |
| fused | 315 | 311 = 0.987 [0.968-0.995] | 313 = 0.994 [0.977-0.998] | 310 = 0.984 [0.963-0.993] | 3 = 0.010 [0.003-0.028] | 0 [0.000-0.012] | 0/603 [0.000-0.006] |

The 13 clips that changed:
- newly named (3, all crop916o+grade+resound): big_buck_bunny_218.4s, the_immigrant_944.0s,
  the_skeleton_dance_262.3s;
- lost (1): felix_busts_a_bubble_216.4s crop916o+grade+resound, below the higher threshold;
- one scene, wrongly flagged as an edit (3): cosmos_laundromat_30.0s crop916c,
  felix_busts_a_bubble_402.7s crop916c+speed125p, one_week_311.5s crop916o+grade+resound;
- same fused film and time, the picture now clears too (6): cosmos_laundromat_147.8s
  crop916c+speed125p, felix_busts_a_bubble_216.4s and 402.7s crop916c, felix 309.6s crop916c
  and crop916c+speed125p, one_week_311.5s crop916o.

**Old results:** the MS-1, milestone 1 and real-world reports rebuild from their saved CSVs
with unchanged numbers (only `judged_by` lines are new). None of the 1,683 test, dev and
real-world clips was opened for it.

**Query time: not measured.** The machine was not quiet (load 7 to 43, swap in use). The
latencies in the new CSVs come from three queries at once and must not be compared with
earlier runs. Index unchanged: audio 236.0 MB, video 91.7 MB.

Verdict: the matcher makes exactly the decisions MS-1 proposed, on every dev and practice
clip. It names portrait edits it used to miss and no longer gives a misleading start time on
almost all edits, with no wrong film and no false accept on dev. The price on single-scene
dev clips is 3/315 wrongly shown as edits. Still open: the query time, and any claim beyond
dev, because the rule was designed on these clips.
Failures: 6/168 edits and 7/42 two-film clips are not flagged. One right answer was lost to
the higher portrait threshold (felix_busts_a_bubble_216.4s crop916o+grade+resound).

### 2026-12-22 — Task SR-1: the video inside a screen recording (measure only)

Change: none to `sceneit/`, the thresholds or `data/*.db`. New practice recordings
(`data/sr1/`, dev only), a box finder and measuring scripts. Questions: how well is a film
found in a phone screen recording, how well once the video is cut out, and can the box be
found automatically without harming ordinary clips? Plan: `data/sr1_plan.md`.

Practice recordings: `scripts/make_sr1_recordings.py`, seed 1234. 583 clips of 10 s from the
102 dev segments: 35 catalogue segments in all 9 layouts, 67 outsiders in 4 of 8 (none in A0).

| layout | screen | what it shows |
|---|---|---|
| A | 602x1310 | portrait reel on an iPhone, bar below, buttons, caption, progress line |
| A0 | 602x1310 | the same without anything drawn over the video |
| B | 720x1600 | portrait reel on Android, 9:16 video, bar below |
| C | 720x1280 | portrait video on the full screen, with overlays |
| D | 602x1310 | landscape video in a reel, on black |
| E | 602x1310 | landscape video in a reel, over a blurred copy of itself |
| F | 602x1310 | landscape video in a feed post, on white |
| G | 720x1280 | landscape video with black bars, no overlays |
| H | 720x1280 | landscape video over a blurred copy of itself, no overlays |

Views: V0 the whole screen; V1 the true box; V2 (A, A0) the true box, sides filled back to
9:16; V3 the box the finder found; V4 (A, A0) the true box against a scratch index with
windows of layout A's shape (36 px wide, every 2 px).

Commands: `scripts/measure_sr1.py --step finder|views|edges|harm|time`, then
`scripts/sr1_report.py`. Seed: 1234.

**Expectations, written before any query.** The picture alone, today's thresholds: right film
out of 35 catalogue segments, with the range that would not be a surprise. Starting points:
the user's earlier probe and MS-2, where the plain clips give 34/35 in portrait (crop916c) and
35/35 in landscape (clean).

| layout | V0 whole screen | V1 true box | V3 found box |
|---|---|---|---|
| A | 1 (0-3) | 20 (14-27) | 17 (10-25) |
| A0 | 2 (0-5) | 22 (16-29) | 19 (12-27) |
| B | 0 (0-2) | 27 (22-32) | 22 (15-30) |
| C | 27 (22-32) | same as V0 | 25 (19-31) |
| D | 0 (0-1) | 34 (32-35) | 28 (22-34) |
| E | 0 (0-1) | 34 (32-35) | 22 (13-31) |
| F | 0 (0-1) | 35 (33-35) | 31 (26-35) |
| G | 0 (0-1) | 35 (34-35) | 29 (23-34) |
| H | 0 (0-1) | 35 (34-35) | 24 (15-32) |

- **Right time:** at most 2 fewer than right film, per cell.
- **Wrong film and outsiders accepted:** 0 per cell, 1 would not be a surprise.
- **Fused:** at least 28 of the 30 segments with sound in every cell, V0 included.
- **V2 (layout A):** 24 (17-31). **V4:** 28 (21-33): the shape is expected to be what hurts.
- **Finder:** hardest in E, then H. In D and G, most errors come from the_immigrant and felix.
- **Box accuracy:** 1% changes almost nothing. 4% inwards costs C about 10 of 35 and G at
  most 2, because a landscape clip only needs 7.5% of its frames to match.
- **Ordinary dev clips:** crops nearly all of the_immigrant and most of
  night_of_the_living_dead, some of felix, and under 5% of the rest. At most 10 of 918 fused
  decisions change.
- **Try both, keep the better:** finds at least as many films as the crop alone, with a higher
  top wrong score.

**Fixed before any query:**
- Layouts B and H are never used to design the finder or pick its constants. They are
  reported apart as "layouts it has never seen", next to the held-out half of the segments.
- The finder's constants are picked by box error on the design half only, never by whether a
  film was found.
- the_immigrant, felix_busts_a_bubble and one_week have black borders of their own. Their box
  error is given against the full frame and against the inner picture, and totals are given
  with and without them.
- "The whole screen" and "not sure" are counted apart. Neither crops anything.
- The highest wrong-film score is reported for V4 too: it has about twice as many windows, so
  noise gets more chances.

#### Finder design (2026-12-22), before any match and before any other clip was looked at

Data: the design set only. 249 recordings (layouts A, A0, C, D, E, F, G; design half) and
the 495 ordinary dev clips of the same segments. No clip of layouts B or H and no held-out
segment was opened. Judged by box error only.
Command: `scripts/measure_sr1.py --step finder --on design`, tables with
`scripts/sr1_report.py --finder <csv>`. Seed 1234.
CSVs: `reports/2026-12-22_sr1_design_v0.csv` (before), `..._design_v1.csv` (after).

**What counts as a right box:** every edge within 1% of the box's width or height. For
the_immigrant, felix_busts_a_bubble and one_week an edge is also right when it is within 1%
of the inner picture. Neither was preferred. In layout C "the whole screen" is the right box.

| step | what changed | why | right | wrong | not sure |
|---|---|---|---|---|---|
| 0 | the untuned finder | | 133 | 14 | 102 |
| 1 | The sharp rows are used only if both their edges lie on a straight border; otherwise the changing block. A border may be brighter in some places and darker in others (either sign). The sides always come from the changing block. | A film that is soft in places was cut to its sharp part, then called "not sure" (hint 1). In E the step changes sign along the line (hint 2). | 179 | 25 | 45 |
| 2 | `EDGE_SHARE` 0.01 to 0.02 | one_week's block starts 1.0-1.3% from the edge of the screen: its own thin border | 189 | 21 | 39 |
| 3 | An edge without a straight border close by moves outwards to the next one. | A sky in felix stands still, so the changing block stops short. | 203 | 24 | 22 |
| 4 | An edge that reaches the edge of the screen stays there. | It was pulled in to straight lines inside the film. | 207 | 20 | 22 |

With step 3 also came: of several equally strong lines side by side, take the middle one. It
needs no constant, and it halves the mean edge error of the right boxes (0.30% to 0.15%).

- **Either sign, tested on all films:** with one sign only, E falls from 29 to 13 right. Every
  other layout stays the same, and so do the ordinary clips. No false line was added.
- **Tried and dropped:** `STEP_MIN` 4 instead of 8 finds 5 more boxes, but gives 26 instead of
  11 false crops of ordinary clips.
- **Not sensitive:** `SNAP_SHARE` 0.03-0.06, `BORDER_LINE_SHARE` 0.4-0.6, `EDGE_SHARE` 0.03 and
  `BLURRED_SHARE` 0.15-0.40 give 202-208 right boxes.

Right boxes of the combined answer, before and after (n, Wilson 95%):

| layout | n | before | after | after: wrong | after: not sure |
|---|---|---|---|---|---|
| A | 38 | 17 = 0.447 [0.301-0.603] | 36 = 0.947 [0.827-0.985] | 1 | 1 |
| A0 | 21 | 9 = 0.429 [0.245-0.635] | 20 = 0.952 [0.773-0.992] | 0 | 1 |
| C | 38 | 21 = 0.553 [0.397-0.699] | 36 = 0.947 [0.827-0.985] | 0 | 2 |
| D | 38 | 22 = 0.579 [0.422-0.721] | 26 = 0.684 [0.525-0.809] | 2 | 10 |
| E | 38 | 11 = 0.289 [0.170-0.448] | 29 = 0.763 [0.608-0.870] | 9 | 0 |
| F | 38 | 27 = 0.711 [0.552-0.830] | 31 = 0.816 [0.666-0.908] | 5 | 2 |
| G | 38 | 26 = 0.684 [0.525-0.809] | 29 = 0.763 [0.608-0.870] | 3 | 6 |
| all | 249 | 133 = 0.534 [0.472-0.595] | 207 = 0.831 [0.780-0.873] | 20 | 22 |

Ordinary dev clips of the design half (n = 495): cropped 76 before, 95 after; "not sure" 153
before, 34 after. After: the_immigrant 27/27, felix 22/27, night_of_the_living_dead 45/90,
gertie 1/90, no clip of the other seven films. 84 of the 95 crops are the film's own black
border.

What the finder still gets wrong on the design set:
- night_of_the_living_dead (11 of the 20 wrong boxes): its own black side bars are cut off.
  They cannot be told from the background.
- E (8): when the clip's edges are too weak, it answers with the whole player, blurred copy
  included (6), or with the clip and everything below it (1). In one, a title card's frame
  was taken for the edge.
- D (1): a dark cosmos_laundromat clip whose lower edge is too weak; the box runs on to the bar.
- "Not sure" in D and G: dark scenes on black (cosmos_laundromat, mclintock) and
  night_of_the_living_dead.

Not in the manifest: gertie_the_dinosaur has black sides of about 1% of its own. Nothing was
changed for it.

**Frozen.** SHA-256 of `scripts/find_video_box.py`:
`cd04b72d96ecd9d30e6a2251d1c6714a02e7616596208eac51a8efe64ab9bb27`

| constant | value | constant | value |
|---|---|---|---|
| SAMPLE_FPS | 5 | DETAIL_MIN | 2.0 |
| SHORT_SIDE_PX | 360 | SHARP_LINE_SHARE | 0.15 |
| CHANGE_STD_MIN | 4.0 | GAP_SHARE | 0.06 |
| CHANGE_LINE_SHARE | 0.30 | **EDGE_SHARE** | **0.02** (was 0.01) |
| STEP_MIN | 8.0 | SNAP_SHARE | 0.04 |
| STEP_PX | 2 | BLURRED_SHARE | 0.25 |
| BORDER_LINE_SHARE | 0.50 | MIN_BOX_SHARE | 0.10 |
| BORDER_FRAME_SHARE | 0.80 | MAX_SHAPE | 3.0 |
| DETAIL_SIGMA_PX | 1.5 | | |

Nothing in that file changes after this line, whatever the next runs show.

#### Results (2026-12-22), one run with the frozen finder

Order: V4 index, `finder --on all` once, `views`, `edges`, `harm`, `time`. The hash of
`find_video_box.py` and the checksums of `data/*.db` are the same before and after.
Full tables: `data/sr1_report.md` and `reports/2026-12-22_sr1_report.txt`. CSVs:
`reports/2026-12-22_sr1_{finder_all,views_part1of4..4of4,edges_part1of2..2of2,harm}.csv`.
Check first: on 36 ordinary dev clips the measuring code gives the same film and flag as the
saved `sceneit evaluate` answers.

Catalogue recordings, all layouts, n = 315 (35 segments x 9 layouts, so not independent: the
intervals are too narrow). Outsiders n = 268.

| view | picture: right film | picture: right time | fused: right film | fused: right time | outsiders accepted (fused) |
|---|---|---|---|---|---|
| V0 whole screen | 36 = 0.114 [0.084-0.154] | 35 = 0.111 [0.081-0.151] | 275 = 0.873 [0.832-0.905] | 269 = 0.854 [0.811-0.889] | 1 = 0.004 [0.001-0.021] |
| V1 true box | 297 = 0.943 [0.911-0.964] | 291 = 0.924 [0.889-0.948] | 315 = 1.000 [0.988-1.000] | 309 = 0.981 [0.959-0.991] | 1 = 0.004 [0.001-0.021] |
| V3 found box | 265 = 0.841 [0.797-0.877] | 259 = 0.822 [0.776-0.860] | 308 = 0.978 [0.955-0.989] | 305 = 0.968 [0.943-0.983] | 1 = 0.004 [0.001-0.021] |

Wrong film: 1 of 315 with V0 (picture), 0 elsewhere. The sound alone names 30 of the 30 segments
that have sound, so the whole fused gain is the_immigrant (no sound): 5/45 with V0, 38/45 with V3.

Picture, right film, V3 by group: design 117/147 = 0.796 [0.724-0.853], held out 88/98 = 0.898
[0.822-0.944], unseen layouts B and H 60/70 = 0.857 [0.757-0.921].

Picture, right film of 35, got (expected):

| layout | V0 | V1 | V3 |
|---|---|---|---|
| A | 1 (0-3) | **30 (14-27)** | **28 (10-25)** |
| A0 | 2 (0-5) | **30 (16-29)** | 26 (12-27) |
| B | 0 (0-2) | 31 (22-32) | 28 (15-30) |
| C | 31 (22-32) | 31 (22-32) | 29 (19-31) |
| D | 0 (0-1) | 35 (32-35) | 29 (22-34) |
| E | 0 (0-1) | 35 (32-35) | **32 (13-31)** |
| F | 0 (0-1) | 35 (33-35) | 32 (26-35) |
| G | 1 (0-1) | 35 (34-35) | 29 (23-34) |
| H | 1 (0-1) | 35 (34-35) | 32 (15-32) |

V2 in A 30 (17-31), V4 in A 33 (21-33). Bold: outside the range, all four higher.

**Right boxes:** design 207/249 = 0.831 [0.780-0.873], held out 167/198 = 0.843 [0.786-0.887],
unseen layouts 109/136 = 0.801 [0.727-0.860]: B 49/68 = 0.721 [0.604-0.813], H 60/68 = 0.882
[0.785-0.939].

**Ordinary dev clips (918):** the finder gives a box for 175 (the_immigrant 45/45, felix 30/45,
night_of_the_living_dead 93/180, gertie 7/180, no other film).

| rule | recordings: fused right film (315) | recordings: outsiders (268) | ordinary: fused right film (315) | ordinary: outsiders (603) | ordinary fused decisions changed |
|---|---|---|---|---|---|
| never crop (today) | 275 = 0.873 [0.832-0.905] | 1 = 0.004 [0.001-0.021] | 313 = 0.994 [0.977-0.998] | 0 = 0.000 [0.000-0.006] | 0 |
| always crop | 308 = 0.978 [0.955-0.989] | 1 = 0.004 [0.001-0.021] | 300 = 0.952 [0.923-0.971] | 0 = 0.000 [0.000-0.006] | 15 |
| both, better score | 308 = 0.978 [0.955-0.989] | 2 = 0.007 [0.002-0.027] | 313 = 0.994 [0.977-0.998] | 0 = 0.000 [0.000-0.006] | 0 |
| crop if the picture names no film | 308 = 0.978 [0.955-0.989] | 2 = 0.007 [0.002-0.027] | 313 = 0.994 [0.977-0.998] | 0 = 0.000 [0.000-0.006] | 0 |
| crop if there is no answer | 308 = 0.978 [0.955-0.989] | 2 = 0.007 [0.002-0.027] | 313 = 0.994 [0.977-0.998] | 0 = 0.000 [0.000-0.006] | 0 |

The last two rules were added after the first results were seen.

**Highest wrong scores** (portrait limit 0.2842, landscape 0.0750): V0 portrait 0.64; V1 portrait
0.1607, landscape 0.08; V3 portrait 0.35, landscape 0.06; V4 0.12. Accepted wrong answers: 2 with
V0, 1 with V1 (an outsider in E, 0.0800), 1 with V3 (an outsider in A).

**Moved edges:** landscape (G) keeps 35/35 at every move up to 4%. Portrait loses at most 1 of 35
at 1%, 2 at 2% and 4 at 4%.

**Finder time:** median 0.53 s, p90 0.64 s per clip, n = 30, alone, load 2.0 on 8 cores.
**V4 index:** 180.5 MB, 1,110,980 hashes.

**Expectations that were wrong:**
- The four bold cells: I was too pessimistic about reels and about E.
- Right time was 3, not at most 2, below right film in A V3 and A0 V1.
- The tall reel shape hardly hurts. In the four films whose windows line up exactly, V1 and V4
  both find 19 of 20, in A and in A0. No case for a new index.
- The finder is weakest in D, B and G, not in E and H. In D and G no error comes from
  the_immigrant or felix; 20 of 38 come from night_of_the_living_dead.
- 4% inwards costs C at most 4 of 35, not about 10.
- Always cropping changes 15 of 918 fused decisions, not at most 10.

**Found on the way:**
- `EDGE_SHARE` 0.02 swallows B's thin status strip: all 12 wrong boxes in B. No film was lost by
  it. The finder stayed frozen.
- A crop that cuts off a film's own black border counts as a right box, but can break the match,
  because the index holds the border: 11 of the 32 films that V3 loses against V1.

**Verdict:** cutting the video out is worth it, always cropping is not. Proposed, not built: ask
today's matcher first, and use the finder's crop only when it names no film. First try real screen
recordings of dev films, because all of this was measured on screens that I drew.

**Decision (user, 2026-12-22): the rule is not built yet.** It is first tried on real phone screen
recordings that the user will make, with the finder still frozen.

**To test there as well: a margin for crops.** Accept a crop's picture answer only when its score
is at least 1.25 times today's limit. Written down now, because it was found after seeing these
results. Worked out from the CSVs above, without a new query:

| crop used | measure | without the margin | with 1.25 |
|---|---|---|---|
| after "no answer" | outsiders accepted (268) | 2 = 0.007 [0.002-0.027] | 1 = 0.004 [0.001-0.021] |
| after "no answer" | right film, fused (315) | 308 = 0.978 [0.955-0.989] | 307 = 0.975 [0.951-0.987] |
| when the picture names no film | right film, picture alone (315) | 266 = 0.844 [0.800-0.880] | 262 = 0.832 [0.786-0.869] |

The outsider that is left is A_gertie_the_dinosaur_326.1s, which today's matcher already accepts.
**1.25 proves nothing yet:** it only just stops A_gertie_the_dinosaur_749.2s (1.23 times the
limit), so it is fitted to one clip. Only new recordings can test it.
