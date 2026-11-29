"""Fuse the audio and video answers into one (experiment 6).

Decided 2026-11-29, before any fusion result (docs/notes.md, Fusion):

- Evidence per path: audio confidence; landscape video confidence; portrait
  video other_films (video_index.other_film_matches). A path clears when it
  names a film, its line keeps the clip inside that film (line_valid) and
  its score is at least its threshold (sceneit/fusion_thresholds.py, set by
  scripts/set_fusion_thresholds.py from dev noise).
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


@dataclass(frozen=True)
class PathAnswer:
    """One path's answer and the evidence it is judged by."""

    film: str | None
    start_s: float | None
    score: float | None
    threshold: float
    line_valid: bool | None

    def clears(self) -> bool:
        return (self.film is not None and self.line_valid is True
                and self.score is not None and self.score >= self.threshold)

    @property
    def ratio(self) -> float:
        assert self.score is not None and self.threshold > 0, (self.score, self.threshold)
        return self.score / self.threshold


NO_ANSWER = PathAnswer(None, None, None, float("inf"), None)


def audio_answer(film, start_s, confidence, line_valid,
                 thresholds: Thresholds = DEFAULT_THRESHOLDS) -> PathAnswer:
    return PathAnswer(film, start_s, confidence, thresholds.audio, line_valid)


def video_answer(film, start_s, confidence, other_films, line_valid, portrait: bool,
                 thresholds: Thresholds = DEFAULT_THRESHOLDS) -> PathAnswer:
    """Portrait queries are judged by other_films, landscape ones by confidence."""
    if portrait:
        return PathAnswer(film, start_s, other_films, thresholds.portrait, line_valid)
    return PathAnswer(film, start_s, confidence, thresholds.landscape, line_valid)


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
