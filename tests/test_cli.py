"""`sceneit query` and `sceneit evaluate` output shape, including the error and
empty cases.

The matchers (in sceneit.query) and the stream probes are replaced with fakes,
so these tests need no ffmpeg and no real index.
"""

import csv
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from sceneit import cli, evaluate, media, query, realworld
from sceneit.index import QueryResult
from sceneit.scenes import SceneLine

AUDIO_HIT = QueryResult(film_id="film_a", start_s=10.25, confidence=0.5, line_valid=True)
VIDEO_HIT = QueryResult(film_id="film_a", start_s=10.2, confidence=0.8, line_valid=True,
                        other_films=0.3, film_images=5)
VIDEO_WEAK = QueryResult(film_id="film_b", start_s=3.0, confidence=0.02, line_valid=True,
                         other_films=0.01, film_images=1)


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
    monkeypatch.setattr(query, "query_index", lambda conn, path, **kw: AUDIO_HIT)
    monkeypatch.setattr(query, "query_video_index", lambda conn, path: VIDEO_HIT)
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
        "flagged_several_scenes[3]{distortion,audio_n,audio,video_n,video,fused_n,fused}:",
        "  clean,1,0.000[0.000-0.793],1,0.000[0.000-0.793],1,0.000[0.000-0.793]",
    ]
    assert lines[13:15] == [
        "audio_failures[3]{distortion,wrong_film,false_accept,start_err_s}:",
        "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.250",
    ]
    assert lines[15] == "  crop916c+speed125p,n/a n=0,1.000[0.207-1.000] n=1,n/a"
    assert lines[17:19] == [
        "video_failures[3]{distortion,wrong_film,false_accept,start_err_s}:",
        "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.200",
    ]
    assert lines[21:23] == [            # agreeing paths: audio's start (10.25)
        "fused_failures[3]{distortion,wrong_film,false_accept,start_err_s}:",
        "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.250",
    ]
    assert lines[25:29] == [
        "speed[3]{distortion,audio,video}:",
        "  clean,0.0000 n=1,0.0000 n=1",
        "  crop916c+speed125p,n/a n=0,n/a n=0",
        "  all,0.0000 n=1,0.0000 n=1",
    ]
    assert lines[29:32] == [
        "false_accept_by_orientation[2]{orientation,audio,video,fused}:",
        "  landscape,1.000[0.207-1.000] n=1,1.000[0.207-1.000] n=1,1.000[0.207-1.000] n=1",
        "  portrait,n/a n=0,n/a n=0,n/a n=0",
    ]
    assert lines[32:39] == [
        "fusion_branches[6]{branch,n}:",
        "  audio_only,0", "  video_only,0", "  agree,2",
        "  disagree_audio,0", "  disagree_video,0", "  none,0",
    ]
    assert lines[39:43] == [
        "false_accepts[3]{path,clip,true_film,film,start_s}:",
        "  audio,n.mp4,negative,film_a,10.2",
        "  video,n.mp4,negative,film_a,10.2",
        "  fused,n.mp4,negative,film_a,10.2",
    ]
    assert lines[43:45] == ["wrong_films[0]{path,clip,true_film,film,start_s}:",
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


# --- the sealed real-world split (task RW-4) ----------------------------------

REALWORLD_CLIP = "data/realworld/clips/R6_a.mp4"
CHECKSUMS = "docs/realworld_checksums.txt"


@pytest.fixture
def realworld_workspace(workspace):
    """The dev workspace plus a frozen one-clip real-world set."""
    clip = workspace / REALWORLD_CLIP
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"clip")
    manifest = workspace / "data/realworld/manifest.csv"
    with manifest.open("w", newline="") as fh:
        csv.writer(fh).writerows([realworld.REALWORLD_COLUMNS, [
            REALWORLD_CLIP, "film_a", "10.0", "R6", "true", "realworld", "cc", "R6", "0.8",
            "landscape", "original", "plain", "gen v1"]])
    (workspace / "data/realworld/plan.csv").write_text("plan\n")
    (workspace / "docs").mkdir()
    frozen = realworld.checksum_lines([Path("data/realworld/manifest.csv"),
                                       Path("data/realworld/plan.csv"), Path(REALWORLD_CLIP)])
    (workspace / CHECKSUMS).write_text("\n".join(frozen) + "\n")
    return workspace


def _evaluate_realworld(monkeypatch, capsys, *flags):
    return _run(monkeypatch, capsys, "evaluate", "--split", "realworld", *flags, *DB_ARGS)


def test_evaluate_refuses_realworld_without_sealed(realworld_workspace, monkeypatch, capsys):
    code, out = _evaluate_realworld(monkeypatch, capsys)
    assert code == 1
    assert out == ("error: realworld split is queried once, as pre-registered\nhelp[1]:\n"
                   "  Run `sceneit evaluate --split realworld --sealed --seed <seed>`\n")


