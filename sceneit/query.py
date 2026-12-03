"""One clip in, one fused decision out: the entry point of the CLI and the GUI.

    query_clip(clip, audio_conn, video_conn, thresholds, on_stage) -> ClipAnswer

Every step has one function, and `sceneit evaluate` uses the same ones, so the
CLI, the GUI and evaluate judge a clip by the same code:

    QueryResult --path_result--> PathResult --fuse_results--> PathAnswers and Fused

audio_path / video_path run one path and time it. The fused decision never
depends on the source film: audio is fused whatever that film has, because
query_clip cannot know it (PathResult.eligible is only how evaluate counts).

The sqlite connections must be opened in the thread that calls query_clip.
"""
from __future__ import annotations

import math
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from sceneit import fusion, media
from sceneit.audio_query import query_index
from sceneit.config import DURATION_TOLERANCE_S
from sceneit.index import ConfirmInfo, QueryResult
from sceneit.ingest import film_duration
from sceneit.video_index import query_video_index
from sceneit.voting import MAX_CLIP_S

# The two matching paths, in report order.
AUDIO = "audio"
VIDEO = "video"
PATHS = (AUDIO, VIDEO)

# The evidence a path is judged by (fusion.video_answer picks video's).
CONFIDENCE = "confidence"
OTHER_FILMS = "other_films"

# Shortest query clip in AGENTS.md's 3–30 s range; voting.MAX_CLIP_S is the
# longest. Both allow config.DURATION_TOLERANCE_S.
MIN_CLIP_S = 3.0

# Stages reported to on_stage, in order.
STAGE_READING = "reading"
STAGE_SOUND = "sound"              # audio step A; not for a clip without audio
STAGE_SPEED_CHECK = "speed_check"  # audio step B; only if the cascade did not skip it
STAGE_PICTURE = "picture"
STAGE_DECISION = "decision"
STAGES = (STAGE_READING, STAGE_SOUND, STAGE_SPEED_CHECK, STAGE_PICTURE, STAGE_DECISION)

NOT_FOUND = "not_found"
UNREADABLE = "unreadable"
NO_VIDEO = "no_video"
TOO_SHORT = "too_short"
TOO_LONG = "too_long"
CLIP_ERROR_CODES = (NOT_FOUND, UNREADABLE, NO_VIDEO, TOO_SHORT, TOO_LONG)

# Any other failure of a query (not the clip's fault), as the CLI and the
# service report it.
INTERNAL = "internal"

# The path whose start (and so speed) each fused branch reports (fusion.fuse).
WINNING_PATH = {
    fusion.AGREE: AUDIO, fusion.AUDIO_ONLY: AUDIO, fusion.DISAGREE_AUDIO: AUDIO,
    fusion.VIDEO_ONLY: VIDEO, fusion.DISAGREE_VIDEO: VIDEO, fusion.NO_MATCH: None,
}
assert set(WINNING_PATH) == set(fusion.BRANCHES)


class ClipError(Exception):
    """The clip cannot be queried; code is one of CLIP_ERROR_CODES."""

    def __init__(self, code: str, message: str) -> None:
        assert code in CLIP_ERROR_CODES, code
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# One path: run it, then turn its result into the answer fusion judges
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PathResult:
    """What one path (audio or video) returned for one clip.

    film / start_s / confidence are None when the path produced no hashes for
    the clip or found no index hits at all. eligible is False when the path
    cannot match the clip even in principle: audio for a source film with no
    audio track (the_immigrant), video for a clip with no video stream.
    Ineligible clips are left out of that path's n in evaluate. It never
    changes a decision: path_answer and fuse_results do not read it.

    no_hashes is True for an audio result that was queried but gave no
    hashes at all (e.g. gertie_the_dinosaur's silent track). Such a clip is
    not tested either, so it is also ineligible (evaluate.count_untested_audio).
    """

    eligible: bool
    film: str | None
    start_s: float | None
    confidence: float | None
    latency_ms: float | None
    speed: float | None = None          # None in CSVs from before line fitting
    fit: str | None = None              # sceneit.voting.FIT_*
    refits: int | None = None           # None in CSVs from before the refit
    tight_inliers: int | None = None    # audio only
    query_hashes: int | None = None     # audio only
    pair_votes: int | None = None       # audio only, from experiment 4c
    confirm: ConfirmInfo | None = None  # audio only, from experiment 5 (step B1b)
    no_hashes: bool = False             # audio only: queried, no hashes, so n = 0
    line_valid: bool | None = None      # from step F1; None without a film or in older CSVs
    other_films: float | None = None    # video only, from step F1
    film_images: int | None = None      # video only; None in CSVs from before experiment 7


