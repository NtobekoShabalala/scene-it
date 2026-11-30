"""sceneit.query: the fused answer, clip errors, stages and the shared builders.

Fake path results and stream probes; the last tests run real ffmpeg on short
synthetic fixtures.
"""

import importlib.util
import json
import shutil
import sqlite3
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from sceneit import audio_query, evaluate, fusion, media, query
from sceneit.config import DURATION_TOLERANCE_S
from sceneit.index import QueryResult
from sceneit.voting import MAX_CLIP_S

T = fusion.Thresholds(audio=0.01, landscape=0.1, portrait=0.2)
CLIP = query.ClipInfo(duration_s=10.0, portrait=False, has_audio=True)
CLIP_KEYS = ["duration_s", "portrait", "has_audio"]
FUSED_KEYS = ["film_id", "start_s", "speed", "branch", "accepted"]
PATH_KEYS = ["film_id", "start_s", "speed", "score", "signal", "threshold", "clears",
             "line_valid", "film_images"]


def _result(film="film_a", start=10.0, confidence=0.5, speed=1.0, line_valid=True, other=0.3,
            images=5):
    return query.PathResult(True, film, start, confidence, 5.0, speed=speed,
                            line_valid=line_valid, other_films=other, film_images=images)


NOTHING = query.PathResult(True, None, None, None, 0.0)


def _build(audio, video, clip=CLIP):
    return query.build_answer(clip, audio, video, T)


# --- build_answer: every fused branch -------------------------------------------


# (audio, video, branch, film, start, speed); video speed 1.25, audio 1.0
VIDEO_OK = _result(start=10.2, speed=1.25)
WEAK = _result(film="film_w", confidence=0.001)
BRANCH_CASES = [
    (_result(), VIDEO_OK, fusion.AGREE, "film_a", 10.0, 1.0),
    (_result(), WEAK, fusion.AUDIO_ONLY, "film_a", 10.0, 1.0),
    (WEAK, VIDEO_OK, fusion.VIDEO_ONLY, "film_a", 10.2, 1.25),
    # audio 0.5/0.01 = 50 against video 0.5/0.1 = 5
    (_result(), replace(VIDEO_OK, film="film_b"), fusion.DISAGREE_AUDIO, "film_a", 10.0, 1.0),
    # audio 0.02/0.01 = 2
    (_result(confidence=0.02), replace(VIDEO_OK, film="film_b"), fusion.DISAGREE_VIDEO,
     "film_b", 10.2, 1.25),
    (WEAK, WEAK, fusion.NO_MATCH, None, None, None),
]


def test_the_cases_cover_every_branch():
    assert {case[2] for case in BRANCH_CASES} == set(fusion.BRANCHES)


@pytest.mark.parametrize("audio,video,branch,film,start,speed", BRANCH_CASES,
                         ids=[case[2] for case in BRANCH_CASES])
def test_fused_branch(audio, video, branch, film, start, speed):
    fused = _build(audio, video).fused
    assert (fused.branch, fused.film_id, fused.start_s, fused.speed) == (branch, film, start, speed)
    assert fused.accepted == (branch != fusion.NO_MATCH)


def test_a_path_that_does_not_clear_names_no_film_but_keeps_its_score():
    report = _build(_result(), WEAK).video
    assert report == query.PathReport(film_id=None, start_s=None, speed=None, score=0.001,
                                      signal="confidence", threshold=0.1, clears=False,
                                      line_valid=True, film_images=5)


def test_portrait_video_is_reported_by_other_films():
    report = _build(NOTHING, VIDEO_OK, replace(CLIP, portrait=True)).video
    assert (report.score, report.signal, report.threshold) == (0.3, "other_films", 0.2)


def test_a_path_with_nothing_keeps_its_threshold():
    report = _build(NOTHING, VIDEO_OK).audio
    assert (report.score, report.threshold, report.clears) == (None, 0.01, False)


def test_shown_score_is_the_winning_paths():
    assert query.shown_score(_build(_result(), VIDEO_OK)) == (0.5, 0.01)
    assert query.shown_score(_build(WEAK, VIDEO_OK)) == (0.5, 0.1)


def test_shown_score_without_a_match_is_the_best_judged_score():
    # audio 0.001/0.01 = 0.1, video 0.05/0.1 = 0.5
    assert query.shown_score(_build(WEAK, replace(WEAK, confidence=0.05))) == (0.05, 0.1)
    # an invalid line counts as 0, however high it scored
    invalid = _result(confidence=0.9, line_valid=False)
    assert query.shown_score(_build(WEAK, invalid)) == (0.001, 0.01)
    # a clip without audio shows video's threshold
    silent = replace(CLIP, has_audio=False)
    assert query.shown_score(_build(NOTHING, NOTHING, silent)) == (0.0, 0.1)


