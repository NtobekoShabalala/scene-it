"""Fuse the audio and video answers into one (experiment 6).

Decided 2026-11-29, before any fusion result (docs/notes.md, Fusion):

- Evidence per path: audio confidence; landscape video confidence; portrait
  video other_films (video_index.other_film_matches). A path clears when it
  names a film, its line keeps the clip inside that film (line_valid) and
  its score is at least its threshold (sceneit/fusion_thresholds.py, set by
  scripts/set_fusion_thresholds.py from dev noise). Portrait video also
  needs MIN_FILM_IMAGES distinct film images (experiment 7); its score and
  its images come from all the film's lines added up (sceneit.scenes, MS-2).
- Only one path clears → its answer. Both clear and agree (same film,
  starts within START_TOLERANCE_S) → that film, with audio's start (audio's
  start error is ~0.007 s, video's ~0.1 s). Both clear and disagree → the
  path with the larger score ÷ threshold (a tie goes to audio). Neither →
  no match.
"""
from __future__ import annotations

from dataclasses import dataclass

from sceneit import fusion_thresholds

# Two answers name the same scene when their starts are within this many
# seconds; also the "located" tolerance of evaluate. Why 2.0 s: close enough
# to find the scene; chosen before looking at per-clip start errors.
START_TOLERANCE_S = 2.0

# Distinct film images a portrait video answer must rest on. From a principle,
# not tuned: one still picture matched over and over is one piece of evidence,
# not many, so the smallest number that is more than one (experiment 7).
MIN_FILM_IMAGES = 2

AUDIO_ONLY = "audio_only"
VIDEO_ONLY = "video_only"
AGREE = "agree"
DISAGREE_AUDIO = "disagree_audio"   # both cleared, disagreed, audio won
DISAGREE_VIDEO = "disagree_video"
NO_MATCH = "none"
BRANCHES = (AUDIO_ONLY, VIDEO_ONLY, AGREE, DISAGREE_AUDIO, DISAGREE_VIDEO, NO_MATCH)


@dataclass(frozen=True)
class Thresholds:
    """One threshold per path and signal."""

    audio: float = fusion_thresholds.AUDIO_CONFIDENCE_THRESHOLD
    landscape: float = fusion_thresholds.LANDSCAPE_CONFIDENCE_THRESHOLD
    portrait: float = fusion_thresholds.PORTRAIT_OTHER_FILMS_THRESHOLD


DEFAULT_THRESHOLDS = Thresholds()

# The matcher before MS-2 judged a portrait clip by one line, not by all its lines
# added up, and had its own threshold for that. Only for results saved back then
# (evaluate.csv_rule).
ONE_LINE_THRESHOLDS = Thresholds(
    portrait=fusion_thresholds.PORTRAIT_ONE_LINE_OTHER_FILMS_THRESHOLD)


@dataclass(frozen=True)
class PathAnswer:
    """One path's answer and the evidence it is judged by."""

    film: str | None
    start_s: float | None
    score: float | None
    threshold: float
    line_valid: bool | None
    images_ok: bool = True   # portrait video only: enough_film_images

    def clears(self) -> bool:
        return (self.film is not None and self.line_valid is True and self.images_ok
                and self.score is not None and self.score >= self.threshold)

    @property
    def ratio(self) -> float:
        assert self.score is not None and self.threshold > 0, (self.score, self.threshold)
        return self.score / self.threshold


def audio_answer(film, start_s, confidence, line_valid,
                 thresholds: Thresholds = DEFAULT_THRESHOLDS) -> PathAnswer:
    return PathAnswer(film, start_s, confidence, thresholds.audio, line_valid)


def enough_film_images(film_images: int | None, portrait: bool) -> bool:
    """The two-film-images rule (experiment 7): portrait answers only.

    None = not measured (a CSV from before experiment 7): the rule is not
    applied, so an old run is judged as it was decided. A live answer always
    has a count (query.video_path asserts it).
    """
    return not portrait or film_images is None or film_images >= MIN_FILM_IMAGES


def video_score(confidence: float | None, other_films: float | None,
                portrait: bool) -> float | None:
    """What a video answer is judged by: other_films (portrait) or confidence."""
    return other_films if portrait else confidence


def video_answer(film, start_s, confidence, other_films, film_images, line_valid,
                 portrait: bool, thresholds: Thresholds = DEFAULT_THRESHOLDS) -> PathAnswer:
    """Portrait queries are judged by other_films and need enough film images;
    landscape ones are judged by confidence."""
    threshold = thresholds.portrait if portrait else thresholds.landscape
    return PathAnswer(film, start_s, video_score(confidence, other_films, portrait), threshold,
                      line_valid, enough_film_images(film_images, portrait))


@dataclass(frozen=True)
class Fused:
    film: str | None
    start_s: float | None
    branch: str

    @property
    def accepted(self) -> bool:
        return self.branch != NO_MATCH


def agree(a: PathAnswer, b: PathAnswer) -> bool:
    return a.film == b.film and abs(a.start_s - b.start_s) <= START_TOLERANCE_S


def fuse(audio: PathAnswer, video: PathAnswer) -> Fused:
    """The fused answer of one query (see the module docstring)."""
    audio_ok, video_ok = audio.clears(), video.clears()
    if audio_ok and video_ok:
        if agree(audio, video):
            return Fused(audio.film, audio.start_s, AGREE)
        if audio.ratio >= video.ratio:
            return Fused(audio.film, audio.start_s, DISAGREE_AUDIO)
        return Fused(video.film, video.start_s, DISAGREE_VIDEO)
    if audio_ok:
        return Fused(audio.film, audio.start_s, AUDIO_ONLY)
    if video_ok:
        return Fused(video.film, video.start_s, VIDEO_ONLY)
    return Fused(None, None, NO_MATCH)
