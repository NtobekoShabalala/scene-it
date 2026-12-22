# Notes — algorithms and where they come from

Every idea implemented in `sceneit/` is recorded here with its source, and any
decision that is not obvious is written down with the reason. Code must be
reimplemented from the paper or text, never copied from a reference repository.

## Source of methods

| Method | Where it is used | Source | Reimplemented by |
|---|---|---|---|
| — | — | — | — |
| Front-end decoder (`audio_chunks`, `video_frames`, `has_audio`) | `sceneit/media.py` | Original; ffmpeg pipe pattern adapted from `sceneit/synthetic.py` | Claude / Ntobeko |
| Constellation-map audio fingerprint (STFT → peaks → hashed pairs → offset-vote query) | `sceneit/fingerprint.py`, `sceneit/index.py` | Wang, A. L-C. (2003). An Industrial-Strength Audio Search Algorithm. *Proc. ISMIR 2003*, pp. 7–13. | Claude / Ntobeko |
| DCT perceptual frame hash (luma → 32×32 → DCT → 8×8 → median bits) | `sceneit/video_fingerprint.py` | Zauner, C. (2010). *Implementation and Benchmarking of Perceptual Image Hash Functions*. Master's thesis, Upper Austria University of Applied Sciences, Hagenberg. | Claude / Ntobeko |
| Multi-index hashing (split hash into bands, probe each band within ⌊r/m⌋ bits) | `sceneit/video_index.py` | Norouzi, M., Punjani, A., Fleet, D. J. (2012). Fast Search in Hamming Space with Multi-Index Hashing. *Proc. CVPR 2012*, pp. 3108–3115. | Claude / Ntobeko |
| Line-fit voting: offset vote (Wang 2003) extended with a slope search over a log-spaced speed grid, then a least-squares line fit | `sceneit/voting.py` | Offset vote: Wang (2003), as above. Slope search and grid step: our extension (derivation in "Line-fit voting"). Least squares: standard linear regression (`numpy.polyfit`). Pruned counting (raw count as an upper bound on distinct voters, a branch-and-bound cut): our own derivation, no paper. | Claude / Ntobeko |
| Speed search (step B1a): undo a tape speed-up by rescaling peaks (frame × s, bin / s) at every grid speed, hash a fixed anchor subset, look each distinct hash up once, vote each speed only at its own slope | `sceneit/speed_search.py`, `sceneit/index.py` (`lookup_hash_rows`) | Hashing and offset vote: Wang (2003), as above. Peak rescaling, anchor subset and slope lock: our own extension, no paper; measured in step B0 (`scripts/measure_speed_rescale.py`). | Claude / Ntobeko |
| Speed confirm (step B1b): resample the clip's audio at the search's top candidates (undoes a tape speed-up), hash in full, line vote; refine once; keep the highest confidence of step A and the confirms | `sceneit/audio_query.py` | Hashing and vote: Wang (2003), as above. Resampling: polyphase resampling (`scipy.signal.resample_poly`). Candidate picking, refine and choice: our own, no paper. | Claude / Ntobeko |
| Wilson score interval | `sceneit/evaluate.py` | Wilson, E. B. (1927). *JASA* 22(158):209–212. | Claude / Ntobeko |

Fill a row before or with the code that implements the idea. An empty row means
the method has no recorded source yet.

## Synthetic data

Source: constructed for this project, not taken from a paper. `sceneit/synthetic.py`
generates six seeded films: a per-scene tone plus a chirp and low noise for audio,
a sliding texture and a moving bright box for video, muxed to H.264/AAC with ffmpeg.

Reason: no real footage exists yet, and the evaluation needs a known true start
time to measure start-time error against. Synthetic films are structurally easier
to match than real film (strong tonal peaks, high frame-to-frame contrast), so
results from them are plumbing validation and never an accuracy claim. The
`distortion_type` column means nothing until the generator in step 3 exists.

## Audio fingerprint

**Source:** Wang, A. L-C. (2003). An Industrial-Strength Audio Search Algorithm.
*Proceedings of the 4th International Conference on Music Information Retrieval
(ISMIR 2003)*, pp. 7–13.

Reimplemented from the paper; not copied from any reference repository.

### Algorithm

1. **STFT** — Hann-windowed short-time Fourier transform; take the magnitude. Only the lower `MAX_FREQ_BIN` bins (0–4 kHz at 16 kHz / 1024-sample window) are retained; high-frequency bins carry little energy and add noise.
2. **Peaks** — `scipy.ndimage.maximum_filter` on the magnitude spectrogram. A cell is a peak when it equals the neighbourhood maximum and exceeds `MIN_PEAK_AMPLITUDE`. This produces a sparse "constellation" of the most prominent time-frequency points.
3. **Pairs** — each anchor peak (t1, f1) is paired with up to `FAN_OUT = 15` target peaks in the time window [t1 + 1, t1 + 50] hops regardless of frequency. The forward window biases the hash towards pairs that survive minor timing jitter.
4. **Hash** — `f1 × MAX_FREQ_BIN × MAX_DELTA_T + f2 × MAX_DELTA_T + (Δt − 1)`. Encodes both frequencies and the time gap in a single integer ≤ 3 276 849 (fits in int32).
5. **Index** — SQLite table `(hash INTEGER, film_id TEXT, t_anchor INTEGER)` with an index on `hash`. The whole-film anchor times are stored in STFT hop units.
6. **Query** — extract hashes from the clip; look up each in the DB; build a `{(film_id, offset): count}` histogram where `offset = t_index_anchor − t_query_anchor`; the winning pair is the mode of the histogram.
7. **Confidence** — `coherent_hit_count / total_query_hashes`. Threshold 0.005 (placeholder).