def test_a_one_image_portrait_answer_does_not_clear_and_scores_0_when_shown():
    portrait = replace(CLIP, portrait=True, has_audio=False)
    answer = _build(NOTHING, _result(other=0.9, images=1), portrait)
    assert answer.fused.branch == fusion.NO_MATCH
    assert (answer.video.clears, answer.video.film_id) == (False, None)
    assert (answer.video.score, answer.video.film_images) == (0.9, 1)   # why, kept
    assert query.shown_score(answer) == (0.0, 0.2)
    # the same clip with two images is a match, and landscape has no such rule
    assert _build(NOTHING, _result(other=0.9, images=2), portrait).fused.film_id == "film_a"
    assert _build(NOTHING, _result(images=1), replace(CLIP, has_audio=False)).fused.accepted


def test_a_live_video_film_without_an_image_count_fails_loudly(monkeypatch):
    uncounted = QueryResult("film_a", 10.2, 0.8, line_valid=True, other_films=0.3)
    monkeypatch.setattr(query, "query_video_index", lambda conn, path: uncounted)
    with pytest.raises(AssertionError):
        query.video_path(None, Path("clip.mp4"))


# --- JSON ---------------------------------------------------------------------


def test_json_keys_are_stable():
    data = json.loads(json.dumps(query.answer_to_dict(_build(_result(), VIDEO_OK))))
    assert list(data) == ["clip", "fused", "audio", "video"]
    assert list(data["clip"]) == CLIP_KEYS and list(data["fused"]) == FUSED_KEYS
    assert list(data["audio"]) == list(data["video"]) == PATH_KEYS


def test_json_is_documented():
    for key in CLIP_KEYS + FUSED_KEYS + PATH_KEYS + list(fusion.BRANCHES):
        assert key in query.answer_to_dict.__doc__, key


@pytest.mark.parametrize("audio,video", [
    (WEAK, WEAK),
    (_result(film="film_w", line_valid=False), _result(film="film_v", line_valid=False)),
    (NOTHING, WEAK),
])
def test_no_match_json_contains_no_film_name_anywhere(audio, video):
    answer = _build(audio, video)
    text = json.dumps(query.answer_to_dict(answer))
    assert not answer.fused.accepted
    for film in {audio.film, video.film} - {None}:
        assert film not in text
    assert "film_w" not in text and "film_v" not in text
    for part in ("fused", "audio", "video"):
        assert json.loads(text)[part]["film_id"] is None


def test_error_json():
    assert query.error_to_dict("too_long", "m") == {"error": {"code": "too_long", "message": "m"}}


# --- read_clip: error codes ------------------------------------------------------


@pytest.fixture
def clip(tmp_path, monkeypatch):
    """A 10 s landscape clip with audio and video, by fake probes."""
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"")
    monkeypatch.setattr(query, "film_duration", lambda p: 10.0)
    monkeypatch.setattr(media, "has_video", lambda p: True)
    monkeypatch.setattr(media, "has_audio", lambda p: True)
    monkeypatch.setattr(media, "video_size", lambda p: (640, 480))
    return path


def _code(clip):
    with pytest.raises(query.ClipError) as info:
        query.read_clip(clip)
    return info.value.code


def _raises(error):
    def probe(path):
        raise error
    return probe


def test_read_clip(clip, monkeypatch):
    assert query.read_clip(clip) == CLIP
    monkeypatch.setattr(media, "video_size", lambda p: (270, 480))
    assert query.read_clip(clip).portrait


def test_no_audio_is_not_an_error(clip, monkeypatch):
    monkeypatch.setattr(media, "has_audio", lambda p: False)
    assert query.read_clip(clip).has_audio is False


def test_not_found(tmp_path):
    assert _code(tmp_path / "nope.mp4") == query.NOT_FOUND
    assert _code(tmp_path) == query.NOT_FOUND   # a folder is not a clip


@pytest.mark.parametrize("error", [RuntimeError("ffprobe failed"), ValueError("N/A")])
def test_unreadable(clip, monkeypatch, error):
    monkeypatch.setattr(query, "film_duration", _raises(error))
    assert _code(clip) == query.UNREADABLE


def test_too_small_to_decode_is_unreadable(clip, monkeypatch):
    monkeypatch.setattr(media, "video_size", lambda p: (64, media.VIDEO_HEIGHT - 1))
    assert _code(clip) == query.UNREADABLE


