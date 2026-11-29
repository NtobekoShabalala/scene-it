"""scripts/profile_audio_query.py: summary helpers, and the staged run
reproduces query_index exactly."""

import importlib.util
import shutil
import sqlite3
from pathlib import Path

import pytest

from sceneit import evaluate, index, synthetic
from sceneit.config import DEFAULT_SEED
from sceneit.ingest import cut_clip

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "profile_audio_query.py"
_spec = importlib.util.spec_from_file_location("profile_audio_query", SCRIPT)
pa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pa)

_SKIP_FFMPEG = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)


def test_percentile_matches_hand_computed_values():
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert pa.percentile(values, 0.5) == 3.0
    assert pa.percentile(values, 0.9) == pytest.approx(4.6)


def test_shares_sum_to_one():
    result = pa.shares({"a": 1.0, "b": 3.0})
    assert result == {"a": 0.25, "b": 0.75}


def test_slope_is_per_thousand_rows():
    xs = [0, 1000, 2000, 4000]
    ys = [5.0, 7.0, 9.0, 13.0]  # 2 ms per 1 000 rows
    assert pa.slope_per_thousand(xs, ys) == pytest.approx(2.0)


@_SKIP_FFMPEG
def test_staged_run_reproduces_query_index(tmp_path):
    film = tmp_path / "film.mp4"
    synthetic.build_film(0, film, seconds=30.0, seed=DEFAULT_SEED)
    clip = tmp_path / "clip.mp4"
    cut_clip(film, clip, start_s=5.0, duration_s=10.0)
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.executescript(index._SCHEMA)
    index.build_film_index(conn, "test_film", film)

    row = evaluate.ManifestRow(clip, "test_film", 5.0, "clean", True, "dev")
    profile = pa.profile_clip(conn, row)
    conn.close()

    assert profile.same_result
    assert set(profile.stage_ms) == set(pa.STAGES)
    assert profile.matched_rows > 0 and profile.films == 1
    assert profile.winner_rows == profile.matched_rows
