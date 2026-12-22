"""One clip in, one fused decision out: the entry point of the CLI and the GUI.

    query_clip(clip, audio_conn, video_conn, thresholds, on_stage) -> ClipAnswer

Every step has one function, and `sceneit evaluate` uses the same ones, so the
CLI, the GUI and evaluate judge a clip by the same code:

    run_paths --> two PathResults --fuse_results--> PathAnswers and Fused
                                  --several_scenes--> is it an edit?

audio_path / video_path run one path and time it. The fused decision never
depends on the source film: audio is fused whatever that film has, because
query_clip cannot know it (PathResult.eligible is only how evaluate counts).

An edit of several scenes (sceneit.scenes, task MS-2) keeps its film, but no
start time or speed is reported: there is no single one to give.

The sqlite connections must be opened in the thread that calls query_clip.
"""
from __future__ import annotations

import math
import sqlite3
import time
from collections.abc import Callable
from dataclasses import InitVar, asdict, dataclass, field, replace
from pathlib import Path

from sceneit import fusion, media, scenes
from sceneit.audio_query import query_index
from sceneit.config import DURATION_TOLERANCE_S
from sceneit.film_durations import film_seconds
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
    # The lines several_scenes looks at. Video: all of them. Audio: only as many as
    # the answer needed (with_sound_lines). Empty in CSVs from before MS-2.
    lines: tuple[scenes.SceneLine, ...] = ()
    # Audio, until with_sound_lines has run: where to look for more lines.
    search: scenes.SoundSearch | None = field(default=None, compare=False, repr=False)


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
        lines=result.lines if has_result else (),
        search=result.search if has_result else None,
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


def _picture_shows_edit(video: PathResult, film: str, portrait: bool,
                        thresholds: fusion.Thresholds) -> bool:
    threshold = thresholds.portrait if portrait else thresholds.landscape
    return scenes.picture_shows_edit(video.lines, film, threshold)


def several_scenes(audio: PathResult, video: PathResult, film: str | None, portrait: bool,
                   thresholds: fusion.Thresholds) -> bool:
    """Is the clip, named as film by fuse_results, an edit of several scenes? Never
    without a film."""
    return film is not None and (
        _picture_shows_edit(video, film, portrait, thresholds)
        or scenes.sound_shows_edit(audio.lines, film, thresholds.audio))


def with_sound_lines(conn: sqlite3.Connection, audio: PathResult, video: PathResult,
                     portrait: bool, thresholds: fusion.Thresholds) -> PathResult:
    """audio with the lines several_scenes needs, and its matches let go.

    Every further sound line costs a full vote, so they are looked for only when a
    film is named and the picture has not shown an edit already. The time is added
    to the audio path's.
    """
    if audio.search is None:
        return audio
    started = time.perf_counter()
    search, audio = audio.search, replace(audio, search=None)
    film = fuse_results(audio, video, portrait, thresholds)[1].film
    if film is None or _picture_shows_edit(video, film, portrait, thresholds):
        return audio
    lines = scenes.sound_lines(search, film, thresholds.audio,
                               lambda film_id: film_seconds(conn, film_id))
    spent_ms = (time.perf_counter() - started) * 1000.0
    return replace(audio, lines=lines, latency_ms=audio.latency_ms + spent_ms)


def run_paths(clip: Path, audio_conn: sqlite3.Connection, video_conn: sqlite3.Connection,
              portrait: bool, thresholds: fusion.Thresholds, *, run_audio: bool = True,
              run_video: bool = True, audio_eligible: bool = True,
              stage: Callable[[str], None] = lambda name: None) -> tuple[PathResult, PathResult]:
    """(audio, video) of one clip, ready for fuse_results and several_scenes. The one
    way a clip is queried: query_clip and evaluate both call it. stage(name) is
    called as each stage starts."""
    audio, video = path_result(None, eligible=True, latency_ms=0.0), NOT_QUERIED
    if run_audio:
        stage(STAGE_SOUND)
        audio = audio_path(audio_conn, clip, thresholds.audio, audio_eligible,
                           on_speed_check=lambda: stage(STAGE_SPEED_CHECK))
    if run_video:
        stage(STAGE_PICTURE)
        video = video_path(video_conn, clip)
    stage(STAGE_DECISION)
    return with_sound_lines(audio_conn, audio, video, portrait, thresholds), video


def path_score(path: str, result: PathResult, portrait: bool) -> float | None:
    """The score path_answer judges a path by, whatever the thresholds."""
    assert path in PATHS, path
    if path == AUDIO:
        return result.confidence
    return fusion.video_score(result.confidence, result.other_films, portrait)


def judged_score(score: float | None, line_valid: bool | None) -> float:
    """A path's score as fusion sees it: 0 without a score or for an invalid line."""
    return 0.0 if score is None or line_valid is False else score


# ---------------------------------------------------------------------------
# The clip
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ClipInfo:
    duration_s: float
    portrait: bool    # taller than wide, as decoded (media.video_size)
    has_audio: bool


def _is_portrait(size: tuple[int, int]) -> bool:
    width, height = size
    return width < height