### Named constants (`sceneit/fingerprint.py`)

| Constant | Value | Reason |
|---|---|---|
| `FFT_WINDOW_SAMPLES` | 1024 | 64 ms at 16 kHz ≈ Wang's 93 ms at 11 025 Hz |
| `FFT_HOP_SAMPLES` | 128 | 8 ms per frame; 125 fps; accurate start-time recovery |
| `MAX_FREQ_BIN` | 256 | 0–4 kHz; energy-rich; reduces hash table size |
| `PEAK_NEIGHBOURHOOD_T` | 10 | ±80 ms window; sparse constellation |
| `PEAK_NEIGHBOURHOOD_F` | 5 | ±78 Hz window |
| `MIN_PEAK_AMPLITUDE` | 1e-6 | ignore silence |
| `TARGET_T_MIN` | 1 hop | 8 ms minimum gap |
| `TARGET_T_MAX` | 50 hops | ~400 ms maximum gap |
| `FAN_OUT` | 15 | max pairs per anchor; limits DB growth |
| `CONFIDENCE_THRESHOLD` | 0.005 | placeholder; tune on dev |

All values are placeholders. Changing any STFT or peak constant invalidates the index (rebuild required).

### Chunk-boundary fix

The original `hashes_for_audio` accumulated `global_frame_offset += n_frames` where `n_frames = 3743` for a 30 s / 480 000-sample chunk, but each chunk spans exactly `480 000 / FFT_HOP_SAMPLES = 3750` hops. The 7-frame under-count drifted to −0.558 s after 10 chunks (at ~311 s in `one_week`).

Two fixes in `_hashes_from_chunks`:

1.  **Sample carry** — the last `len(combined) − n_frames × FFT_HOP_SAMPLES` samples of each chunk are prepended to the next. This makes the STFT continuous: every hop-aligned sample belongs to exactly one frame. `global_sample_offset` (integer, in samples) advances by `n_frames × FFT_HOP_SAMPLES` each iteration; `gf_offset = global_sample_offset // FFT_HOP_SAMPLES` gives the global frame index of `combined[0]`. For chunks that are multiples of `FFT_HOP_SAMPLES` the carry is always exactly `FFT_WINDOW_SAMPLES − FFT_HOP_SAMPLES = 896` samples.

2.  **Peak carry** — peaks within `TARGET_T_MAX` frames of the right edge of a chunk have incomplete target zones. They are stored in `pending_peaks` and merged with the next chunk's peaks. `_compute_hashes_global` only emits anchors with `frame ≤ last_global_frame − TARGET_T_MAX`. After the last chunk all remaining pending peaks are flushed.

Verified: `one_week_311.5s_clean.mp4` → `start_s: 311.504` (error 0.002 s, one hop = 0.008 s).

