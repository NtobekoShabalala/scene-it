"""Audio fingerprinting via constellation-map hashing.

Implements the algorithm from:
  Wang, A. L-C. (2003). An Industrial-Strength Audio Search Algorithm.
  Proceedings of the 4th International Conference on Music Information
  Retrieval (ISMIR 2003), pp. 7–13.

Reimplemented from the paper; not copied from any reference repository.

Index path: hashes_for_audio → build_film_index (sceneit/index.py)
Query path: hashes_for_audio → query_index (sceneit/index.py)

All constants below are placeholders derived from the paper's description.
They will be tuned on split=dev once recall data exists; changing them
invalidates the index (rebuild required).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter

from sceneit import media
from sceneit.media import SAMPLE_RATE_HZ

# ---------------------------------------------------------------------------
# STFT parameters
# ---------------------------------------------------------------------------

# 1024 samples at 16 kHz = 64 ms. Wang uses a ~93 ms window at 11 025 Hz.
# 64 ms gives enough frequency resolution (15.6 Hz/bin) to distinguish
# adjacent musical tones while keeping timing tolerances small.
FFT_WINDOW_SAMPLES = 1024

# 128-sample hop = 8 ms between frames = 125 frames per second.
# High temporal resolution keeps start-time error well below the 400 ms
# target zone; coarser hops would smear the hash encoding of Δt.
FFT_HOP_SAMPLES = 128

# ---------------------------------------------------------------------------
# Peak selection parameters
# ---------------------------------------------------------------------------

# Only keep the lower MAX_FREQ_BIN bins (0 to ~4 kHz at 16 kHz / 1024 bins).
# Energy for speech and music is concentrated here; high-frequency bins add
# noise without improving recall.
MAX_FREQ_BIN = 256   # bins 0-255 → 0 to 4 kHz (15.6 Hz/bin)

# A cell is a peak only if it is the maximum within a neighbourhood of
# (2*T+1) frames × (2*F+1) frequency bins.  Wider neighbourhood → sparser
# but more discriminative constellation; narrower → denser but less stable.
PEAK_NEIGHBOURHOOD_T = 10   # half-extent in time frames (20-frame / 160 ms window)
PEAK_NEIGHBOURHOOD_F = 5    # half-extent in freq bins (10-bin / ~156 Hz window)

# Discard peaks below this magnitude to avoid pairing noise-floor bins.
MIN_PEAK_AMPLITUDE = 1e-6

# ---------------------------------------------------------------------------
# Target-zone (pairing) parameters
# ---------------------------------------------------------------------------

# For each anchor peak at (t1, f1), pair it with up to FAN_OUT peaks in the
# time window [t1+TARGET_T_MIN, t1+TARGET_T_MAX] regardless of frequency.
# The hash encodes (f1, f2, Δt), so frequency restriction is not needed for
# discrimination.

TARGET_T_MIN = 1    # min Δt in hop units (8 ms minimum gap)
TARGET_T_MAX = 50   # max Δt in hop units (~400 ms maximum gap)

# Number of encoded Δt values: 50. Combined with MAX_FREQ_BIN=256:
# max hash = 255 * 256 * 50 + 255 * 50 + 49 = 3 276 849 — fits in int32.
MAX_DELTA_T = TARGET_T_MAX - TARGET_T_MIN + 1

# Max pairs per anchor peak. Limits the number of DB rows per anchor and
# biases towards targets that are chronologically closest.
FAN_OUT = 15


# ---------------------------------------------------------------------------
# Core signal-processing functions
# ---------------------------------------------------------------------------


def stft_magnitude(samples: np.ndarray) -> np.ndarray:
    """Return a magnitude spectrogram of shape (MAX_FREQ_BIN, n_frames).

    Uses a Hann window of FFT_WINDOW_SAMPLES samples with a hop of
    FFT_HOP_SAMPLES samples.  Frequencies above MAX_FREQ_BIN bins are
    discarded.  Returns float32.

    If the input is shorter than one window, returns an empty array of shape
    (MAX_FREQ_BIN, 0).
    """
    if len(samples) < FFT_WINDOW_SAMPLES:
        return np.empty((MAX_FREQ_BIN, 0), dtype=np.float32)

    n_frames = 1 + (len(samples) - FFT_WINDOW_SAMPLES) // FFT_HOP_SAMPLES
    hann = np.hanning(FFT_WINDOW_SAMPLES).astype(np.float32)

    # Build an index matrix: each row is the sample indices for one frame.
    # Shape: (n_frames, FFT_WINDOW_SAMPLES)
    frame_starts = np.arange(n_frames, dtype=np.int32) * FFT_HOP_SAMPLES
    indices = frame_starts[:, None] + np.arange(FFT_WINDOW_SAMPLES, dtype=np.int32)[None, :]
    frames = samples[indices] * hann  # (n_frames, FFT_WINDOW_SAMPLES)

    # rfft: last axis → freq bins; output shape (n_frames, FFT_WINDOW_SAMPLES//2+1)
    spectrum = np.abs(np.fft.rfft(frames, axis=1)).astype(np.float32)

    # Transpose to (freq_bins, n_frames) and keep only the lower MAX_FREQ_BIN bins.
    return spectrum[:, :MAX_FREQ_BIN].T  # (MAX_FREQ_BIN, n_frames)


def find_peaks(mag: np.ndarray) -> np.ndarray:
    """Return (n_peaks, 2) int32 array of [frame_idx, freq_bin] local maxima.

    A cell is a peak when it equals the maximum over its neighbourhood AND
    exceeds MIN_PEAK_AMPLITUDE.  The neighbourhood footprint is
    (2*PEAK_NEIGHBOURHOOD_F+1) rows × (2*PEAK_NEIGHBOURHOOD_T+1) columns,
    matching the (freq, time) layout of mag.
    """
    if mag.size == 0:
        return np.empty((0, 2), dtype=np.int32)

    footprint = np.ones(
        (2 * PEAK_NEIGHBOURHOOD_F + 1, 2 * PEAK_NEIGHBOURHOOD_T + 1),
        dtype=bool,
    )
    # maximum_filter output has the same shape as mag; mode='constant' pads
    # with 0 at borders so edge bins can still be peaks.
    local_max = maximum_filter(mag, footprint=footprint, mode="constant", cval=0.0)
    peaks_mask = (mag == local_max) & (mag > MIN_PEAK_AMPLITUDE)

    # peaks_mask shape: (MAX_FREQ_BIN, n_frames) → freq along axis 0, time axis 1
    freq_bins, frames = np.where(peaks_mask)
    if len(frames) == 0:
        return np.empty((0, 2), dtype=np.int32)

    # Return columns [frame, freq_bin]
    return np.column_stack([frames, freq_bins]).astype(np.int32)


def compute_hashes(
    peaks: np.ndarray,
    global_frame_offset: int = 0,
) -> list[tuple[int, int]]:
    """Return (hash_value, global_anchor_frame) pairs from a peaks array.

    peaks: (n_peaks, 2) int32 with columns [frame_idx, freq_bin].
    global_frame_offset: frame index of the first sample in this chunk within
        the full audio stream. Added to each anchor frame so the returned
        offsets are absolute within the film.

    Hash formula: f1 * MAX_FREQ_BIN * MAX_DELTA_T
                  + f2 * MAX_DELTA_T
                  + (dt - TARGET_T_MIN)
    where dt = t2 - t1 (in hop units), TARGET_T_MIN ≤ dt ≤ TARGET_T_MAX.

    At most FAN_OUT hashes are emitted per anchor peak; targets are taken in
    chronological order (the nearest-in-time ones first).
    """
    if len(peaks) == 0:
        return []

    # Sort peaks by frame so we can walk forward with a pointer.
    order = np.argsort(peaks[:, 0], kind="stable")
    peaks = peaks[order]
    n = len(peaks)

    result: list[tuple[int, int]] = []
    for i in range(n):
        t1 = int(peaks[i, 0])
        f1 = int(peaks[i, 1])
        count = 0
        for j in range(i + 1, n):
            t2 = int(peaks[j, 0])
            dt = t2 - t1
            if dt < TARGET_T_MIN:
                continue
            if dt > TARGET_T_MAX:
                break  # peaks are sorted; nothing further can be in range
            f2 = int(peaks[j, 1])
            hash_val = (
                f1 * MAX_FREQ_BIN * MAX_DELTA_T
                + f2 * MAX_DELTA_T
                + (dt - TARGET_T_MIN)
            )
            result.append((hash_val, global_frame_offset + t1))
            count += 1
            if count >= FAN_OUT:
                break

    return result


def hashes_for_audio(path: Path | str) -> list[tuple[int, int]]:
    """Return all (hash_value, global_anchor_frame) pairs for a media file.

    Streams audio via media.audio_chunks so the full file is never in RAM.
    Returns an empty list if the file has no audio (e.g. the_immigrant).

    Chunk-boundary note: peaks within TARGET_T_MAX frames (~400 ms) of the
    end of each 30 s chunk cannot be paired with peaks in the next chunk.
    With 30 s chunks this is < 1 % of pairings; acceptable for the first
    implementation.  The global frame offset is accumulated correctly so
    absolute anchor times are consistent across chunks.
    """
    all_hashes: list[tuple[int, int]] = []
    global_frame_offset = 0

    for chunk in media.audio_chunks(path):
        mag = stft_magnitude(chunk)
        if mag.shape[1] == 0:
            continue
        peaks = find_peaks(mag)
        all_hashes.extend(compute_hashes(peaks, global_frame_offset))
        global_frame_offset += mag.shape[1]  # frames consumed by this chunk

    return all_hashes
