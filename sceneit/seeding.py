"""Seeded random streams, one per clip and purpose.

Moved here unchanged from sceneit/distort.py (2026-12-03) so that the scripts
of the sealed real-world set can draw seeded choices without loading the
distortion generator.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from sceneit.config import DEFAULT_SEED


def clip_rng(
    clip_path: Path | str,
    seed: int = DEFAULT_SEED,
    distortion_type: str = "",
) -> np.random.Generator:
    """Return a deterministic RNG for one clip (and optionally one distortion type).

    Pass clip_path as the manifest-relative string (e.g.
    ``"data/distorted/film_30.0s_clean.mp4"``) so the hash is stable
    regardless of where the project lives.  Uses sha256; hash() is
    randomised across Python sessions.

    When distortion_type is given, the hash is derived from
    ``"{clip_path}:{distortion_type}"`` so each distortion gets an
    independent RNG stream.
    """
    combined = f"{clip_path}:{distortion_type}" if distortion_type else str(clip_path)
    h = int(hashlib.sha256(combined.encode()).hexdigest(), 16)
    h &= 0xFFFF_FFFF_FFFF_FFFF
    return np.random.default_rng(seed ^ h)
