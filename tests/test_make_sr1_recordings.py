"""scripts/make_sr1_recordings.py: borders, manifest and the ffmpeg pictures."""

import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from sr1_helpers import job, mk, sm

from sceneit import media

ms = mk.ms
_SKIP_FFMPEG = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


def first_frame(path):
    width, height = media.video_size(path)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-f",
                          "rawvideo", "-pix_fmt", "gray", "pipe:1"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(height, width).astype(int)


# --- borders ---


def test_leading_dark():
    assert mk.leading_dark(np.array([0, 10, 40, 41, 0])) == 3
    assert mk.leading_dark(np.array([0, 0])) == 0   # a black clip shows no border


def test_inner_box():
    box = sm.Box(0, 100, 600, 400)
    assert mk.inner_box(box, mk.NO_BORDERS) == box
    assert mk.inner_box(box, (0.05, 0.1, 0.02, 0.01)) == sm.Box(30, 108, 510, 388)


@_SKIP_FFMPEG
def test_film_borders_take_the_smallest(tmp_path):
    clips = []
    for n, (side, top) in enumerate(((20, 10), (30, 10))):
        clips.append(tmp_path / f"{n}.mp4")
        ffmpeg("-f", "lavfi", "-i", "color=c=white:s=200x100:d=1:r=10", "-vf",
               f"drawbox=0:0:{side}:100:black:fill,drawbox=0:0:200:{top}:black:fill",
               "-qp", "0", clips[-1])
    assert mk.film_borders(clips) == (0.1, 0.0, 0.1, 0.0)


# --- manifest ---


def test_the_manifest_reads_back_and_is_not_changed_by_accident(tmp_path):
    path = tmp_path / "manifest.csv"
    jobs = [job(layout) for layout in sm.LAYOUTS]
    mk.write_manifest(jobs, False, path)
    assert ms.read_rows(path, sm.Recording) == [j.recording for j in jobs]
    mk.write_manifest(jobs, False, path)
    with pytest.raises(RuntimeError, match="another plan"):
        mk.write_manifest(jobs[:3], False, path)
    assert len(ms.read_rows(path, sm.Recording)) == len(jobs)
    mk.write_manifest(jobs[:3], True, path)
    assert len(ms.read_rows(path, sm.Recording)) == 3


def test_the_row_holds_every_parameter():
    j = job("E")
    assert j.recording.parameters == {"seed": 1234} | j.look
    assert "blurred copy" in j.recording.above_fill and "app bar" in j.recording.below_fill
    assert job("E") == job("E")


# --- pictures ---


def make(tmp_path, layout, colour="gray", size="320x180"):
    source, out = tmp_path / "source.mp4", tmp_path / f"{layout}.mp4"
    ffmpeg("-f", "lavfi", "-i", f"color=c={colour}:s={size}:d=10:r=10", "-qp", "0", source)
    j = job(layout, size=media.video_size(source))
    j = replace(j, recording=replace(j.recording, path=str(out), source=str(source)),
                look=j.look | {"crf": 10})
    mk.make_clip(j, tmp_path)
    return j, out


@_SKIP_FFMPEG
@pytest.mark.parametrize("layout", ["A0", "D", "G"])
def test_the_true_box_holds_the_clip_and_nothing_else_does(tmp_path, layout):
    j, out = make(tmp_path, layout)
    r, frame = j.recording, first_frame(out)
    assert frame.shape == (r.screen_h, r.screen_w)
    inside = np.zeros(frame.shape, bool)
    inside[r.box_y:r.box_y + r.box_h, r.box_x:r.box_x + r.box_w] = True
    quiet = np.ones(frame.shape, bool)
    if layout == "D":   # leave out what is drawn over it
        quiet = mk.ss.overlay_picture(layout, j.where, j.look)[:, :, 3] == 0
        quiet[mk.ss.progress_top(j.where) - 4:r.screen_h - 120] = False
    quiet[max(0, r.box_y - 2):r.box_y + 2] = quiet[r.box_y + r.box_h - 2:r.box_y + r.box_h + 2] = False
    assert abs(np.median(frame[inside & quiet]) - 128) < 4
    assert frame[~inside & quiet].max() < 40


@_SKIP_FFMPEG
def test_a_recording_is_ten_seconds_at_30_fps_without_sound(tmp_path):
    _, out = make(tmp_path, "C")
    shown = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries",
                            "stream=nb_read_packets,avg_frame_rate", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True).stdout.split()
    assert shown == ["30/1,300"]


def test_the_progress_line_slides_in():
    graph = mk.screen_graph(job("A"), True)
    start, end = job("A").look["progress"]
    assert f"x='602*({start:g}+{(end - start) / 10:g}*t)-602'" in graph
    assert "y=1180" in graph


def test_nothing_is_made_when_the_disk_is_nearly_full(tmp_path, monkeypatch):
    def full(folder=Path(".")):
        raise sm.DiskFullError("only 1 GB")
    monkeypatch.setattr(sm, "check_free_space", full)
    with pytest.raises(sm.DiskFullError):
        mk.run_to(tmp_path / "x.mp4", lambda part: ["false"])
    assert not list(tmp_path.iterdir())
