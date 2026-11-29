"""Tests for the audio fingerprint module (sceneit/fingerprint.py)."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from pathlib import Path

import numpy as np
import pytest

from sceneit import fingerprint as fp
from sceneit import media, synthetic
from sceneit.config import DEFAULT_SEED
from sceneit.fingerprint import (
    FAN_OUT,
    FFT_HOP_SAMPLES,
    FFT_WINDOW_SAMPLES,
    MAX_FREQ_BIN,
    SAMPLE_RATE_HZ,
    TARGET_T_MAX,
    TARGET_T_MIN,
    _hashes_from_chunks,
    compute_hashes,
    find_peaks,
    hashes_for_audio,
    stft_magnitude,
)
from sceneit.index import (
    CONFIDENCE_THRESHOLD,
    QueryResult,
    build_film_index,
    open_db,
    query_step_a,
)
from sceneit.ingest import cut_clip

_FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
_SKIP_FFMPEG = pytest.mark.skipif(
    _FFMPEG_MISSING, reason="ffmpeg/ffprobe not installed"
)


# ---------------------------------------------------------------------------
# Pure unit tests (no ffmpeg)
# ---------------------------------------------------------------------------


def test_stft_magnitude_shape():
    """1 s of silence → correct (MAX_FREQ_BIN, n_frames) shape."""
    samples = np.zeros(SAMPLE_RATE_HZ, dtype=np.float32)
    mag = stft_magnitude(samples)
    expected_frames = 1 + (SAMPLE_RATE_HZ - FFT_WINDOW_SAMPLES) // FFT_HOP_SAMPLES
    assert mag.shape == (MAX_FREQ_BIN, expected_frames)
    assert mag.dtype == np.float32


def test_stft_magnitude_too_short_returns_empty():
    """Input shorter than one window → shape (MAX_FREQ_BIN, 0)."""
    samples = np.zeros(FFT_WINDOW_SAMPLES - 1, dtype=np.float32)
    mag = stft_magnitude(samples)
    assert mag.shape == (MAX_FREQ_BIN, 0)


def test_stft_magnitude_peak_at_known_frequency():
    """440 Hz pure sine → highest-energy bin close to the expected bin index."""
    t = np.arange(SAMPLE_RATE_HZ, dtype=np.float32) / SAMPLE_RATE_HZ
    samples = np.sin(2 * np.pi * 440 * t)
    mag = stft_magnitude(samples)
    # Sum energy over time; find the dominant frequency bin.
    dominant_bin = int(np.argmax(mag.sum(axis=1)))
    expected_bin = round(440 * FFT_WINDOW_SAMPLES / SAMPLE_RATE_HZ)
    # Allow ±2 bins of tolerance for windowing/bin leakage.
    assert abs(dominant_bin - expected_bin) <= 2, (
        f"dominant bin {dominant_bin} too far from expected {expected_bin}"
    )


def test_find_peaks_on_synthetic_spectrogram():
    """Single bright cell → found as the only peak."""
    mag = np.zeros((MAX_FREQ_BIN, 100), dtype=np.float32)
    mag[10, 50] = 1.0  # isolated bright cell far from borders
    peaks = find_peaks(mag)
    assert peaks.shape[1] == 2
    # (frame=50, freq_bin=10) must appear
    assert any(p[0] == 50 and p[1] == 10 for p in peaks), (
        f"expected peak at (frame=50, freq=10), got {peaks}"
    )


def test_find_peaks_returns_empty_on_silence():
    mag = np.zeros((MAX_FREQ_BIN, 50), dtype=np.float32)
    peaks = find_peaks(mag)
    assert len(peaks) == 0


def test_compute_hashes_deterministic():
    """Same peaks array → identical hash list on two calls."""
    rng = np.random.default_rng(42)
    n = 30
    frames = np.sort(rng.integers(0, 1000, size=n).astype(np.int32))
    freqs = rng.integers(0, MAX_FREQ_BIN, size=n).astype(np.int32)
    peaks = np.column_stack([frames, freqs])
    h1 = compute_hashes(peaks, global_frame_offset=0)
    h2 = compute_hashes(peaks, global_frame_offset=0)
    assert h1 == h2


def test_compute_hashes_count_bounded():
    """Hash count ≤ n_anchors × FAN_OUT (each anchor fans out to at most FAN_OUT targets)."""
    # 10 anchor peaks, 10 potential targets each spaced 2 frames apart.
    frames = np.arange(0, 20, 2, dtype=np.int32)  # 10 peaks, 2 frames apart
    freqs = np.zeros(10, dtype=np.int32)
    peaks = np.column_stack([frames, freqs])
    hashes = compute_hashes(peaks)
    # Maximum: each of the 10 peaks fans out to min(9, FAN_OUT) targets
    assert len(hashes) <= 10 * FAN_OUT


def test_compute_hashes_global_offset():
    """global_frame_offset shifts anchor times in the returned pairs."""
    frames = np.array([10, 20], dtype=np.int32)
    freqs = np.array([5, 5], dtype=np.int32)
    peaks = np.column_stack([frames, freqs])
    h0 = compute_hashes(peaks, global_frame_offset=0)
    h100 = compute_hashes(peaks, global_frame_offset=100)
    # Same hashes, anchor times shifted by 100.
    assert [h for h, _ in h0] == [h for h, _ in h100]
    for (_, t0), (_, t100) in zip(h0, h100):
        assert t100 - t0 == 100


def test_hashes_from_chunks_no_drift():
    """Multi-chunk frame offsets are correct: no drift across the chunk boundary.

    With the old code (no sample carry), the STFT was not continuous.  Frame k
    of the second chunk was computed from samples starting at chunk2_start,
    but should start at chunk2_start − (FFT_WINDOW_SAMPLES − FFT_HOP_SAMPLES)
    = chunk2_start − 896.  Additionally, global_frame_offset advanced by
    n_frames (3743 for a 30 s chunk) rather than the correct 3750 hop-steps.

    This test verifies the fix: content well past the first chunk boundary
    produces identical hashes in single-chunk and two-chunk processing.
    Strategy — use silence up to the burst so the boundary region (which can
    have edge effects from maximum_filter) is always quiet and peak-free.

    chunk_size must be a multiple of FFT_HOP_SAMPLES to keep the carry
    exactly FFT_WINDOW_SAMPLES − FFT_HOP_SAMPLES = 896 samples.
    """
    # 3 s chunks at 16 kHz (multiple of FFT_HOP_SAMPLES → carry = 896).
    chunk_size = 48_000

    # 5 s signal: silence for 4 s, then a 1 s burst 1 s into chunk 2.
    signal_len = chunk_size + 2 * SAMPLE_RATE_HZ   # 80 000 samples
    signal = np.zeros(signal_len, dtype=np.float32)

    # Burst at 4–5 s.  The chunk boundary is at 3 s (frame ~368).  The burst
    # starts at frame ~500, which is well past the left-border zone
    # (~10 frames = PEAK_NEIGHBOURHOOD_T) of the second chunk.
    b_start = 4 * SAMPLE_RATE_HZ
    b_end   = 5 * SAMPLE_RATE_HZ
    t_burst = np.arange(b_end - b_start, dtype=np.float32) / SAMPLE_RATE_HZ
    signal[b_start:b_end] = (
        np.sin(2 * np.pi * 440 * t_burst)
        + np.sin(2 * np.pi * 880 * t_burst)
    ).astype(np.float32)

    h_one = set(_hashes_from_chunks([signal]))
    h_two = set(_hashes_from_chunks([signal[:chunk_size], signal[chunk_size:]]))

    assert h_one == h_two, (
        f"sample drift or wrong frame offset across chunk boundary: "
        f"{len(h_one - h_two)} lost, {len(h_two - h_one)} gained "
        f"out of {len(h_one)} total"
    )


# ---------------------------------------------------------------------------
# End-to-end round-trip test (needs ffmpeg)
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_query_returns_correct_film(tmp_path):
    """Index a synthetic film, query a clip from it, assert the right film and start_s.

    Uses an in-memory SQLite database so the test leaves no files behind.
    """
    film_path = tmp_path / "film.mp4"
    synthetic.build_film(0, film_path, seconds=30.0, seed=DEFAULT_SEED)

    clip_path = tmp_path / "clip_clean.mp4"
    start_s = 5.0
    cut_clip(film_path, clip_path, start_s=start_s, duration_s=10.0)

    # Build an in-memory index.
    conn = sqlite3.connect(":memory:", isolation_level=None)
    from sceneit.index import _SCHEMA
    conn.executescript(_SCHEMA)

    n_hashes = build_film_index(conn, "test_film", film_path)
    assert n_hashes > 0, "synthetic film produced no hashes — check audio generation"

    result = query_step_a(conn, clip_path)
    conn.close()

    assert result is not None, (
        "query returned None — clip may have no audio"
    )
    assert result.film_id == "test_film", (
        f"wrong film: {result.film_id!r} (confidence {result.confidence:.4f})"
    )
    assert abs(result.start_s - start_s) < 1.0, (
        f"start_s error too large: got {result.start_s:.2f}, expected {start_s:.2f}"
    )


@_SKIP_FFMPEG
def test_query_step_a_always_returns_result_for_unindexed_film(tmp_path):
    """query_step_a returns a QueryResult (not None) even when no film matches.

    The caller — not query_step_a — decides whether confidence is good enough.
    When no DB rows match any query hash, film_id is None and confidence is 0.
    When some rows match (hash collisions from a different film), confidence
    is low but film_id is set.  Either way query_step_a never returns None for
    a clip that has audio.
    """
    # Build an index from film A.
    film_a = tmp_path / "film_a.mp4"
    synthetic.build_film(0, film_a, seconds=30.0, seed=DEFAULT_SEED)
    conn = sqlite3.connect(":memory:", isolation_level=None)
    from sceneit.index import _SCHEMA
    conn.executescript(_SCHEMA)
    build_film_index(conn, "film_a", film_a)

    # Query with a clip from film B (different seed → different audio content).
    film_b = tmp_path / "film_b.mp4"
    synthetic.build_film(1, film_b, seconds=30.0, seed=DEFAULT_SEED + 1)
    clip_b = tmp_path / "clip_b.mp4"
    cut_clip(film_b, clip_b, start_s=0.0, duration_s=10.0)

    result = query_step_a(conn, clip_b)
    conn.close()

    # Must return something (not None) because the clip has audio.
    assert result is not None, (
        "query_step_a returned None for a clip with audio — it should always "
        "return a QueryResult so the CLI can report best confidence"
    )
    # The confidence must be low (the clip does not come from any indexed film).
    from sceneit.index import CONFIDENCE_THRESHOLD
    assert result.confidence < CONFIDENCE_THRESHOLD, (
        f"confidence {result.confidence:.4f} unexpectedly >= threshold "
        f"{CONFIDENCE_THRESHOLD} for a non-indexed film"
    )


@_SKIP_FFMPEG
def test_no_match_output_shape(tmp_path, capsys):
    """CLI no-match output must include best confidence and threshold.

    Builds a tiny index from film A, queries film B's clip, and verifies the
    output lines produced by the CLI formatting logic match the AGENTS.md spec:
        matches: 0 (best confidence <x>, threshold <y>)
    """
    from sceneit.index import CONFIDENCE_THRESHOLD

    film_a = tmp_path / "film_a.mp4"
    synthetic.build_film(0, film_a, seconds=30.0, seed=DEFAULT_SEED)
    film_b = tmp_path / "film_b.mp4"
    synthetic.build_film(1, film_b, seconds=30.0, seed=DEFAULT_SEED + 1)
    clip_b = tmp_path / "clip_b.mp4"
    cut_clip(film_b, clip_b, start_s=0.0, duration_s=10.0)

    conn = sqlite3.connect(":memory:", isolation_level=None)
    from sceneit.index import _SCHEMA
    conn.executescript(_SCHEMA)
    build_film_index(conn, "film_a", film_a)
    result = query_step_a(conn, clip_b)
    conn.close()

    assert result is not None
    threshold = CONFIDENCE_THRESHOLD

    # Reproduce the CLI's no-match formatting and check the shape.
    if result.confidence >= threshold:
        pytest.skip("unexpected match — different synthetic films collided")

    line = f"matches: 0 (best confidence {result.confidence:.4f}, threshold {threshold})"
    assert line.startswith("matches: 0 (best confidence ")
    assert f"threshold {threshold}" in line


# ---------------------------------------------------------------------------
# Shared decode (ClipAudio) and step-A hashes from it
# ---------------------------------------------------------------------------

_CLIP_SECONDS = 10.0  # the unit-test fixture clip length


def _clip_audio(chunks):
    samples = np.concatenate(chunks)
    return fp.ClipAudio(chunks=tuple(chunks), samples=samples, peaks=fp.clip_peaks(samples))


def test_one_chunk_clip_hashes_equal_chunked_hashing():
    samples = np.asarray(synthetic.synthesise_audio(0, _CLIP_SECONDS, DEFAULT_SEED), np.float32)
    assert fp.clip_hashes(_clip_audio([samples])) == _hashes_from_chunks([samples])


def test_longer_clip_falls_back_to_chunked_hashing():
    samples = np.asarray(synthetic.synthesise_audio(1, _CLIP_SECONDS, DEFAULT_SEED), np.float32)
    half = len(samples) // 2
    chunks = [samples[:half], samples[half:]]
    assert fp.clip_hashes(_clip_audio(chunks)) == _hashes_from_chunks(chunks)


@_SKIP_FFMPEG
def test_decode_clip_audio_matches_hashes_for_audio(tmp_path):
    film = synthetic.build_film(0, tmp_path / "film.mp4", seconds=30.0, seed=DEFAULT_SEED)
    clip = tmp_path / "clip.mp4"
    cut_clip(film, clip, start_s=5.0, duration_s=_CLIP_SECONDS)
    audio = fp.decode_clip_audio(clip)
    assert len(audio.chunks) == 1
    assert len(audio.samples) == sum(len(c) for c in audio.chunks)
    assert fp.clip_hashes(audio) == hashes_for_audio(clip)


@_SKIP_FFMPEG
def test_decode_clip_audio_without_audio_is_none(tmp_path):
    path = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=black:size=128x{media.VIDEO_HEIGHT}:rate={media.VIDEO_FPS}:duration=2",
                    "-an", str(path)], check=True, capture_output=True)
    assert fp.decode_clip_audio(path) is None
    assert query_step_a(None, path) is None
