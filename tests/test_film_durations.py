"""sceneit.film_durations: each index stores its films' durations (step F3a)."""

import shutil
import sqlite3

import pytest

from sceneit import index, ingest, synthetic, video_index
from sceneit.config import DEFAULT_SEED
from sceneit.film_durations import (DurationMismatchError, MissingDurationError,
                                    all_film_seconds, create_films_table, film_seconds,
                                    store_film_seconds)

_SKIP_FFMPEG = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed")

FILM_SECONDS = 4.0


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    create_films_table(connection)
    yield connection
    connection.close()


def test_stored_duration_reads_back_exactly(conn):
    assert store_film_seconds(conn, "f", 1234.5678901) is True
    assert film_seconds(conn, "f") == 1234.5678901


def test_storing_the_same_value_again_is_skipped(conn):
    store_film_seconds(conn, "f", 10.0)
    assert store_film_seconds(conn, "f", 10.0) is False


def test_storing_a_different_value_fails_loudly(conn):
    store_film_seconds(conn, "f", 10.0)
    with pytest.raises(DurationMismatchError):
        store_film_seconds(conn, "f", 11.0)


def test_missing_film_fails_loudly(conn):
    with pytest.raises(MissingDurationError, match="add_film_durations"):
        film_seconds(conn, "absent")


def test_missing_table_fails_loudly():
    with sqlite3.connect(":memory:") as bare, pytest.raises(MissingDurationError):
        film_seconds(bare, "f")


@pytest.fixture(scope="module")
def tiny_film(tmp_path_factory):
    path = tmp_path_factory.mktemp("durations") / "film.mp4"
    return synthetic.build_film(0, path, seconds=FILM_SECONDS, seed=DEFAULT_SEED)


@_SKIP_FFMPEG
def test_audio_build_stores_the_ffprobe_duration(tiny_film, tmp_path):
    conn = index.open_db(tmp_path / "audio.db", create=True)
    index.build_film_index(conn, "f", tiny_film)
    assert film_seconds(conn, "f") == ingest.film_duration(tiny_film)
    conn.close()


@_SKIP_FFMPEG
def test_video_build_stores_the_ffprobe_duration(tiny_film, tmp_path):
    conn = video_index.open_video_db(tmp_path / "video.db", create=True)
    video_index.build_film_video_index(conn, "f", tiny_film)
    assert film_seconds(conn, "f") == ingest.film_duration(tiny_film)
    conn.close()


def test_all_film_seconds_lists_every_film_in_id_order(conn):
    store_film_seconds(conn, "b", 2.5)
    store_film_seconds(conn, "a", 1.25)
    assert all_film_seconds(conn) == {"a": 1.25, "b": 2.5}
    assert list(all_film_seconds(conn)) == ["a", "b"]


def test_all_film_seconds_of_an_empty_table_is_empty(conn):
    assert all_film_seconds(conn) == {}


def test_all_film_seconds_without_the_table_names_the_migration():
    bare = sqlite3.connect(":memory:")
    with pytest.raises(MissingDurationError, match="add_film_durations"):
        all_film_seconds(bare)
    bare.close()
