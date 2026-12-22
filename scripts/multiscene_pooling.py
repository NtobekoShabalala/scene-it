"""Pooled answers and the "several scenes" flag from measured lines (task MS-1).

Pure functions over measure_multiscene.py's rows: no queries, no files. The
fusion rule itself is sceneit.fusion's, unchanged; only the scores fed to it
are pooled over every line of a film.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import measure_multiscene as ms
import multiscene_manifest as mm

from sceneit import fusion
from sceneit.voting import MIN_FIT_TIMES

PICTURE, SOUND = ms.PICTURE, ms.SOUND
CHANNELS = (PICTURE, SOUND)

# Which line-validity check a pooled line must pass.
OWN, STRETCHED, WHOLE = "own", "stretched", "whole"
VALIDITY = {OWN: "valid_own", STRETCHED: "valid_stretched", WHOLE: "valid_whole"}

# Image rules for portrait pictures: today's counts images on the film side.
FILM_SIDE, BOTH_SIDES, NO_RULE = "film_side", "both_sides", "off"


@dataclass(frozen=True)
class ClipData:
    """Everything measured for one clip."""

    clip: mm.MultiClip
    row: ms.ClipRow
    lines: dict[tuple[str, str], list[ms.LineRow]]      # (channel, mode)
    images: dict[tuple[str, str], ms.FilmRow]           # (mode, film)
    today: fusion.Fused | None = None

    @property
    def portrait(self) -> bool:
        return self.clip.orientation == mm.PORTRAIT


@dataclass(frozen=True)
class Pooled:
    """One channel's pooled result: every film's score, and the lines behind it."""

    scores: dict[str, float] = field(default_factory=dict)
    lines: tuple[ms.LineRow, ...] = ()

    @property
    def film(self) -> str | None:
        """The highest score; a tie goes to the lowest film_id, as in the matcher."""
        return min(self.scores, key=lambda f: (-self.scores[f], f)) if self.scores else None

    @property
    def score(self) -> float:
        return max(self.scores.values(), default=0.0)

    def of(self, film: str) -> list[ms.LineRow]:
        return [r for r in self.lines if r.film == film]


def line_score(line: ms.LineRow, portrait: bool) -> float:
    """One line's share of the evidence its channel is judged by."""
    if line.channel == SOUND:
        return line.tight / line.total
    return (line.evidence_other if portrait else line.support) / line.total


def counted(lines, min_times: int = MIN_FIT_TIMES, validity: str = OWN) -> list[ms.LineRow]:
    """The lines that may add evidence."""
    return [r for r in lines if r.times >= min_times and getattr(r, VALIDITY[validity])]


def pool(lines, portrait: bool, min_times: int = MIN_FIT_TIMES, validity: str = OWN,
         max_lines: int | None = None) -> Pooled:
    """Evidence added up per film. Several passes (sound): the pass whose best film
    scores highest; a tie goes to the earlier pass (step A first)."""
    passes: dict[int, list[ms.LineRow]] = {}
    for r in counted(lines, min_times, validity):
        if max_lines is None or r.round_no <= max_lines:
            passes.setdefault(r.pass_no, []).append(r)
    best = Pooled()
    for number in sorted(passes):
        scores: dict[str, float] = {}
        for r in passes[number]:
            scores[r.film] = scores.get(r.film, 0.0) + line_score(r, portrait)
        found = Pooled(scores, tuple(passes[number]))
        if best.film is None or found.score > best.score:
            best = found
    return best


def main_line(lines: list[ms.LineRow], portrait: bool) -> ms.LineRow | None:
    """The line with the most evidence; a tie goes to the earlier round."""
    return min(lines, key=lambda r: (-line_score(r, portrait), r.round_no)) if lines else None


# ---------------------------------------------------------------------------
# The pooled answer
# ---------------------------------------------------------------------------


def images_ok(data: ClipData, mode: str, film: str | None, rule: str) -> bool:
    """The two-film-images rule on the pooled frames, on one or both sides."""
    if film is None or rule == NO_RULE or not data.portrait:
        return True
    row = data.images[(mode, film)]
    count = row.film_images if rule == FILM_SIDE else min(row.film_images, row.clip_images)
    return fusion.enough_film_images(count, data.portrait)


def path_answer(data: ClipData, channel: str, pooled: Pooled, thresholds: fusion.Thresholds,
                rule: str = FILM_SIDE, mode: str = ms.PRESENT) -> fusion.PathAnswer:
    """The pooled result as fusion judges it. Its lines already passed validity."""
    threshold = (thresholds.audio if channel == SOUND else
                 thresholds.portrait if data.portrait else thresholds.landscape)
    film = pooled.film
    if film is None:
        return fusion.PathAnswer(None, None, None, threshold, None)
    ok = channel == SOUND or images_ok(data, mode, film, rule)
    start = main_line(pooled.of(film), data.portrait).start_s
    return fusion.PathAnswer(film, start, pooled.score, threshold, True, ok)


