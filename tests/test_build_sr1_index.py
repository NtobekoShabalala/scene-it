"""scripts/build_sr1_index.py: window shape and steps, and a tiny index the matcher reads."""

import shutil

import numpy as np
import pytest

from sr1_helpers import SEED

import build_sr1_index as bi

from sceneit import synthetic, video_index
from sceneit.video_fingerprint import FULL_FRAME_WINDOW

CATALOGUE_WIDTHS = (96, 98, 108, 128, 172)


def test_windows_have_layout_a_s_shape():
    assert bi.window_width() == 36
    assert abs(bi.window_width() / 72 - 602 / 1184) < 0.01


@pytest.mark.parametrize("width", CATALOGUE_WIDTHS)
def test_windows_step_by_two_and_reach_the_right_edge(width):
    starts = bi.window_starts(width)
    assert starts[0] == 0 and starts[-1] == width - 36
    assert set(np.diff(starts)) <= {1, 2}
    centre = (width - 36) / 2
    assert min(abs(s - centre) for s in starts) <= 1


def test_flat_windows_are_left_out():
    frame = np.zeros((72, 128, 3), np.uint8)
    assert bi.window_hashes(frame) == []


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")
def test_the_matcher_can_read_the_scratch_index(tmp_path):
    film = synthetic.build_film(0, tmp_path / "film.mp4", seconds=4.0, seed=SEED)
    out = tmp_path / "index.db"
    stored = bi.build({"film": film}, out)
    assert [p.name for p in tmp_path.iterdir() if "index" in p.name] == ["index.db"]
    conn = video_index.open_video_db(out)
    rows = conn.execute("SELECT film_id, window_no, hash FROM hashes").fetchall()
    assert len(rows) == stored > 0 and all(w != FULL_FRAME_WINDOW for _, w, _ in rows)
    value = video_index.to_unsigned(rows[0][2])
    assert "film" in {f for f, _ in video_index.find_neighbours(conn, value, portrait=True)}
    conn.close()
