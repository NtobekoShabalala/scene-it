"""The front-end decoder must produce the canonical audio and video form."""

import shutil
import subprocess
import threading

import numpy as np
import pytest

from sceneit import media, synthetic
from sceneit.config import DEFAULT_SEED

_FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
_SKIP_FFMPEG = pytest.mark.skipif(
    _FFMPEG_MISSING, reason="ffmpeg/ffprobe not installed"
)


# The synthetic films are 640×360 (16:9); at VIDEO_HEIGHT = 72 that is 128 wide.
SYNTHETIC_SCALED_WIDTH = 128

SILENT_WIDTH = 128

# Below VIDEO_HEIGHT, so decoding it would need an upscale.
SHORT_SOURCE_SIZE = (64, 36)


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
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            (
                f"color=black:size={SILENT_WIDTH}x{media.VIDEO_HEIGHT}"
                f":rate={media.VIDEO_FPS}:duration=2"
            ),
            "-an",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


# ---------------------------------------------------------------------------
# audio_chunks
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_audio_chunks_produce_mono_float32(tiny_film):
    chunks = list(media.audio_chunks(tiny_film))
    assert len(chunks) > 0
    for chunk in chunks:
        assert chunk.ndim == 1
        assert chunk.dtype == np.float32


@_SKIP_FFMPEG
def test_audio_chunks_match_canonical_rate(tiny_film):
    all_samples = np.concatenate(list(media.audio_chunks(tiny_film)))
    # 2 s film; allow 5% tolerance for codec rounding
    assert len(all_samples) == pytest.approx(2 * media.SAMPLE_RATE_HZ, rel=0.05)


@_SKIP_FFMPEG
def test_audio_chunks_empty_for_silent_film(silent_film):
    assert list(media.audio_chunks(silent_film)) == []


@_SKIP_FFMPEG
def test_early_exit_from_audio_does_not_hang(tiny_film):
    """Breaking after one 1 s chunk must not leave a hanging ffmpeg process."""
    done = threading.Event()

    def consume_one():
        for _ in media.audio_chunks(tiny_film, chunk_seconds=1):
            break
        done.set()

    t = threading.Thread(target=consume_one, daemon=True)
    t.start()
    t.join(timeout=5.0)
    assert done.is_set(), "audio_chunks did not return after break (process may have hung)"


# ---------------------------------------------------------------------------
# video_frames
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_video_frames_have_canonical_shape(tiny_film):
    frames = list(media.video_frames(tiny_film))
    assert len(frames) > 0
    for frame in frames:
        assert frame.shape == (media.VIDEO_HEIGHT, SYNTHETIC_SCALED_WIDTH, 3)
        assert frame.dtype == np.uint8


@_SKIP_FFMPEG
def test_video_frames_refuse_to_upscale(tmp_path):
    width, height = SHORT_SOURCE_SIZE
    small = tmp_path / "small.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
            "-i", f"color=gray:size={width}x{height}:rate={media.VIDEO_FPS}:duration=1",
            str(small),
        ],
        check=True,
        capture_output=True,
    )
    with pytest.raises(AssertionError, match="refusing to upscale"):
        next(media.video_frames(small))


@pytest.mark.parametrize(
    "source, expected_width",
    [
        ((1920, 1080), 128),  # 16:9
        ((640, 480), 96),     # 4:3
        ((720, 480), 108),    # felix: stored pixels, SAR ignored
        ((270, 480), 40),     # 9:16 crop clip
        ((1920, 804), 172),   # cosmos_laundromat, 2.39:1
        ((1462, 1080), 98),   # the_skeleton_dance
    ],
)
def test_scaled_width_keeps_aspect_and_is_even(source, expected_width):
    assert media.scaled_width(*source) == expected_width


@_SKIP_FFMPEG
def test_video_size_reports_stored_pixels(tiny_film):
    assert media.video_size(tiny_film) == (synthetic.FRAME_WIDTH, synthetic.FRAME_HEIGHT)


@_SKIP_FFMPEG
def test_has_video_true_for_film(tiny_film):
    assert media.has_video(tiny_film) is True


@_SKIP_FFMPEG
def test_video_frame_count_matches_canonical_fps(tiny_film):
    frames = list(media.video_frames(tiny_film))
    # 2 s film at VIDEO_FPS; allow ±1 frame for rounding
    assert len(frames) == pytest.approx(2 * media.VIDEO_FPS, abs=1)


@_SKIP_FFMPEG
def test_early_exit_from_video_does_not_hang(tiny_film):
    """Breaking after one frame must not leave a hanging ffmpeg process."""
    done = threading.Event()

    def consume_one():
        for _ in media.video_frames(tiny_film):
            break
        done.set()

    t = threading.Thread(target=consume_one, daemon=True)
    t.start()
    t.join(timeout=5.0)
    assert done.is_set(), "video_frames did not return after break (process may have hung)"


# ---------------------------------------------------------------------------
# has_audio
# ---------------------------------------------------------------------------


@_SKIP_FFMPEG
def test_has_audio_true_for_film_with_audio(tiny_film):
    assert media.has_audio(tiny_film) is True


@_SKIP_FFMPEG
def test_has_audio_false_for_silent_film(silent_film):
    assert media.has_audio(silent_film) is False


@_SKIP_FFMPEG
def test_has_audio_raises_for_missing_file():
    with pytest.raises(RuntimeError, match="ffprobe failed"):
        media.has_audio("/nonexistent/no_such_file.mp4")
