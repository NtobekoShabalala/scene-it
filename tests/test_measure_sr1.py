"""scripts/measure_sr1.py: views, crops, the hidden film, and one real query."""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from sr1_helpers import SEED, recording, sm

import find_video_box as fv
import measure_sr1 as m

from sceneit import query, synthetic, video_index
from sceneit.video_index import BestWindow, VideoLookup
from sceneit.voting import build_matches

_SKIP_FFMPEG = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")
Box = sm.Box


# --- views ---


def test_views_per_layout():
    found = Box(0, 10, 602, 1000)
    a = dict(m.views_of(recording("A"), found))
    assert list(a) == ["V0", "V1", "V2", "V3", "V4"]
    assert a["V0"].box == Box(0, 0, 602, 1310) and a["V1"].box == Box(0, 0, 602, 1184)
    assert a["V2"] == m.View(Box(0, 0, 602, 1184), fill_to=666)
    assert a["V3"].box == found and a["V4"] == m.View(Box(0, 0, 602, 1184), scratch=True)
    assert list(dict(m.views_of(recording("D"), found))) == ["V0", "V1", "V3"]


def test_c_and_a_finder_that_crops_nothing_show_the_whole_screen():
    c = dict(m.views_of(recording("C"), None))
    assert c["V0"] == c["V1"] == c["V3"]


def test_edge_moves_stay_on_the_screen():
    c, g, b = (dict(m.edge_views(recording(layout))) for layout in "CGB")
    assert len(c) == 12 and all("-" in move for move in c)
    assert len(g) == 18 and {m_ for m_ in g if "+" in m_} == {
        f"{edge}+{n}" for edge in ("top", "bottom") for n in (1, 2, 4)}
    assert set(b) == {"bottom+1", "bottom+2", "bottom+4"}
    assert not m.edge_views(recording("A"))


def test_moved_edge():
    box = Box(100, 200, 500, 1000)
    assert m.moved_edge(box, "left", -0.04) == Box(120, 200, 480, 1000)
    assert m.moved_edge(box, "right", 0.02) == Box(100, 200, 510, 1000)
    assert m.moved_edge(box, "top", 0.01) == Box(100, 190, 500, 1010)
    assert m.moved_edge(box, "bottom", -0.04) == Box(100, 200, 500, 960)


# --- which clips the finder may see while it is designed ---


def test_the_design_step_never_opens_b_h_or_a_held_out_segment(monkeypatch):
    row = m.load_manifest.__globals__["ManifestRow"]
    recordings = [recording(layout, half=half, start=start) for layout in sm.LAYOUTS
                  for half, start in ((sm.DESIGN, 30.0), (sm.HELD_OUT, 90.0))]
    clips = [row(Path(f"{start}.mp4"), "one_week", start, "clean", True, "dev")
             for start in (30.0, 90.0)]
    monkeypatch.setattr(m, "load_manifest", lambda path, split: clips)
    design = {r.path for r in recordings if r.half == sm.DESIGN and r.layout not in "BH"}
    assert {p for p, _ in m.finder_tasks(recordings, "design")} == design | {"30.0.mp4"}
    assert len(m.finder_tasks(recordings, "all")) == len(recordings) + 2


# --- crops ---


def numbered_clip(path):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=120x200:rate=5:duration=1", "-vf", "format=yuv420p", "-c:v",
                    "libx264", "-qp", "0", str(path)], check=True)
    return path


def frames_of(path, size):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt",
                          "gray", "pipe:1"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, size[1], size[0])


@_SKIP_FFMPEG
def test_a_crop_is_lossless(tmp_path):
    clip, out, box = numbered_clip(tmp_path / "clip.mp4"), tmp_path / "crop.mkv", Box(10, 20, 80, 100)
    m.make_crop(str(clip), m.View(box), out)
    whole = frames_of(clip, (120, 200))
    assert np.array_equal(frames_of(out, (80, 100)), whole[:, 20:120, 10:90])


@_SKIP_FFMPEG
def test_filled_sides_repeat_the_outermost_column(tmp_path):
    clip, out = numbered_clip(tmp_path / "clip.mp4"), tmp_path / "crop.mkv"
    m.make_crop(str(clip), m.View(Box(10, 20, 80, 100), fill_to=100), out)
    got, whole = frames_of(out, (100, 100)), frames_of(clip, (120, 200))[:, 20:120, 10:90]
    assert np.array_equal(got[:, :, 10:90], whole)
    assert (got[:, :, :10] == whole[:, :, :1]).all() and (got[:, :, 90:] == whole[:, :, -1:]).all()