**Remaining limitation — peak detection is not carried across chunk boundaries.**
`find_peaks` runs `maximum_filter` on each combined buffer independently with `mode="constant"` (zero-pad). The first `PEAK_NEIGHBOURHOOD_T = 10` frames of every new combined buffer (i.e., the first 10 frames after each 30 s boundary) are compared against zeros on the left side. This means peaks at those ~10 frames per boundary may differ from what whole-signal processing would produce — roughly `10 / 3750 ≈ 0.3 %` of frames per boundary. The effect on hash recall is negligible for the current 10-film catalogue, but can be eliminated later by extending the combined buffer by `PEAK_NEIGHBOURHOOD_T` frames to the left (using the PREVIOUS chunk's peaks as a guide) if needed.

`test_hashes_from_chunks_no_drift` deliberately places silence at the 3 s chunk boundary so the boundary region contains no peaks and the test proves the sample-carry and gf_offset logic without contamination from the border effect.

## Video fingerprint

### Front end: fixed height, aspect kept

`media.video_frames` decodes `v:0` at `VIDEO_FPS = 5` and `VIDEO_HEIGHT = 72`
px, width = source width × 72 / source height rounded to even (what ffmpeg's
`scale=-2:72` does; the width is computed in Python and passed explicitly so
the pipe reader knows the exact frame size). This replaces the old fixed
64×36 grid, which stretched 4:3 films and squashed 9:16 crops.

Sizes are in **decoded** pixels, meaning stored pixels after any rotation
flag; the sample aspect ratio is ignored. Only
felix_busts_a_bubble has non-square pixels (720×480, SAR 8:9), and its 9:16
crops were cut in stored pixels too (270×480), so index windows and query
crops agree. A source under 72 px tall fails an assert: never upscale.

### Frame hash — Zauner (2010) pHash, reimplemented

1. BT.601 luma: Y = 0.299 R + 0.587 G + 0.114 B.
2. Area downscale to 32×32 (`cv2.INTER_AREA`).
3. 2-D DCT-II (`scipy.fft.dctn`, orthonormal).
4. Keep DCT rows and columns 1–8: 64 coefficients. Row 0 and column 0 are
   dropped, which removes the DC term and gives exactly 64 bits; "top-left
   8×8 minus DC" alone would give 63.
5. Bit = coefficient > median of the 64.

Brightness changes only the DC term and contrast scales every AC coefficient
equally, so neither moves a coefficient across the median. Saturation about
the luma does not change luma at all. Colour grading should cost few bits.

**Deliberate deviation:** Zauner's pHash smooths with a 7×7 mean filter before
the resize. It is left out. Frames here are already 72 px tall, and a 9:16
window is only 40 px wide; a 7×7 box filter at that size would erase most of
the window's detail before the 32×32 downscale.

**Flat frames:** if the 32×32 luma variance is below `FLAT_VARIANCE_MAX = 25`
(grey levels², placeholder), the image is not hashed. Flat images (black,
fades, plain cards) give near-identical hashes, so they would match
everything. Checked per image: a frame's windows can be flat while the full
frame is not.

### Crop handling: portrait windows

Each index frame stores its full-frame hash plus hashes of 9:16 windows
(width `distort.crop_width_for_height(72)` = 40 px). A query clip whose frames
are portrait (width < height) is compared with window hashes only; a landscape
clip with full-frame hashes only.

- Experiment 2: 5 windows, left edges at round(i·(W − 40)/4), i = 0..4.
  Off-centre crops mostly fell between two windows: video recall 9/35.
- Experiment 3: one window every `WINDOW_STRIDE_PX = 4` px from x = 0, plus a
  final window flush with the right edge if the last step misses it. Any 9:16
  crop is then at most 2 px (5% of the window) from a stored window. On the
  catalogue widths this is 15–34 windows per frame (96 → 15, 98 → 16,
  108 → 18, 128 → 23, 172 → 34), about 3.4× the hashes of experiment 2.

### Index — multi-index hashing (Norouzi, Punjani & Fleet 2012)

Each 64-bit hash is split into m = 4 bands of 16 bits, and `(band_no,
band_value)` is indexed in SQLite. Pigeonhole: if two hashes differ in at most
r bits, at least one band differs in at most ⌊r/m⌋ bits. So with `HAMMING_MAX =
10` each band is probed with every value within `BAND_RADIUS = 10 // 4 = 2`
bits (1 + 16 + 120 = 137 values per band), and candidates are then filtered
by their full 64-bit distance. No stored hash within `HAMMING_MAX` is missed.
An exact-band lookup alone would only guarantee r ≤ 3. `BAND_RADIUS` is
derived from `HAMMING_MAX`, never tuned on its own.

Hashes are stored as signed 64-bit integers (SQLite has no unsigned type).

Each band row also carries `is_window` (0 = full frame, 1 = portrait window),
and the band index is `(is_window, band_no, band_value)`. A landscape query
looks up `is_window = 0` and a portrait query `is_window = 1`, so neither ever
fetches the other kind of row. Before this (experiments 2–3) the index was
`(band_no, band_value)` and `window_no` was filtered after the join, so with
stride-4 windows every landscape lookup also fetched about 20× as many window
rows and discarded them. This is a performance change only: the set of
neighbours returned is the same. Indexes built before it (no `is_window`
column) are refused with a "rebuild" error.

### Matching

Each query frame votes at most once per bin (several windows of one index
frame do not count twice). Voting is the line fit below, shared with audio.
confidence = distinct query frames in the winning bin pair ÷ hashable query
frames (≤ 1). The caller applies `VIDEO_CONFIDENCE_THRESHOLD = 0.1`
(placeholder).

## Line-fit voting (`sceneit/voting.py`, experiment 4)

Used by both paths. It replaced audio's single-offset histogram and video's
paired-bin vote (`paired_winner`).

**Idea.** Wang (2003) votes on offset = t_index − t_query: if the clip is the
film played at normal speed, every true match has the same offset. A clip
played at speed s from film time `start` has its matches on the line
film_time = start + s × query_time instead, so at s ≠ 1 the offsets drift and
the votes spread out. The vote is therefore repeated for each speed on a
grid. At speed s each match votes for the bin of film_time − s × query_time,
and the best (film, speed, bin) wins. This slope search is our extension of
Wang's offset vote; the line fit is ordinary least squares.

**Grid.** The speeds are 1.0 · r^k for every integer k with the speed inside
[`SPEED_MIN` = 0.80, `SPEED_MAX` = 1.50]. That range comes from purpose
(slow-downs to typical social-media speed-ups) and is not tuned. Halfway
between two grid speeds the speed error is at most s·(r − 1)/2, so over a clip
of `MAX_CLIP_S` = 30 s at `SPEED_MAX` the offset drifts by
30 · 1.5 · (r − 1)/2. Setting that equal to one bin (`OFFSET_BIN_S` = 0.2 s,
one video frame) gives r = 1 + 2 · 0.2 / (30 · 1.5) = 1.00889. That makes
71 speeds (k = −25 … 45). 1.0 is on the grid exactly. The points around 1.25
are 1.2476 and 1.2587; no constant was moved to hit 1.25.

**Bins.** Bins are rounded, not floored (`rint(offset / 0.2)`), so a video
offset of exactly k frames lands in bin k despite float error. Bins are scored
in adjacent pairs, as before: pair k = number of distinct voters in bin k or
k + 1. A voter is a query frame (video) or a query hash (audio).

**Tie-break** (never row order): most votes, then lowest film_id, then speed
nearest 1.0 (smallest |k|), then lowest bin, then lower speed.

**Refinement.** The winning pair's matches are fitted by least squares,
film_time = start + speed × query_time (`np.polyfit`). The matches are sorted
first, so the float sums do not depend on row order either. A fit (first fit
or refit) is accepted only if it passes both checks:
- **Drift check:** |slope − grid speed| × q_max ≤ 2 × `OFFSET_BIN_S`, where
  q_max is the largest fitted query time. From query time 0 to the last match
  the line stays within the 0.4 s pair window the votes were counted in, so
  the start cannot move further than the vote allows.
- **Range check:** the slope lies in [`SPEED_MIN` / r, `SPEED_MAX` · r]. The
  drift check protects the start, not the reported speed: two matches 0.2 s
  apart pass it with a slope of 1.75.

The positive-slope assert runs after both checks. Without an accepted first
fit the result falls back to the grid speed and the offset of the pair's
bigger bin: `few_times` (fewer than 2 distinct query times) or `rejected`.

**Refit (experiment 4b).** After an accepted first fit, the winning film's
matches within `REFIT_RESIDUAL_S` = 0.2 s (one bin) of the line are fitted
again, from all of that film's matches, not only the pair. Each refit passes
the same two checks, against the original grid speed. The loop stops when:
- the match set stops changing;
- a refit fails a check or has too few query times (the last accepted line is
  kept);
- `MAX_REFITS` = 3 changing refits are done. This is a safety stop, not tuned.

`refits` counts the refits whose set changed, so 3 means the cap stopped it.

Why a refit: video frames match their near-duplicate neighbours, so the
matches form a band about ±1 frame wide. The first fit sees only the part of
the band inside the grid speed's pair window, a cut along the grid line, and
returns roughly the grid speed. On a synthetic band at 1.25× the first fit
gives 1.193, and three refits give 1.217.

The tied-span guard of experiment 4 was removed. It rejected correct fits
whenever a nearby grid speed won outright by a few random votes.

**Audio confidence: tight inliers (experiment 4c).** A tight inlier is a
query hash with a match within one hop (8 ms, `TIGHT_INLIER_TOLERANCE_S`) of
the final fitted line. Each pair is 0.4 s wide, 50 audio hops, so pair votes
also collect random hits; tight inliers keep only the hits the line explains
to the anchors' own time resolution.
- Since experiment 4c, audio confidence = tight inliers ÷ query hashes.
- The winner is still chosen by pair votes, which are written to the CSV as
  `audio_pair_votes`.
- Confidence can be 0 for a returned film, when the line is a fallback (grid
  speed, bin offset) that misses every hash by more than 8 ms.
- Video confidence is unchanged (pair voting frames ÷ hashable frames): video
  frames are 0.2 s apart, so the pair is only 2 frames wide.

**Pruned counting (performance change, 2026-11-29).** Counting distinct
voters needs a sort (`np.unique`), and doing it for every pair at all 71
speeds was 67% of an audio query. A pair's raw match count, from one
`np.bincount`, is never below its distinct-voter count, because each distinct
voter has at least one match. So:
- Speeds are visited 0, −1, 1, −2, … The best exact count found so far is
  shared across speeds.
- At each speed, the pair with the most raw matches is counted exactly, which
  lifts the bar. Then only pairs with raw count ≥ the bar get exact counts.
  `≥`, not `>`, because tied pairs need exact counts for the tie-break.
- Why the result cannot change: the bar is always some real pair's exact
  count, so it never exceeds the winning count V. Every pair with V voters
  has raw ≥ V ≥ bar, so it is counted. A skipped pair has distinct ≤ raw <
  bar ≤ V. The choice uses the same key (−votes, film, |k|, bin, k).
- Cells start at the lowest bin − 1, because a match also votes for the
  pair starting one bin below its own. That pair can tie with the next one
  and win the lowest-bin tie-break.
- Above `MAX_COUNT_CELLS` (a 32 MB memory cap) a speed is counted exactly
  over every pair instead.
- `tests/voting_oracle.py` keeps the unpruned counting; tests check the two
  agree on 500 seeded random match sets.

## Speed search (`sceneit/speed_search.py`, step B1a)

**Problem.** A tape speed-up by s (ffmpeg `asetrate`) plays the film s times
faster and raises every frequency by s. A peak at film (frame, bin) appears
in the clip at about (frame / s, bin × s), so Wang's hash (f1, f2, Δt) changes
and step A's offset vote finds nothing (audio speed125: 0/30).

**Idea.** Undo each candidate speed before lookup. At grid speed s the
clip's peaks become (round(frame × s), round(bin / s)), and peaks whose bin
leaves [0, `MAX_FREQ_BIN`) are dropped. They are then hashed with the
package's own `compute_hashes`. At s = 1.0 this reproduces
`hashes_for_audio` exactly (B0: 90/90 clips).

**Grid.** The speeds are (1 + r)^k inside [`SPEED_MIN`, `SPEED_MAX`],
anchored at 1.0. r comes from B0's fixed rule: median relative survival
≥ 0.80 at ±r/2. For tape with the peak method that gives r = 0.4213 %, so 150
speeds. The step is recomputed from the B0 survival CSV and passed in; it is
not stored as a constant yet.

**Anchor subset.** The anchors are every `ANCHOR_EVERY` = 64th distinct
original peak frame, chosen once before rescaling (B0: 2.55 distinct lookups
per query hash at N = 64). Every peak is still a target.
- The mask is carried with each peak row through rescaling: "identity
  tracking". B0 instead matched rescaled frames, which let a few non-anchors
  in below s = 1.
- `compute_hashes(anchor_mask=…)` reorders the mask with the same frame
  argsort as the peaks, because `find_peaks` returns peaks in frequency-major
  order.

**Lookup.** Each distinct hash over all speeds is looked up once, by
`index.lookup_hash_rows`. That function uses `WHERE hash IN (…)` in batches
of `LOOKUP_BATCH` = 999 (SQLite's oldest default variable limit) and sorts
the rows, so the result never depends on batch size or row order.

**Slope lock.** Hashes from speed s vote only at slope s
(film_time = start + s × clip_time), with clip time = rescaled frame × hop / s.
Every speed is scored exactly by `voting.best_pair_at_slope(…, best_votes=0)`,
the same cell layout, pruning and exact distinct-voter count as `_winner`.
No best-so-far is shared across speeds, because a shared bar would make the
losing speeds' scores inexact. Candidates are sorted by score, then film_id,
then speed nearest 1.0 (|k|), then lower speed.

## Speed confirm (`sceneit/audio_query.py`, step B1b, experiment 5)

The search (above) only ranks speeds: its hashes come from a 1/64 anchor
subset and rounded peaks. The confirm pass checks its best candidates with
the method B0 found keeps 4× more true hashes: resampling.

**Order per audio query** (one decode shared by every pass):
1. Step A, unchanged (`index.query_decoded`).
2. Search at `TAPE_STEP_PCT` = 0.42130 % (150 speeds). Logged constant from
   B0's rule, `reports/2026-11-29_0827_speed_rescale.csv`;
   `scripts/measure_speed_search.py` fails if the CSV disagrees.
3. **Pick** `CONFIRM_COUNT` = 3 candidates down the ranked list. Score-0
   entries are skipped, and so is any entry with the same film within
   `CANDIDATE_EXCLUSION_STEPS` = 2 grid steps of one already picked, because
   neighbouring speeds of one true speed would waste confirms. A pick at
   exactly 1.0 (k = 0) is not confirmed: resampling by 1/1 reproduces step
   A's hashes, so it can only tie with A, and the tie goes to A. It still
   uses up a pick.
4. **Confirm** at speed s:
   - resample by `resample_ratio(s)` (`Fraction.limit_denominator(1000)`),
     which makes the clip about s times longer and its pitch s times lower,
     undoing `asetrate`;
   - hash in full, batched lookup, `voting.best_line` with its guard and
     refits;
   - the actual factor is a = up/down, so overall speed = a × fitted slope;
   - start = the line's intercept: film time at clip time 0, the same in
     resampled and clip time;
   - confidence = tight inliers / that pass's query hashes.
5. **Refine** the best confirm (highest confidence, then better search rank)
   once, if its line is fitted and |slope − 1| > `RESAMPLE_STEP_PCT` / 2
   (0.13723 % / 2, the resample step from the same B0 rule). It confirms
   again at a × slope and keeps the higher confidence; a tie keeps the first.
   Motivating case: `felix_busts_a_bubble_309.6s_speed125`, where the search
   found the right film 0.45 % too slow.
6. **Final:** the highest confidence among step A and the best confirm. A tie
   goes to step A.

The passes have different hash counts: a resampled clip is about s times
longer, so it has more hashes. Their confidence ratios are therefore not
like for like, and `scripts/speed_confirm_report.py` lists tight inliers and
hash counts side by side for close calls.

### Cascade (step F3c, experiment 6c)

Step B costs most of the audio query (search, up to 3 confirms, refine). It
is skipped when step A is already accepted:
- **The test** is the rule fusion judges audio by (`fusion.PathAnswer.clears`):
  a film, a valid line (`voting.line_inside_film`) and confidence ≥ the audio
  threshold.
- **The threshold** is the run's own (`--threshold`; default
  `fusion_thresholds.AUDIO_CONFIDENCE_THRESHOLD`), passed down as
  `accept_threshold`.
- **The result** is step A as it is, with route `cascade`.
- **Turning it off:** `accept_threshold=None` runs the full query.
  `scripts/measure_fusion_signals.py` uses this, so F0's signals stay those of
  the full query.

Idea: an early-exit cascade, the cheap stage first and the costly one only
when the cheap one cannot decide. Adapted from the attentional cascade of
Viola and Jones (2001), "Rapid object detection using a boosted cascade of
simple features". Theirs exits early to **reject** (a window failing any
stage is discarded); ours exits early to **accept**. A step A that already
clears the audio rule fusion uses is returned, with one rule and no trained
stages.

