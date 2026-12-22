"""`sceneit serve` (sceneit/serve.py), through FastAPI's TestClient.

A 10 s synthetic film with both real indexes built on it (module scope), so
startup, the answer identity and the frame endpoint run on real files. Most
query tests replace query.query_clip with a fake, for speed and control.
"""

import dataclasses
import json
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from sceneit import cli, evaluate, fusion, index, ingest, query, serve, synthetic, video_index
from sceneit.config import DEFAULT_SEED, SERVE_CORS_ORIGINS, SERVE_HOST, SERVE_PORT
from sceneit.film_durations import film_seconds
from sceneit.index import QueryResult
from sceneit.scenes import SceneLine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed")

FILM_ID = "synthetic_0"
TITLE = "Synthetic 0"
FILM_SECONDS = 10.0
CLIP_START_S = 3.0
CLIP_SECONDS = 4.0
# Long enough for a blocked worker thread, short enough to fail a hung test fast.
TIMEOUT_S = 30.0
ALLOWED_ORIGIN = "http://localhost:5173"
FOREIGN_ORIGIN = "http://evil.example"

AUDIO_HIT = QueryResult(film_id=FILM_ID, start_s=3.0, confidence=0.5, line_valid=True)
VIDEO_HIT = QueryResult(film_id=FILM_ID, start_s=3.0, confidence=0.8, line_valid=True,
                        other_films=0.3, film_images=5)
VIDEO_RUNNER_UP = QueryResult(film_id="runner_up", start_s=8.0, confidence=0.01,
                              line_valid=True, other_films=0.01, film_images=1)
LANDSCAPE = query.ClipInfo(duration_s=CLIP_SECONDS, portrait=False, has_audio=True)


