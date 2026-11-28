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

Sizes are in **stored** pixels; the sample aspect ratio is ignored. Only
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

### Matching — paired-bin offset voting

As in audio, each match votes for (film_id, t_index − t_query) in frame units.
Each query frame votes at most once per bin (several windows of one index
frame do not count twice). Clips start at arbitrary times, but frames are
sampled on a 0.2 s grid, so the true offset's votes split between two
neighbouring bins. Each bin k is therefore scored as the number of distinct
query frames voting for k or k + 1. The best pair wins, and start_s comes from
whichever of the two bins has more votes (k on a tie).
confidence = winning pair's voting frames ÷ hashable query frames (≤ 1). The
caller applies `VIDEO_CONFIDENCE_THRESHOLD = 0.1` (placeholder).

Speed changes are not handled (as for audio).

## Fusion

Not built yet.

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

- Accepted: a film came back with confidence ≥ `CONFIDENCE_THRESHOLD`.
- Audio recall: positive clips, accepted with the right film. n counts only
  clips whose source film has an audio track, so every the_immigrant clip
  (including its `resound` variants, whose dubbed track is not the film's) is
  n = 0 for audio, not a miss.
- Wrong-film: positive clip, accepted, wrong film. Same n as recall.
- False-accept: negative clip (`in_catalogue=false`), accepted. n = negatives.
- Start error: mean |returned − true start| on correct matches only
  (film-correct, whether or not located).
- Located recall (from 2026-11-28, after experiment 2): film recall plus
  |start error| ≤ `START_TOLERANCE_S = 2.0` s. Reason: close enough to find the
  scene; chosen before looking at per-clip start errors. Film recall is still
  reported unchanged next to it, and experiment 2 was re-scored under this rule
  from its saved CSV (`scripts/rescore_queries.py`), with no re-querying.
- Latency: wall time of `query_index` per clip (decode + fingerprint + SQL).

## Open questions

- Real footage is not yet available; everything to date is synthetic.
- No footage has been chosen, so the `licence` column of the manifest is untested
  against real sources.