Consequences:
- **The query result depends on the audio threshold.** Re-scoring a cascaded CSV
  (`rescore_queries.py`) at another audio threshold is not the same as
  re-querying at it. Below the old threshold, step B might have run and won.
  A threshold change needs a fresh evaluate.
- **When the cascade skips step B, the recorded start, speed and confidence are
  step A's.** Before, step B's could win on confidence, so these values may
  differ on clips step A already accepted.
- **Decisions are not guaranteed to stay the same.** Before the cascade, a
  confirm with higher confidence could win with another film or an invalid
  line. Experiment 6c measures this on dev.

## Fusion

Built in experiment 6 (`sceneit/fusion.py`). The rule was decided on 2026-11-29,
before any fusion result.

- **Evidence per path:**
  - audio: confidence (tight inliers ÷ query hashes);
  - landscape video: confidence;
  - portrait video: `other_films` (`video_index.other_film_matches`, see F0c below),
    since task MS-2 added up over all lines of the film (see Several scenes).
- **A path clears** when it names a film, its line keeps the clip inside that film
  (`voting.line_inside_film`, one offset bin of tolerance), and its score is at least
  its threshold.
- **Thresholds** are 1.5 × the highest dev noise for each path and signal. Noise is
  negatives' best answer plus in-catalogue runner-ups, with invalid lines rejected.
  - They are written by `scripts/set_fusion_thresholds.py` into
    `sceneit/fusion_thresholds.py`, a generated file that records the source CSVs and
    the sample that set each value.
  - Since experiment 6b, the negatives come from an evaluate CSV: each negative's
    own result, scored by `evaluate.judged_score`, the same score fusion judges.
    The runner-ups still come from the F0c CSV, because evaluate runs no P1 pass.
    On experiment 6's rows the two routes give identical values.
  - Since task MS-2, portrait noise is added up too, because the score is. It is the
    highest wrong-film score in MS-1's saved lines that passes the two-film-images rule:
    0.1895, which gives 0.284. The image rule has to be part of it. Without it, one still
    card matched at many timings adds up to 0.540, and the rule rejects that answer.
  - The old one-line value (0.225, `PORTRAIT_ONE_LINE_…`) is still generated. It only
    judges CSVs saved before MS-2. `evaluate.csv_rule` picks the thresholds from a CSV's
    columns, and each report prints the choice as `judged_by`.
  - The generator reads no threshold, so its result cannot depend on the values it sets.
  - The 1.5 margin is a decision, not a fit. Its purpose is that noise has to be 50%
    stronger than anything seen on dev before it is accepted.
