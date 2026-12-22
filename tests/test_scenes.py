"""sceneit/scenes.py: finding every line of a clip, and telling an edit from one scene."""

from dataclasses import replace

import numpy as np
import pytest

from sceneit import scenes, voting
from sceneit.scenes import SceneLine

FPS = 5
FILM_S = 500.0
TOLERANCE_S = 0.008      # sound: the hop index.TIGHT_INLIER_TOLERANCE_S has
THRESHOLD = 0.02         # of TOTAL hashes: 10
TOTAL = 500


def seconds(film):
    return FILM_S


def scene(film, film_start, first_frame, frames, speed=1.0):
    """(film, clip time, film time, voter) per frame of a scene."""
    return [(film, n / FPS, film_start + speed * (n - first_frame) / FPS, n)
            for n in range(first_frame, first_frame + frames)]


def build(*parts):
    return voting.build_matches(*zip(*(r for part in parts for r in part)))


def line(film="film_a", start=100.0, at=(0.0, 4.0), voters=10, evidence=0.4):
    return SceneLine(film, start, 1.0, voters, evidence, *at)


# --- finding lines ---


def test_each_scene_is_a_line_and_the_first_is_the_matchers_own():
    matches = build(scene("film_a", 100.0, 0, 30), scene("film_b", 300.0, 30, 20))
    found = scenes.peel(matches, 12)
    assert [(x.line.film_id, len(x.voters)) for x in found] == [("film_a", 30), ("film_b", 20)]
    assert found[0].line == voting.best_line(matches)


def test_peeling_stops_at_the_cap_and_at_single_frames():
    parts = [scene("film_a", 50.0 * i + 10, 5 * i, 5) for i in range(6)]
    assert len(scenes.peel(build(*parts), 4)) == 4
    assert scenes.peel(build([("film_a", 0.0, 10.0, 0), ("film_a", 3.0, 200.0, 15)]), 4) == []


def test_a_line_counts_where_it_was_voted_not_over_the_whole_clip():
    """Film second 0 at clip second 5: the line has no film before that."""
    matches = build(scene("film_a", 0.0, 25, 20))
    found, = scenes.peel(matches, 12)
    assert scenes.may_count(matches, found, FILM_S)
    assert not scenes.may_count(matches, found, film_s=2.0)     # past the film's end


def test_two_hashes_at_one_moment_are_not_a_line():
    matches = build([("film_a", 1.0, 10.0, 0), ("film_a", 1.0, 10.0, 1)])
    found, = scenes.peel(matches, 12)
    assert not scenes.may_count(matches, found, FILM_S)


# --- one scene or an edit ---


def test_another_scene_is_elsewhere_in_the_film_at_another_moment():
    main, second = line(), line(start=294.0, at=(6.0, 9.0), evidence=0.1)
    assert scenes.other_scenes([main, second], "film_a") == [second]
    assert scenes.other_scenes([main, second], "film_b") == []
    repeat = replace(second, core_from_s=1.0, core_to_s=3.0)     # same moment: repeated music
    near = replace(second, start_s=101.5)                        # 1.5 s away: the same scene
    assert scenes.other_scenes([main, repeat, near], "film_a") == []


def test_the_main_line_has_the_most_evidence_then_came_first():
    first, second = line(evidence=0.2), line(start=300.0, evidence=0.2)
    assert scenes.main_line([first, second]) is first
    assert scenes.main_line([first, replace(second, evidence=0.3)]).start_s == 300.0
    assert scenes.main_line([]) is None


@pytest.mark.parametrize("frames,flagged", [(2, False), (3, True)])
def test_a_second_scene_needs_three_frames_in_the_picture(frames, flagged):
    lines = (line(), line(start=294.0, at=(6.0, 9.0), voters=frames, evidence=0.01))
    assert scenes.picture_shows_edit(lines, "film_a", 0.3) is flagged


@pytest.mark.parametrize("share,flagged", [(0.019, False), (0.02, True)])
def test_a_second_scene_needs_the_threshold_in_the_sound(share, flagged):
    lines = (line(), line(start=294.0, at=(6.0, 9.0), evidence=share))
    assert scenes.sound_shows_edit(lines, "film_a", 0.02) is flagged


