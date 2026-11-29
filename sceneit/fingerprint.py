"""Audio fingerprinting via constellation-map hashing.

Implements the algorithm from:
  Wang, A. L-C. (2003). An Industrial-Strength Audio Search Algorithm.
  Proceedings of the 4th International Conference on Music Information
  Retrieval (ISMIR 2003), pp. 7–13.

Reimplemented from the paper; not copied from any reference repository.

Index path: hashes_for_audio → build_film_index (sceneit/index.py)
Query path: decode_clip_audio → clip_hashes → query_step_a (sceneit/index.py), inside sceneit.audio_query.query_index

All constants below are placeholders derived from the paper's description.
They will be tuned on split=dev once recall data exists; changing them
invalidates the index (rebuild required).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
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


def _anchor_rows(order: np.ndarray, anchor_mask: np.ndarray | None) -> Iterable[int]:
    """Rows of the frame-sorted peaks that are anchors: all, or the masked ones.

    anchor_mask is indexed like the unsorted input, so it is reordered with
    the same argsort as the peaks.
    """
    if anchor_mask is None:
        return range(len(order))
    mask = np.asarray(anchor_mask, dtype=bool)
    assert mask.shape == order.shape, (mask.shape, order.shape)
    return np.flatnonzero(mask[order]).tolist()


def _compute_hashes_global(
    all_peaks: np.ndarray,
    anchor_cutoff: int,
    anchor_mask: np.ndarray | None = None,
) -> list[tuple[int, int]]:
    """Emit (hash_val, global_anchor_frame) for anchors with frame ≤ anchor_cutoff.

    all_peaks: (n, 2) int32, columns [global_frame, freq_bin].  Peaks are
    already in global (film-level) frame coordinates.  All peaks are used as
    potential targets; only anchors with frame ≤ anchor_cutoff are emitted so
    that every anchor's full target zone [f+TARGET_T_MIN, f+TARGET_T_MAX] is
    guaranteed to lie within the accumulated peak buffer.

    anchor_mask: optional (n,) bool, one entry per row of all_peaks; only
    those rows are anchors (every peak is still a target). None: all rows.
    """
    if len(all_peaks) == 0:
        return []

    order = np.argsort(all_peaks[:, 0], kind="stable")
    peaks = all_peaks[order]
    n = len(peaks)

    result: list[tuple[int, int]] = []
    for i in _anchor_rows(order, anchor_mask):
        t1 = int(peaks[i, 0])
        if t1 > anchor_cutoff:
            break  # sorted; no further anchor in range
        f1 = int(peaks[i, 1])
        count = 0
        for j in range(i + 1, n):
            t2 = int(peaks[j, 0])
            dt = t2 - t1
            if dt < TARGET_T_MIN:
                continue
            if dt > TARGET_T_MAX:
                break
            f2 = int(peaks[j, 1])
            hash_val = (
                f1 * MAX_FREQ_BIN * MAX_DELTA_T
                + f2 * MAX_DELTA_T
                + (dt - TARGET_T_MIN)
            )
            result.append((hash_val, t1))
            count += 1
            if count >= FAN_OUT:
                break

    return result


def _hashes_from_chunks(
    chunks: Iterable[np.ndarray],
) -> list[tuple[int, int]]:
    """Fingerprint an audio stream given as an iterable of float32 sample arrays.

    Two corrections for chunk-boundary accuracy:

    1.  Sample carry — fixes frame-count drift.  The leftover samples at the end
        of each combined buffer (those that begin but cannot complete a new STFT
        frame) are prepended to the next chunk.  This makes the STFT continuous:
        every hop-aligned sample in the full stream belongs to exactly one frame,
        and global_sample_offset tracks which one.

    2.  Peak carry — fixes missed anchor-target pairings.  An anchor at frame f
        needs targets in [f+TARGET_T_MIN, f+TARGET_T_MAX]; if those frames lie
        past the edge of the current buffer the pairing would be incomplete.
        Peaks within TARGET_T_MAX frames of the buffer's right edge are held in
        pending_peaks and merged with the next chunk's peaks.  An anchor is
        emitted only once its entire target zone fits inside the accumulated
        peak buffer.
    """
    all_hashes: list[tuple[int, int]] = []
    sample_carry = np.empty(0, dtype=np.float32)
    pending_peaks = np.empty((0, 2), dtype=np.int32)
    global_sample_offset = 0   # global sample index of combined[0]
    last_global_frame = -1

    for chunk in chunks:
        chunk = np.asarray(chunk, dtype=np.float32)
        combined = (
            np.concatenate([sample_carry, chunk])
            if len(sample_carry) > 0
            else chunk
        )
        mag = stft_magnitude(combined)
        n_frames = mag.shape[1]
        if n_frames == 0:
            # Too short for a single frame; absorb into carry and wait.
            sample_carry = combined
            continue

        # Frame i of combined starts at global sample global_sample_offset + i*hop.
        gf_offset = global_sample_offset // FFT_HOP_SAMPLES

        # Advance carry and offset for the next iteration.
        sample_carry = combined[n_frames * FFT_HOP_SAMPLES:]
        global_sample_offset += n_frames * FFT_HOP_SAMPLES
        last_global_frame = gf_offset + n_frames - 1

        # Convert chunk-local peaks to global frame coordinates.
        local_peaks = find_peaks(mag)
        if len(local_peaks) > 0:
            global_peaks = local_peaks.copy()
            global_peaks[:, 0] += gf_offset
        else:
            global_peaks = np.empty((0, 2), dtype=np.int32)

        # Merge carried peaks from prior chunks with this chunk's peaks.
        if len(pending_peaks) > 0 and len(global_peaks) > 0:
            all_active = np.concatenate([pending_peaks, global_peaks], axis=0)
        elif len(pending_peaks) > 0:
            all_active = pending_peaks
        else:
            all_active = global_peaks

        # Emit only anchors whose full target zone lies inside all_active.
        cutoff = last_global_frame - TARGET_T_MAX
        all_hashes.extend(_compute_hashes_global(all_active, cutoff))

        # Carry forward peaks that haven't been emitted as anchors yet.
        if len(all_active) > 0:
            mask = all_active[:, 0] > cutoff
            pending_peaks = all_active[mask]
        else:
            pending_peaks = np.empty((0, 2), dtype=np.int32)

    # Final flush: emit all remaining pending peaks, using themselves as targets.
    # (Anchors near the stream end will have partial target zones — that is correct;
    # the same happens in single-chunk processing.)
    if len(pending_peaks) > 0 and last_global_frame >= 0:
        all_hashes.extend(_compute_hashes_global(pending_peaks, last_global_frame))

    return all_hashes


def compute_hashes(
    peaks: np.ndarray,
    global_frame_offset: int = 0,
    anchor_mask: np.ndarray | None = None,
) -> list[tuple[int, int]]:
    """Return (hash_value, global_anchor_frame) pairs from a peaks array.

    Thin wrapper around _compute_hashes_global: shifts local frame indices by
    global_frame_offset and emits all anchors (no cutoff).

    peaks: (n_peaks, 2) int32 with columns [local_frame_idx, freq_bin].
    global_frame_offset: added to each local frame index so returned anchor
        times are absolute within the film.

    Hash formula (in _compute_hashes_global):
        f1 * MAX_FREQ_BIN * MAX_DELTA_T + f2 * MAX_DELTA_T + (dt − TARGET_T_MIN)
    where dt = t2 − t1 in hop units, TARGET_T_MIN ≤ dt ≤ TARGET_T_MAX.
    At most FAN_OUT hashes per anchor; targets taken nearest-in-time first.

    anchor_mask: optional (n_peaks,) bool in the order of peaks; only those
    rows are anchors, every peak is still a target (speed search, step B).
    """
    if len(peaks) == 0:
        return []
    global_peaks = np.array(peaks, dtype=np.int32)
    global_peaks[:, 0] += global_frame_offset
    # No cutoff: emit every anchor in the array.
    return _compute_hashes_global(global_peaks, int(global_peaks[:, 0].max()), anchor_mask)


def hashes_for_audio(path: Path | str) -> list[tuple[int, int]]:
    """Return all (hash_value, global_anchor_frame) pairs for a media file.

    Streams audio via media.audio_chunks so the full file is never in RAM.
    Returns an empty list if the file has no audio (e.g. the_immigrant).

    Uses _hashes_from_chunks internally, which corrects for sample-level and
    peak-level chunk-boundary drift (see _hashes_from_chunks docstring).
    """
    return _hashes_from_chunks(media.audio_chunks(path))


# ---------------------------------------------------------------------------
# One decode per query clip, shared by every pass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ClipAudio:
    """A query clip's canonical audio, decoded once.

    chunks are media.audio_chunks' chunks as decoded; samples is their
    concatenation and peaks are find_peaks over the whole clip, in
    find_peaks' order.
    """

    chunks: tuple[np.ndarray, ...]
    samples: np.ndarray
    peaks: np.ndarray


def clip_samples(path: Path | str) -> np.ndarray:
    """The whole clip's canonical audio as one float32 array (clips are ≤ 30 s)."""
    chunks = list(media.audio_chunks(path))
    if not chunks:
        return np.empty(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def clip_peaks(samples: np.ndarray) -> np.ndarray:
    """(n, 2) [frame, bin] peaks of the whole clip, in find_peaks' order."""
    return find_peaks(stft_magnitude(samples))


def decode_clip_audio(path: Path | str) -> ClipAudio | None:
    """Decode a query clip once (one ffmpeg pass); None when it has no audio."""
    chunks = tuple(np.asarray(c, dtype=np.float32) for c in media.audio_chunks(path))
    if not chunks:
        return None
    samples = np.concatenate(chunks)
    return ClipAudio(chunks=chunks, samples=samples, peaks=clip_peaks(samples))


def clip_hashes(audio: ClipAudio) -> list[tuple[int, int]]:
    """The clip's step-A hashes, equal to hashes_for_audio on the same file.

    One chunk (every clip up to media.CHUNK_SECONDS): compute_hashes over
    the whole-clip peaks, which equals _hashes_from_chunks on that chunk
    (tested; B0 checked 90/90 real clips). Longer clips use the chunked
    hashing itself, so nothing silently differs.
    """
    if len(audio.chunks) == 1:
        return compute_hashes(audio.peaks)
    return _hashes_from_chunks(audio.chunks)