def test_no_video(clip, monkeypatch):
    monkeypatch.setattr(media, "has_video", lambda p: False)
    assert _code(clip) == query.NO_VIDEO


@pytest.mark.parametrize("seconds,code", [
    (query.MIN_CLIP_S - DURATION_TOLERANCE_S - 0.01, query.TOO_SHORT),
    (MAX_CLIP_S + DURATION_TOLERANCE_S + 0.01, query.TOO_LONG),
])
def test_length_errors(clip, monkeypatch, seconds, code):
    monkeypatch.setattr(query, "film_duration", lambda p: seconds)
    assert _code(clip) == code


@pytest.mark.parametrize("seconds", [query.MIN_CLIP_S - DURATION_TOLERANCE_S, query.MIN_CLIP_S,
                                     MAX_CLIP_S, MAX_CLIP_S + DURATION_TOLERANCE_S])
def test_lengths_within_the_tolerance_pass(clip, monkeypatch, seconds):
    monkeypatch.setattr(query, "film_duration", lambda p: seconds)
    assert query.read_clip(clip).duration_s == seconds


def test_a_missing_ffprobe_is_not_a_clip_error(clip, monkeypatch):
    monkeypatch.setattr(query, "film_duration", _raises(FileNotFoundError("ffprobe")))
    with pytest.raises(FileNotFoundError):
        query.read_clip(clip)


def test_min_length_matches_the_real_world_plan():
    scripts = Path(__file__).resolve().parent.parent / "scripts"
    spec = importlib.util.spec_from_file_location("realworld_plan", scripts / "realworld_plan.py")
    plan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plan)
    assert plan.SHORT_LENGTH_S[0] == query.MIN_CLIP_S


# --- query_clip: stages and paths ------------------------------------------------


AUDIO_RESULT = QueryResult("film_a", 10.0, 0.5, line_valid=True)
VIDEO_RESULT = QueryResult("film_a", 10.2, 0.8, line_valid=True, other_films=0.3,
                           film_images=5)


def _fake_matchers(monkeypatch, speed_check=False):
    """Fake both matchers; speed_check: whether audio step B runs."""
    def audio(conn, path, accept_threshold, on_speed_check):
        if speed_check:
            on_speed_check()
        return AUDIO_RESULT
    monkeypatch.setattr(query, "query_index", audio)
    monkeypatch.setattr(query, "query_video_index", lambda conn, path: VIDEO_RESULT)


def _stages(clip):
    seen = []
    answer = query.query_clip(clip, None, None, T, lambda name, ms: seen.append((name, ms)))
    times = [ms for _, ms in seen]
    assert times == sorted(times) and times[0] >= 0
    return [name for name, _ in seen], answer


def test_stage_order_with_the_cascade(clip, monkeypatch):
    _fake_matchers(monkeypatch)
    stages, answer = _stages(clip)
    assert stages == ["reading", "sound", "picture", "decision"]
    assert answer.fused.branch == fusion.AGREE


def test_stage_order_with_the_speed_check(clip, monkeypatch):
    _fake_matchers(monkeypatch, speed_check=True)
    assert _stages(clip)[0] == ["reading", "sound", "speed_check", "picture", "decision"]


def test_no_audio_clip_skips_sound_and_runs_video(clip, monkeypatch):
    _fake_matchers(monkeypatch)
    monkeypatch.setattr(media, "has_audio", lambda p: False)
    stages, answer = _stages(clip)
    assert stages == ["reading", "picture", "decision"]
    assert answer.fused.branch == fusion.VIDEO_ONLY and answer.audio.score is None


def test_on_stage_is_optional_and_changes_nothing(clip, monkeypatch):
    _fake_matchers(monkeypatch, speed_check=True)
    assert query.query_clip(clip, None, None, T) == _stages(clip)[1]


def test_a_clip_error_stops_after_reading(clip, monkeypatch):
    monkeypatch.setattr(media, "has_video", lambda p: False)
    seen = []
    with pytest.raises(query.ClipError):
        query.query_clip(clip, None, None, T, lambda name, ms: seen.append(name))
    assert seen == ["reading"]


def _failing(error):
    def fail(*args, **kwargs):
        raise error
    return fail


@pytest.mark.parametrize("matcher", ["query_index", "query_video_index"])
def test_a_decode_failure_is_unreadable(clip, monkeypatch, matcher):
    _fake_matchers(monkeypatch)
    monkeypatch.setattr(query, matcher, _failing(media.DecodeError("ffmpeg decode failed")))
    with pytest.raises(query.ClipError) as info:
        query.query_clip(clip, None, None, T)
    assert info.value.code == query.UNREADABLE


