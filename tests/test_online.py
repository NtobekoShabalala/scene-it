"""The online matcher (sceneit/online.py) and its packed index (scripts/pack_online_index.py).

A 10 s synthetic film with both real indexes, packed as for the website. The day's
count is a stand-in here; DailyBudget itself is tried against a small local server.
"""

import http.server
import importlib.util
import json
import shutil
import sqlite3
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sceneit import index, ingest, online, query, serve, synthetic, video_index
from sceneit.config import DEFAULT_SEED

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed")

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "pack_online_index.py"
_spec = importlib.util.spec_from_file_location("pack_online_index", SCRIPT)
packing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(packing)

FILM_ID = "synthetic_0"
TITLE = "Synthetic 0"
FILM_SECONDS = 10.0
CLIP_START_S = 3.0
CLIP_SECONDS = 4.0
TIMEOUT_S = 30.0
SITE = "https://site.example"


class CountedDay:
    """A stand-in for DailyBudget: allows `left` scans, or does not answer."""

    def __init__(self, left=100, answers=True):
        self.left, self.answers, self.took = left, answers, []

    def start(self):
        if not self.answers:
            raise online.BudgetError("no answer")
        self.left -= 1
        return self.left >= 0

    def finish(self, seconds):
        if not self.answers:
            raise online.BudgetError("no answer")
        self.took.append(seconds)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """(dir with both indexes and both packed ones, a 4 s clip of the film)."""
    tmp = tmp_path_factory.mktemp("online")
    film = synthetic.build_film(0, tmp / f"{FILM_ID}.mp4", seconds=FILM_SECONDS, seed=DEFAULT_SEED)
    audio_conn = index.open_db(tmp / "audio.db", create=True)
    index.build_film_index(audio_conn, FILM_ID, film)
    audio_conn.close()
    video_conn = video_index.open_video_db(tmp / "video.db", create=True)
    video_index.build_film_video_index(video_conn, FILM_ID, film)
    video_conn.close()
    packing.pack(tmp / "audio.db", tmp / online.AUDIO_INDEX, packing.AUDIO_SQL, packing.AUDIO_TABLES)
    packing.pack(tmp / "video.db", tmp / online.VIDEO_INDEX, packing.VIDEO_SQL, packing.VIDEO_TABLES)
    return tmp, ingest.cut_clip(film, tmp / "clip.mp4", CLIP_START_S, CLIP_SECONDS)


@pytest.fixture
def settings(built, tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    return serve.ServeSettings(audio_db=built[0] / online.AUDIO_INDEX,
                               video_db=built[0] / online.VIDEO_INDEX, cors_origins=(),
                               titles={FILM_ID: TITLE}, upload_parent=uploads,
                               max_upload_bytes=online.MAX_UPLOAD_BYTES)


@pytest.fixture
def day():
    return CountedDay()


@pytest.fixture
def client(settings, day):
    return TestClient(online.create_app(settings, day, "abc1234", (SITE,)))


def _post_clip(client, data, origin=SITE):
    return client.post("/query", files={"clip": ("clip.mp4", data, "video/mp4")},
                       headers={"Origin": origin} if origin else {})


def _refusal(response):
    return response.status_code, response.json()["error"]["code"]


def _is_free(client, settings):
    """Nothing left behind: the lock is free and the upload is gone."""
    return (not client.app.state.service.query_lock.locked()
            and list(settings.upload_parent.iterdir()) == [])


# ---------------------------------------------------------------------------
# The packed index
# ---------------------------------------------------------------------------


def test_the_packed_index_gives_the_same_answer(built, client, day, settings):
    tmp, clip = built
    audio_conn, video_conn = index.open_db(tmp / "audio.db"), video_index.open_video_db(tmp / "video.db")
    direct = query.query_clip(clip, audio_conn, video_conn)
    audio_conn.close()
    video_conn.close()

    response = _post_clip(client, clip.read_bytes())
    name, answer = serve.parse_sse(response.text)[-1]
    assert name == serve.EVENT_ANSWER and direct.fused.film_id == FILM_ID
    assert answer.pop(serve.TITLES_KEY) == {FILM_ID: TITLE}
    assert answer == query.answer_to_dict(direct)
    assert response.headers["access-control-allow-origin"] == SITE
    assert len(day.took) == 1 and day.took[0] > 0
    assert _is_free(client, settings)


def test_packing_notices_a_row_that_was_lost(built, tmp_path):
    lossy = packing.VIDEO_SQL + "DELETE FROM bands WHERE hash_id = 1;"
    with pytest.raises((AssertionError, ValueError)):
        packing.pack(built[0] / "video.db", tmp_path / "video.db", lossy, packing.VIDEO_TABLES)


def test_an_index_that_is_not_there_is_not_made(tmp_path):
    with pytest.raises(FileNotFoundError):
        online.open_read_only(tmp_path / "none.db")
    assert not (tmp_path / "none.db").exists()


# ---------------------------------------------------------------------------
# Who may ask, and for what
# ---------------------------------------------------------------------------


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "films": 1, "version": "abc1234"}


