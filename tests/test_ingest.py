"""Segment selection and clip cutting must be deterministic and correct."""

import json
import shutil
import subprocess

import numpy as np
import pytest

from sceneit import ingest, synthetic
from sceneit.config import DEFAULT_SEED

_FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
_SKIP_FFMPEG = pytest.mark.skipif(
    _FFMPEG_MISSING, reason="ffmpeg/ffprobe not installed"
)


@pytest.fixture
def tiny_film(tmp_path):
    """A 2 s synthetic film with both audio and video."""
    return synthetic.build_film(0, tmp_path / "film.mp4", seconds=2.0, seed=DEFAULT_SEED)


@pytest.fixture
def silent_film(tmp_path):
    """A 2 s video-only file: no audio stream."""
    path = tmp_path / "silent.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi",
            "-i", "color=black:size=64x36:rate=5:duration=2",
            "-an",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


# ---------------------------------------------------------------------------
# segment_starts — pure function, no ffmpeg needed
# ---------------------------------------------------------------------------


def test_segment_starts_within_margins():
    starts = ingest.segment_starts(duration=200.0, n=4)
    assert len(starts) == 4
    for s in starts:
        assert s >= ingest.MARGIN_SECONDS
        assert s <= 200.0 - ingest.MARGIN_SECONDS - ingest.CLIP_DURATION_SECONDS


def test_segment_starts_non_overlapping():
    starts = ingest.segment_starts(duration=300.0, n=4)
    assert len(starts) == 4
    for a, b in zip(starts, starts[1:]):
        assert b - a >= ingest.CLIP_DURATION_SECONDS


def test_segment_starts_deterministic():
    first = ingest.segment_starts(duration=500.0, n=4)
    second = ingest.segment_starts(duration=500.0, n=4)
    assert first == second


def test_segment_starts_capped_for_short_film():
    # 80 s film: usable range is 30–40 s, fits at most 2 clips, not 4
    starts = ingest.segment_starts(duration=80.0, n=4)
    assert len(starts) < 4
    assert len(starts) >= 1


def test_segment_starts_empty_when_film_too_short():
    # Usable end < usable start: no clip can fit within the margins
    starts = ingest.segment_starts(duration=65.0, n=1)
    assert starts == []


# ---------------------------------------------------------------------------
# clip_specs_for_film — pure function, no ffmpeg needed
# ---------------------------------------------------------------------------


def test_clip_specs_for_positive_film_has_dev_and_test():
    specs = ingest.clip_specs_for_film(
        film_id="test_film", duration=200.0, in_catalogue=True
    )
    splits = {spec.split for spec in specs}
    assert "dev" in splits
    assert "test" in splits
    assert all(spec.in_catalogue for spec in specs)


def test_clip_specs_for_positive_film_alternates_dev_test():
    # Use a long film so the cap does not reduce n below N_SEGMENTS_POSITIVE.
    specs = ingest.clip_specs_for_film(
        film_id="test_film", duration=500.0, in_catalogue=True
    )
    assert len(specs) == ingest.N_SEGMENTS_POSITIVE
    for i, spec in enumerate(specs):
        expected = "dev" if i % 2 == 0 else "test"
        assert spec.split == expected, (
            f"segment {i}: expected split={expected!r}, got {spec.split!r}"
        )


def test_negative_segment_starts_keeps_the_original_four_then_fills():
    starts = ingest.negative_segment_starts(568.0)
    first = ingest.segment_starts(568.0, ingest.N_SEGMENTS_NEGATIVE)
    assert set(first) <= set(starts)
    assert starts == sorted(first + ingest.fill_segment_starts(first, 568.0, 20))
    assert len(starts) == ingest.N_SEGMENTS_NEGATIVE_MAX


def test_clip_specs_for_negative_film_use_the_negative_rule():
    specs = ingest.clip_specs_for_film("neg_film", 568.0, in_catalogue=False,
                                       forced_split="dev")
    assert [spec.start_s for spec in specs] == ingest.negative_segment_starts(568.0)


def test_clip_specs_for_negative_film_all_one_split():
    specs = ingest.clip_specs_for_film(
        film_id="neg_film", duration=200.0, in_catalogue=False, forced_split="dev"
    )
    assert len(specs) > 0
    assert all(spec.split == "dev" for spec in specs)
    assert all(not spec.in_catalogue for spec in specs)


# ---------------------------------------------------------------------------
# film_duration — needs ffprobe
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_film_duration_matches_encoded_length(tiny_film):
    duration = ingest.film_duration(tiny_film)
    assert duration == pytest.approx(2.0, abs=0.2)


# ---------------------------------------------------------------------------
# cut_clip — needs ffmpeg
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_cut_clip_produces_correct_duration(tiny_film, tmp_path):
    out = tmp_path / "clip.mp4"
    ingest.cut_clip(tiny_film, out, start_s=0.0, duration_s=1.0)
    assert out.exists()
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "json",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    duration = float(json.loads(probe.stdout)["format"]["duration"])
    assert duration == pytest.approx(1.0, abs=0.2)


@_SKIP_FFMPEG
def test_cut_clip_handles_no_audio(silent_film, tmp_path):
    out = tmp_path / "clip.mp4"
    ingest.cut_clip(silent_film, out, start_s=0.0, duration_s=1.0)
    assert out.exists()
    probe = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "", "expected no audio stream in clip"


