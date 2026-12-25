"""`sceneit serve`: the matcher as a local HTTP service for the GUI.

docs/api.md is the contract; keep the two in step. Endpoints:

    GET  /health                       status, films, version, index sizes
    GET  /films                        one entry per indexed film
    POST /query                        multipart field `clip`; text/event-stream reply
    GET  /films/{film_id}/frame?t=<s>  one JPEG of an indexed film

No matching happens here: POST /query runs query.query_clip, and its answer
event is query.answer_to_dict (what `sceneit query --json` prints) plus one
key, `titles`.

Memory (8 GB machine): one query at a time, and one frame at a time. A second
request is refused with `busy` at once; nothing is queued. The upload goes to
a new temporary directory outside data/, deleted when the query ends, however
it ends.

Threads: the query runs in its own worker thread, which opens both sqlite
connections itself (query_clip's rule). The worker holds the query lock from
the moment the upload is saved; threading.Lock may be released by a thread
other than the one that acquired it.
"""
from __future__ import annotations

import asyncio
import copy
import json
import math
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import traceback
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from uvicorn.config import LOGGING_CONFIG

from sceneit import evaluate, film_frame, fusion, ingest, media, query
from sceneit.config import SERVE_CORS_ORIGINS
from sceneit.film_durations import MissingDurationError, all_film_seconds
from sceneit.index import DB_PATH, open_db
from sceneit.video_index import VIDEO_DB_PATH, open_video_db

BYTES_PER_MIB = 1024 * 1024

# Why 200 MiB: a 30 s phone clip in 4K at 50 Mb/s is about 190 MB. The whole
# request body is held to this (Content-Length), before any of it is read.
MAX_UPLOAD_BYTES = 200 * BYTES_PER_MIB

# The upload is copied to its temp file in pieces of this size.
COPY_CHUNK_BYTES = BYTES_PER_MIB

UPLOAD_FIELD = "clip"
UPLOAD_DIR_PREFIX = "sceneit-upload-"
UPLOAD_STEM = "upload"
# The upload's own extension is kept (ffprobe may need it) only if it is this
# plain; the client's file name is never used otherwise.
SAFE_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,8}")

# Rounding of the numbers the GUI shows.
INDEX_MB_DECIMALS = 1
FPS_DECIMALS = 3

# Origins and hosts that count as this machine.
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
LOCAL_SCHEMES = ("http", "https")

UNKNOWN_VERSION = "unknown"
PROJECT_ROOT = Path(__file__).resolve().parent.parent

EVENT_STREAM = "text/event-stream"
EVENT_STAGE = "stage"
EVENT_ANSWER = "answer"
EVENT_ERROR = "error"
END_OF_STREAM = None

# The one key added to the ClipAnswer JSON in the answer event.
TITLES_KEY = "titles"

# The service's own error codes; a query's are query.CLIP_ERROR_CODES and
# query.INTERNAL. Every error body is query.error_to_dict.
BUSY = "busy"
LENGTH_REQUIRED = "length_required"
TOO_LARGE = "too_large"
BAD_UPLOAD = "bad_upload"
UNKNOWN_FILM = "unknown_film"
T_OUT_OF_RANGE = "t_out_of_range"
BAD_REQUEST = "bad_request"

HTTP_BAD_REQUEST = 400
HTTP_NOT_FOUND = 404
HTTP_LENGTH_REQUIRED = 411
HTTP_TOO_LARGE = 413
HTTP_INTERNAL = 500
HTTP_BUSY = 503


class ServeSetupError(Exception):
    """The service cannot start: message says what, fix says what to do."""

    def __init__(self, message: str, fix: str) -> None:
        super().__init__(message)
        self.message = message
        self.fix = fix


class UploadError(Exception):
    """The POST /query body is not one file in the `clip` field."""


@dataclass(frozen=True)
class ServeSettings:
    audio_db: Path = DB_PATH
    video_db: Path = VIDEO_DB_PATH
    thresholds: fusion.Thresholds = fusion.DEFAULT_THRESHOLDS
    cors_origins: tuple[str, ...] = SERVE_CORS_ORIGINS
    raw_dir: Path = ingest.RAW_DIR
    titles: Mapping[str, str] = field(default_factory=lambda: dict(ingest.FILM_TITLES))
    upload_parent: Path = Path(tempfile.gettempdir())
    max_upload_bytes: int = MAX_UPLOAD_BYTES
    frame_max_width: int = film_frame.FRAME_MAX_WIDTH_PX

    def __post_init__(self) -> None:
        data_dir = (PROJECT_ROOT / "data").resolve()
        assert not Path(self.upload_parent).resolve().is_relative_to(data_dir), (
            f"uploads must never go into data/: {self.upload_parent}")
        assert all(is_local_origin(origin) for origin in self.cors_origins), self.cors_origins