def clip_is_portrait(clip: Path | str) -> bool:
    """True when the clip's video is taller than wide, as ffmpeg decodes it."""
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
    """The decision. film_id is None unless accepted; start_s and speed are None
    unless accepted and one scene."""

    film_id: str | None
    start_s: float | None
    speed: float | None   # of the path whose start is reported (WINNING_PATH)
    branch: str           # one of fusion.BRANCHES
    accepted: bool
    several_scenes: bool  # an edit of several scenes: a film, but no single start

    def __post_init__(self) -> None:
        assert self.accepted == (self.film_id is not None), self
        assert self.accepted or not self.several_scenes, self
        assert (self.start_s is None) == (not self.accepted or self.several_scenes), self


@dataclass(frozen=True)
class PathReport:
    """One path. film_id, start_s and speed are None unless the path clears, so a
    runner-up film is never shown; the score is kept either way.

    clears means what it says: the path found a film at or above its threshold. So
    a film_id is there exactly when it clears, with one exception. In an edit of
    several scenes the path may have found the clip's other film. That is never
    shown: clears stays True and film_id is None. hides_other_film says so to the
    check below; it is not kept and not in the JSON.
    """

    film_id: str | None
    start_s: float | None
    speed: float | None
    score: float | None     # None: the path had nothing to score
    signal: str             # CONFIDENCE or OTHER_FILMS
    threshold: float
    clears: bool
    line_valid: bool | None
    film_images: int | None   # video only; kept, like the score, if the path does not clear
    hides_other_film: InitVar[bool] = False

    def __post_init__(self, hides_other_film: bool) -> None:
        assert self.clears or not hides_other_film, self
        assert (self.film_id is not None) == (self.clears and not hides_other_film), self


@dataclass(frozen=True)
class ClipAnswer:
    """Everything the CLI and the GUI show for one clip."""

    clip: ClipInfo
    fused: FusedAnswer
    audio: PathReport
    video: PathReport

    def __post_init__(self) -> None:
        """In an edit no path has a start or a film of its own; else each path that
        clears has both."""
        for report in (self.audio, self.video):
            if self.fused.several_scenes:
                assert report.start_s is None and report.speed is None, report
                assert report.film_id in (None, self.fused.film_id), report
            else:
                assert report.clears == (report.film_id is not None), report
                assert report.clears == (report.start_s is not None), report

    def path(self, name: str) -> PathReport:
        assert name in PATHS, name
        return self.audio if name == AUDIO else self.video


def _path_report(path: str, result: PathResult, answer: fusion.PathAnswer,
                 portrait: bool, edit_of: str | None) -> PathReport:
    """edit_of: the named film if the clip is an edit of several scenes, else None."""
    clears = answer.clears()
    hidden = clears and edit_of is not None and answer.film != edit_of
    timed = clears and edit_of is None
    return PathReport(
        film_id=answer.film if clears and not hidden else None,
        start_s=answer.start_s if timed else None,
        speed=result.speed if timed else None,
        score=answer.score,
        signal=OTHER_FILMS if path == VIDEO and portrait else CONFIDENCE,
        threshold=answer.threshold,
        clears=clears,
        line_valid=answer.line_valid,
        film_images=result.film_images,
        hides_other_film=hidden,
    )


def build_answer(clip: ClipInfo, audio: PathResult, video: PathResult,
                 thresholds: fusion.Thresholds) -> ClipAnswer:
    """The fused decision from both paths' results, with each path's own report."""
    results = {AUDIO: audio, VIDEO: video}
    answers, fused = fuse_results(audio, video, clip.portrait, thresholds)
    several = several_scenes(audio, video, fused.film, clip.portrait, thresholds)
    winner = WINNING_PATH[fused.branch]
    timed = winner is not None and not several
    return ClipAnswer(
        clip=clip,
        fused=FusedAnswer(fused.film, fused.start_s if timed else None,
                          results[winner].speed if timed else None,
                          fused.branch, fused.accepted, several),
        **{path: _path_report(path, results[path], answers[path], clip.portrait,
                              fused.film if several else None)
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
    fused:        film_id, start_s, speed, branch, accepted, several_scenes
    audio, video: film_id, start_s, speed, score, signal, threshold, clears,
                  line_valid, film_images

    branch: agree, audio_only, video_only, disagree_audio (both cleared and
    disagreed, audio won), disagree_video or none. signal: confidence or
    other_films. film_id, start_s and speed are null unless fused.accepted
    (or, per path, clears); score and line_valid are null when the path had
    nothing to judge. film_images is the count of distinct film images behind
    video's answer, shown whether or not it clears; always null for audio.
    several_scenes: the clip cuts between several scenes. film_id stays, but every
    start_s and speed is null, and a path that found another film has film_id
    null with clears still true (PathReport). Errors are error_to_dict.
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
        audio, video = run_paths(clip, audio_conn, video_conn, info.portrait, thresholds,
                                 run_audio=info.has_audio, stage=stage)
    except media.DecodeError as error:
        raise ClipError(UNREADABLE, f"cannot decode {clip.name}: {error}") from error
    return build_answer(info, audio, video, thresholds)