# A path that was not run on the clip.
NOT_QUERIED = PathResult(eligible=False, film=None, start_s=None, confidence=None,
                         latency_ms=None)


def path_result(result: QueryResult | None, eligible: bool, latency_ms: float) -> PathResult:
    """A matcher result as PathResult; result is None when the clip gave no hashes."""
    has_result = result is not None and result.film_id is not None
    return PathResult(
        eligible=eligible,
        film=result.film_id if has_result else None,
        start_s=result.start_s if has_result else None,
        confidence=result.confidence if result is not None else None,
        latency_ms=latency_ms,
        speed=result.speed if has_result else None,
        fit=result.fit if has_result else None,
        refits=result.refits if has_result else None,
        tight_inliers=result.tight_inliers if result is not None else None,
        query_hashes=result.query_hashes if result is not None else None,
        pair_votes=result.pair_votes if result is not None else None,
        confirm=result.confirm if result is not None else None,
        line_valid=result.line_valid if has_result else None,
        other_films=result.other_films if has_result else None,
        film_images=result.film_images if has_result else None,
    )


def _timed(run: Callable[[], QueryResult | None], eligible: bool) -> PathResult:
    """Run one path's query and time it (decode + hash + lookup), in ms."""
    started = time.perf_counter()
    result = run()
    return path_result(result, eligible, (time.perf_counter() - started) * 1000.0)


def audio_path(conn: sqlite3.Connection, clip: Path, accept_threshold: float,
               eligible: bool = True,
               on_speed_check: Callable[[], None] | None = None) -> PathResult:
    """The audio path on one clip. accept_threshold: the cascade's threshold, the
    same one fusion judges audio by. An ineligible clip is still queried, as in
    experiment 1; eligible only records how evaluate counts it."""
    return _timed(lambda: query_index(conn, clip, accept_threshold=accept_threshold,
                                      on_speed_check=on_speed_check), eligible)


def video_path(conn: sqlite3.Connection, clip: Path) -> PathResult:
    """The video path on one clip (the clip must have a video stream).

    A named film must have its image count: without one the two-film-images
    rule would be skipped (fusion.enough_film_images).
    """
    result = _timed(lambda: query_video_index(conn, clip), eligible=True)
    assert result.film is None or result.film_images is not None, (clip, result.film)
    return result


def path_answer(path: str, result: PathResult, portrait: bool,
                thresholds: fusion.Thresholds) -> fusion.PathAnswer:
    """The answer fusion judges for one path: score, threshold and line validity.

    Audio: confidence. Video: other_films for portrait queries, confidence
    for landscape ones. A path with no result has no film, so it never clears.
    """
    assert path in PATHS, path
    if path == AUDIO:
        return fusion.audio_answer(result.film, result.start_s, result.confidence,
                                   result.line_valid, thresholds)
    return fusion.video_answer(result.film, result.start_s, result.confidence,
                               result.other_films, result.film_images, result.line_valid,
                               portrait, thresholds)


def fuse_results(audio: PathResult, video: PathResult, portrait: bool,
                 thresholds: fusion.Thresholds) -> tuple[dict[str, fusion.PathAnswer],
                                                         fusion.Fused]:
    """(each path's answer, the fused decision): the one place results are fused."""
    answers = {AUDIO: path_answer(AUDIO, audio, portrait, thresholds),
               VIDEO: path_answer(VIDEO, video, portrait, thresholds)}
    return answers, fusion.fuse(answers[AUDIO], answers[VIDEO])


def judged_score(score: float | None, line_valid: bool | None) -> float:
    """A path's score as fusion sees it: 0 without a score or for an invalid line."""
    return 0.0 if score is None or line_valid is False else score