@dataclass(frozen=True)
class FilmInfo:
    film_id: str
    title: str
    duration_s: float   # from the index's films table
    fps: float          # ffprobe of the raw film
    raw_path: Path

    def to_dict(self) -> dict:
        return {"film_id": self.film_id, "title": self.title,
                "duration_s": self.duration_s, "fps": round(self.fps, FPS_DECIMALS)}


@dataclass
class Service:
    """What the app serves from: fixed at startup, plus the two locks."""

    settings: ServeSettings
    films: dict[str, FilmInfo]
    version: str
    query_lock: threading.Lock = field(default_factory=threading.Lock)
    frame_lock: threading.Lock = field(default_factory=threading.Lock)


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------


def is_local_origin(origin: str) -> bool:
    """True for http(s)://<localhost | 127.0.0.1 | [::1]>[:port] and nothing more."""
    try:
        parts = urlsplit(origin)
        parts.port   # raises ValueError on a bad port
    except ValueError:
        return False
    return (parts.scheme in LOCAL_SCHEMES and parts.hostname in LOCAL_HOSTS
            and parts.username is None and parts.path == ""
            and not parts.query and not parts.fragment)


def _index_film_seconds(settings: ServeSettings) -> dict[str, float]:
    """{film_id: duration_s}, which both indexes must list identically."""
    try:
        audio_conn = open_db(settings.audio_db, create=False)
        try:
            video_conn = open_video_db(settings.video_db, create=False)
            try:
                audio, video = all_film_seconds(audio_conn), all_film_seconds(video_conn)
            finally:
                video_conn.close()
        finally:
            audio_conn.close()
    except (FileNotFoundError, MissingDurationError, RuntimeError) as error:
        raise ServeSetupError(str(error), "Build both indexes, then run `sceneit serve`")
    if audio != video:
        raise ServeSetupError(
            f"the audio and video indexes list different films or durations: "
            f"audio {sorted(audio)}, video {sorted(video)}",
            "Rebuild both indexes from the same films")
    if not video:
        raise ServeSetupError("the indexes hold no films", "Build both indexes")
    return video


def _film_info(film_id: str, duration_s: float, settings: ServeSettings) -> FilmInfo:
    if film_id not in settings.titles:
        raise ServeSetupError(f"no display title for {film_id}",
                              "Add it to FILM_TITLES in sceneit/ingest.py")
    try:
        raw_path = ingest.raw_film_path(film_id, settings.raw_dir)
    except FileNotFoundError as error:
        raise ServeSetupError(str(error), f"Put the downloaded film in {settings.raw_dir}/")
    return FilmInfo(film_id, settings.titles[film_id], duration_s,
                    media.frame_rate(raw_path), raw_path)


def load_films(settings: ServeSettings) -> dict[str, FilmInfo]:
    """Every indexed film, by film_id: duration from the index, fps from its raw file."""
    return {film_id: _film_info(film_id, seconds, settings)
            for film_id, seconds in _index_film_seconds(settings).items()}


def code_version() -> str:
    """`git describe --always --dirty` of this code (`-dirty`: uncommitted changes)."""
    try:
        result = subprocess.run(["git", "describe", "--always", "--dirty"],
                                capture_output=True, text=True, cwd=PROJECT_ROOT)
    except OSError:
        return UNKNOWN_VERSION
    version = result.stdout.strip()
    return version if result.returncode == 0 and version else UNKNOWN_VERSION