- **Decision:**
  - only one path clears → its answer;
  - both clear and agree (same film, starts within `START_TOLERANCE_S`) → that film,
    with audio's start, since audio's start error is ~0.007 s against video's ~0.1 s;
  - both clear and disagree → the larger score ÷ threshold, a tie going to audio;
  - neither clears → no match.
- **Audio is fused whatever the source film has (task D-1).** The app cannot know the
  source film, so evaluate does not use it either: `query.fuse_results` is the one place
  both fuse. A clip of a film with no audio track (the_immigrant) with replaced music has
  its audio judged like any other clip's. `PathResult.eligible` only decides whether a
  clip counts in a path's own column.
- **Two film images (experiment 7, portrait video only):** a portrait answer also needs
  its voting frames to land on at least `MIN_FILM_IMAGES = 2` distinct film images
  (`video_index.count_film_images`, judged by `fusion.enough_film_images`).
  - Each voting frame (a query frame with a match of the named film near the line)
    lands on its best match on the line: lowest Hamming distance, then film frame, then
    window. The stored hashes landed on are joined by single linkage at `HAMMING_MAX`;
    the number of clusters is the number of film images.
  - Principle: one still picture matched over and over is one piece of evidence, not
    many. The 2 is the smallest number that is more than one; it is not tuned. This is
    the burstiness idea below, used as a minimum and not as a weight. Our own rule,
    not from a paper.
  - It never changes which film video names; the answer only stops clearing. On the
    fused answer there is one exception: if both paths cleared, disagreed and video
    won, rejecting video leaves audio's own cleared answer.
  - The one-line scores that thresholds are set from (`evaluate.judged_score`) ignore this
    rule. The added-up portrait noise uses it (see Thresholds above).
  - A CSV from before experiment 7 has no count and is judged without the rule.