def _answer(audio=AUDIO_HIT, video=VIDEO_HIT):
    return query.build_answer(LANDSCAPE, query.path_result(audio, True, 1.0),
                              query.path_result(video, True, 1.0), fusion.DEFAULT_THRESHOLDS)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", *args], check=True)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """(dir, film, clip): a raw film in dir/raw, both indexes, a 4 s clip of it."""
    tmp = tmp_path_factory.mktemp("serve")
    (tmp / "raw").mkdir()
    film = synthetic.build_film(0, tmp / "raw" / f"{FILM_ID}.mp4", seconds=FILM_SECONDS,
                                seed=DEFAULT_SEED)
    audio_conn = index.open_db(tmp / "audio.db", create=True)
    index.build_film_index(audio_conn, FILM_ID, film)
    audio_conn.close()
    video_conn = video_index.open_video_db(tmp / "video.db", create=True)
    video_index.build_film_video_index(video_conn, FILM_ID, film)
    video_conn.close()
    clip = ingest.cut_clip(film, tmp / "clip.mp4", CLIP_START_S, CLIP_SECONDS)
    return tmp, film, clip


@pytest.fixture(scope="module")
def bad_clips(tmp_path_factory):
    """One real file per clip error code that an upload can produce."""
    tmp = tmp_path_factory.mktemp("bad_clips")
    junk = tmp / "junk.mp4"
    junk.write_text("not a video")
    sound, short, long = tmp / "sound.wav", tmp / "short.mp4", tmp / "long.mp4"
    _ffmpeg("-f", "lavfi", "-i", "sine=duration=4", str(sound))
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=10", str(short))
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=32:size=160x120:rate=5", str(long))
    return {query.UNREADABLE: junk, query.NO_VIDEO: sound, query.TOO_SHORT: short,
            query.TOO_LONG: long}


@pytest.fixture
def settings(built, tmp_path):
    tmp, _, _ = built
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    return serve.ServeSettings(audio_db=tmp / "audio.db", video_db=tmp / "video.db",
                               raw_dir=tmp / "raw", titles={FILM_ID: TITLE},
                               upload_parent=uploads)


@pytest.fixture
def app(settings):
    return serve.create_app(settings)


@pytest.fixture
def client(app):
    return TestClient(app)


def _post_clip(client, data, name="clip.mp4", field="clip"):
    return client.post("/query", files={field: (name, data, "application/octet-stream")})


def _events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(serve.EVENT_STREAM)
    return serve.parse_sse(response.text)


def _fake_query(monkeypatch, behaviour):
    """Replace query.query_clip; behaviour(clip, on_stage) runs in the worker thread."""
    def fake(clip, audio_conn, video_conn, thresholds, on_stage):
        assert isinstance(audio_conn, sqlite3.Connection)
        assert isinstance(video_conn, sqlite3.Connection)
        return behaviour(Path(clip), on_stage)
    monkeypatch.setattr(query, "query_clip", fake)


def _answers(clip, on_stage):
    on_stage(query.STAGE_READING, 0.0)
    return _answer()


def _raises(error):
    def behaviour(clip, on_stage):
        on_stage(query.STAGE_READING, 0.0)
        raise error
    return behaviour


def _error_code(response):
    return response.json()["error"]["code"]


# ---------------------------------------------------------------------------
# GET /health and GET /films
# ---------------------------------------------------------------------------


def test_health_shape(client, settings):
    body = client.get("/health").json()
    assert body == {
        "status": "ok", "films": 1, "version": serve.code_version(),
        "index_mb": {"audio": round(evaluate.index_size_mb(settings.audio_db), 1),
                     "video": round(evaluate.index_size_mb(settings.video_db), 1)},
    }


def test_films_shape(client, settings):
    conn = sqlite3.connect(settings.video_db)
    duration_s = film_seconds(conn, FILM_ID)
    conn.close()
    assert client.get("/films").json() == {"count": 1, "films": [
        {"film_id": FILM_ID, "title": TITLE, "duration_s": duration_s,
         "fps": float(synthetic.FRAMES_PER_SECOND)}]}


def test_generated_api_docs_are_off(client):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


# ---------------------------------------------------------------------------
# POST /query: the stream
# ---------------------------------------------------------------------------


def test_a_real_clip_streams_its_stages_then_query_clips_answer(client, settings, built):
    _, _, clip = built
    events = _events(_post_clip(client, clip.read_bytes()))

    stages = []
    audio_conn = index.open_db(settings.audio_db)
    video_conn = video_index.open_video_db(settings.video_db)
    direct = query.query_clip(clip, audio_conn, video_conn, settings.thresholds,
                              lambda name, ms: stages.append(name))
    audio_conn.close()
    video_conn.close()

    assert [name for name, _ in events] == [serve.EVENT_STAGE] * len(stages) + ["answer"]
    assert [data["stage"] for _, data in events[:-1]] == stages
    elapsed = [data["elapsed_ms"] for _, data in events[:-1]]
    assert elapsed == sorted(elapsed) and elapsed[0] >= 0
    answer = events[-1][1]
    assert {k: v for k, v in answer.items() if k != serve.TITLES_KEY} == query.answer_to_dict(direct)
    assert direct.fused.accepted and direct.fused.film_id == FILM_ID
    assert answer[serve.TITLES_KEY] == {FILM_ID: TITLE}


def test_the_answer_is_what_sceneit_query_json_prints(client, settings, built, monkeypatch,
                                                      capsys):
    _, _, clip = built
    answer = _events(_post_clip(client, clip.read_bytes()))[-1][1]
    monkeypatch.setattr(sys, "argv", ["sceneit", "query", str(clip), "--json",
                                      "--db", str(settings.audio_db),
                                      "--video-db", str(settings.video_db)])
    with pytest.raises(SystemExit):
        cli.main()
    printed = json.loads(capsys.readouterr().out)
    assert {k: v for k, v in answer.items() if k != serve.TITLES_KEY} == printed


def test_the_titles_name_only_the_films_the_answer_shows():
    data = serve.answer_event_data(_answer(video=VIDEO_RUNNER_UP), {FILM_ID: TITLE})
    assert data[serve.TITLES_KEY] == {FILM_ID: TITLE}
    assert "runner_up" not in json.dumps(data)
    assert {k: v for k, v in data.items() if k != serve.TITLES_KEY} == query.answer_to_dict(
        _answer(video=VIDEO_RUNNER_UP))


def test_events_round_trip():
    text = serve.sse_event("stage", {"stage": "reading", "elapsed_ms": 1.5})
    assert text == 'event: stage\ndata: {"stage": "reading", "elapsed_ms": 1.5}\n\n'
    assert serve.parse_sse(text + serve.sse_event("answer", {"a": [1, None]})) == [
        ("stage", {"stage": "reading", "elapsed_ms": 1.5}), ("answer", {"a": [1, None]})]


# ---------------------------------------------------------------------------
# POST /query: errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", [query.UNREADABLE, query.NO_VIDEO, query.TOO_SHORT,
                                  query.TOO_LONG])
def test_real_files_give_their_clip_error_code(client, bad_clips, code):
    path = bad_clips[code]
    name, data = _events(_post_clip(client, path.read_bytes(), name=path.name))[-1]
    assert name == serve.EVENT_ERROR
    assert data["error"]["code"] == code and data["error"]["message"]


@pytest.mark.parametrize("code", query.CLIP_ERROR_CODES)
def test_every_clip_error_ends_the_stream_with_its_code_and_message(client, monkeypatch, code):
    _fake_query(monkeypatch, _raises(query.ClipError(code, f"clip says {code}")))
    assert _events(_post_clip(client, b"clip")) == [
        (serve.EVENT_STAGE, {"stage": query.STAGE_READING, "elapsed_ms": 0.0}),
        (serve.EVENT_ERROR, query.error_to_dict(code, f"clip says {code}"))]


def test_any_other_failure_is_internal(client, monkeypatch, capsys):
    _fake_query(monkeypatch, _raises(RuntimeError("index exploded")))
    assert _events(_post_clip(client, b"clip"))[-1] == (
        serve.EVENT_ERROR, query.error_to_dict(query.INTERNAL, "query failed: index exploded"))
    assert "index exploded" in capsys.readouterr().err   # the traceback, for the log


# ---------------------------------------------------------------------------
# POST /query: one at a time
# ---------------------------------------------------------------------------


def test_a_second_query_is_refused_as_busy_not_queued(app, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow(clip, on_stage):
        started.set()
        assert release.wait(TIMEOUT_S)
        return _answer()
    _fake_query(monkeypatch, slow)
    results = {}
    first = threading.Thread(
        target=lambda: results.update(first=_post_clip(TestClient(app), b"first")))
    first.start()
    assert started.wait(TIMEOUT_S)
    second = _post_clip(TestClient(app), b"second")
    release.set()
    first.join(TIMEOUT_S)

    assert second.status_code == serve.HTTP_BUSY and _error_code(second) == serve.BUSY
    assert _events(results["first"])[-1][0] == serve.EVENT_ANSWER
    assert _events(_post_clip(TestClient(app), b"third"))[-1][0] == serve.EVENT_ANSWER


def test_the_lock_is_free_again_after_every_outcome(client, monkeypatch):
    for behaviour in (_raises(query.ClipError(query.TOO_SHORT, "short")),
                      _raises(RuntimeError("boom")), _answers):
        _fake_query(monkeypatch, behaviour)
        assert _events(_post_clip(client, b"clip"))[-1][0] in (serve.EVENT_ANSWER,
                                                               serve.EVENT_ERROR)
    assert _post_clip(client, b"clip", field="video").status_code == serve.HTTP_BAD_REQUEST
    _fake_query(monkeypatch, _answers)
    assert _events(_post_clip(client, b"clip"))[-1][0] == serve.EVENT_ANSWER


def test_the_lock_is_held_until_the_answer(app, client, monkeypatch):
    held = []

    def check(clip, on_stage):
        held.append(app.state.service.query_lock.locked())
        return _answer()
    _fake_query(monkeypatch, check)
    _post_clip(client, b"clip")
    assert held == [True] and not app.state.service.query_lock.locked()


# ---------------------------------------------------------------------------
# POST /query: the upload
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("outcome", [_answers, _raises(query.ClipError(query.UNREADABLE, "x")),
                                     _raises(RuntimeError("boom"))])
def test_the_upload_is_deleted_whatever_happens(client, settings, monkeypatch, outcome):
    seen = {}

    def check(clip, on_stage):
        seen.update(bytes=clip.read_bytes(), name=clip.name, parent=clip.parent.parent)
        return outcome(clip, on_stage)
    _fake_query(monkeypatch, check)
    _post_clip(client, b"the uploaded bytes", name="My Clip.MOV")
    assert seen == {"bytes": b"the uploaded bytes", "name": "upload.MOV",
                    "parent": settings.upload_parent}
    assert list(settings.upload_parent.iterdir()) == []


@pytest.mark.parametrize("filename, suffix", [("a.mp4", ".mp4"), ("a.MOV", ".MOV"),
                                              ("noext", ""), ("a.m p4", ""),
                                              ("../../etc/passwd", ""), (None, ""),
                                              ("a.waytoolongext", "")])
def test_only_a_plain_extension_of_the_clients_name_is_kept(filename, suffix):
    assert serve.safe_suffix(filename) == suffix


def test_an_upload_above_the_limit_is_refused_before_it_is_read(settings, monkeypatch):
    small = TestClient(serve.create_app(dataclasses.replace(settings, max_upload_bytes=1000)))
    _fake_query(monkeypatch, _answers)
    refused = _post_clip(small, b"x" * 2000)
    assert refused.status_code == serve.HTTP_TOO_LARGE and _error_code(refused) == serve.TOO_LARGE
    assert list(settings.upload_parent.iterdir()) == []
    assert _events(_post_clip(small, b"x" * 10))[-1][0] == serve.EVENT_ANSWER


def test_a_body_without_a_length_is_refused(client):
    refused = client.post("/query", content=iter([b"--x\r\n"]),
                          headers={"content-type": "multipart/form-data; boundary=x"})
    assert refused.status_code == serve.HTTP_LENGTH_REQUIRED
    assert _error_code(refused) == serve.LENGTH_REQUIRED


@pytest.mark.parametrize("request_kwargs", [
    {"files": {"video": ("clip.mp4", b"clip")}},                        # wrong field
    {"data": {"clip": "not a file"}},                                   # a field, not a file
    {"files": [("clip", ("a.mp4", b"a")), ("clip", ("b.mp4", b"b"))]},  # two files
    {"files": {"clip": ("a.mp4", b"a")}, "data": {"note": "extra"}},    # a file and a field
    {"content": b"{}", "headers": {"content-type": "application/json"}},
])
def test_anything_but_one_file_named_clip_is_a_bad_upload(client, settings, monkeypatch,
                                                          request_kwargs):
    _fake_query(monkeypatch, _answers)
    refused = client.post("/query", **request_kwargs)
    assert refused.status_code == serve.HTTP_BAD_REQUEST and _error_code(refused) == serve.BAD_UPLOAD
    assert list(settings.upload_parent.iterdir()) == []
    assert _events(_post_clip(client, b"clip"))[-1][0] == serve.EVENT_ANSWER


def test_uploads_may_never_go_into_data(settings):
    with pytest.raises(AssertionError, match="data/"):
        dataclasses.replace(settings, upload_parent=serve.PROJECT_ROOT / "data" / "uploads")


# ---------------------------------------------------------------------------
# GET /films/{film_id}/frame
# ---------------------------------------------------------------------------


def _jpeg_size(response):
    assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
    image = cv2.imdecode(np.frombuffer(response.content, np.uint8), cv2.IMREAD_COLOR)
    return image.shape[1], image.shape[0]


def test_the_frame_is_a_jpeg_within_the_width_bound(client, settings):
    assert _jpeg_size(client.get(f"/films/{FILM_ID}/frame", params={"t": 4.4})) == (640, 360)
    narrow = TestClient(serve.create_app(dataclasses.replace(settings, frame_max_width=320)))
    assert _jpeg_size(narrow.get(f"/films/{FILM_ID}/frame", params={"t": 4.4})) == (320, 180)


@pytest.mark.parametrize("film_id", ["nope", f"{FILM_ID}.mp4", "raw", "%2E%2E"])
def test_only_an_indexed_films_id_is_accepted(client, film_id):
    response = client.get(f"/films/{film_id}/frame", params={"t": 1.0})
    assert response.status_code == serve.HTTP_NOT_FOUND
    assert _error_code(response) == serve.UNKNOWN_FILM


def test_a_path_in_the_film_id_never_reaches_the_endpoint(client):
    for path in ("/films/../raw/frame", f"/films/{FILM_ID}%2F..%2Fx/frame"):
        assert client.get(path, params={"t": 1.0}).status_code == serve.HTTP_NOT_FOUND


@pytest.mark.parametrize("t", ["-0.1", str(FILM_SECONDS + 0.5), "nan", "inf", "-inf",
                               str(FILM_SECONDS - 0.01)])
def test_t_outside_the_film_is_refused(client, t):
    response = client.get(f"/films/{FILM_ID}/frame", params={"t": t})
    assert response.status_code == serve.HTTP_BAD_REQUEST
    assert _error_code(response) == serve.T_OUT_OF_RANGE


@pytest.mark.parametrize("params", [{}, {"t": "abc"}])
def test_a_missing_or_bad_t_is_a_bad_request(client, params):
    response = client.get(f"/films/{FILM_ID}/frame", params=params)
    assert response.status_code == serve.HTTP_BAD_REQUEST
    assert _error_code(response) == serve.BAD_REQUEST and "t" in response.json()["error"]["message"]


def test_a_second_frame_at_once_is_refused_as_busy(app, client):
    lock = app.state.service.frame_lock
    assert lock.acquire(blocking=False)
    try:
        response = client.get(f"/films/{FILM_ID}/frame", params={"t": 1.0})
    finally:
        lock.release()
    assert response.status_code == serve.HTTP_BUSY and _error_code(response) == serve.BUSY
    assert _jpeg_size(client.get(f"/films/{FILM_ID}/frame", params={"t": 1.0}))


# ---------------------------------------------------------------------------
# CORS and origins
# ---------------------------------------------------------------------------


def test_the_default_origins_are_the_pwas_dev_and_preview_servers():
    assert serve.ServeSettings().cors_origins == SERVE_CORS_ORIGINS == (
        "http://localhost:5173", "http://127.0.0.1:5173",
        "http://localhost:4173", "http://127.0.0.1:4173")


def test_cors_answers_the_local_origins_only(client):
    for origin in SERVE_CORS_ORIGINS:
        allowed = client.get("/health", headers={"Origin": origin})
        assert allowed.headers["access-control-allow-origin"] == origin
    foreign = client.get("/health", headers={"Origin": FOREIGN_ORIGIN})
    assert "access-control-allow-origin" not in foreign.headers


def test_cors_preflight_for_the_upload(client):
    preflight = {"Access-Control-Request-Method": "POST"}
    allowed = client.options("/query", headers={"Origin": ALLOWED_ORIGIN, **preflight})
    assert allowed.status_code == 200 and "POST" in allowed.headers["access-control-allow-methods"]
    refused = client.options("/query", headers={"Origin": FOREIGN_ORIGIN, **preflight})
    assert refused.status_code == 400


@pytest.mark.parametrize("origin, local", [
    ("http://localhost:5173", True), ("https://127.0.0.1", True), ("http://[::1]:4173", True),
    ("http://evil.example", False), ("http://localhost.evil.example", False),
    ("http://localhost:5173/path", False), ("ftp://localhost", False),
    ("http://user@localhost:5173", False), ("http://localhost:99999", False), ("*", False),
])
def test_what_counts_as_a_local_origin(origin, local):
    assert serve.is_local_origin(origin) is local


def test_settings_refuse_a_foreign_origin():
    with pytest.raises(AssertionError):
        serve.ServeSettings(cors_origins=(FOREIGN_ORIGIN,))


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------


def test_a_film_without_a_title_stops_startup(settings):
    with pytest.raises(serve.ServeSetupError, match=f"no display title for {FILM_ID}"):
        serve.load_films(dataclasses.replace(settings, titles={}))


def test_a_missing_raw_film_stops_startup(settings, tmp_path):
    with pytest.raises(serve.ServeSetupError, match="No raw film found"):
        serve.load_films(dataclasses.replace(settings, raw_dir=tmp_path / "empty"))


def test_indexes_that_disagree_stop_startup(settings, tmp_path):
    other = tmp_path / "audio.db"
    shutil.copy(settings.audio_db, other)
    conn = sqlite3.connect(other)
    conn.execute("UPDATE films SET duration_s = duration_s + 1")
    conn.commit()
    conn.close()
    with pytest.raises(serve.ServeSetupError, match="different films or durations"):
        serve.load_films(dataclasses.replace(settings, audio_db=other))


def test_a_missing_index_stops_startup(settings, tmp_path):
    with pytest.raises(serve.ServeSetupError, match="not found"):
        serve.load_films(dataclasses.replace(settings, video_db=tmp_path / "none.db"))


def test_the_version_is_this_codes_git_commit():
    version = serve.code_version()
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                          text=True, cwd=serve.PROJECT_ROOT).stdout.strip()
    assert version.startswith(head[:7])


# ---------------------------------------------------------------------------
# `sceneit serve`
# ---------------------------------------------------------------------------


def _cli(monkeypatch, capsys, settings, *flags):
    """Run `sceneit serve` on the test indexes with run() recorded, not started."""
    calls = []
    films = serve.load_films(settings)
    monkeypatch.setattr(serve, "load_films", lambda s: films)
    monkeypatch.setattr(serve, "run", lambda app, host, port: calls.append((app, host, port)))
    monkeypatch.setattr(sys, "argv", ["sceneit", "serve", "--db", str(settings.audio_db),
                                      "--video-db", str(settings.video_db), *flags])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    captured = capsys.readouterr()
    return exit_info.value.code, captured.out, captured.err, calls


def test_serve_defaults_to_this_machine_on_port_8765(settings, monkeypatch, capsys):
    monkeypatch.setattr(serve, "port_problem", lambda host, port: None)
    code, out, err, calls = _cli(monkeypatch, capsys, settings)
    assert code == 0 and err == ""
    app, host, port = calls[0]
    assert (host, port) == (SERVE_HOST, SERVE_PORT) == ("127.0.0.1", 8765)
    assert app.state.service.settings.cors_origins == SERVE_CORS_ORIGINS


def test_serve_startup_lines(settings, monkeypatch, capsys):
    monkeypatch.setattr(serve, "port_problem", lambda host, port: None)
    sizes = serve.index_mb(settings)
    code, out, _, _ = _cli(monkeypatch, capsys, settings)
    conn = sqlite3.connect(settings.video_db)
    duration_s = film_seconds(conn, FILM_ID)
    conn.close()
    assert out.splitlines() == [
        "serve: http://127.0.0.1:8765",
        f"version: {serve.code_version()}",
        f"index_mb: audio={sizes['audio']} video={sizes['video']}",
        "max_upload_mb: 200",
        "films[1]{film_id,title,duration_s,fps}:",
        f"  {FILM_ID},{TITLE},{duration_s},25.0",
        "cors_origins[4]:",
        *(f"  {origin}" for origin in sorted(SERVE_CORS_ORIGINS)),
        "help[3]:",
        "  Run `curl http://127.0.0.1:8765/health`",
        "  Run `curl -N -F clip=@<clip> http://127.0.0.1:8765/query`",
        "  Stop with Ctrl-C",
    ]


def test_serve_takes_host_port_and_origins(settings, monkeypatch, capsys):
    monkeypatch.setattr(serve, "port_problem", lambda host, port: None)
    code, out, err, calls = _cli(monkeypatch, capsys, settings, "--host", "0.0.0.0",
                                 "--port", "9000", "--cors-origin", "http://localhost:3000")
    assert code == 0 and calls[0][1:] == ("0.0.0.0", 9000)
    assert calls[0][0].state.service.settings.cors_origins == ("http://localhost:3000",)
    assert "warning: --host 0.0.0.0 accepts connections from other machines" in err
    assert out.startswith("serve: http://0.0.0.0:9000\n")


def test_serve_refuses_a_foreign_origin(settings, monkeypatch, capsys):
    code, out, _, calls = _cli(monkeypatch, capsys, settings, "--cors-origin", FOREIGN_ORIGIN)
    assert code == 1 and not calls
    assert out.splitlines() == [f"error: CORS origin is not on this machine: {FOREIGN_ORIGIN}",
                                "help[1]:", "  Pass `--cors-origin http://localhost:<port>`"]


def test_serve_refuses_a_port_in_use(settings, monkeypatch, capsys):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        code, out, _, calls = _cli(monkeypatch, capsys, settings, "--port", str(port))
    assert code == 1 and not calls
    assert out.startswith(f"error: cannot listen on 127.0.0.1:{port}: ")
    assert out.splitlines()[-1] == "  Run `sceneit serve --port <port>`"


def test_serve_refuses_a_missing_index(settings, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(sys, "argv", ["sceneit", "serve", "--db", str(tmp_path / "none.db")])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 1
    assert capsys.readouterr().out.startswith(f"error: audio index not found at {tmp_path}")


def test_serve_reports_a_setup_error(settings, monkeypatch, capsys):
    def fail(settings):
        raise serve.ServeSetupError("no display title for x", "Add it to FILM_TITLES")
    monkeypatch.setattr(serve, "port_problem", lambda host, port: None)
    monkeypatch.setattr(serve, "load_films", fail)
    monkeypatch.setattr(sys, "argv", ["sceneit", "serve", "--db", str(settings.audio_db),
                                      "--video-db", str(settings.video_db)])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        "error: no display title for x", "help[1]:", "  Add it to FILM_TITLES"]


def test_serve_unknown_flag_exits_2(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["sceneit", "serve", "--bogus"])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 2


def test_serve_help_is_short_and_exits_0(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["sceneit", "serve", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    out = capsys.readouterr().out
    assert exit_info.value.code == 0 and "--host" in out and "--port" in out


def test_uvicorn_logs_only_to_stderr_without_colour(monkeypatch):
    config = serve.log_config()
    assert {handler["stream"] for handler in config["handlers"].values()} == {"ext://sys.stderr"}
    assert all(formatter["use_colors"] is False for formatter in config["formatters"].values())
    calls = []
    monkeypatch.setattr(serve.uvicorn, "run", lambda app, **kwargs: calls.append(kwargs))
    serve.run("app", "127.0.0.1", 8765)
    assert calls == [{"host": "127.0.0.1", "port": 8765, "log_config": config}]


def test_query_and_evaluate_do_not_load_fastapi():
    loaded = subprocess.run(
        [sys.executable, "-c", "import sys, sceneit.cli; print('fastapi' in sys.modules)"],
        capture_output=True, text=True, cwd=serve.PROJECT_ROOT, check=True).stdout.strip()
    assert loaded == "False"


def test_an_edits_other_film_gets_no_title():
    lines = (SceneLine(FILM_ID, 3.0, 1.0, 20, 0.8, 0.0, 1.5),
             SceneLine(FILM_ID, 8.0, 1.0, 9, 0.3, 2.5, 3.9))
    other = dataclasses.replace(AUDIO_HIT, film_id="other_film", confidence=0.003)
    data = serve.answer_event_data(
        _answer(audio=other, video=dataclasses.replace(VIDEO_HIT, lines=lines)),
        {FILM_ID: TITLE, "other_film": "Other"})
    assert data["fused"]["several_scenes"] is True and data["fused"]["start_s"] is None
    assert data["audio"]["clears"] is True and data["audio"]["film_id"] is None
    assert data[serve.TITLES_KEY] == {FILM_ID: TITLE}
    assert "other_film" not in json.dumps(data)
