"""`sceneit query` and `sceneit evaluate` output shape, including the error and
empty cases.

query_index, query_video_index and the stream probes are replaced with fakes,
so these tests need no ffmpeg and no real index.
"""

import csv
import sys

import pytest

from sceneit import cli, evaluate, media
from sceneit.index import QueryResult

AUDIO_HIT = QueryResult(film_id="film_a", start_s=10.25, confidence=0.5, line_valid=True)
VIDEO_HIT = QueryResult(film_id="film_a", start_s=10.2, confidence=0.8, line_valid=True,
                        other_films=0.3)
VIDEO_WEAK = QueryResult(film_id="film_b", start_s=3.0, confidence=0.02, line_valid=True,
                         other_films=0.01)


class _FakeConnection:
    def close(self):
        pass


def _write_manifest(path, rows):
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.MANIFEST_COLUMNS)
        writer.writerows(rows)


def _fake_databases(tmp_path, monkeypatch):
    (tmp_path / "index.db").write_bytes(b"")
    (tmp_path / "video.db").write_bytes(b"")
    monkeypatch.setattr(cli, "open_db", lambda path, create: _FakeConnection())
    monkeypatch.setattr(cli, "open_video_db", lambda path, create: _FakeConnection())


def _run(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["sceneit", *argv])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    return exit_info.value.code, capsys.readouterr().out


# Thresholds passed explicitly, so the expected output does not depend on the
# generated sceneit/fusion_thresholds.py.
DB_ARGS = ("--db", "index.db", "--video-db", "video.db", "--threshold", "0.005",
           "--video-threshold", "0.1", "--portrait-threshold", "0.2")


# ---------------------------------------------------------------------------
# evaluate
# ---------------------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A temp project dir with a two-row dev manifest and fake indexes."""
    monkeypatch.chdir(tmp_path)
    _write_manifest(tmp_path / "manifest.csv", [
        ["a.mp4", "film_a", "10.0", "clean", "true", "dev", "cc"],
        ["n.mp4", "negative", "5.0", "crop916c+speed125p", "false", "dev", "cc"],
    ])
    _fake_databases(tmp_path, monkeypatch)
    monkeypatch.setattr(evaluate, "query_index", lambda conn, path, **kw: AUDIO_HIT)
    monkeypatch.setattr(evaluate, "query_video_index", lambda conn, path: VIDEO_HIT)
    monkeypatch.setattr(evaluate, "source_has_audio", lambda ids: {i: True for i in ids})
    monkeypatch.setattr(media, "has_video", lambda path: True)
    monkeypatch.setattr(evaluate, "clip_is_portrait", lambda path: False)
    return tmp_path


def _evaluate_dev(monkeypatch, capsys):
    return _run(
        monkeypatch, capsys, "evaluate", "--split", "dev",
        *DB_ARGS, "--manifest", "manifest.csv",
    )