@pytest.mark.parametrize("path", ["/films", f"/films/{FILM_ID}/frame?t=1", "/docs", "/openapi.json"])
def test_nothing_else_is_online(client, path):
    assert client.get(path).status_code == serve.HTTP_NOT_FOUND


@pytest.mark.parametrize("origin", [None, "https://evil.example", SITE + ".evil.example"])
def test_another_page_may_not_send_clips(client, day, origin):
    assert _refusal(_post_clip(client, b"clip", origin)) == (online.HTTP_FORBIDDEN, online.NOT_ALLOWED)
    assert day.left == 100


def test_a_clip_that_is_too_large_does_not_use_up_a_scan(client, day):
    large = _post_clip(client, bytes(online.MAX_UPLOAD_BYTES))
    assert _refusal(large) == (serve.HTTP_TOO_LARGE, serve.TOO_LARGE)
    assert day.left == 100


# ---------------------------------------------------------------------------
# The daily limit
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("day, refused", [
    (CountedDay(left=0), (online.HTTP_TOO_MANY, online.DAILY_LIMIT)),
    (CountedDay(answers=False), (online.HTTP_UNAVAILABLE, online.UNAVAILABLE))])
def test_no_scan_without_the_days_consent(client, settings, monkeypatch, refused):
    monkeypatch.setattr(query, "query_clip", lambda *args: pytest.fail("it was scanned"))
    response = _post_clip(client, b"clip")
    assert _refusal(response) == refused
    assert response.headers["access-control-allow-origin"] == SITE   # so the website can read why
    assert _is_free(client, settings)


def test_a_scan_that_fails_is_counted_too(client, day, settings, monkeypatch):
    def fails(*args):
        raise RuntimeError("index exploded")
    monkeypatch.setattr(query, "query_clip", fails)
    assert serve.parse_sse(_post_clip(client, b"clip").text)[-1][0] == serve.EVENT_ERROR
    assert len(day.took) == 1 and _is_free(client, settings)


def test_an_answer_still_arrives_when_its_count_does_not(client, day, settings, monkeypatch):
    def goes_quiet(*args):
        day.answers = False
        raise query.ClipError(query.TOO_SHORT, "short")
    monkeypatch.setattr(query, "query_clip", goes_quiet)
    name, data = serve.parse_sse(_post_clip(client, b"clip").text)[-1]
    assert (name, data["error"]["code"]) == (serve.EVENT_ERROR, query.TOO_SHORT)
    assert _is_free(client, settings)


def test_one_visitor_can_not_use_up_the_day(client, day, settings):
    client.app.state.service.visitors = online.VisitorLimit(clips=2)
    for _ in range(2):
        assert _post_clip(client, b"not a video").status_code == 200
        assert _is_free(client, settings)
    assert _refusal(_post_clip(client, b"not a video")) == (429, online.VISITOR_LIMIT)
    other = client.post("/query", files={"clip": ("clip.mp4", b"not a video")},
                        headers={"Origin": SITE, online.ADDRESS_HEADER: "192.0.2.7"})
    assert other.status_code == 200
    assert day.left == 97


