"""Clips that cut between several scenes: all their lines, and what they say (MS-2).

A clip of one scene lies on one line, film_time = start + speed × clip_time. An
edit has one line per scene. So the lines are found one at a time: take the best
line (sceneit.voting), remove the frames (picture) or hashes (sound) that voted
for it, and vote again on what is left. Each frame or hash counts once.

From a clip's lines, for the film the matcher named:
- another scene: a second line of that film, somewhere else in the film and at
  another moment of the clip;
- a second film: another film that clears the threshold in the same channel.
Either one means "edit of several scenes": the film is right, but no single
start time is. See docs/notes.md (Several scenes) for the source and the rule.
"""
from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable
from dataclasses import astuple, dataclass

import numpy as np

from sceneit.fusion import START_TOLERANCE_S
from sceneit.voting import (MIN_FIT_TIMES, REFIT_RESIDUAL_S, LineVote, Matches, best_line,
                            line_inside_film, line_possible, near_line_mask)

# Lines taken per channel, above the 6 scenes of the longest practice clip. Caps,
# not tuned. Picture nearly always ends by itself; sound always has another
# chance line, so there the cap (or line_possible) ends it.
MAX_PICTURE_LINES = 12
MAX_SOUND_LINES = 8

# Frames a second scene of the named film needs in the picture. Decided for MS-2
# from the MS-1 table: 3 frames flag 5/357 single scenes and miss 6/168 edits.
MIN_SCENE_FRAMES = 3

# When a line plays in the clip: the middle 90% of its voters' times, so that one
# stray chance hash cannot stretch it. Not tuned.
CORE_PERCENTILES = (5, 95)

FilmSeconds = Callable[[str], float]


# ---------------------------------------------------------------------------
# Finding the lines
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FoundLine:
    """One line, and the rows of the full Matches that voted for it."""

    line: LineVote
    rows: np.ndarray
    voters: np.ndarray


def take(matches: Matches, keep: np.ndarray) -> Matches:
    """The rows of matches where keep is True (or at those row numbers)."""
    return Matches(matches.film_ids, matches.film_index[keep], matches.query_time_s[keep],
                   matches.film_time_s[keep], matches.voter_id[keep])


class LineSearch:
    """The lines of one set of matches, best first. rows: the row numbers to
    start from (default: all)."""

    def __init__(self, matches: Matches, rows: np.ndarray | None = None) -> None:
        self.matches = matches
        self._rows = np.arange(len(matches)) if rows is None else rows
        self._left = take(matches, self._rows)

    def use_up(self, line: LineVote) -> FoundLine:
        """Remove the voters of line: every frame or hash near it, with all it matched."""
        near = near_line_mask(self._left, line, REFIT_RESIDUAL_S)
        voters = np.unique(self._left.voter_id[near])
        assert len(voters), line
        found = FoundLine(line, self._rows[near], voters)
        self._rows = self._rows[~np.isin(self._left.voter_id, voters)]
        self._left = take(self.matches, self._rows)
        return found

    def next(self) -> FoundLine | None:
        """The best line left. None when every line left has fewer than
        MIN_FIT_TIMES votes: that is a single frame or hash, not a line."""
        line = best_line(self._left, MIN_FIT_TIMES)
        return None if line is None else self.use_up(line)

    def possible(self, voters: int, tolerance_s: float) -> bool:
        """voting.line_possible on what is left."""
        return line_possible(self._left, voters, tolerance_s)


def peel(matches: Matches, max_lines: int, rows: np.ndarray | None = None) -> list[FoundLine]:
    """Up to max_lines lines, best first."""
    search, found = LineSearch(matches, rows), []
    while len(found) < max_lines:
        line = search.next()
        if line is None:
            break
        found.append(line)
    return found


def core_span(matches: Matches, rows: np.ndarray, ratio: float = 1.0) -> tuple[float, float]:
    """Clip times holding the middle 90% of the voters among rows. ratio: how much
    longer than the clip the matched sound was (resampled passes)."""
    _, first = np.unique(matches.voter_id[rows], return_index=True)
    low, high = np.percentile(matches.query_time_s[rows][first] / ratio, CORE_PERCENTILES)
    return float(low), float(high)


# ---------------------------------------------------------------------------
# One line's evidence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SceneLine:
    """One line that may add evidence. evidence is the line's share of what its
    channel is judged by: other_films (portrait picture), frames on the line
    (landscape picture) or hashes within one hop (sound), ÷ all the clip's
    frames or hashes. core_*: when it plays in the clip (CORE_PERCENTILES)."""

    film: str
    start_s: float     # film time at clip time 0
    speed: float
    voters: int        # frames (picture) or hashes (sound) near the line
    evidence: float
    core_from_s: float
    core_to_s: float

    def film_time(self, clip_s: float) -> float:
        return self.start_s + self.speed * clip_s

    @property
    def middle_s(self) -> float:
        return (self.core_from_s + self.core_to_s) / 2


def may_count(matches: Matches, found: FoundLine, film_s: float) -> bool:
    """Votes at MIN_FIT_TIMES different clip times, on a line that lies inside the
    film where it was voted for. Not over the whole clip: a scene that starts at
    clip second 6 has no line before that."""
    times = np.unique(matches.query_time_s[found.rows])
    first, last, line = float(times[0]), float(times[-1]), found.line
    return len(times) >= MIN_FIT_TIMES and line_inside_film(
        line.start_s + line.speed * first, line.speed, last - first, film_s)


def scene_line(matches: Matches, found: FoundLine, evidence: float, core_rows: np.ndarray,
               ratio: float = 1.0) -> SceneLine:
    line = found.line
    return SceneLine(line.film_id, line.start_s, line.speed * ratio, len(found.voters), evidence,
                     *core_span(matches, core_rows, ratio))