def port_problem(host: str, port: int) -> str | None:
    """Why host:port cannot be listened on, or None (checked by binding it once)."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # as uvicorn binds
        try:
            probe.bind((host, port))
        except OSError as error:
            return error.strerror or str(error)
    return None


def log_config() -> dict:
    """uvicorn's logging with the access log on stderr too, and no colour:
    stdout is data (AGENTS.md)."""
    config = copy.deepcopy(LOGGING_CONFIG)
    config["handlers"]["access"]["stream"] = "ext://sys.stderr"
    for formatter in config["formatters"].values():
        formatter["use_colors"] = False
    return config


# ---------------------------------------------------------------------------
# Bodies
# ---------------------------------------------------------------------------


def index_mb(settings: ServeSettings) -> dict[str, float]:
    return {query.AUDIO: round(evaluate.index_size_mb(settings.audio_db), INDEX_MB_DECIMALS),
            query.VIDEO: round(evaluate.index_size_mb(settings.video_db), INDEX_MB_DECIMALS)}


def health_body(service: Service) -> dict:
    return {"status": "ok", "films": len(service.films), "version": service.version,
            "index_mb": index_mb(service.settings)}


def films_body(service: Service) -> dict:
    return {"count": len(service.films),
            "films": [service.films[film_id].to_dict() for film_id in sorted(service.films)]}


def sse_event(name: str, data: dict) -> str:
    """One server-sent event: an event line, one data line of JSON, a blank line."""
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"


def parse_sse(text: str) -> list[tuple[str, dict]]:
    """(name, data) of each event, in order: the inverse of sse_event (our events only)."""
    events = []
    for block in text.split("\n\n"):
        if block.strip():
            fields = dict(line.split(": ", 1) for line in block.splitlines())
            events.append((fields["event"], json.loads(fields["data"])))
    return events


def answer_event_data(answer: query.ClipAnswer, titles: Mapping[str, str]) -> dict:
    """query.answer_to_dict(answer) unchanged, plus `titles`: {film_id: title} for
    each film_id it shows. A path that does not clear shows none, so no runner-up
    is ever named."""
    data = query.answer_to_dict(answer)
    assert TITLES_KEY not in data, data.keys()
    shown = {data[part]["film_id"] for part in ("fused", *query.PATHS)} - {None}
    return {**data, TITLES_KEY: {film_id: titles[film_id] for film_id in sorted(shown)}}


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(query.error_to_dict(code, message), status_code=status)


# ---------------------------------------------------------------------------
# POST /query: the upload
# ---------------------------------------------------------------------------


def upload_size_refusal(request: Request, max_bytes: int) -> JSONResponse | None:
    """411 without a Content-Length, 413 above max_bytes; None if the size is fine."""
    length = request.headers.get("content-length")
    if length is None:
        return error_response(HTTP_LENGTH_REQUIRED, LENGTH_REQUIRED,
                              "the upload needs a Content-Length (send a FormData body)")
    if not length.isdigit():
        return error_response(HTTP_BAD_REQUEST, BAD_UPLOAD, f"bad Content-Length {length!r}")
    if int(length) > max_bytes:
        return error_response(HTTP_TOO_LARGE, TOO_LARGE,
                              f"upload is {int(length) / BYTES_PER_MIB:.1f} MB, above the "
                              f"{max_bytes / BYTES_PER_MIB:.0f} MB limit")
    return None


def safe_suffix(filename: str | None) -> str:
    """The upload's extension if it is plain letters and digits, else ''."""
    suffix = Path(filename or "").suffix
    return suffix if SAFE_SUFFIX.fullmatch(suffix) else ""


def single_clip(form: FormData) -> UploadFile:
    """The one file in the `clip` field; UploadError for any other form."""
    items = form.multi_items()
    if len(items) != 1 or items[0][0] != UPLOAD_FIELD or not isinstance(items[0][1], UploadFile):
        raise UploadError(f"expected exactly one file, in the form field {UPLOAD_FIELD!r}")
    return items[0][1]


async def _copy_upload(upload: UploadFile, path: Path) -> None:
    with path.open("wb") as out:
        while chunk := await upload.read(COPY_CHUNK_BYTES):
            out.write(chunk)


async def save_upload(request: Request, upload_parent: Path) -> Path:
    """The uploaded clip, saved alone in a new temp directory under upload_parent.

    UploadError if the body is not one file in the `clip` field. On any failure
    the directory is gone again.
    """
    try:
        form = await request.form(max_files=1, max_fields=1)
    except StarletteHTTPException as error:
        raise UploadError(f"bad multipart body: {error.detail}") from error
    try:
        upload = single_clip(form)
        directory = Path(tempfile.mkdtemp(prefix=UPLOAD_DIR_PREFIX, dir=upload_parent))
        try:
            path = directory / f"{UPLOAD_STEM}{safe_suffix(upload.filename)}"
            await _copy_upload(upload, path)
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return path
    finally:
        await form.close()