@pytest.mark.parametrize("matcher", ["query_index", "query_video_index"])
def test_any_other_runtime_error_propagates_unchanged(clip, monkeypatch, matcher):
    _fake_matchers(monkeypatch)
    bug = RuntimeError("a matcher bug")
    monkeypatch.setattr(query, matcher, _failing(bug))
    with pytest.raises(RuntimeError) as info:
        query.query_clip(clip, None, None, T)
    assert info.value is bug


@pytest.mark.parametrize("stage", ["reading", "sound", "speed_check", "picture", "decision"])
def test_an_on_stage_error_propagates_unchanged(clip, monkeypatch, stage):
    _fake_matchers(monkeypatch, speed_check=True)
    bug = RuntimeError("a GUI bug")

    def on_stage(name, ms):
        if name == stage:
            raise bug
    with pytest.raises(RuntimeError) as info:
        query.query_clip(clip, None, None, T, on_stage)
    assert info.value is bug


def test_an_index_fault_is_not_a_clip_error(clip, monkeypatch):
    _fake_matchers(monkeypatch)
    def fail(conn, path):
        raise sqlite3.OperationalError("no such table")
    monkeypatch.setattr(query, "query_video_index", fail)
    with pytest.raises(sqlite3.OperationalError):
        query.query_clip(clip, None, None, T)


# --- evaluate shares the pieces ------------------------------------------------


def _row(clip):
    return evaluate.ManifestRow(path=clip, film_id="film_a", true_start_s=10.0,
                                distortion_type="resound", in_catalogue=True, split="dev")


def test_evaluate_and_query_clip_give_the_same_decision(clip, monkeypatch):
    _fake_matchers(monkeypatch)
    record = evaluate.run_query(None, None, _row(clip), True, T.audio)
    fused = evaluate.fused_answer(record, T)
    answer = query.query_clip(clip, None, None, T).fused
    assert (fused.film, fused.start_s, fused.branch) == (
        answer.film_id, answer.start_s, answer.branch)


def test_there_is_no_difference_for_a_source_film_without_audio(clip, monkeypatch):
    """evaluate knows the source film has no audio; its fused decision ignores that."""
    _fake_matchers(monkeypatch)
    record = evaluate.run_query(None, None, _row(clip), False, T.audio)
    assert not record.audio.eligible
    fused = evaluate.fused_answer(record, T)
    answer = query.query_clip(clip, None, None, T).fused
    assert (fused.film, fused.start_s, fused.branch) == (
        answer.film_id, answer.start_s, answer.branch)
    assert fused.branch == fusion.AGREE


@pytest.mark.parametrize("path", query.PATHS)
def test_eligible_never_changes_an_answer(path):
    """eligible is how evaluate counts a path, not how the path is judged."""
    counted, uncounted = _result(), replace(_result(), eligible=False)
    for portrait in (False, True):
        assert (query.path_answer(path, uncounted, portrait, T)
                == query.path_answer(path, counted, portrait, T))


# --- paths with no result -----------------------------------------------------

STRONG = _result()   # clears on either path

# Every way a path comes back without an answer; none names a film.
NO_HASHES = query.path_result(None, eligible=True, latency_ms=5.0)
NO_RESULT_CASES = {
    "not queried": evaluate.NOT_QUERIED,
    "clip without audio stream": query.path_result(None, eligible=True, latency_ms=0.0),
    "source film without audio, clip without audio":
        query.path_result(None, eligible=False, latency_ms=5.0),
    "no hashes": evaluate.count_untested_audio(NO_HASHES),
    "hashes without index hits": _result(film=None, start=None, confidence=0.0,
                                         line_valid=None, other=None, images=None),
    "hashes without index hits, untested":
        replace(_result(film=None, start=None, confidence=0.0, line_valid=None, other=None,
                        images=None), eligible=False),
}
no_result = pytest.mark.parametrize("empty", NO_RESULT_CASES.values(),
                                    ids=NO_RESULT_CASES.keys())


def test_the_no_result_cases_are_what_they_say():
    assert all(r.film is None for r in NO_RESULT_CASES.values())
    assert not evaluate.NOT_QUERIED.eligible
    untested = NO_RESULT_CASES["no hashes"]
    assert untested.no_hashes and not untested.eligible and untested.confidence is None