# ---------------------------------------------------------------------------
# The clip
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ClipInfo:
    duration_s: float
    portrait: bool    # taller than wide, in stored pixels
    has_audio: bool


def _is_portrait(size: tuple[int, int]) -> bool:
    width, height = size
    return width < height


def clip_is_portrait(clip: Path | str) -> bool:
    """True when the clip's video is taller than wide (stored pixels)."""
    return _is_portrait(media.video_size(clip))


def _check_length(clip: Path, duration_s: float) -> None:
    if duration_s < MIN_CLIP_S - DURATION_TOLERANCE_S:
        raise ClipError(TOO_SHORT, f"{clip.name} is {duration_s:.1f} s, "
                                   f"shorter than {MIN_CLIP_S:g} s")
    if duration_s > MAX_CLIP_S + DURATION_TOLERANCE_S:
        raise ClipError(TOO_LONG, f"{clip.name} is {duration_s:.1f} s, "
                                  f"longer than {MAX_CLIP_S:g} s")


def _check_height(clip: Path, height: int) -> None:
    """The decoder never upscales (media.video_frames asserts the same limit)."""
    if height < media.VIDEO_HEIGHT:
        raise ClipError(UNREADABLE, f"{clip.name} is {height} px tall, "
                                    f"below {media.VIDEO_HEIGHT} px")


def read_clip(clip: Path) -> ClipInfo:
    """Probe the clip; ClipError if it cannot be queried. No audio is not an error.

    A missing ffprobe is not the clip's fault and raises FileNotFoundError.
    """
    if not clip.is_file():
        raise ClipError(NOT_FOUND, f"clip not found: {clip}")
    try:
        duration_s = film_duration(clip)   # ValueError when ffprobe prints N/A
        if not media.has_video(clip):
            raise ClipError(NO_VIDEO, f"{clip.name} has no video stream")
        _check_length(clip, duration_s)
        size = media.video_size(clip)
        _check_height(clip, size[1])
        return ClipInfo(duration_s, _is_portrait(size), media.has_audio(clip))
    except (RuntimeError, ValueError) as error:
        raise ClipError(UNREADABLE, f"cannot read {clip.name}: {error}") from error


# ---------------------------------------------------------------------------
# The answer
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FusedAnswer:
    """The decision. film_id, start_s and speed are None unless accepted."""

    film_id: str | None
    start_s: float | None
    speed: float | None   # of the path whose start is reported (WINNING_PATH)
    branch: str           # one of fusion.BRANCHES
    accepted: bool

    def __post_init__(self) -> None:
        assert self.accepted == (self.film_id is not None), self


@dataclass(frozen=True)
class PathReport:
    """One path. film_id, start_s and speed are None unless the path clears, so a
    runner-up film is never shown; the score is kept either way."""

    film_id: str | None
    start_s: float | None
    speed: float | None
    score: float | None     # None: the path had nothing to score
    signal: str             # CONFIDENCE or OTHER_FILMS
    threshold: float
    clears: bool
    line_valid: bool | None
    film_images: int | None   # video only; kept, like the score, if the path does not clear

    def __post_init__(self) -> None:
        assert self.clears == (self.film_id is not None), self


@dataclass(frozen=True)
class ClipAnswer:
    """Everything the CLI and the GUI show for one clip."""

    clip: ClipInfo
    fused: FusedAnswer
    audio: PathReport
    video: PathReport

    def path(self, name: str) -> PathReport:
        assert name in PATHS, name
        return self.audio if name == AUDIO else self.video


def _path_report(path: str, result: PathResult, answer: fusion.PathAnswer,
                 portrait: bool) -> PathReport:
    clears = answer.clears()
    return PathReport(
        film_id=answer.film if clears else None,
        start_s=answer.start_s if clears else None,
        speed=result.speed if clears else None,
        score=answer.score,
        signal=OTHER_FILMS if path == VIDEO and portrait else CONFIDENCE,
        threshold=answer.threshold,
        clears=clears,
        line_valid=answer.line_valid,
        film_images=result.film_images,
    )


