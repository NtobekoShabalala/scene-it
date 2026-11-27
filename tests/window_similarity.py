"""Coarse descriptors for asking "are two 3 s windows nearly the same?".

If two windows of the catalogue are near-identical, a matcher can return the
wrong start time -- or the wrong film -- and the metrics would show it as a
mysterious failure. The generator must therefore not repeat itself, and these
descriptors are how the test checks that.

Both descriptors ignore overall level (audio has its per-frame mean removed in
the log domain, video is centred over the whole window), so a window matches
only if its content repeats, not if it is merely louder or brighter. Video keeps
all three colour channels: the generator gives each scene its own base colour,
and discarding colour made every frame look like the same bright box.
"""

from __future__ import annotations

import numpy as np

WINDOW_SECONDS = 3.0
AUDIO_FRAME_SAMPLES = 1024
AUDIO_HOP_SAMPLES = 512
AUDIO_BAND_COUNT = 64
VIDEO_GRID_ROWS = 36
VIDEO_GRID_COLUMNS = 40
VIDEO_FRAME_STRIDE = 9


def audio_descriptor(samples: np.ndarray) -> np.ndarray:
    """Log band energies over time, per-frame mean removed, unit length."""
    frame_offsets = np.arange(AUDIO_FRAME_SAMPLES)[None, :]
    hop_offsets = AUDIO_HOP_SAMPLES * np.arange(
        1 + (len(samples) - AUDIO_FRAME_SAMPLES) // AUDIO_HOP_SAMPLES
    )[:, None]
    frames = samples[frame_offsets + hop_offsets] * np.hanning(AUDIO_FRAME_SAMPLES)
    spectrum = np.abs(np.fft.rfft(frames, axis=1))

    band_edges = np.unique(
        np.geomspace(1, spectrum.shape[1] - 1, AUDIO_BAND_COUNT + 1).astype(int)
    )
    bands = np.add.reduceat(spectrum, band_edges[:-1], axis=1)[:, :AUDIO_BAND_COUNT]
    log_bands = np.log(bands + 1e-8)
    log_bands -= log_bands.mean(axis=1, keepdims=True)

    flat = log_bands.ravel()
    return flat / np.linalg.norm(flat)


def video_descriptor(frames: list[np.ndarray]) -> np.ndarray:
    """Downsampled colour frames in time order, centred and unit length."""
    parts = []
    for frame in frames[::VIDEO_FRAME_STRIDE]:
        rows = frame.shape[0] // VIDEO_GRID_ROWS
        columns = frame.shape[1] // VIDEO_GRID_COLUMNS
        region = frame[: rows * VIDEO_GRID_ROWS, : columns * VIDEO_GRID_COLUMNS]
        grid = region.astype(np.float64).reshape(
            VIDEO_GRID_ROWS, rows, VIDEO_GRID_COLUMNS, columns, frame.shape[2]
        )
        parts.append(grid.mean(axis=(1, 3)).ravel())
    flat = np.concatenate(parts)
    flat -= flat.mean()
    return flat / np.linalg.norm(flat)


def highest_cosine_similarity(descriptors: np.ndarray) -> float:
    """Largest cosine similarity between two different rows, ignoring self-pairs."""
    descriptors = descriptors / np.linalg.norm(descriptors, axis=1, keepdims=True)
    similarity = descriptors @ descriptors.T
    np.fill_diagonal(similarity, -np.inf)
    return float(similarity.max())