@no_result
@pytest.mark.parametrize("portrait", [False, True])
@pytest.mark.parametrize("path", query.PATHS)
def test_a_path_with_no_result_does_not_clear(path, portrait, empty):
    answer = query.path_answer(path, empty, portrait, T)
    assert answer.film is None and answer.start_s is None and not answer.clears()


def _before_d1(audio, video, portrait):
    """The fused decision with the gate of before task D-1: an ineligible path
    gave fusion an answer with no film and an infinite threshold."""
    gated = fusion.PathAnswer(None, None, None, float("inf"), None)
    answers = [query.path_answer(path, result, portrait, T) if result.eligible else gated
               for path, result in ((query.AUDIO, audio), (query.VIDEO, video))]
    return fusion.fuse(*answers)


@no_result
@pytest.mark.parametrize("portrait", [False, True])
@pytest.mark.parametrize("other", [STRONG, WEAK, evaluate.NOT_QUERIED],
                         ids=["clears", "weak", "nothing"])
def test_fusing_a_path_with_no_result(other, portrait, empty):
    """The other path's answer or none, and what the gate gave before D-1."""
    for audio, video, path, branch in (
            (empty, other, query.VIDEO, fusion.VIDEO_ONLY),
            (other, empty, query.AUDIO, fusion.AUDIO_ONLY)):
        record = evaluate.QueryRecord(_row(Path("clip.mp4")), audio, video, portrait)
        fused = evaluate.fused_answer(record, T)
        if query.path_answer(path, other, portrait, T).clears():
            assert fused == fusion.Fused("film_w" if other is WEAK else "film_a", 10.0, branch)
        else:
            assert other is not STRONG
            assert fused == fusion.Fused(None, None, fusion.NO_MATCH)
        assert fused == _before_d1(audio, video, portrait)


@no_result
def test_a_missing_score_is_shown_and_serialised(empty):
    """The CLI's "best confidence" and the JSON, for a path with no result."""
    for has_audio in (True, False):
        answer = _build(empty, empty, replace(CLIP, has_audio=has_audio))
        score, threshold = query.shown_score(answer)
        assert (f"{score:.4f}", threshold) == ("0.0000", T.audio if has_audio else T.landscape)
        data = json.loads(json.dumps(query.answer_to_dict(answer), allow_nan=False))
        assert data["fused"] == {"film_id": None, "start_s": None, "speed": None,
                                 "branch": fusion.NO_MATCH, "accepted": False}
        for path, own in ((query.AUDIO, T.audio), (query.VIDEO, T.landscape)):
            assert (data[path]["score"], data[path]["film_id"]) == (empty.confidence, None)
            assert (data[path]["threshold"], data[path]["clears"]) == (own, False)
    # beside a weak path, the weak path's score is the best one
    assert query.shown_score(_build(WEAK, empty)) == (0.001, 0.01)


# --- audio_query's on_speed_check -----------------------------------------------


@pytest.mark.parametrize("threshold,called", [(0.01, 0), (0.9, 1), (None, 1)])
def test_on_speed_check_is_called_only_if_step_b_runs(monkeypatch, films_conn, threshold, called):
    events = []
    monkeypatch.setattr(audio_query, "query_decoded", lambda conn, audio, ex: QueryResult(
        "a", 5.0, 0.3, tight_inliers=30, query_hashes=100))
    monkeypatch.setattr(audio_query, "search_peaks", lambda *a: events.append("search"))
    audio = type("Audio", (), {"peaks": [], "samples": [0.0] * 160_000})()
    result = audio_query.query_decoded_with_speed(
        films_conn({"a": 600.0}), audio, accept_threshold=threshold,
        on_speed_check=lambda: events.append("speed_check"))
    assert events == ["speed_check", "search"] * called
    assert (result.confirm.route == audio_query.ROUTE_CASCADE) == (called == 0)


# --- real files ------------------------------------------------------------------


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", *args], check=True)


@needs_ffmpeg
def test_real_files_give_the_right_codes(tmp_path):
    junk = tmp_path / "junk.mp4"
    junk.write_text("not a video")
    sound = tmp_path / "sound.wav"
    _ffmpeg("-f", "lavfi", "-i", "sine=duration=4", str(sound))
    short = tmp_path / "short.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10", str(short))
    assert [_code(p) for p in (junk, sound, short)] == [
        query.UNREADABLE, query.NO_VIDEO, query.TOO_SHORT]


@needs_ffmpeg
def test_real_silent_portrait_clip(tmp_path):
    path = tmp_path / "portrait.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=4:size=120x160:rate=10", str(path))
    info = query.read_clip(path)
    assert (info.duration_s, info.portrait, info.has_audio) == (4.0, True, False)