@dataclass(frozen=True)
class Answer:
    """The pooled channels and what the existing fusion rule makes of them."""

    pooled: dict[str, Pooled]
    fused: fusion.Fused


def one_line(lines, portrait: bool) -> Pooled:
    """Today's judgement: the first line alone, checked over the whole clip."""
    return pool(lines, portrait, validity=WHOLE, max_lines=1)


def pooled_answer(data: ClipData, thresholds: fusion.Thresholds, rule: str = FILM_SIDE,
                  mode: str = ms.PRESENT, one_line_for: tuple[str, ...] = ()) -> Answer:
    """one_line_for: channels that name the film from one line, as today. Their other
    lines stay in Answer.pooled, where the flag looks for more scenes."""
    lines = {c: data.lines.get((c, mode), []) for c in CHANNELS}
    pooled = {c: pool(lines[c], data.portrait) for c in CHANNELS}
    judged = {c: one_line(lines[c], data.portrait) if c in one_line_for else pooled[c]
              for c in CHANNELS}
    paths = {c: path_answer(data, c, judged[c], thresholds, rule, mode) for c in CHANNELS}
    return Answer(pooled, fusion.fuse(paths[SOUND], paths[PICTURE]))


def portrait_only(data: ClipData) -> tuple[str, ...]:
    """one_line_for, to pool the picture of portrait clips and nothing else."""
    return (SOUND,) if data.portrait else CHANNELS


# ---------------------------------------------------------------------------
# One scene or an edit
# ---------------------------------------------------------------------------


def film_time(line: ms.LineRow, clip_s: float) -> float:
    return line.start_s + line.speed * clip_s


def middle(line: ms.LineRow) -> float:
    return (line.core_from_s + line.core_to_s) / 2


def other_place(line: ms.LineRow, main: ms.LineRow) -> bool:
    """At line's own moment in the clip, it is somewhere else in the film."""
    at = middle(line)
    return abs(film_time(line, at) - film_time(main, at)) > fusion.START_TOLERANCE_S


def other_time(line: ms.LineRow, main: ms.LineRow) -> bool:
    """line's moment in the clip lies outside main's: two scenes of an edit
    follow each other, they never play at once."""
    return not main.core_from_s <= middle(line) <= main.core_to_s


def other_scenes(lines: list[ms.LineRow], portrait: bool, need_other_time: bool) -> list[ms.LineRow]:
    """The lines that look like another scene than the main one."""
    main = main_line(lines, portrait)
    return [r for r in lines if r is not main and other_place(r, main)
            and (other_time(r, main) or not need_other_time)]


def strength(line: ms.LineRow) -> float:
    """What a second scene rests on: frames (picture), share of hashes (sound)."""
    return line.support if line.channel == PICTURE else line.tight / line.total


def flag_strength(answer: Answer, channel: str, portrait: bool, need_other_time: bool) -> float:
    """The strongest other scene of the named film in one channel (0: none).
    Without a named film, the channel's own best film is used."""
    pooled = answer.pooled[channel]
    film = answer.fused.film or pooled.film
    lines = pooled.of(film) if film else []
    return max((strength(r) for r in other_scenes(lines, portrait, need_other_time)), default=0.0)


# ---------------------------------------------------------------------------
# What a user sees
# ---------------------------------------------------------------------------

RIGHT_TIME, SEVERAL, MISLEADING, WRONG_FILM, NO_MATCH = (
    "right_time", "several_scenes", "misleading_time", "wrong_film", "no_match")
OUTCOMES = (RIGHT_TIME, SEVERAL, MISLEADING, WRONG_FILM, NO_MATCH)


def inside_a_scene(clip: mm.MultiClip, film: str, start_s: float, tolerance_s: float) -> bool:
    """start_s lies in a stretch of film the clip really shows."""
    return any(s.film_start_s - tolerance_s <= start_s <= s.film_end_s + tolerance_s
               for s in clip.scenes if s.film_id == film)


def right_time(clip: mm.MultiClip, film: str, start_s: float) -> bool:
    """One scene: the start itself, as evaluate counts it. An edit: a moment that
    is really shown. Both within fusion.START_TOLERANCE_S."""
    if len(clip.scenes) == 1:
        return abs(start_s - clip.scenes[0].film_start_s) <= fusion.START_TOLERANCE_S
    return inside_a_scene(clip, film, start_s, fusion.START_TOLERANCE_S)


def user_outcome(clip: mm.MultiClip, fused: fusion.Fused, flagged: bool) -> str:
    """A negative clip that is given any film counts as WRONG_FILM (a false accept)."""
    if not fused.accepted:
        return NO_MATCH
    if not clip.in_catalogue or fused.film not in clip.films:
        return WRONG_FILM
    if flagged:
        return SEVERAL
    return RIGHT_TIME if right_time(clip, fused.film, fused.start_s) else MISLEADING