- **Source:** this is late fusion of independent matchers by thresholded scores with
  a normalised tie-break, the simplest form of score-level fusion. No particular
  paper is followed; the normalisation by threshold is our own choice so that the
  scales of the different scores can be compared.

Signals measured in step F0 (`scripts/measure_fusion_signals.py`):
- **Best ÷ runner-up:** the ratio test of Lowe (2004), *Distinctive Image Features from
  Scale-Invariant Keypoints*, IJCV 60(2). There it compares a descriptor's nearest
  and second-nearest neighbours. Here it compares the winning film's confidence with
  the best confidence once that film is removed (`exclude_films` on the query
  functions; in audio that covers step A, the search and every confirm).
- **Portrait window consistency:** our own idea, not from a paper. A fixed 9:16 crop
  should match through one index window on every frame, while chance matches should
  scatter. F0 found that chance matches near the fitted line are just as consistent
  (median share 1.0 for both), so it does not separate them.

Frame-level signals measured in step F0b (`scripts/measure_frame_signals.py`):
- **Distinctiveness:** `distinct_films` and `distinct_frames`, Σ 1/(films or index
  frames a voting frame matched) ÷ hashable frames. This is inverse document frequency
  weighting, as in Sivic and Zisserman (2003), *Video Google: A Text Retrieval
  Approach to Object Matching in Videos*, ICCV: a visual word found in many documents
  carries little evidence.
- **Variety:** single-linkage clustering of the voting frames' query hashes, using
  Hamming distance ≤ `HAMMING_MAX` and union-find. This is the standard method and
  comes from no particular paper.
- **Detail:** the standard deviation of the 32×32 hash grid, the same quantity as the
  flatness check (Zauner, 2010, see Video fingerprint). F0b found that it measures
  contrast, not structure: a white sky with one dark corner scores 81.

Signals measured in step F0c (`scripts/measure_line_signals.py`):
- **`other_films`:** Σ 1/(1 + index frames matched in films other than the one named)
  ÷ hashable frames. This is IDF weighting again (Sivic and Zisserman, 2003), with
  the named film's own repeats left out.
- **`other_films_clustered`:** each held-still cluster of voting frames counts once.
  This follows the burstiness idea of Jégou, Douze and Schmid (2009), *On the
  burstiness of visual elements*, CVPR: repeated elements are down-weighted so that
  one repeated pattern does not dominate the vote. F0c found that it also punishes
  correct matches on static shots (felix).
- **`line_valid`:** the fitted line must keep the clip inside the named film,
  within one offset bin (`OFFSET_BIN_S`). This is our own consistency check, not
  from a paper.

## Evaluation

### Wilson score interval

Source: E. B. Wilson (1927), "Probable inference, the law of succession, and
statistical inference", *Journal of the American Statistical Association*
22(158):209–212.

For k successes in n trials, p̂ = k/n and z = 1.96 (95%):

    centre     = (p̂ + z²/2n) / (1 + z²/n)
    half_width = z · sqrt(p̂(1−p̂)/n + z²/4n²) / (1 + z²/n)
    interval   = [centre − half_width, centre + half_width]

Why Wilson rather than p̂ ± z·sqrt(p̂(1−p̂)/n): the plain normal interval
collapses to width 0 at k = 0 or k = n and can leave [0, 1]. With 30–40 queries
per cell both happen often. Wilson stays inside [0, 1] and is still wide when
k = 0 (0/10 → [0, 0.278]). Implemented in `sceneit/evaluate.py:wilson_interval`.
n = 0 gives no interval and is printed `n/a`.

### Counting rules (`sceneit evaluate`)

