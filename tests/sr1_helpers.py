"""Hand-made segments and recordings for the SR-1 tests (no real clip is opened)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_sr1_recordings as mk  # noqa: E402
import sr1_manifest as sm  # noqa: E402

SEED = 1234
WIDE = (1920, 1080)


def segment(film="one_week", start=30.0, known=True, half=sm.DESIGN):
    return sm.Segment(film, start, known, Path(f"{film}_clean.mp4"), Path(f"{film}_crop.mp4"), half)


def job(layout, size=WIDE, borders=mk.NO_BORDERS, sound="s.m4a", **kwargs):
    return mk.make_job(layout, segment(**kwargs), size, sound, borders, SEED)


def recording(layout, **kwargs):
    return job(layout, **kwargs).recording
