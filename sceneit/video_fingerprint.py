"""DCT perceptual hash for video frames, after Zauner (2010).

Each sampled frame (VIDEO_HEIGHT px tall, from media.video_frames) becomes a
64-bit hash: BT.601 luma, area-downscaled to 32×32, 2-D DCT, the 8×8 block of
lowest non-DC frequencies, each bit = coefficient above the block's median.

Near-flat images (black, fades, plain cards) are skipped: every flat image
hashes to roughly the same bits, so they would match everything.

For crop handling, an index frame also gets one hash per portrait 9:16 window,
one window every WINDOW_STRIDE_PX from the left edge, the last flush right.

See docs/notes.md (Video fingerprint) for the source and the deviations.
"""

from __future__ import annotations

import cv2
import numpy as np
from scipy.fft import dctn

from sceneit.distort import crop_width_for_height

# BT.601 luma weights for R, G, B (ITU-R BT.601).
BT601_LUMA_WEIGHTS = np.array([0.299, 0.587, 0.114])

# Zauner (2010) / pHash: downscale to 32×32 before the DCT, so the hash sees
# only coarse structure and ignores fine noise and compression artefacts.
HASH_GRID = 32

# Side of the kept low-frequency DCT block: 8×8 = 64 bits.
DCT_KEEP = 8

HASH_BITS = DCT_KEEP * DCT_KEEP

# A 32×32 luma image with variance below this (grey levels², 0-255 scale; ~5
# levels standard deviation) is treated as flat and not hashed.
# Placeholder: to be checked against real fades and title cards on dev.
FLAT_VARIANCE_MAX = 25.0

# Step between portrait 9:16 windows on the VIDEO_HEIGHT-px frame. With 40 px
# wide windows, a 9:16 crop from anywhere is at most 2 px (5%) from a window.
# Experiment 2 used 5 evenly spaced windows; off-centre crops fell between them.
# Placeholder: to be measured against index size and latency on dev.
WINDOW_STRIDE_PX = 4

# window_no of the hash of the whole frame; windows are numbered 1, 2, ... left to right.
FULL_FRAME_WINDOW = 0


def luma(frame_rgb: np.ndarray) -> np.ndarray:
    """BT.601 luma of an (h, w, 3) RGB frame, as float64 (h, w)."""
    assert frame_rgb.ndim == 3 and frame_rgb.shape[2] == 3, frame_rgb.shape
    return frame_rgb.astype(np.float64) @ BT601_LUMA_WEIGHTS


def to_hash_grid(gray: np.ndarray) -> np.ndarray:
    """Area-downscale a 2-D luma image to HASH_GRID × HASH_GRID."""
    assert gray.ndim == 2, gray.shape
    assert min(gray.shape) >= 1
    return cv2.resize(
        gray.astype(np.float32),
        (HASH_GRID, HASH_GRID),
        interpolation=cv2.INTER_AREA,
    ).astype(np.float64)


def is_flat(grid: np.ndarray) -> bool:
    """True when a hash-grid image has too little variance to hash."""
    assert grid.shape == (HASH_GRID, HASH_GRID), grid.shape
    return float(grid.var()) < FLAT_VARIANCE_MAX


def dct_hash(grid: np.ndarray) -> int:
    """64-bit DCT hash of a HASH_GRID × HASH_GRID luma image.

    Keeps DCT rows and columns 1..DCT_KEEP (dropping row 0 and column 0, which
    hold the DC term and the pure horizontal/vertical averages), as pHash does,
    so the block has exactly 64 coefficients. Bit i is 1 where coefficient i
    is above the median; bit 0 is the most significant.
    """
    assert grid.shape == (HASH_GRID, HASH_GRID), grid.shape
    coefficients = dctn(grid, type=2, norm="ortho")
    block = coefficients[1 : DCT_KEEP + 1, 1 : DCT_KEEP + 1].ravel()
    bits = block > np.median(block)
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def hamming(a: int, b: int) -> int:
    """Number of differing bits between two hashes."""
    return (a ^ b).bit_count()


def window_boxes(width: int, height: int) -> list[tuple[int, int]]:
    """(x0, window_width) of portrait 9:16 windows, left to right.

    Windows start at x0 = 0, WINDOW_STRIDE_PX, 2·WINDOW_STRIDE_PX, ...; if the
    last step does not end flush with the right edge, one more window is added
    that does.
    """
    window_width = crop_width_for_height(height)
    assert window_width <= width, f"frame {width}×{height} narrower than 9:16"
    last_x0 = width - window_width
    starts = list(range(0, last_x0 + 1, WINDOW_STRIDE_PX))
    if starts[-1] != last_x0:
        starts.append(last_x0)
    return [(x0, window_width) for x0 in starts]


def _hash_unless_flat(gray: np.ndarray) -> int | None:
    grid = to_hash_grid(gray)
    return None if is_flat(grid) else dct_hash(grid)


def frame_hashes(frame_rgb: np.ndarray, with_windows: bool) -> list[tuple[int, int]]:
    """[(window_no, hash)] for one frame; flat images are left out.

    window_no FULL_FRAME_WINDOW is the whole frame. With with_windows, each
    portrait window (1, 2, ... from window_boxes) is cut and hashed too.
    """
    gray = luma(frame_rgb)
    images = [(FULL_FRAME_WINDOW, gray)]
    if with_windows:
        height, width = gray.shape
        for window_no, (x0, w) in enumerate(window_boxes(width, height), start=1):
            images.append((window_no, gray[:, x0 : x0 + w]))
    hashes = []
    for window_no, image in images:
        value = _hash_unless_flat(image)
        if value is not None:
            hashes.append((window_no, value))
    return hashes


def is_portrait(frame: np.ndarray) -> bool:
    """True when a frame is taller than it is wide."""
    height, width = frame.shape[:2]
    return width < height