# ---------------------------------------------------------------------------
# POST /query: the worker
# ---------------------------------------------------------------------------


def _nothing() -> None:
    """The default QueryJob.on_end."""


@dataclass(frozen=True)
class QueryJob:
    clip: Path                        # alone in its own temp directory
    settings: ServeSettings
    lock: threading.Lock              # held by the job until it ends
    emit: Callable[[str | None], None]  # sends one event's text; END_OF_STREAM ends it
    # How sceneit.online opens its read-only indexes, and what it does after each query,
    # before the lock is free again.
    open_audio: Callable[[Path], sqlite3.Connection] = open_db
    open_video: Callable[[Path], sqlite3.Connection] = open_video_db
    on_end: Callable[[], None] = _nothing


def _run_query_clip(job: QueryJob) -> query.ClipAnswer:
    """query_clip, with both sqlite connections opened in this (the worker's) thread."""
    def on_stage(name: str, elapsed_ms: float) -> None:
        job.emit(sse_event(EVENT_STAGE, {"stage": name, "elapsed_ms": elapsed_ms}))

    audio_conn = job.open_audio(job.settings.audio_db)
    try:
        video_conn = job.open_video(job.settings.video_db)
        try:
            return query.query_clip(job.clip, audio_conn, video_conn,
                                    job.settings.thresholds, on_stage)
        finally:
            video_conn.close()
    finally:
        audio_conn.close()


def _final_event(job: QueryJob) -> str:
    """The answer event, or the error event (a ClipError's code, or internal)."""
    try:
        answer = _run_query_clip(job)
        return sse_event(EVENT_ANSWER, answer_event_data(answer, job.settings.titles))
    except query.ClipError as error:
        return sse_event(EVENT_ERROR, query.error_to_dict(error.code, str(error)))
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        return sse_event(EVENT_ERROR,
                         query.error_to_dict(query.INTERNAL, query.internal_message(error)))


def run_query_job(job: QueryJob) -> None:
    """Worker thread: query, clean up, then send the final event and end the stream.

    The upload is deleted and the lock released before the final event, so a
    client that posts again as soon as it has the answer is never refused as busy.
    """
    try:
        try:
            final = _final_event(job)
        finally:
            shutil.rmtree(job.clip.parent, ignore_errors=True)
            try:
                job.on_end()
            finally:
                job.lock.release()
        job.emit(final)
    finally:
        job.emit(END_OF_STREAM)


def _emitter(loop: asyncio.AbstractEventLoop,
             events: asyncio.Queue) -> Callable[[str | None], None]:
    """emit(item) from the worker thread onto the request's event loop."""
    def emit(item: str | None) -> None:
        try:
            loop.call_soon_threadsafe(events.put_nowait, item)
        except RuntimeError:   # the loop has closed: nobody is listening any more
            pass
    return emit


async def _drain(events: asyncio.Queue) -> AsyncIterator[str]:
    while (item := await events.get()) is not END_OF_STREAM:
        yield item


def start_job(service: Service, clip: Path,
              make_job: Callable[..., QueryJob] = QueryJob) -> StreamingResponse:
    """Start the worker on a saved upload; it owns the upload and the lock from here."""
    events: asyncio.Queue = asyncio.Queue()
    job = make_job(clip, service.settings, service.query_lock,
                   _emitter(asyncio.get_running_loop(), events))
    threading.Thread(target=run_query_job, args=(job,), name="sceneit-query").start()
    return StreamingResponse(_drain(events), media_type=EVENT_STREAM,
                             headers={"Cache-Control": "no-cache"})


async def post_query(request: Request, service: Service) -> Response:
    refusal = upload_size_refusal(request, service.settings.max_upload_bytes)
    if refusal is not None:
        return refusal
    if not service.query_lock.acquire(blocking=False):
        return error_response(HTTP_BUSY, BUSY, "another query is running; one at a time")
    try:
        clip = await save_upload(request, service.settings.upload_parent)
    except UploadError as error:
        service.query_lock.release()
        return error_response(HTTP_BAD_REQUEST, BAD_UPLOAD, str(error))
    except BaseException:
        service.query_lock.release()
        raise
    try:
        return start_job(service, clip)
    except BaseException:
        shutil.rmtree(clip.parent, ignore_errors=True)
        service.query_lock.release()
        raise