def build_answer(clip: ClipInfo, audio: PathResult, video: PathResult,
                 thresholds: fusion.Thresholds) -> ClipAnswer:
    """The fused decision from both paths' results, with each path's own report."""
    results = {AUDIO: audio, VIDEO: video}
    answers, fused = fuse_results(audio, video, clip.portrait, thresholds)
    winner = WINNING_PATH[fused.branch]
    return ClipAnswer(
        clip=clip,
        fused=FusedAnswer(fused.film, fused.start_s,
                          None if winner is None else results[winner].speed,
                          fused.branch, fused.accepted),
        **{path: _path_report(path, results[path], answers[path], clip.portrait)
           for path in PATHS},
    )


def _shown(report: PathReport, portrait: bool) -> float:
    """A path's score for display: 0 if fusion rejects it for something else
    than its score (an invalid line, or too few film images)."""
    if not fusion.enough_film_images(report.film_images, portrait):
        return 0.0
    return judged_score(report.score, report.line_valid)


def shown_score(answer: ClipAnswer) -> tuple[float, float]:
    """(score, threshold) to print: the winning path's, or without a match the
    best judged score ÷ threshold. Audio only counts if the clip has audio."""
    winner = WINNING_PATH[answer.fused.branch]
    if winner is not None:
        report = answer.path(winner)
        return report.score, report.threshold
    paths = PATHS if answer.clip.has_audio else (VIDEO,)
    scored = [(_shown(r, answer.clip.portrait), r.threshold)
              for r in (answer.path(p) for p in paths)]
    return max(scored, key=lambda pair: pair[0] / pair[1] if pair[1] > 0 else math.inf)


def answer_to_dict(answer: ClipAnswer) -> dict:
    """ClipAnswer as plain JSON types. Keys (stable, the GUI reads them):

    clip:         duration_s, portrait, has_audio
    fused:        film_id, start_s, speed, branch, accepted
    audio, video: film_id, start_s, speed, score, signal, threshold, clears,
                  line_valid, film_images

    branch: agree, audio_only, video_only, disagree_audio (both cleared and
    disagreed, audio won), disagree_video or none. signal: confidence or
    other_films. film_id, start_s and speed are null unless fused.accepted
    (or, per path, clears); score and line_valid are null when the path had
    nothing to judge. film_images is the count of distinct film images behind
    video's answer, shown whether or not it clears; always null for audio.
    Errors are error_to_dict.
    """
    return asdict(answer)


def error_to_dict(code: str, message: str) -> dict:
    """{"error": {"code", "message"}}; code: CLIP_ERROR_CODES, INTERNAL, or the
    CLI's or the service's own."""
    return {"error": {"code": code, "message": message}}


def internal_message(error: Exception) -> str:
    """The message of an INTERNAL error, the same in the CLI and the service."""
    return f"query failed: {error}"


# ---------------------------------------------------------------------------
# The entry point
# ---------------------------------------------------------------------------


def query_clip(clip: Path | str, audio_conn: sqlite3.Connection,
               video_conn: sqlite3.Connection,
               thresholds: fusion.Thresholds = fusion.DEFAULT_THRESHOLDS,
               on_stage: Callable[[str, float], None] | None = None) -> ClipAnswer:
    """The fused answer for one clip; ClipError if the clip cannot be queried.

    on_stage(name, elapsed_ms) is called in this thread as each stage starts;
    elapsed_ms counts from the start of query_clip. Only media.DecodeError
    counts as an unreadable clip; any other error, on_stage's included,
    propagates unchanged.
    """
    clip = Path(clip)
    started = time.perf_counter()

    def stage(name: str) -> None:
        if on_stage is not None:
            on_stage(name, (time.perf_counter() - started) * 1000.0)

    stage(STAGE_READING)
    info = read_clip(clip)
    try:
        audio = path_result(None, eligible=True, latency_ms=0.0)
        if info.has_audio:
            stage(STAGE_SOUND)
            audio = audio_path(audio_conn, clip, thresholds.audio,
                               on_speed_check=lambda: stage(STAGE_SPEED_CHECK))
        stage(STAGE_PICTURE)
        video = video_path(video_conn, clip)
    except media.DecodeError as error:
        raise ClipError(UNREADABLE, f"cannot decode {clip.name}: {error}") from error
    stage(STAGE_DECISION)
    return build_answer(info, audio, video, thresholds)