def test_evaluate_refuses_sealed_on_another_split(realworld_workspace, monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, "evaluate", "--split", "dev", "--sealed", *DB_ARGS,
                     "--manifest", "manifest.csv")
    assert code == 1
    assert out.startswith("error: --sealed is for --split realworld only, not dev\nhelp[1]:")


def test_evaluate_refuses_realworld_when_a_checksum_differs(realworld_workspace, monkeypatch,
                                                            capsys):
    (realworld_workspace / REALWORLD_CLIP).write_bytes(b"clip, edited")
    code, out = _evaluate_realworld(monkeypatch, capsys, "--sealed")
    assert code == 1
    assert out.splitlines()[:4] == [
        f"error: real-world set does not match {CHECKSUMS}",
        "problems[1]:",
        f"  {REALWORLD_CLIP}: sha256 differs from {CHECKSUMS}",
        "help[1]:",
    ]
    assert not (realworld_workspace / "reports").exists()


def test_evaluate_refuses_a_spent_realworld_set(realworld_workspace, monkeypatch, capsys):
    earlier = realworld_workspace / "reports/2026-12-03_1200_realworld_queries.csv"
    earlier.parent.mkdir()
    earlier.write_text("")
    code, out = _evaluate_realworld(monkeypatch, capsys, "--sealed")
    assert code == 1
    assert out.startswith("error: real-world set is spent: already queried "
                          "(reports/2026-12-03_1200_realworld_queries.csv)\nhelp[1]:")


def test_evaluate_realworld_writes_the_manifest_labels(realworld_workspace, monkeypatch, capsys):
    code, out = _evaluate_realworld(monkeypatch, capsys, "--sealed")
    assert code == 0
    assert out.startswith("evaluate: split=realworld seed=1234 queries=1 ")
    (csv_path,) = (realworld_workspace / "reports").glob("*_realworld_queries.csv")
    with csv_path.open(newline="") as fh:
        header, values = list(csv.reader(fh))
    assert tuple(header) == evaluate.REALWORLD_QUERY_CSV_COLUMNS
    assert values[0] == REALWORLD_CLIP and values[-4:] == ["R6", "landscape", "original", "plain"]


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


LANDSCAPE_SIZE, PORTRAIT_SIZE = (640, 480), (270, 480)


