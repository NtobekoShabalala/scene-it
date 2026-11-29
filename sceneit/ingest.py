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

# 4 segments per negative film: the original evenly spaced set. Kept so those
# segments stay exactly where they are; more are added by fill_segment_starts.
N_SEGMENTS_NEGATIVE = 4

# Step N (2026-11-29): negative films are raised to as many segments as fit,
# up to this many, so fusion thresholds are not set on a thin negative set.
# Set by the task, not tuned.
N_SEGMENTS_NEGATIVE_MAX = 20

# Least free time between two segments placed by fill_segment_starts. Why:
# clips are re-encoded, and a guard band keeps a rounded frame from being
# shared by neighbouring clips. Not tuned.
MIN_SEGMENT_GAP_SECONDS = 1.0

# Segment starts are kept to the millisecond, as segment_starts rounds them.
# fill_segment_starts also compares gap spacings at this precision, so float
# noise in a gap's length (243.82 vs 243.82000000000005) cannot break a tie.
START_DECIMALS = 3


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
    # Added 2026-11-29 (user decision, before any result on these films):
    # more negative films, so the fusion thresholds rest on more than two.
    CatalogueFilm("night_of_the_living_dead", False, "dev"),
    CatalogueFilm("mclintock", False, "dev"),
    CatalogueFilm("his_girl_friday", False, "test"),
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


# Film durations probed so far, by film_id: each raw film is probed once per
# process, never once per query.
_FILM_SECONDS: dict[str, float] = {}


def indexed_film_seconds(film_id: str) -> float:
    """Duration in seconds of a catalogue film (ffprobe of its raw file, cached).

    Needs data/raw/ at query time; storing durations in the index is planned.
    """
    if film_id not in _FILM_SECONDS:
        _FILM_SECONDS[film_id] = film_duration(raw_film_path(film_id))
    return _FILM_SECONDS[film_id]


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


def _free_gaps(existing: list[float], story_end: float) -> list[tuple[float, float]]:
    """(from, to) free stretches where new segments may start and end.

    A segment covers [start, start + CLIP_DURATION_SECONDS]. The stretches lie
    between MARGIN_SECONDS and story_end − MARGIN_SECONDS, before, between
    and after the existing segments.
    """
    low = MARGIN_SECONDS
    high = story_end - MARGIN_SECONDS
    gaps = []
    for start in sorted(existing):
        gaps.append((low, start))
        low = start + CLIP_DURATION_SECONDS
    gaps.append((low, high))
    return gaps


def _spacing(gap_length: float, k: int) -> float:
    """Free space before, between and after k segments spread evenly in a gap."""
    return (gap_length - k * CLIP_DURATION_SECONDS) / (k + 1)


def _segments_per_gap(gaps: list[tuple[float, float]], to_add: int) -> list[int]:
    """How many new segments each gap gets, added one at a time.

    Each goes to the gap whose free spacing stays largest after taking it;
    a tie goes to the earlier gap. A gap takes one only while its spacing
    stays at least MIN_SEGMENT_GAP_SECONDS.
    """
    counts = [0] * len(gaps)
    for _ in range(to_add):
        spacings = [round(_spacing(end - begin, k + 1), START_DECIMALS)
                    for (begin, end), k in zip(gaps, counts)]
        best = max(range(len(gaps)), key=lambda i: (spacings[i], -i))
        if spacings[best] < MIN_SEGMENT_GAP_SECONDS:
            break
        counts[best] += 1
    return counts


def _overlaps(start: float, others: list[float]) -> bool:
    return any(abs(start - other) < CLIP_DURATION_SECONDS for other in others)


def fill_segment_starts(
    existing_starts: list[float], story_end: float, max_total: int
) -> list[float]:
    """New segment starts placed between and around existing_starts, sorted.

    Existing segments are never moved. Up to max_total segments per film in
    all (existing included). Within one gap the new segments are spread
    evenly, with equal free space before, between and after them, never less
    than MIN_SEGMENT_GAP_SECONDS (see _segments_per_gap). Deterministic: no
    random choices. Starts are rounded to START_DECIMALS, like segment_starts.
    """
    to_add = max(0, max_total - len(existing_starts))
    gaps = _free_gaps(existing_starts, story_end)
    new_starts = []
    for (begin, end), k in zip(gaps, _segments_per_gap(gaps, to_add)):
        free = _spacing(end - begin, k)
        new_starts += [
            round(begin + free + i * (free + CLIP_DURATION_SECONDS), START_DECIMALS)
            for i in range(k)
        ]
    for i, start in enumerate(new_starts):
        assert not _overlaps(start, list(existing_starts) + new_starts[:i]), start
    return sorted(new_starts)


def negative_segment_starts(story_end: float) -> list[float]:
    """Every segment start of a negative film, sorted: the one rule for negatives.

    First the N_SEGMENTS_NEGATIVE evenly spaced starts of the original rule,
    then fill_segment_starts around them up to N_SEGMENTS_NEGATIVE_MAX. A
    fresh build and the incremental route (scripts/build_clips.py
    --add-negative-segments) both come down to this, so they give the same
    starts.
    """
    first = segment_starts(story_end, N_SEGMENTS_NEGATIVE)
    return sorted(first + fill_segment_starts(first, story_end, N_SEGMENTS_NEGATIVE_MAX))


def clip_specs_for_film(
    film_id: str,
    duration: float,
    in_catalogue: bool,
    forced_split: str | None = None,
) -> list[ClipSpec]:
    """Return one ClipSpec per segment for a single film.

    Positive films (in_catalogue=True, forced_split=None): segments alternate
    dev, test, dev, test … so both splits span the full film timeline.
    Negative films (forced_split='dev' or 'test'): all segments share that
    split, placed by negative_segment_starts.
    """
    if forced_split is not None:
        starts = negative_segment_starts(duration)
        return [
            ClipSpec(
                film_id=film_id,
                start_s=s,
                split=forced_split,
                in_catalogue=in_catalogue,
            )
            for s in starts
        ]
    starts = segment_starts(duration, N_SEGMENTS_POSITIVE)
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