- Accepted (one path): the path clears (see Fusion). It names a film, its line keeps the
  clip inside that film, and its score is at least its threshold in
  `sceneit/fusion_thresholds.py`: audio confidence ≥ `AUDIO_CONFIDENCE_THRESHOLD`,
  landscape video confidence ≥ `LANDSCAPE_CONFIDENCE_THRESHOLD`, portrait video
  `other_films` ≥ `PORTRAIT_OTHER_FILMS_THRESHOLD`. Portrait video also needs
  `MIN_FILM_IMAGES` film images. Accepted (fused): the fusion branch is not "none".
- Audio recall: positive clips, accepted with the right film. n counts only
  clips whose source film has an audio track, so every the_immigrant clip
  (including its `resound` variants, whose dubbed track is not the film's) is
  n = 0 for audio, not a miss. This is for the audio column only: the fused
  decision uses that audio, as the app does (task D-1).
- Wrong-film: positive clip, accepted, wrong film. Same n as recall.
- Flagged (from task MS-2): positive clip, accepted with the right film, and
  `several_scenes` is true. It counts as the right film but not as located, because no
  start is given, and it has no start error. A flagged clip with a wrong film is still a
  wrong film, and a flagged negative is still a false accept.
- False-accept: negative clip (`in_catalogue=false`), accepted. n = negatives.
- Start error: mean |returned − true start| on correct matches only
  (film-correct, whether or not located).
- Speed error: against the manifest's `speed` when it records one (the real-world
  set, `evaluate.row_speed`, task RW-4), else against the speed in `distortion_type`.
- Located recall (from 2026-11-28, after experiment 2): film recall plus
  |start error| ≤ `START_TOLERANCE_S = 2.0` s. Reason: close enough to find the
  scene; chosen before looking at per-clip start errors. Film recall is still
  reported unchanged next to it, and experiment 2 was re-scored under this rule
  from its saved CSV (`scripts/rescore_queries.py`), with no re-querying.
- Latency: wall time of `query_index` per clip (decode + fingerprint + SQL).

## Real-world clip generator (`scripts/make_realworld_clips.py`, task RW-3)

Not part of the matcher: it makes the 72 script-made real-world clips
(docs/real_world_set.md, Change 2026-12-03). Its edits are written from the
spec's recipe table, not taken from `sceneit/distort.py`.

- **Cut:** `ffmpeg -ss <start − 2 s> -i <film>`, then `trim=start=2:end=2+span`
  and `setpts=PTS-STARTPTS` (`atrim`/`asetpts` for sound), re-encoded. A
  plain input-side seek straight to the start (the `ingest.cut_clip` method) is
  frame-accurate on the MP4 sources. On felix_busts_a_bubble.mpg (DVD MPEG-PS)
  it landed 0.17–0.28 s late at 383.1, 425.3 and 474.3 s: a full sequential
  decode has frames there with no timestamp gap, but the seek returned none of
  them (measured 2026-12-03 with `showinfo`). After a seek, timestamps are
  relative to the requested point even when the seek lands late, so `trim` by
  timestamp is exact as long as the pre-roll is longer than the overshoot.
  The R1 pan expression relies on `t` starting at 0 after `setpts=PTS-STARTPTS`.
- **Picture:** first `scale` to the display size with `setsar=1` (square
  pixels), then the recipe: `crop` with an x expression in `t` for the R1 pan,
  a fixed `crop` for R2/R3/R8, `split` + `gblur` + `overlay` for R4, `eq`,
  `colorbalance` and `colorchannelmixer` for the grades, `setpts` for R6. The
  sepia matrix (0.393 0.769 0.189 / 0.349 0.686 0.168 / 0.272 0.534 0.131) is
  the commonly cited sepia-tone matrix; its original source was not traced. The
  other grade values were set by eye.
- **Sound:** R6 with pitch kept uses `atempo`; without, `asetrate` (the samples
  played faster, like tape). Music for R3/R5 is a second input.
- **Text (R7):** this ffmpeg has no `drawtext`, so OpenCV's `putText` (Hershey
  font) draws the caption and watermark into a transparent PNG that ffmpeg
  overlays.
- **Music check:** an excerpt is used only if `silencedetect` (−50 dB, 1 s)
  finds no silence in it and its `astats` RMS level is at least −40 dBFS. This
  shows sustained sound, not that the sound is music.
- **Seeds:** `sceneit/seeding.clip_rng(<clip path>, seed, "make_realworld_clips")`
  for the edit, `":music"` for the excerpt, so one choice cannot shift the other.

## Pooled evidence over several scenes (`scripts/measure_multiscene.py`, task MS-1)

This was the measurement. The part that was built is described under Several scenes.

**Idea.** A clip that cuts between scenes lies on several lines, one per scene. Take the
best line, remove the frames (picture) or hashes (sound) that voted for it, and vote
again. This is fitting several models one after the other; Zuliani, Kenney & Manjunath,
"The multiRANSAC algorithm and its application to detect planar homographies" (IEEE ICIP
2005) describe it for RANSAC: apply it in sequence and remove the inliers each time a
model is found. They note its weakness too: a poor early fit takes points from later
ones. Here the "fit" is our own line vote (`voting.best_line`), not RANSAC.

- **Counted once.** A frame or hash leaves with everything it matched, so a shot that
  repeats in the film adds nothing the second time.
- **Evidence** is what each path is judged by today: for portrait the other-films weight,
  for landscape the share of frames on the line, for sound the hashes within 8 ms. Added
  up over a film's lines and divided by the clip's frames or hashes.
- **Sound** is peeled once per set of hashes (normal speed, each confirmed speed, the one
  refine) and the best set is kept. Hashes of different sets are never added together.
