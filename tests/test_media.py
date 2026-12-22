"""The front-end decoder must produce the canonical audio and video form."""

import shutil
import subprocess
import threading

import numpy as np
import pytest
import turned_clips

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
def test_video_size_without_a_flag_is_the_stored_size(tiny_film):
    assert media.video_size(tiny_film) == (synthetic.FRAME_WIDTH, synthetic.FRAME_HEIGHT)


@pytest.fixture(scope="module")
def upright(tmp_path_factory):
    return turned_clips.upright_clip(tmp_path_factory.mktemp("turned") / "upright.mp4")


@pytest.fixture(scope="module", params=sorted(turned_clips.STORED_TURN))
def flagged(upright, request):
    """The upright clip stored turned, once per rotation flag."""
    return turned_clips.flagged_copy(upright, request.param)


@_SKIP_FFMPEG
def test_video_size_of_a_flagged_clip_is_the_size_shown(flagged):
    """+90 and -90 are stored 192x108 and shown 108x192; 180 keeps its shape."""
    assert media.video_size(flagged) == turned_clips.PORTRAIT


@_SKIP_FFMPEG
def test_a_flagged_clip_decodes_to_the_upright_shape(upright, flagged):
    first, upright_first = (next(media.video_frames(p)) for p in (flagged, upright))
    assert first.shape == upright_first.shape
    assert first.shape[0] == media.VIDEO_HEIGHT > first.shape[1]


@_SKIP_FFMPEG
def test_a_flagged_clip_decodes_to_the_upright_frames(upright, flagged):
    frames, upright_frames = (list(media.video_frames(p)) for p in (flagged, upright))
    assert len(frames) == len(upright_frames) == media.VIDEO_FPS
    assert np.array_equal(frames, upright_frames)


@pytest.mark.parametrize("side_data, degrees", [
    (None, 0),
    ([], 0),
    ([{"side_data_type": "Something else"}], 0),
    ([{"rotation": 90}], 90),
    ([{"rotation": -90}], 270),
    ([{"rotation": -180}], 180),
    ([{"rotation": 45}], 45),      # not a quarter turn: ffmpeg keeps the stored size
])
def test_rotation_degrees(side_data, degrees):
    stream = {} if side_data is None else {"side_data_list": side_data}
    assert media._rotation_degrees(stream) == degrees


@_SKIP_FFMPEG
def test_video_size_without_a_video_stream_fails_loudly(tmp_path):
    sound = tmp_path / "sound.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", str(sound)],
                   check=True)
    with pytest.raises(AssertionError, match="no video stream"):
        media.video_size(sound)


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


# ---------------------------------------------------------------------------
# audio_chunks without a pre-probe (step F3b)
# ---------------------------------------------------------------------------


def _count_ffprobes(monkeypatch):
    """Patch subprocess.run to count ffprobe calls; returns the running list."""
    calls = []
    real_run = subprocess.run

    def counting_run(args, *rest, **kwargs):
        if args and args[0] == "ffprobe":
            calls.append(args)
        return real_run(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "run", counting_run)
    return calls


@_SKIP_FFMPEG
def test_decoding_a_file_with_audio_runs_no_ffprobe(tiny_film, monkeypatch):
    calls = _count_ffprobes(monkeypatch)
    assert len(list(media.audio_chunks(tiny_film))) > 0
    assert calls == []


@_SKIP_FFMPEG
def test_no_audio_is_told_apart_by_one_probe_after_ffmpeg_fails(silent_film, monkeypatch):
    calls = _count_ffprobes(monkeypatch)
    assert list(media.audio_chunks(silent_film)) == []
    assert len(calls) == 1


@_SKIP_FFMPEG
def test_decode_clip_audio_is_none_without_audio(silent_film):
    from sceneit.fingerprint import decode_clip_audio
    assert decode_clip_audio(silent_film) is None


@_SKIP_FFMPEG
def test_a_corrupt_file_still_raises(tmp_path):
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not a media file" * 64)
    with pytest.raises(RuntimeError):
        list(media.audio_chunks(corrupt))


@_SKIP_FFMPEG
def test_a_missing_file_still_raises():
    with pytest.raises(RuntimeError):
        list(media.audio_chunks("/nonexistent/no_such_file.mp4"))


@_SKIP_FFMPEG
def test_an_ffmpeg_decode_failure_is_a_decode_error(tmp_path, monkeypatch):
    """The probes answer (as for a file with a good header), ffmpeg cannot decode."""
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"not a media file" * 64)
    monkeypatch.setattr(media, "has_audio", lambda path: True)
    monkeypatch.setattr(media, "video_size", lambda path: (160, 120))
    for decode in (media.audio_chunks, media.video_frames):
        with pytest.raises(media.DecodeError, match="decode failed"):
            list(decode(corrupt))


@_SKIP_FFMPEG
@pytest.mark.parametrize("rate, expected", [("10", 10.0), ("30000/1001", 30000 / 1001)])
def test_frame_rate_is_the_average_frame_rate(tmp_path, rate, expected):
    path = tmp_path / "rate.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi",
                    "-i", f"testsrc=duration=1:size=160x120:rate={rate}", str(path)], check=True)
    assert media.frame_rate(path) == pytest.approx(expected)


@_SKIP_FFMPEG
def test_frame_rate_of_a_file_without_video_fails_loudly(tmp_path):
    path = tmp_path / "sound.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                    str(path)], check=True)
    with pytest.raises(AssertionError, match="no video stream"):
        media.frame_rate(path)