def _decode_first_frame(path, seek_s: float = 0.0) -> np.ndarray:
    """Return the first video frame as a (36, 64, 3) uint8 array.

    Decodes at 64×36 (the descriptor grid) so comparisons are fast and
    compression artefacts are small relative to frame-to-frame differences.
    """
    cmd = ["ffmpeg", "-loglevel", "error"]
    if seek_s > 0:
        cmd += ["-ss", str(seek_s)]
    cmd += [
        "-i", str(path),
        "-frames:v", "1",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", "64x36",
        "pipe:1",
    ]
    result = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(result.stdout, dtype=np.uint8).reshape(36, 64, 3).copy()


@_SKIP_FFMPEG
def test_cut_clip_first_frame_matches_source(tiny_film, tmp_path):
    """The first frame of a cut clip must match the source at start_s.

    A correct input-seek + re-encode produces a clip whose first frame is
    the source frame at start_s. If the seek landed on the wrong keyframe
    (and accurate-decode was skipped), the bright moving box would shift
    ~100 px and the mean absolute error would far exceed the threshold.
    """
    start_s = 0.5
    out = tmp_path / "clip.mp4"
    ingest.cut_clip(tiny_film, out, start_s=start_s, duration_s=1.0)

    source_frame = _decode_first_frame(tiny_film, seek_s=start_s)
    clip_frame = _decode_first_frame(out)

    mae = np.abs(source_frame.astype(np.int32) - clip_frame.astype(np.int32)).mean()
    assert mae < 20.0, (
        f"clip first frame differs from source at {start_s}s: MAE={mae:.1f} "
        "(cut may have landed on the wrong keyframe)"
    )


def test_raw_film_path_finds_mp4_before_mpg(tmp_path):
    (tmp_path / "film.mp4").write_bytes(b"")
    (tmp_path / "film.mpg").write_bytes(b"")
    assert ingest.raw_film_path("film", tmp_path) == tmp_path / "film.mp4"


def test_raw_film_path_falls_back_to_mpg(tmp_path):
    (tmp_path / "film.mpg").write_bytes(b"")
    assert ingest.raw_film_path("film", tmp_path) == tmp_path / "film.mpg"


def test_raw_film_path_missing_film_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        ingest.raw_film_path("film", tmp_path)


# --- fill_segment_starts (step N: more negative segments) -------------------


def _overlap_free(starts):
    ordered = sorted(starts)
    return all(b - a >= ingest.CLIP_DURATION_SECONDS for a, b in zip(ordered, ordered[1:]))


def test_fill_segment_starts_caminandes_one_per_12s_gap():
    # Story end 136 s; existing every 22 s: three 12 s gaps, one segment each.
    assert ingest.fill_segment_starts([30.0, 52.0, 74.0, 96.0], 136.0, 20) == [41.0, 63.0, 85.0]


def test_fill_segment_starts_no_room_returns_empty():
    # le_squelette_joyeux: two existing segments already fill the usable range.
    assert ingest.fill_segment_starts([30.0, 40.256], 80.256, 20) == []


def test_fill_segment_starts_respects_cap_and_keeps_existing_apart():
    existing = [30.0, 196.0, 362.0, 528.0]
    new = ingest.fill_segment_starts(existing, 568.0, 20)
    assert len(new) == 16
    assert _overlap_free(existing + new)
    assert all(ingest.MARGIN_SECONDS <= s <= 568.0 - 40.0 for s in new)
    assert ingest.fill_segment_starts(existing, 568.0, 4) == []
    assert ingest.fill_segment_starts(existing, 568.0, 5) == [113.0]


def test_fill_segment_starts_tie_goes_to_earlier_gap_despite_float_noise():
    # Gertie: three equal gaps (the last 243.82000000000005 s in floats).
    existing = [30.0, 283.82, 537.64, 791.46]
    new = ingest.fill_segment_starts(existing, 831.460136, 20)
    per_gap = [sum(a < s < b for s in new) for a, b in zip(existing, existing[1:])]
    assert per_gap == [6, 5, 5]
    assert new == ingest.fill_segment_starts(existing, 831.460136, 20)   # deterministic


def test_fill_segment_starts_keeps_the_guard_band():
    # A 11.5 s gap leaves 0.75 s each side: below MIN_SEGMENT_GAP_SECONDS.
    assert ingest.fill_segment_starts([30.0, 51.5], 101.5, 20) == []
    new = ingest.fill_segment_starts([30.0, 52.0], 102.0, 20)
    assert new == [41.0]
    assert new[0] - 40.0 >= ingest.MIN_SEGMENT_GAP_SECONDS


def test_indexed_film_seconds_probes_each_film_once(monkeypatch):
    probed = []
    monkeypatch.setattr(ingest, "_FILM_SECONDS", {})
    monkeypatch.setattr(ingest, "raw_film_path", lambda film_id: f"{film_id}.mp4")
    monkeypatch.setattr(ingest, "film_duration", lambda path: probed.append(path) or 123.4)
    assert ingest.indexed_film_seconds("x") == 123.4
    assert ingest.indexed_film_seconds("x") == 123.4
    assert ingest.indexed_film_seconds("y") == 123.4
    assert probed == ["x.mp4", "y.mp4"]