# --- the hidden film ---


def test_hiding_a_film_drops_its_matches_only():
    matches = build_matches(["a", "b", "a"], [0.0, 0.0, 0.2], [5.0, 9.0, 5.2], [0, 0, 1])
    best = tuple(BestWindow(n, n, n) for n in range(3))
    lookup = VideoLookup(matches, ((1,), (2,), (3,)), best, 2, 2, True)
    hidden = m.without_films(lookup, frozenset({"a"}))
    assert len(hidden.matches) == 1 and hidden.windows == ((2,),) and hidden.best == best[1:2]
    assert hidden.hashable == 2 and hidden.portrait


@pytest.fixture(scope="module")
def two_films(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sr1")
    films = [synthetic.build_film(n, tmp / f"{n}.mp4", seconds=8.0, seed=SEED) for n in range(2)]
    conn = video_index.open_video_db(tmp / "video.db", create=True)
    for n, film in enumerate(films):
        video_index.build_film_video_index(conn, f"film_{n}", film)
    yield films, conn
    conn.close()


@_SKIP_FFMPEG
def test_hiding_equals_a_query_without_the_film(two_films):
    films, conn = two_films
    own = frozenset({"film_0"})
    lookup = video_index.video_lookup(conn, films[0])
    assert (video_index.result_with_scenes(conn, m.without_films(lookup, own))
            == video_index.query_video_index(conn, films[0], own))


@_SKIP_FFMPEG
def test_a_landscape_clip_on_a_tall_screen_is_found_only_after_the_crop(two_films, tmp_path, monkeypatch):
    films, conn = two_films
    width, height = 320, 180
    screen = tmp_path / "screen.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(films[0]), "-an", "-vf",
                    f"scale={width}:{height},pad={width}:640:0:200:black", "-qp", "10", str(screen)],
                   check=True)
    monkeypatch.setattr(m, "_conns", {False: conn, "audio": None})
    views = (("V0", m.View(Box(0, 0, width, 640))), ("V1", m.View(Box(0, 200, width, height))))
    rows = m.run_job(m.Job("", "film_0", ((str(screen), views),), True))
    by = {(r.version, r.mode): r for r in rows}
    assert by["V0", m.PRESENT].portrait and not by["V1", m.PRESENT].portrait
    good = by["V1", m.PRESENT]
    assert good.picture_film == good.fused_film == "film_0" and good.score > 0.5
    assert by["V0", m.PRESENT].picture_film == "" and by["V1", m.HIDDEN].film != "film_0"


def test_the_decision_is_the_matchers_own():
    assert m.decision(m.NO_SOUND, m.NO_SOUND, True) == ("", None, False, "none")
    video = query.PathResult(True, "x", 5.0, 0.9, 0.0, line_valid=True, other_films=0.9, film_images=2)
    assert m.decision(m.NO_SOUND, video, True) == ("x", 5.0, False, "video_only")
    assert m.decision(m.NO_SOUND, replace(video, film_images=1), True)[0] == ""


# --- jobs ---


def test_one_job_per_segment_and_no_own_film_for_an_outsider():
    some = [recording("A"), recording("D"), recording("G", film="gertie", known=False, sound="")]
    jobs = m.recording_jobs(some, lambda r: m.views_of(r, None), True)
    assert [(len(j.clips), j.own_film, j.sound) for j in jobs] == [(2, "one_week", "s.m4a"), (1, "", "")]
    assert m.part_of([1, 2, 3, 4, 5], "2/3") == [2, 5]


def test_finder_rows_read_back(tmp_path):
    rows = [m.FinderRow("a.mp4", m.RECORDING, fv.COMBINED, fv.BOX, 0, 10, 20, 30, 0.5),
            m.FinderRow("b.mp4", m.DEV_CLIP, fv.COMBINED, fv.NOT_SURE, None, None, None, None, 0.5),
            m.FinderRow("a.mp4", m.RECORDING, fv.CHANGE, fv.WHOLE, None, None, None, None, 0.5)]
    m.ms.write_rows(tmp_path / "f.csv", m.FinderRow, rows)
    assert m.found_boxes(tmp_path / "f.csv") == {"a.mp4": Box(0, 10, 20, 30), "b.mp4": None}