def test_a_second_film_must_clear_the_threshold_itself():
    a, b = line(), line("film_b", 50.0, at=(5.0, 9.0), evidence=0.15)
    assert not scenes.picture_shows_edit((a, b), "film_a", 0.3)
    assert scenes.picture_shows_edit((a, b, replace(b, start_s=90.0)), "film_a", 0.3)
    # sound: one line has to do it, small lines are not added up
    assert not scenes.sound_shows_edit((a, b, replace(b, start_s=90.0)), "film_a", 0.3)
    assert scenes.sound_shows_edit((a, replace(b, evidence=0.3)), "film_a", 0.3)


def test_the_best_film_tie_goes_to_the_lowest_name():
    assert scenes.best_film({"film_b": 0.2, "film_a": 0.2}) == "film_a"
    assert scenes.best_film({}) is None


def test_no_lines_no_edit():
    """A saved run from before MS-2 has no lines, so it is never flagged."""
    assert not scenes.picture_shows_edit((), "film_a", 0.3)
    assert not scenes.sound_shows_edit((), "film_a", 0.3)


# --- sound: stopping early never changes the verdict ---


def search_of(matches, ratio=1.0):
    return scenes.SoundSearch(matches, voting.best_line(matches), TOTAL, TOLERANCE_S, ratio)


def sound(matches, film="film_a", **options):
    return scenes.sound_lines(search_of(matches), film, THRESHOLD, seconds, **options)


def test_sound_stops_after_the_first_line_when_nothing_else_can_matter():
    noise = [("film_b", q / FPS, 20.0 + 7 * q, q) for q in range(0, 50, 9)]
    matches = build(scene("film_a", 100.0, 0, 50), noise)
    assert len(sound(matches)) == 1


def test_sound_goes_on_to_the_second_scene():
    matches = build(scene("film_a", 100.0, 0, 30), scene("film_a", 300.0, 30, 20))
    lines = sound(matches)
    assert [round(x.start_s) for x in lines] == [100, 294]
    assert scenes.sound_shows_edit(lines, "film_a", THRESHOLD)


def test_times_of_a_resampled_pass_are_clip_times():
    matches = build(scene("film_a", 100.0, 0, 50))
    found, = scenes.sound_lines(search_of(matches, 1.25), "film_a", THRESHOLD, seconds)
    assert found.speed == pytest.approx(1.25)
    assert found.core_to_s < 9.8 / 1.25


def random_clip(rng):
    """1 to 4 scenes of two films, some repeated elsewhere, among chance hashes."""
    parts, frame = [], 0
    for _ in range(rng.integers(1, 5)):
        frames = int(rng.integers(4, 25))
        film, start = str(rng.choice(["film_a", "film_b"])), float(rng.uniform(0, 400))
        parts.append(scene(film, start, frame, frames, float(rng.uniform(0.85, 1.4))))
        if rng.random() < 0.3:
            parts.append(scene(film, start + 60, frame, frames // 2 + 1))
        frame += frames
    n = int(rng.integers(0, 120))
    chance = zip(rng.choice(["film_a", "film_b"], n), rng.integers(0, frame, n) / FPS,
                 rng.uniform(0, FILM_S, n), rng.integers(0, frame, n))
    return build(*parts, [(str(f), float(q), float(t), int(v)) for f, q, t, v in chance])


def test_stopping_early_gives_the_verdict_of_the_full_search():
    rng = np.random.default_rng(1234)
    verdicts, shorter = [], 0
    for i in range(150):
        matches = random_clip(rng)
        for film in ("film_a", "film_b"):
            full, early = (sound(matches, film, stop_early=s) for s in (False, True))
            verdict = scenes.sound_shows_edit(full, film, THRESHOLD)
            assert scenes.sound_shows_edit(early, film, THRESHOLD) == verdict, (i, film)
            assert early == full[:len(early)]
            verdicts.append(verdict)
            shorter += len(early) < len(full)
    assert 0 < sum(verdicts) < len(verdicts) and shorter > 50   # the test really tests it


@pytest.mark.parametrize("threshold,total,needed", [
    (0.02, 500, 10), (0.0201, 500, 11), (0.0021525, 14271, 31), (0.001, 10, 1)])
def test_voters_needed_is_the_smallest_count_that_clears(threshold, total, needed):
    assert scenes.voters_needed(threshold, total) == needed
    assert needed / total >= threshold and (needed == 1 or (needed - 1) / total < threshold)


# --- text ---


def test_lines_survive_as_text():
    lines = (line(start=1 / 3), line("film_b", evidence=0.1 + 0.2))
    assert scenes.lines_from_text(scenes.lines_to_text(lines)) == lines
    assert scenes.lines_from_text(scenes.lines_to_text(())) == ()
