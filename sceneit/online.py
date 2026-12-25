"""The matcher on the public web: the service the website uploads clips to.

It is `sceneit serve` (sceneit/serve.py) with what a public address needs, and it
answers with the same events (docs/api.md, "Online"):

    GET  /health   status, films, version
    POST /query    multipart field `clip`; text/event-stream reply

- **No films here.** Only the two indexes are online, packed smaller and opened
  read-only (scripts/pack_online_index.py), so there are no film frames to ask for.
- **Only the website may ask:** a request from another page is refused.
- **A daily limit.** The host is free up to a number of processor hours a month, and
  going over it would stop everything on that account. So each scan first asks the
  database for its share of the day, and afterwards says what it really took
  (web/supabase/migrations/20261225220000_matcher_days.sql).
- **A limit for each visitor,** so that one of them can't use up the day at once.
- One clip at a time, as in serve, but a second clip waits a moment for its turn.

Run by the Dockerfile. Settings come from the environment (settings_from).
"""
from __future__ import annotations

import asyncio
import functools
import json
import os
import resource
import shutil
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from sceneit import serve
from sceneit.film_durations import all_film_seconds

WEBSITE = "https://sceneit.ntobekoshabalala.com"
INDEX_DIR = Path("data/online")
AUDIO_INDEX = "audio_index.db"
VIDEO_INDEX = "video_index.db"

# The host refuses request bodies above 4.5 MB before they get here. The form around
# the clip takes a few hundred bytes of that. The website makes larger clips smaller.
MAX_UPLOAD_BYTES = 4_500_000

# How long a clip waits for the one before it. Longer than nearly every scan.
WAIT_FOR_TURN_S = 20.0
CHECK_TURN_EVERY_S = 0.1

# What a scan counts as until it has ended: more than nearly every scan takes, so scans
# running side by side can't go over the limit together unnoticed.
EXPECTED_SCAN_S = 8.0
DATABASE_TIMEOUT_S = 5.0

# One visitor may send this many clips in this time.
VISITOR_CLIPS = 15
VISITOR_WINDOW_S = 600.0

# Where the host puts the visitor's address. It overwrites what the visitor sends here.
ADDRESS_HEADER = "x-forwarded-for"

# The service's own error codes, next to those in sceneit/serve.py.
NOT_ALLOWED = "not_allowed"
DAILY_LIMIT = "daily_limit"
VISITOR_LIMIT = "visitor_limit"
UNAVAILABLE = "unavailable"

HTTP_FORBIDDEN = 403
HTTP_TOO_MANY = 429
HTTP_UNAVAILABLE = 503

DEFAULT_PORT = 8080
VERSION_LENGTH = 7


# ---------------------------------------------------------------------------
# The daily limit
# ---------------------------------------------------------------------------


class BudgetError(Exception):
    """The database that keeps the day's count did not answer."""


class Budget(Protocol):
    def start(self) -> bool: ...
    def finish(self, seconds: float) -> None: ...