def test_evaluate_dev_output_shape(workspace, monkeypatch, capsys):
    code, out = _evaluate_dev(monkeypatch, capsys)
    lines = out.splitlines()
    assert code == 0
    assert lines[0] == ("evaluate: split=dev seed=1234 queries=2 audio_threshold=0.005 "
                        "video_threshold=0.1 portrait_threshold=0.2")
    hit = "1,1.000[0.207-1.000]"
    assert lines[1:5] == [
        "results[3]{distortion,audio_n,audio,video_n,video,fused_n,fused}:",
        f"  clean,{hit},{hit},{hit}",
        "  crop916c+speed125p,0,n/a,0,n/a,0,n/a",
        f"  all,{hit},{hit},{hit}",
    ]
    assert lines[5] == "located[3]{distortion,audio_n,audio,video_n,video,fused_n,fused}:"
    assert lines[9:11] == [
        "audio_failures[3]{distortion,wrong_film,false_accept,start_err_s}:",
        "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.250",
    ]
    assert lines[11] == "  crop916c+speed125p,n/a n=0,1.000[0.207-1.000] n=1,n/a"
    assert lines[13:15] == [
        "video_failures[3]{distortion,wrong_film,false_accept,start_err_s}:",
        "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.200",
    ]
    assert lines[17:19] == [            # agreeing paths: audio's start (10.25)
        "fused_failures[3]{distortion,wrong_film,false_accept,start_err_s}:",
        "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.250",
    ]
    assert lines[21:25] == [
        "speed[3]{distortion,audio,video}:",
        "  clean,0.0000 n=1,0.0000 n=1",
        "  crop916c+speed125p,n/a n=0,n/a n=0",
        "  all,0.0000 n=1,0.0000 n=1",
    ]
    assert lines[25:28] == [
        "false_accept_by_orientation[2]{orientation,audio,video,fused}:",
        "  landscape,1.000[0.207-1.000] n=1,1.000[0.207-1.000] n=1,1.000[0.207-1.000] n=1",
        "  portrait,n/a n=0,n/a n=0,n/a n=0",
    ]
    assert lines[28:35] == [
        "fusion_branches[6]{branch,n}:",
        "  audio_only,0", "  video_only,0", "  agree,2",
        "  disagree_audio,0", "  disagree_video,0", "  none,0",
    ]
    assert lines[35:39] == [
        "false_accepts[3]{path,clip,true_film,film,start_s}:",
        "  audio,n.mp4,negative,film_a,10.2",
        "  video,n.mp4,negative,film_a,10.2",
        "  fused,n.mp4,negative,film_a,10.2",
    ]
    assert lines[39:41] == ["wrong_films[0]{path,clip,true_film,film,start_s}:",
                            "fused_disagreements[0]{clip,branch,audio,video,right}:"]
    assert "  positives: 1 (no-audio 0, no-video 0)" in lines
    assert "  negatives: 1" in lines
    assert "  fit_rejected: audio=0 video=0" in lines
    assert "  refit_capped: audio=0 video=0" in lines
    assert any(line.startswith("  video_index_mb: ") for line in lines)
    assert any(line.startswith("  video_latency_ms_median: ") for line in lines)
    assert lines[-3] == "help[2]:"


def test_evaluate_writes_one_csv_row_per_query(workspace, monkeypatch, capsys):
    _evaluate_dev(monkeypatch, capsys)
    (csv_path,) = (workspace / "reports").glob("*_dev_queries.csv")
    with csv_path.open(newline="") as fh:
        assert len(list(csv.reader(fh))) == 3


def test_evaluate_refuses_test_split_without_milestone(workspace, monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, "evaluate", "--split", "test")
    assert code == 1
    assert out.startswith("error: test split is reported only at milestones\nhelp[1]:")


def test_evaluate_missing_audio_index_is_an_error(workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "evaluate", "--split", "dev",
        "--db", "missing.db", "--video-db", "video.db", "--manifest", "manifest.csv",
    )
    assert code == 1
    assert out.startswith("error: audio index not found at missing.db")


def test_evaluate_missing_video_index_is_an_error(workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "evaluate", "--split", "dev",
        "--db", "index.db", "--video-db", "missing.db", "--manifest", "manifest.csv",
    )
    assert code == 1
    assert out.startswith("error: video index not found at missing.db")
    assert "scripts/build_video_index.py" in out


def test_evaluate_empty_split_is_explicit(workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "evaluate", "--split", "test", "--milestone",
        *DB_ARGS, "--manifest", "manifest.csv",
    )
    assert code == 1
    assert out.startswith("error: queries: 0 in split=test of manifest.csv")


def test_evaluate_unknown_flag_exits_2(workspace, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["sceneit", "evaluate", "--split", "dev", "--bogus"])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 2


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


@pytest.fixture
def query_workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clip.mp4").write_bytes(b"")
    _fake_databases(tmp_path, monkeypatch)
    monkeypatch.setattr(cli, "film_duration", lambda path: 10.0)
    monkeypatch.setattr(evaluate, "clip_is_portrait", lambda path: False)
    return tmp_path