@pytest.fixture
def query_workspace(tmp_path, monkeypatch):
    """A 10 s landscape clip with audio, and fake indexes."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clip.mp4").write_bytes(b"")
    _fake_databases(tmp_path, monkeypatch)
    monkeypatch.setattr(query, "film_duration", lambda path: 10.0)
    monkeypatch.setattr(media, "has_video", lambda path: True)
    monkeypatch.setattr(media, "has_audio", lambda path: True)
    monkeypatch.setattr(media, "video_size", lambda path: LANDSCAPE_SIZE)
    return tmp_path


def _query(monkeypatch, capsys, audio, video, *flags):
    monkeypatch.setattr(query, "query_index", lambda conn, path, **kw: audio)
    monkeypatch.setattr(query, "query_video_index", lambda conn, path: video)
    return _run(monkeypatch, capsys, "query", "clip.mp4", *DB_ARGS, *flags)


def test_query_match_output_shape(query_workspace, monkeypatch, capsys):
    code, out = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT)
    assert code == 0
    assert out.splitlines() == [
        "query: clip.mp4 (10.0 s)",
        "matches: 1",
        "film_id: film_a",
        "start_s: 10.250",
        "speed: 1.0000",
        "confidence: 0.5000 (threshold 0.005)",
        "paths: audio=hit video=hit",
        "decided_by: agree",
        "results[2]{path,film_id,start_s,score}:",
        "  audio,film_a,10.250,0.5000 (confidence, threshold 0.005)",
        "  video,film_a,10.200,0.8000 (confidence, threshold 0.1, film_images 5)",
        "help[1]:",
        "  Run `sceneit evaluate --split dev`",
    ]


def test_query_no_match_shows_the_best_score_and_no_film(query_workspace, monkeypatch, capsys):
    weak_audio = QueryResult(film_id="film_c", start_s=1.0, confidence=0.0001, line_valid=True)
    code, out = _query(monkeypatch, capsys, weak_audio, VIDEO_WEAK)
    assert code == 0
    assert out.splitlines() == [
        "query: clip.mp4 (10.0 s)",
        "matches: 0 (best confidence 0.0200, threshold 0.1)",   # 0.2 of it; audio 0.02
        "paths: audio=miss video=miss",
        "decided_by: none",
        "results[2]{path,film_id,start_s,score}:",
        "  audio,n/a,n/a,0.0001 (confidence, threshold 0.005)",
        "  video,n/a,n/a,0.0200 (confidence, threshold 0.1, film_images 1)",
        "help[1]:",
        "  Run `sceneit evaluate --split dev`",
    ]


def test_query_no_audio_clip_is_not_an_error(query_workspace, monkeypatch, capsys):
    monkeypatch.setattr(media, "has_audio", lambda path: False)
    code, out = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT)   # audio is never asked
    lines = out.splitlines()
    assert code == 0
    assert lines[5:8] == ["confidence: 0.8000 (threshold 0.1)",
                          "paths: audio=no-audio video=hit", "decided_by: video_only"]
    assert lines[9] == "  audio,n/a,n/a,n/a (confidence, threshold 0.005)"


def test_query_no_index_hits_is_explicit(query_workspace, monkeypatch, capsys):
    empty = QueryResult(film_id=None, start_s=0.0, confidence=0.0)
    code, out = _query(monkeypatch, capsys, empty, None)
    lines = out.splitlines()
    assert code == 0
    assert lines[1] == "matches: 0 (best confidence 0.0000, threshold 0.005)"
    assert lines[2] == "paths: audio=miss video=miss"
    assert lines[5] == "  audio,n/a,n/a,0.0000 (confidence, threshold 0.005)"
    assert lines[6] == "  video,n/a,n/a,n/a (confidence, threshold 0.1)"


def test_query_with_no_score_on_either_path(query_workspace, monkeypatch, capsys):
    """A silent track and a video without hashes: nothing to score, no crash."""
    code, out = _query(monkeypatch, capsys, None, None)
    lines = out.splitlines()
    assert code == 0
    assert lines[1] == "matches: 0 (best confidence 0.0000, threshold 0.005)"
    assert lines[2] == "paths: audio=no-audio video=miss"
    assert lines[5] == "  audio,n/a,n/a,n/a (confidence, threshold 0.005)"
    assert lines[6] == "  video,n/a,n/a,n/a (confidence, threshold 0.1)"
    code, out = _query(monkeypatch, capsys, None, None, "--json")
    data = json.loads(out)
    assert code == 0 and data["fused"]["accepted"] is False
    assert (data["audio"]["score"], data["video"]["score"]) == (None, None)
    assert (data["audio"]["threshold"], data["video"]["threshold"]) == (0.005, 0.1)


def test_query_portrait_video_is_judged_by_other_films(query_workspace, monkeypatch, capsys):
    monkeypatch.setattr(media, "video_size", lambda path: PORTRAIT_SIZE)
    code, out = _query(monkeypatch, capsys, None, VIDEO_HIT)   # other_films 0.3 > 0.2
    lines = out.splitlines()
    assert lines[5] == "confidence: 0.3000 (threshold 0.2)"
    assert lines[6] == "paths: audio=no-audio video=hit"
    assert lines[10] == "  video,film_a,10.200,0.3000 (other_films, threshold 0.2, film_images 5)"


def test_query_invalid_line_is_a_miss(query_workspace, monkeypatch, capsys):
    from dataclasses import replace
    code, out = _query(monkeypatch, capsys, replace(AUDIO_HIT, line_valid=False), VIDEO_HIT)
    lines = out.splitlines()
    assert lines[6:8] == ["paths: audio=miss video=hit", "decided_by: video_only"]
    assert lines[9] == "  audio,n/a,n/a,0.5000 (confidence, threshold 0.005)"


def test_query_json_is_the_clip_answer(query_workspace, monkeypatch, capsys):
    code, out = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_WEAK, "--json")
    assert code == 0
    assert json.loads(out) == {
        "clip": {"duration_s": 10.0, "portrait": False, "has_audio": True},
        "fused": {"film_id": "film_a", "start_s": 10.25, "speed": 1.0,
                  "branch": "audio_only", "accepted": True, "several_scenes": False},
        "audio": {"film_id": "film_a", "start_s": 10.25, "speed": 1.0, "score": 0.5,
                  "signal": "confidence", "threshold": 0.005, "clears": True,
                  "line_valid": True, "film_images": None},
        "video": {"film_id": None, "start_s": None, "speed": None, "score": 0.02,
                  "signal": "confidence", "threshold": 0.1, "clears": False,
                  "line_valid": True, "film_images": 1},
    }


def test_query_json_is_one_line_and_repeatable(query_workspace, monkeypatch, capsys):
    _, first = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT, "--json")
    _, second = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT, "--json")
    assert first == second and first.count("\n") == 1


def test_query_clip_error_text_and_json(query_workspace, monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, "query", "nope.mp4", *DB_ARGS)
    assert (code, out) == (1, "error: clip not found: nope.mp4\nhelp[1]:\n"
                              "  Provide a valid clip path\n")
    code, out = _run(monkeypatch, capsys, "query", "nope.mp4", *DB_ARGS, "--json")
    assert code == 1
    assert json.loads(out) == {"error": {"code": "not_found",
                                         "message": "clip not found: nope.mp4"}}


def test_query_length_error_names_the_range(query_workspace, monkeypatch, capsys):
    monkeypatch.setattr(query, "film_duration", lambda path: 45.0)
    code, out = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT)
    assert code == 1
    assert out.splitlines() == ["error: clip.mp4 is 45.0 s, longer than 30 s", "help[1]:",
                                "  Provide a clip of 3-30 s"]


def test_query_missing_video_index_is_an_error(query_workspace, monkeypatch, capsys):
    argv = ("query", "clip.mp4", "--db", "index.db", "--video-db", "nope.db")
    code, out = _run(monkeypatch, capsys, *argv)
    assert code == 1
    assert out.startswith("error: video index not found at nope.db")
    code, out = _run(monkeypatch, capsys, *argv, "--json")
    assert code == 1
    assert json.loads(out)["error"]["code"] == cli.INDEX_MISSING


def test_query_other_failures_are_internal_not_clip_errors(query_workspace, monkeypatch, capsys):
    def no_ffprobe(path):
        raise FileNotFoundError("ffprobe")
    monkeypatch.setattr(query, "film_duration", no_ffprobe)
    code, out = _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT, "--json")
    assert code == 1
    assert json.loads(out) == {"error": {"code": "internal", "message": "query failed: ffprobe"}}


def test_query_unknown_flag_exits_2(query_workspace, monkeypatch, capsys):
    code, _ = _run(monkeypatch, capsys, "query", "clip.mp4", "--bogus")
    assert code == 2


def test_query_passes_the_audio_threshold_to_the_cascade(query_workspace, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(query, "query_index", lambda conn, path, accept_threshold, **kw:
                        seen.append(accept_threshold) or AUDIO_HIT)
    monkeypatch.setattr(query, "query_video_index", lambda conn, path: VIDEO_HIT)
    _run(monkeypatch, capsys, "query", "clip.mp4", *DB_ARGS, "--threshold", "0.5")
    assert seen == [0.5]


def test_cli_and_evaluate_use_the_same_path_answer_builder(
        query_workspace, monkeypatch, capsys):
    """Both reach query.path_answer, with the same arguments for the same clip."""
    seen = []
    real = query.path_answer

    def recording(path, result, portrait, thresholds):
        seen.append((path, replace(result, latency_ms=None), portrait, thresholds))
        return real(path, result, portrait, thresholds)
    monkeypatch.setattr(query, "path_answer", recording)
    _query(monkeypatch, capsys, AUDIO_HIT, VIDEO_HIT)
    from_cli = list(seen)
    seen.clear()
    row = evaluate.ManifestRow(path=query_workspace / "clip.mp4", film_id="film_a",
                               true_start_s=10.0, distortion_type="clean",
                               in_catalogue=True, split="dev")
    record = evaluate.run_query(None, None, row, audio_eligible=True,
                                thresholds=from_cli[0][3])
    evaluate.fused_answer(record, from_cli[0][3])
    assert len(from_cli) == 2 and seen == from_cli


def test_evaluate_passes_the_audio_threshold_to_the_cascade(workspace, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(query, "query_index",
                        lambda conn, path, accept_threshold, **kw: seen.append(accept_threshold) or AUDIO_HIT)
    _run(monkeypatch, capsys, "evaluate", "--split", "dev", *DB_ARGS,
         "--manifest", "manifest.csv", "--threshold", "0.25")
    assert seen == [0.25, 0.25]


def test_query_prints_an_edit_without_a_start_or_the_other_film(query_workspace, monkeypatch,
                                                                capsys):
    lines = (SceneLine("film_a", 10.2, 1.0, 20, 0.8, 0.0, 4.0),
             SceneLine("film_a", 300.0, 1.0, 9, 0.3, 6.0, 9.0))
    other = replace(AUDIO_HIT, film_id="film_b", confidence=0.006)   # clears, and loses
    code, out = _query(monkeypatch, capsys, other, replace(VIDEO_HIT, lines=lines))
    assert code == 0
    assert out.splitlines()[1:10] == [
        "matches: 1",
        "film_id: film_a",
        "start_s: edit of several scenes",
        "speed: n/a",
        "confidence: 0.8000 (threshold 0.1)",
        "paths: audio=hit video=hit",
        "decided_by: disagree_video",
        "results[2]{path,film_id,start_s,score}:",
        "  audio,n/a,n/a,0.0060 (confidence, threshold 0.005)",
    ]
    assert "film_b" not in out and "300" not in out and "10.2" not in out