- **Caps.** 12 lines for picture, 8 for sound, both above the 6 scenes of the longest
  clip. Not tuned. Sound nearly always has another chance line, so its cap ends it.
- **Line validity.** Checked over the line's own votes (first to last), the whole clip
  (today's rule), and the span up to the neighbouring lines' votes. The first cannot
  reject a line: its votes already lie inside the film.
- **Still pictures are the danger.** One still card matches another at many slightly
  different timings, and each is a new line. Only the image count stops the sum.
- **Film images.** `video_index.cluster_count`, today's clustering, on the pooled frames:
  once on the film frames they landed on, once on the clip's own frame hashes.

**Another scene.** A second line of the same film counts when, at its own moment in the
clip, it is more than `START_TOLERANCE_S` = 2 s from the main line. A stricter version
also asks that its moment lies outside the main line's: scenes of an edit follow each
other, while repeated music matches two places at the same moment. A line's moment is the
middle of the 5th-95th percentile of its voters' clip times.

**Practice clips** (`scripts/make_multiscene_clips.py`): cut as in the real-world
generator above (seek with a pre-roll, `trim` by timestamp), then joined with ffmpeg's
`concat` filter.

## Several scenes (`sceneit/scenes.py`, task MS-2)

The rule chosen from MS-1's measurement, as the matcher uses it.

**Film.** A portrait clip's film is the one whose lines hold the most evidence together.
A line counts if its votes lie inside the film and cover at least two moments of the clip.
Its start and speed come from the film's strongest line. The two-film-images rule counts
the images of all its lines. Landscape picture and sound still name a film from one line:
MS-1 found that adding up sound only adds noise.

**Edit or one scene.** `several_scenes` is true when a path that names the fused film shows:
- a second line of that film, more than `START_TOLERANCE_S` (2 s) away in the film and at
  another moment of the clip, with at least `MIN_SCENE_FRAMES = 3` frames in the picture,
  or the audio threshold in the sound; or
- a second film that clears its own threshold in the same channel. In the picture that is
  the sum over its lines, in the sound a single line.

"Another moment" is what separates an edit from a film that repeats itself: music or
animation used twice matches two places at the same moment of the clip.

**Stopping early.**
- Picture: every line is found, because each one can add evidence. The search ends after
  12 lines, or when no line has two frames left.
- Sound: more lines are looked for only if a film is named and the picture has not already
  shown an edit. The next line must have enough hashes to reach the threshold.
  `voting.line_possible` first asks whether any line still could, by counting in wide bins
  that cannot miss one. If none can, the search ends.
- `tests/test_scenes.py` compares the early stop with a full search on 150 seeded random
  clips: the verdict is always the same.

**What the answer hides.** In an edit, `start_s` and `speed` are null everywhere, because
one start is wrong for most of the clip. A path that found another film keeps
`clears: true` with `film_id: null` (`query.PathReport`).

**Source.** Removing a line's voters and voting again is the sequential fitting described
under MS-1 (Zuliani, Kenney & Manjunath, 2005). The rules for an edit are our own.

## The video inside a screen recording (`scripts/find_video_box.py`, task SR-1)

Measured only; the matcher does not use it. Results: docs/experiments.md, task SR-1.

**Why a crop is needed.** A frame hash describes a whole picture. In a screen recording the
picture is a phone screen, so the hash describes bars and buttons as well as the film.

**What the finder looks at.** 5 grey frames per second, short side at most 360 px. Three cues:
- **Change:** a pixel belongs to the video when its grey level varies over the clip (standard
  deviation of at least 4). Rows where 30% of the pixels do so form a block, then columns.
  Buttons and captions leave holes, and holes of up to 6% are bridged.
- **Straight borders:** between two rows, the mean of the 2 pixels before is compared with
  the 2 after. A border is a line where at least half of the pixels show a step of 8 grey
  levels, in 80% of the frames. Film content moves, so its lines rarely last that long.
- **Fine detail:** the distance between a frame and a slightly blurred copy of it. A blurred
  background has almost none.

**How they are combined.**
1. Take the changing block. An edge that reaches the edge of the screen stays there.
2. Move every other edge to the strongest straight border close by (within 4%). If there is
   none, go outwards to the next one: part of a film can stand still, such as a sky.
3. If an edge finds no border, the answer is "not sure" and nothing is cropped.
4. If much of the changing block has no fine detail, the sharp rows are tried first. They are
   used only when both their edges lie on a straight border. A clip in front of a blurred copy
   of itself has two such edges; a film that is soft in places does not.

**A step of either sign.** A clip in front of its own blurred copy is brighter than the copy in
some places and darker in others. Counting only one sign misses that edge, so both count.

**What it cannot see.** A film's own black border on a black background: nothing marks where
the film ends and the screen begins. The finder then cuts to the picture inside the border.

**Two weak points the measurement showed.** A thin strip (1-2.5%) between the screen's edge and
the video is taken for video. And a crop that removes a film's own black border can miss the
film, because the index was built from frames with the border.

**Crops for the matcher.** ffmpeg `crop` to even pixels, H.264 lossless (`-qp 0`), so the
unchanged matcher reads a normal file. V2 widens the crop to 9:16 by repeating its outermost
pixel column (ffmpeg `pad`, then `fillborders=mode=smear`).

**Sources.** The rules are our own, built from textbook parts: temporal variance to separate
moving from still pixels, a difference of box means as an edge filter, and an unsharp mask
(image minus its Gaussian blur) as a measure of detail (Gonzalez & Woods, *Digital Image
Processing*). No code was copied.

## Open questions

- Real footage is not yet available; everything to date is synthetic.
- No footage has been chosen, so the `licence` column of the manifest is untested
  against real sources.
