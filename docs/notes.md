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

### Chunk-boundary note

Audio is streamed in 30 s chunks. Peaks within `TARGET_T_MAX` frames (~400 ms) of a chunk boundary lose some target pairings with the next chunk. With 30 s chunks this is < 1 % of pairings; acceptable for the first implementation. If it matters, add a small overlap buffer in `hashes_for_audio`.

## Video fingerprint

Not built yet.

## Fusion

Not built yet.

## Open questions

- Real footage is not yet available; everything to date is synthetic.
- No footage has been chosen, so the `licence` column of the manifest is untested
  against real sources.