@dataclass(frozen=True)
class DailyBudget:
    """The day's count, kept in the website's database."""

    url: str
    public_key: str              # the one in the website's own code
    scan_key: str = field(repr=False)   # the matcher's secret

    def start(self) -> bool:
        """May one more clip be scanned today? BudgetError if nobody can say."""
        return self._call("start_scan", expected=EXPECTED_SCAN_S) is True

    def finish(self, seconds: float) -> None:
        """Count what the scan really took. BudgetError leaves it at EXPECTED_SCAN_S."""
        self._call("finish_scan", expected=EXPECTED_SCAN_S, took=seconds)

    def _call(self, function: str, **arguments: float) -> object:
        request = urllib.request.Request(
            f"{self.url}/rest/v1/rpc/{function}",
            data=json.dumps({"key": self.scan_key, **arguments}).encode(),
            headers={"apikey": self.public_key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=DATABASE_TIMEOUT_S) as reply:
                body = reply.read()
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise BudgetError(f"{function}: {error}") from error
        return json.loads(body) if body else None


def processor_seconds() -> float:
    """What this process and the ffmpeg runs it has finished used, since it started."""
    used = [resource.getrusage(who) for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return sum(u.ru_utime + u.ru_stime for u in used)


class ProcessorMeter:
    """lap(): processor seconds since the last lap. The first lap has the start-up in it."""

    def __init__(self) -> None:
        self._counted = 0.0

    def lap(self) -> float:
        now = processor_seconds()
        spent, self._counted = now - self._counted, now
        return spent


class VisitorLimit:
    """How many clips each address sent lately. Only in memory, and only for the window."""

    def __init__(self, clips: int = VISITOR_CLIPS, window_s: float = VISITOR_WINDOW_S) -> None:
        self._clips, self._window_s = clips, window_s
        self._sent: dict[str, deque[float]] = {}

    def allows(self, address: str, now: float) -> bool:
        """Count one more clip from this address, unless it has sent too many."""
        for known, times in list(self._sent.items()):
            while times and times[0] <= now - self._window_s:
                times.popleft()
            if not times:
                del self._sent[known]
        times = self._sent.setdefault(address, deque())
        if len(times) >= self._clips:
            return False
        times.append(now)
        return True


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------


@dataclass
class OnlineService(serve.Service):
    budget: Budget | None = None
    origins: tuple[str, ...] = (WEBSITE,)
    meter: ProcessorMeter = field(default_factory=ProcessorMeter)
    visitors: VisitorLimit = field(default_factory=VisitorLimit)


def open_read_only(path: Path) -> sqlite3.Connection:
    """An index that is never written: no lock files, so its folder may be read-only."""
    if not path.is_file():
        raise FileNotFoundError(f"no index at {path}")
    return sqlite3.connect(f"{path.resolve().as_uri()}?immutable=1", uri=True)


def index_films(settings: serve.ServeSettings) -> list[str]:
    """The indexed films, which both indexes must list alike; each needs a title."""
    listed = []
    for path in (settings.audio_db, settings.video_db):
        conn = open_read_only(path)
        try:
            listed.append(all_film_seconds(conn))
        finally:
            conn.close()
    assert listed[0] == listed[1] and listed[0], listed
    assert set(listed[0]) <= set(settings.titles), sorted(listed[0])
    return sorted(listed[0])


def read_ahead(settings: serve.ServeSettings) -> None:
    """Read both indexes once, so that the first clip doesn't wait for the disk."""
    for path in (settings.audio_db, settings.video_db):
        with path.open("rb") as file:
            while file.read(serve.COPY_CHUNK_BYTES):
                pass


# ---------------------------------------------------------------------------
# POST /query
# ---------------------------------------------------------------------------


async def _own_turn(service: OnlineService) -> bool:
    """Take the query lock, waiting up to WAIT_FOR_TURN_S. Asks again and again rather
    than waiting in a thread, which would keep the lock if the visitor has gone."""
    deadline = time.monotonic() + WAIT_FOR_TURN_S
    while not service.query_lock.acquire(blocking=False):
        if time.monotonic() > deadline:
            return False
        await asyncio.sleep(CHECK_TURN_EVERY_S)
    return True


async def _refusal(service: OnlineService) -> Response | None:
    """Why the day's count says no, or None if this clip may be scanned."""
    try:
        if await asyncio.to_thread(service.budget.start):
            return None
    except BudgetError as error:
        print(f"no count of the day: {error}", file=sys.stderr)
        return serve.error_response(HTTP_UNAVAILABLE, UNAVAILABLE,
                                    "the matcher can't check today's limit just now")
    return serve.error_response(HTTP_TOO_MANY, DAILY_LIMIT,
                                "the matcher has read all it may today")


def _count_scan(service: OnlineService) -> None:
    try:
        service.budget.finish(service.meter.lap())
    except BudgetError as error:
        print(f"a scan was not counted exactly: {error}", file=sys.stderr)


async def _scan(service: OnlineService, clip: Path) -> Response:
    """The answer's stream, or a refusal. The clip is deleted either way."""
    if not await _own_turn(service):
        shutil.rmtree(clip.parent, ignore_errors=True)
        return serve.error_response(serve.HTTP_BUSY, serve.BUSY, "other clips are being read")
    started = False
    try:
        refusal = await _refusal(service)
        if refusal is not None:
            return refusal
        reply = serve.start_job(service, clip, functools.partial(
            serve.QueryJob, open_audio=open_read_only, open_video=open_read_only,
            on_end=lambda: _count_scan(service)))
        started = True   # the job deletes the clip and frees the lock
        return reply
    finally:
        if not started:
            shutil.rmtree(clip.parent, ignore_errors=True)
            service.query_lock.release()


async def post_query(request: Request, service: OnlineService) -> Response:
    if request.headers.get("origin") not in service.origins:
        return serve.error_response(HTTP_FORBIDDEN, NOT_ALLOWED,
                                    f"only {', '.join(service.origins)} may send clips")
    refusal = serve.upload_size_refusal(request, service.settings.max_upload_bytes)
    if refusal is not None:
        return refusal
    if not service.visitors.allows(request.headers.get(ADDRESS_HEADER, ""), time.monotonic()):
        return serve.error_response(HTTP_TOO_MANY, VISITOR_LIMIT,
                                    "that is many clips in a short time; wait a few minutes")
    try:
        clip = await serve.save_upload(request, service.settings.upload_parent)
    except serve.UploadError as error:
        return serve.error_response(serve.HTTP_BAD_REQUEST, serve.BAD_UPLOAD, str(error))
    return await _scan(service, clip)


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------


def create_app(settings: serve.ServeSettings, budget: Budget, version: str,
               origins: tuple[str, ...] = (WEBSITE,)) -> FastAPI:
    service = OnlineService(settings, films=dict.fromkeys(index_films(settings)),
                            version=version, budget=budget, origins=origins)
    app = FastAPI(title="SceneIt", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service

    async def health() -> dict:
        return {"status": "ok", "films": len(service.films), "version": version}

    async def query_clip(request: Request) -> Response:
        return await post_query(request, service)

    app.get("/health")(health)
    app.post("/query")(query_clip)
    app.add_middleware(CORSMiddleware, allow_origins=list(origins), allow_methods=["GET", "POST"])
    return app


def settings_from(index_dir: Path = INDEX_DIR) -> serve.ServeSettings:
    return serve.ServeSettings(audio_db=index_dir / AUDIO_INDEX, video_db=index_dir / VIDEO_INDEX,
                               cors_origins=(), max_upload_bytes=MAX_UPLOAD_BYTES)


def budget_from(environment: Mapping[str, str]) -> DailyBudget:
    """KeyError without the three settings: never online without its daily limit."""
    return DailyBudget(environment["SUPABASE_URL"], environment["SUPABASE_KEY"],
                       environment["SCAN_KEY"])


def version_from(environment: Mapping[str, str]) -> str:
    return environment.get("VERCEL_GIT_COMMIT_SHA", serve.UNKNOWN_VERSION)[:VERSION_LENGTH]


def main() -> None:
    settings = settings_from()
    app = create_app(settings, budget_from(os.environ), version_from(os.environ))
    threading.Thread(target=read_ahead, args=(settings,), name="read-ahead", daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", DEFAULT_PORT)),
                log_config=serve.log_config())


if __name__ == "__main__":
    main()