# ---------------------------------------------------------------------------
# Sound: one more line at a time, only while it can matter
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SoundSearch:
    """The set of hashes the audio answer came from, kept to look for more lines.
    ratio: the resample factor of that set (1.0 for step A)."""

    matches: Matches
    first: LineVote       # the audio answer's own line
    total: int            # hashes
    tolerance_s: float    # evidence: hashes with a match this close to the line
    ratio: float = 1.0


def _sound_line(search: SoundSearch, found: FoundLine, film_seconds: FilmSeconds) -> SceneLine | None:
    matches = search.matches
    if not may_count(matches, found, film_seconds(found.line.film_id)):
        return None
    tight = found.rows[near_line_mask(take(matches, found.rows), found.line, search.tolerance_s)]
    evidence = len(np.unique(matches.voter_id[tight])) / search.total
    return scene_line(matches, found, evidence, tight if len(tight) else found.rows, search.ratio)


def voters_needed(threshold: float, total: int) -> int:
    """The smallest count (at least 1) whose share of total reaches threshold."""
    count = max(1, math.ceil(threshold * total))
    while count > 1 and (count - 1) / total >= threshold:
        count -= 1
    while count / total < threshold:
        count += 1
    return count


def _sound_settled(lines: list[SceneLine], left: LineSearch, search: SoundSearch, film: str,
                   threshold: float) -> bool:
    """True when no line still to come can change sound_shows_edit.

    A second film, once found, stays. Another scene stays unless a stronger
    line of the film becomes the main one. Otherwise only a line that reaches
    the threshold by itself can matter.
    """
    if has_second_film(best_by_film(lines), threshold):
        return True
    needed = voters_needed(threshold, search.total)
    if sound_shows_edit(lines, film, threshold):
        main = main_line([x for x in lines if x.film == film])
        needed = max(needed, round(main.evidence * search.total) + 1)
    return not left.possible(needed, search.tolerance_s)


def sound_lines(search: SoundSearch, film: str, threshold: float,
                film_seconds: FilmSeconds, stop_early: bool = True) -> tuple[SceneLine, ...]:
    """The audio answer's own line and the lines after it, as far as they matter.

    film: the film the clip was named as, by either channel. stop_early=False
    always goes on to MAX_SOUND_LINES; sound_shows_edit gives the same verdict
    either way (_sound_settled).
    """
    left = LineSearch(search.matches)
    found: FoundLine | None = left.use_up(search.first)
    lines: list[SceneLine] = []
    for taken in range(1, MAX_SOUND_LINES + 1):
        line = _sound_line(search, found, film_seconds)
        lines += [] if line is None else [line]
        if taken == MAX_SOUND_LINES or (
                stop_early and _sound_settled(lines, left, search, film, threshold)):
            break
        found = left.next()
        if found is None:
            break
    return tuple(lines)


# ---------------------------------------------------------------------------
# One scene or an edit
# ---------------------------------------------------------------------------


def main_line(lines: Iterable[SceneLine]) -> SceneLine | None:
    """The line with the most evidence; a tie goes to the one found first."""
    return max(lines, key=lambda x: x.evidence, default=None)


def other_scenes(lines: Iterable[SceneLine], film: str) -> list[SceneLine]:
    """The film's lines that show another scene than its main line: at their own
    moment in the clip they are more than START_TOLERANCE_S away in the film,
    and that moment lies outside the main line's. Scenes of an edit follow each
    other; repeated music matches two places at the same moment."""
    own = [x for x in lines if x.film == film]
    main = main_line(own)
    return [x for x in own if x is not main
            and abs(x.film_time(x.middle_s) - main.film_time(x.middle_s)) > START_TOLERANCE_S
            and not main.core_from_s <= x.middle_s <= main.core_to_s]


def sum_by_film(lines: Iterable[SceneLine]) -> dict[str, float]:
    """Evidence added up over each film's lines (picture)."""
    scores: dict[str, float] = {}
    for x in lines:
        scores[x.film] = scores.get(x.film, 0.0) + x.evidence
    return scores


def best_by_film(lines: Iterable[SceneLine]) -> dict[str, float]:
    """Each film's strongest single line (sound: adding up sound adds only noise)."""
    scores: dict[str, float] = {}
    for x in lines:
        scores[x.film] = max(scores.get(x.film, 0.0), x.evidence)
    return scores


def best_film(scores: dict[str, float]) -> str | None:
    """The highest score; a tie goes to the lowest film_id, as in the vote."""
    return min(scores, key=lambda film: (-scores[film], film), default=None)


def has_second_film(scores: dict[str, float], threshold: float) -> bool:
    """Two films clear the threshold in one channel."""
    return sum(score >= threshold for score in scores.values()) >= 2


def picture_shows_edit(lines: tuple[SceneLine, ...], film: str, threshold: float) -> bool:
    return (any(x.voters >= MIN_SCENE_FRAMES for x in other_scenes(lines, film))
            or has_second_film(sum_by_film(lines), threshold))


def sound_shows_edit(lines: Iterable[SceneLine], film: str, threshold: float) -> bool:
    return (any(x.evidence >= threshold for x in other_scenes(lines, film))
            or has_second_film(best_by_film(lines), threshold))


# ---------------------------------------------------------------------------
# Lines as text (one CSV cell)
# ---------------------------------------------------------------------------


def lines_to_text(lines: tuple[SceneLine, ...]) -> str:
    """JSON, one list per line in field order; floats in full, so nothing is lost."""
    return json.dumps([astuple(x) for x in lines], separators=(",", ":"))


def lines_from_text(text: str) -> tuple[SceneLine, ...]:
    return tuple(SceneLine(*values) for values in json.loads(text))