def test_a_visitor_may_send_clips_again_later():
    limit = online.VisitorLimit(clips=2, window_s=10.0)
    assert [limit.allows("a", now) for now in (0.0, 1.0, 9.0, 10.0, 10.5, 11.0)] == [
        True, True, False, True, False, True]
    assert limit.allows("b", 30.0)
    assert set(limit._sent) == {"b"}


def test_the_meter_counts_every_second_once():
    meter = online.ProcessorMeter()
    before = online.processor_seconds()
    first = meter.lap()
    sum(i * i for i in range(200_000))
    second = meter.lap()
    assert first >= before and second > 0
    assert first + second == pytest.approx(online.processor_seconds(), abs=0.05)


# ---------------------------------------------------------------------------
# Taking turns
# ---------------------------------------------------------------------------


def _hold_first_scan(monkeypatch):
    """query_clip that waits in its first call: (it has started, let it go)."""
    started, release = threading.Event(), threading.Event()

    def scan(*args):
        if not started.is_set():
            started.set()
            assert release.wait(TIMEOUT_S)
        raise query.ClipError(query.TOO_SHORT, "short")
    monkeypatch.setattr(query, "query_clip", scan)
    return started, release


@pytest.mark.parametrize("patience, comes_in", [(TIMEOUT_S, True), (0.0, False)])
def test_a_second_clip_waits_for_its_turn_but_not_for_ever(client, settings, monkeypatch,
                                                          patience, comes_in):
    monkeypatch.setattr(online, "WAIT_FOR_TURN_S", patience)
    started, release = _hold_first_scan(monkeypatch)
    replies = {}
    first, second = (threading.Thread(target=lambda n=n: replies.update(
        {n: _post_clip(TestClient(client.app), b"clip")})) for n in ("first", "second"))
    first.start()
    assert started.wait(TIMEOUT_S)
    second.start()
    if comes_in:
        release.set()
    second.join(TIMEOUT_S)
    release.set()
    first.join(TIMEOUT_S)
    assert replies["first"].status_code == 200
    if comes_in:
        assert replies["second"].status_code == 200
    else:
        assert _refusal(replies["second"]) == (serve.HTTP_BUSY, serve.BUSY)
    assert _is_free(client, settings)


# ---------------------------------------------------------------------------
# DailyBudget
# ---------------------------------------------------------------------------


@pytest.fixture
def database():
    """(address, what it was asked, what it replies): Supabase's two functions, by hand."""
    asked, reply = [], {"status": 200, "body": b"true"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append((self.path, self.headers["apikey"], body))
            self.send_response(reply["status"])
            self.end_headers()
            self.wfile.write(reply["body"])

        def log_message(self, *args):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", asked, reply
    server.shutdown()
    server.server_close()


def test_the_database_is_asked_before_a_scan_and_told_after(database):
    address, asked, reply = database
    budget = online.DailyBudget(address, "public", "secret")
    assert budget.start() is True
    reply.update(body=b"false")
    assert budget.start() is False
    reply.update(status=204, body=b"")
    budget.finish(2.5)
    expected = online.EXPECTED_SCAN_S
    assert asked[1:] == [
        ("/rest/v1/rpc/start_scan", "public", {"key": "secret", "expected": expected}),
        ("/rest/v1/rpc/finish_scan", "public", {"key": "secret", "expected": expected, "took": 2.5})]
    assert "secret" not in repr(budget)


def test_a_database_that_refuses_or_is_gone_is_a_budget_error(database):
    address, _, reply = database
    reply.update(status=401)
    with pytest.raises(online.BudgetError):
        online.DailyBudget(address, "public", "wrong").start()
    with pytest.raises(online.BudgetError):
        online.DailyBudget("http://127.0.0.1:9", "public", "secret").start()


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def test_never_online_without_its_daily_limit():
    whole = {"SUPABASE_URL": "u", "SUPABASE_KEY": "p", "SCAN_KEY": "s"}
    assert online.budget_from(whole) == online.DailyBudget("u", "p", "s")
    for name in whole:
        with pytest.raises(KeyError):
            online.budget_from({k: v for k, v in whole.items() if k != name})


def test_the_version_is_the_commit():
    assert online.version_from({"VERCEL_GIT_COMMIT_SHA": "0123456789abcdef"}) == "0123456"
    assert online.version_from({}) == serve.UNKNOWN_VERSION
