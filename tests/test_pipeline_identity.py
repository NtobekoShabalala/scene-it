"""Index and query must decode with exactly the same media settings.

Rather than checking that both sides import the same constants, this records
every ffmpeg decode pipe that indexing and querying start, and asserts the
command lines are identical once the input file name is masked out.
"""

import shutil
import subprocess

import pytest

from sceneit import audio_query, index, ingest, synthetic, video_index
from sceneit.config import DEFAULT_SEED

_FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
pytestmark = pytest.mark.skipif(_FFMPEG_MISSING, reason="ffmpeg/ffprobe not installed")

FILM_SECONDS = 10.0
CLIP_START_S = 3.0
CLIP_SECONDS = 4.0

# media.audio_chunks and media.video_frames are the only callers that stream
# decoded data to stdout; other ffmpeg calls (cutting clips) do not.
DECODE_OUTPUT = "pipe:1"
INPUT_PLACEHOLDER = "<input>"


@pytest.fixture(scope="module")
def film_and_clip(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("identity")
    film = synthetic.build_film(0, tmp / "film.mp4", seconds=FILM_SECONDS, seed=DEFAULT_SEED)
    clip = ingest.cut_clip(film, tmp / "clip.mp4", CLIP_START_S, CLIP_SECONDS)
    return tmp, film, clip


def _record_decodes(monkeypatch, inputs):
    """Patch subprocess.Popen to log every ffmpeg decode pipe, input masked."""
    recorded = []
    real_popen = subprocess.Popen

    def recording_popen(args, *rest, **kwargs):
        if args and args[0] == "ffmpeg" and DECODE_OUTPUT in args:
            recorded.append(
                [INPUT_PLACEHOLDER if a in inputs else a for a in args]
            )
        return real_popen(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", recording_popen)
    return recorded


def _decodes_during(monkeypatch, inputs, action):
    recorded = _record_decodes(monkeypatch, inputs)
    action()
    monkeypatch.undo()
    return recorded


def test_audio_index_and_query_decode_identically(film_and_clip, monkeypatch, film_seconds):
    tmp, film, clip = film_and_clip
    inputs = {str(film), str(clip)}
    conn = index.open_db(tmp / "audio.db", create=True)
    built = _decodes_during(monkeypatch, inputs, lambda: index.build_film_index(conn, "f", film))
    # Seeded inside the action: _decodes_during undoes monkeypatch after each step.
    queried = _decodes_during(monkeypatch, inputs, lambda: (
        film_seconds({"f": FILM_SECONDS}), audio_query.query_index(conn, clip)))
    conn.close()
    assert len(built) == len(queried) == 1
    assert built == queried


def test_video_index_and_query_decode_identically(film_and_clip, monkeypatch, film_seconds):
    tmp, film, clip = film_and_clip
    inputs = {str(film), str(clip)}
    conn = video_index.open_video_db(tmp / "video.db", create=True)
    built = _decodes_during(
        monkeypatch, inputs, lambda: video_index.build_film_video_index(conn, "f", film)
    )
    queried = _decodes_during(
        monkeypatch, inputs, lambda: (
            film_seconds({"f": FILM_SECONDS}), video_index.query_video_index(conn, clip))
    )
    conn.close()
    assert len(built) == len(queried) == 1
    assert built == queried