def _query(monkeypatch, capsys, audio, video):
    monkeypatch.setattr(cli, "query_index", lambda conn, path, **kw: audio)
    monkeypatch.setattr(cli, "query_video_index", lambda conn, path: video)
    return _run(monkeypatch, capsys, "query", "clip.mp4", *DB_ARGS)


def test_query_both_paths_hit(query_workspace, monkeypatch, capsys):
    code, out = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT)
    assert code == 0
    assert out.splitlines() == [
        "query: clip.mp4 (10.0 s)",
        "paths: audio=hit video=hit",
        "results[2]{path,film_id,start_s,score}:",
        "  audio,film_a,10.250,0.5000 (confidence, threshold 0.005)",
        "  video,film_a,10.200,0.8000 (confidence, threshold 0.1)",
        "help[1]:",
        "  Run `sceneit evaluate --split dev`",
    ]


def test_query_no_audio_and_weak_video(query_workspace, monkeypatch, capsys):
    code, out = _query(monkeypatch, capsys, None, VIDEO_WEAK)
    lines = out.splitlines()
    assert code == 0
    assert lines[1] == "paths: audio=no-audio video=miss"
    assert lines[3] == "  audio,n/a,n/a,n/a (confidence, threshold 0.005)"
    assert lines[4] == "  video,film_b,3.000,0.0200 (confidence, threshold 0.1)"


def test_query_no_index_hits_is_explicit(query_workspace, monkeypatch, capsys):
    empty = QueryResult(film_id=None, start_s=0.0, confidence=0.0)
    code, out = _query(monkeypatch, capsys, empty, None)
    lines = out.splitlines()
    assert lines[1] == "paths: audio=miss video=miss"
    assert lines[3] == "  audio,n/a,n/a,0.0000 (confidence, threshold 0.005)"
    assert lines[4] == "  video,n/a,n/a,n/a (confidence, threshold 0.1)"


def test_query_portrait_video_is_judged_by_other_films(query_workspace, monkeypatch, capsys):
    monkeypatch.setattr(evaluate, "clip_is_portrait", lambda path: True)
    code, out = _query(monkeypatch, capsys, None, VIDEO_HIT)   # other_films 0.3 > 0.2
    lines = out.splitlines()
    assert lines[1] == "paths: audio=no-audio video=hit"
    assert lines[4] == "  video,film_a,10.200,0.3000 (other_films, threshold 0.2)"


def test_query_invalid_line_is_a_miss(query_workspace, monkeypatch, capsys):
    from dataclasses import replace
    code, out = _query(monkeypatch, capsys, replace(AUDIO_HIT, line_valid=False), VIDEO_HIT)
    assert out.splitlines()[1] == "paths: audio=miss video=hit"


def test_query_missing_video_index_is_an_error(query_workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "query", "clip.mp4", "--db", "index.db", "--video-db", "nope.db"
    )
    assert code == 1
    assert out.startswith("error: video index not found at nope.db")


def test_query_missing_clip_is_an_error(query_workspace, monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, "query", "nope.mp4", *DB_ARGS)
    assert code == 1
    assert out.startswith("error: clip not found: nope.mp4\nhelp[1]:")


def test_query_passes_the_audio_threshold_to_the_cascade(query_workspace, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(cli, "query_index",
                        lambda conn, path, accept_threshold: seen.append(accept_threshold) or AUDIO_HIT)
    monkeypatch.setattr(cli, "query_video_index", lambda conn, path: VIDEO_HIT)
    _run(monkeypatch, capsys, "query", "clip.mp4", *DB_ARGS, "--threshold", "0.5")
    assert seen == [0.5]


def test_evaluate_passes_the_audio_threshold_to_the_cascade(workspace, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(evaluate, "query_index",
                        lambda conn, path, accept_threshold: seen.append(accept_threshold) or AUDIO_HIT)
    _run(monkeypatch, capsys, "evaluate", "--split", "dev", *DB_ARGS,
         "--manifest", "manifest.csv", "--threshold", "0.25")
    assert seen == [0.25, 0.25]