# ---------------------------------------------------------------------------
# GET /films/{film_id}/frame
# ---------------------------------------------------------------------------


def get_frame(service: Service, film_id: str, t: float) -> Response:
    """The JPEG of an indexed film at t s. film_id is only ever a key of
    service.films: the file path comes from the server, never the client."""
    film = service.films.get(film_id)
    if film is None:
        return error_response(HTTP_NOT_FOUND, UNKNOWN_FILM, f"no indexed film {film_id!r}")
    if not (math.isfinite(t) and 0.0 <= t <= film.duration_s):
        return error_response(HTTP_BAD_REQUEST, T_OUT_OF_RANGE,
                              f"t must be within 0-{film.duration_s} s for {film_id}, not {t}")
    if not service.frame_lock.acquire(blocking=False):
        return error_response(HTTP_BUSY, BUSY, "another frame is being made; one at a time")
    try:
        jpeg = film_frame.film_frame_jpeg(film.raw_path, t, service.settings.frame_max_width)
    except film_frame.NoFrameError as error:
        return error_response(HTTP_BAD_REQUEST, T_OUT_OF_RANGE, str(error))
    except RuntimeError as error:
        return error_response(HTTP_INTERNAL, query.INTERNAL, str(error))
    finally:
        service.frame_lock.release()
    return Response(jpeg, media_type="image/jpeg")


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------


def _validation_message(error: RequestValidationError) -> str:
    return "; ".join(f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
                     for problem in error.errors())


def _add_routes(app: FastAPI, service: Service) -> None:
    async def health() -> dict:
        return health_body(service)

    async def films() -> dict:
        return films_body(service)

    async def query_clip(request: Request) -> Response:
        return await post_query(request, service)

    def frame(film_id: str, t: float) -> Response:   # sync: FastAPI runs it in a thread
        return get_frame(service, film_id, t)

    async def bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return error_response(HTTP_BAD_REQUEST, BAD_REQUEST, _validation_message(error))

    app.get("/health")(health)
    app.get("/films")(films)
    app.post("/query")(query_clip)
    app.get("/films/{film_id}/frame")(frame)
    app.add_exception_handler(RequestValidationError, bad_request)


def create_app(settings: ServeSettings) -> FastAPI:
    """The service app. Reads the indexes' film lists and probes the raw films
    once, here; ServeSetupError if they do not fit together.

    FastAPI's generated docs (/docs, /redoc, /openapi.json) are off: docs/api.md
    is the one contract, and /docs would load its page from a CDN.
    """
    service = Service(settings, load_films(settings), code_version())
    app = FastAPI(title="Scene-It", version=service.version,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    _add_routes(app, service)
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                       allow_methods=["GET", "POST"])
    return app


def run(app: FastAPI, host: str, port: int) -> None:
    """Serve app until Ctrl-C, logging (access lines included) to stderr only."""
    uvicorn.run(app, host=host, port=port, log_config=log_config())


def _url(host: str, port: int) -> str:
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


def startup_text(service: Service, host: str, port: int) -> str:
    """What `sceneit serve` prints before it starts listening (AXI house format)."""
    url = _url(host, port)
    sizes = index_mb(service.settings)
    origins = sorted(service.settings.cors_origins)
    films = [service.films[film_id] for film_id in sorted(service.films)]
    return "\n".join([
        f"serve: {url}",
        f"version: {service.version}",
        f"index_mb: audio={sizes[query.AUDIO]} video={sizes[query.VIDEO]}",
        f"max_upload_mb: {service.settings.max_upload_bytes / BYTES_PER_MIB:g}",
        f"films[{len(films)}]{{film_id,title,duration_s,fps}}:",
        *(f"  {f.film_id},{f.title},{f.duration_s},{round(f.fps, FPS_DECIMALS)}" for f in films),
        f"cors_origins[{len(origins)}]:",
        *(f"  {origin}" for origin in origins),
        "help[3]:",
        f"  Run `curl {url}/health`",
        f"  Run `curl -N -F clip=@<clip> {url}/query`",
        "  Stop with Ctrl-C",
    ])
