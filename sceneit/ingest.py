"""Segment selection and clip cutting for real-film ingest.

Provides pure functions for choosing non-overlapping segments within a film
and cutting clean clips with ffmpeg. No knowledge of data/ paths or the
manifest; that belongs to scripts/build_clips.py.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from sceneit import media

# Why 10 s: long enough to contain several fingerprint landmarks; short enough
# that many non-overlapping clips fit in even a short film. Distorted versions
# share this duration.
CLIP_DURATION_SECONDS = 10.0

# Shared H.264 encoding settings used by cut_clip and distort.py so all clips
# in data/distorted/ have the same quality baseline.
VIDEO_ENCODE_PRESET = "veryfast"
VIDEO_ENCODE_CRF = "18"

# Why 30 s: skips typical opening/closing credits and fade-in/out sequences.
# The shortest catalogue film (le_squelette_joyeux, 80 s) still yields two
# clips with this margin.
MARGIN_SECONDS = 30.0

# 10 segments per indexed film give 5 dev + 5 test from the start, spread
# evenly across the film's timeline, so both splits see early, middle, and
# late scenes before any tuning begins.
N_SEGMENTS_POSITIVE = 10

# 4 segments per negative film; enough for false-accept rate estimates.
N_SEGMENTS_NEGATIVE = 4


@dataclass(frozen=True)
class CatalogueFilm:
    """One downloaded film and its fixed role in the evaluation."""

    film_id: str
    in_catalogue: bool          # True: indexed; False: negative queries only
    negative_split: str | None  # split for every clip of a negative film


# Catalogue as fixed in docs/status.md. Never alter after seeing results.
CATALOGUE = (
    CatalogueFilm("big_buck_bunny", True, None),
    CatalogueFilm("cosmos_laundromat", True, None),
    CatalogueFilm("tears_of_steel", True, None),
    CatalogueFilm("felix_busts_a_bubble", True, None),
    CatalogueFilm("one_week", True, None),
    CatalogueFilm("the_immigrant", True, None),
    CatalogueFilm("the_skeleton_dance", True, None),
    CatalogueFilm("caminandes_llamigos", False, "dev"),
    CatalogueFilm("gertie_the_dinosaur", False, "dev"),
    CatalogueFilm("elephants_dream", False, "test"),
    CatalogueFilm("le_squelette_joyeux", False, "test"),
)

# The films that go into the audio and video indexes, in catalogue order.
INDEXED_FILMS = tuple(film.film_id for film in CATALOGUE if film.in_catalogue)

# Where the user's downloaded films live. Read-only: nothing here is modified.
RAW_DIR = Path("data/raw")

# Container extensions found among the downloads, checked in this order.
RAW_EXTENSIONS = (".mp4", ".mpg")


def raw_film_path(film_id: str, raw_dir: Path | str = RAW_DIR) -> Path:
    """Return the raw film file for film_id, checking each RAW_EXTENSIONS entry.

    Raises FileNotFoundError if no file with a known extension exists.
    """
    raw_dir = Path(raw_dir)
    for ext in RAW_EXTENSIONS:
        candidate = raw_dir / f"{film_id}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"No raw film found for {film_id!r} in {raw_dir}")


@dataclass(frozen=True)
class ClipSpec:
    """Everything needed to identify and cut one clean clip."""

    film_id: str
    start_s: float     # exact start in the source film
    split: str         # "dev" or "test"
    in_catalogue: bool


def film_duration(path: Path | str) -> float:
    """Return the duration of a media file in seconds via ffprobe.

    Raises RuntimeError if ffprobe cannot open the file.
    """
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed for {path}: {result.stderr.strip()}"
        )
    return float(result.stdout.strip())


def segment_starts(duration: float, n: int) -> list[float]:
    """Return up to n evenly-spaced segment start times within the usable range.

    The usable range is [MARGIN_SECONDS, duration − MARGIN_SECONDS −
    CLIP_DURATION_SECONDS]. Returns fewer than n starts when the film is too
    short to fit n non-overlapping clips; returns [] when no clip fits.

    Results are fully deterministic (no random choices). Consecutive starts
    always differ by at least CLIP_DURATION_SECONDS, so clips never overlap.
    """
    if n <= 0:
        return []
    usable_start = MARGIN_SECONDS
    usable_end = duration - MARGIN_SECONDS - CLIP_DURATION_SECONDS
    if usable_end < usable_start:
        return []
    usable_range = usable_end - usable_start
    max_n = int(usable_range / CLIP_DURATION_SECONDS) + 1
    n = min(n, max_n)
    if n == 1:
        return [round((usable_start + usable_end) / 2, 3)]
    step = (usable_end - usable_start) / (n - 1)
    return [round(usable_start + i * step, 3) for i in range(n)]


def clip_specs_for_film(
    film_id: str,
    duration: float,
    in_catalogue: bool,
    forced_split: str | None = None,
) -> list[ClipSpec]:
    """Return one ClipSpec per segment for a single film.

    Positive films (in_catalogue=True, forced_split=None): segments alternate
    dev, test, dev, test … so both splits span the full film timeline.
    Negative films (forced_split='dev' or 'test'): all segments share that split.
    """
    n = N_SEGMENTS_POSITIVE if in_catalogue else N_SEGMENTS_NEGATIVE
    starts = segment_starts(duration, n)
    if forced_split is not None:
        return [
            ClipSpec(
                film_id=film_id,
                start_s=s,
                split=forced_split,
                in_catalogue=in_catalogue,
            )
            for s in starts
        ]
    # Alternate dev/test so both splits span the full timeline of the film,
    # not just one half each.
    return [
        ClipSpec(
            film_id=film_id,
            start_s=s,
            split="dev" if i % 2 == 0 else "test",
            in_catalogue=in_catalogue,
        )
        for i, s in enumerate(starts)
    ]


def cut_clip(
    film_path: Path | str,
    out_path: Path | str,
    start_s: float,
    duration_s: float = CLIP_DURATION_SECONDS,
) -> Path:
    """Cut one clip from film_path starting at start_s seconds.

    Re-encodes to H.264/AAC (or video-only if the source has no audio). Input-
    side fast seek combined with re-encoding gives an accurate start time: ffmpeg
    finds the nearest keyframe, decodes forward, and outputs content from exactly
    start_s.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # -map v:0 / -map a:0 mirror the explicit stream selection in media.py so
    # both paths always pick the same streams. With only -map v:0 and no audio
    # map, ffmpeg outputs a video-only file without needing -an.
    command = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-ss",
        str(start_s),
        "-i",
        str(film_path),
        "-t",
        str(duration_s),
        "-map",
        "v:0",
        "-c:v",
        "libx264",
        "-preset",
        VIDEO_ENCODE_PRESET,
        "-crf",
        VIDEO_ENCODE_CRF,
    ]
    if media.has_audio(film_path):
        command += ["-map", "a:0", "-c:a", "aac"]
    command.append(str(out_path))
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg clip cut failed for {film_path}: "
            f"{result.stderr.decode(errors='replace')}"
        )
    return out_path
