"""scripts/multiscene_pooling.py: pooled scores, the flag, and what a user sees."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import multiscene_pooling as mp  # noqa: E402

from sceneit import fusion  # noqa: E402

ms, mm = mp.ms, mp.mm
PICTURE, SOUND = mp.PICTURE, mp.SOUND
LIMITS = fusion.Thresholds(audio=0.002, landscape=0.075, portrait=0.225)


def line(film="film_a", start=100.0, support=10, at=(0.0, 4.0), channel=PICTURE, **changes):
    row = ms.LineRow("x.mp4", channel, ms.PRESENT, 0, 1, film, start, 1.0, "fitted", support,
                     support, support, support / 2, 0, 50, *at, *at, 500.0, 12.0, True, True, True)
    return replace(row, **changes)


def sound(tight, film="film_a", start=100.0, at=(0.0, 4.0), **changes):
    return line(film, start, 30, at, SOUND, tight=tight, total=1000, **changes)


def clip_of(scenes=((100.0, 0.0, 6.0), (300.0, 6.0, 12.0)), film="film_a", **changes):
    made = tuple(mm.Scene(film, *s) for s in scenes)
    clip = mm.MultiClip(Path("x.mp4"), mm.ONE_FILM, str(len(made)), mm.PORTRAIT, mm.MUTED, None,
                        True, "", "", made)
    return replace(clip, **changes)


def data(picture=(), heard=(), clip=None, images=(5, 5)):
    films = {r.film for r in picture}
    rows = {(ms.PRESENT, f): ms.FilmRow("x.mp4", ms.PRESENT, f, 9, *images) for f in films}
    return mp.ClipData(clip or clip_of(), None,
                       {(PICTURE, ms.PRESENT): list(picture), (SOUND, ms.PRESENT): list(heard)},
                       rows)


# --- pooling ---


def test_evidence_adds_up_per_film():
    found = mp.pool([line(), line(start=200.0), line("film_b", support=12)], portrait=False)
    assert found.scores == {"film_a": 0.4, "film_b": 0.24}
    assert (found.film, found.score) == ("film_a", 0.4)


def test_portrait_uses_the_other_films_weight():
    assert mp.pool([line()], portrait=True).score == 0.1
    assert mp.pool([line()], portrait=False).score == 0.2


def test_a_tie_goes_to_the_lowest_film_id():
    assert mp.pool([line("film_b"), line("film_a")], False).film == "film_a"


def test_lines_must_have_enough_frames_and_be_valid():
    rows = [line(), line(support=3), line(support=20, valid_whole=False)]
    assert mp.pool(rows, False).score == pytest.approx(33 / 50)
    assert mp.pool(rows, False, min_times=5).score == pytest.approx(30 / 50)
    assert mp.pool(rows, False, validity=mp.WHOLE).score == pytest.approx(13 / 50)


def test_sound_keeps_the_best_pass():
    a, b = sound(5), sound(9, pass_no=2)
    found = mp.pool([a, b, sound(3)], False)
    assert found.lines == (b,) and found.score == 0.009
    assert mp.pool([sound(9), b], False).lines[0].pass_no == 0   # a tie goes to step A


def test_no_lines_no_film():
    assert mp.pool([], True).film is None
    assert not mp.pooled_answer(data(), LIMITS).fused.accepted


# --- the pooled answer ---


def test_two_weak_scenes_together_clear():
    weak = [line(support=14), line(start=294.0, support=12, at=(6.0, 9.0))]
    assert not mp.pooled_answer(data(weak[:1]), LIMITS).fused.accepted
    found = mp.pooled_answer(data(weak), LIMITS).fused
    assert (found.film, found.start_s, found.branch) == ("film_a", 100.0, fusion.VIDEO_ONLY)


def test_one_line_channels_judge_as_today_but_keep_their_lines():
    lines = [line(support=14), line(start=294.0, support=12, at=(6.0, 9.0), round_no=2)]
    found = mp.pooled_answer(data(lines), LIMITS, one_line_for=(PICTURE,))
    assert not found.fused.accepted
    assert len(found.pooled[PICTURE].lines) == 2
    invalid = [line(support=40, valid_whole=False)]
    assert not mp.pooled_answer(data(invalid), LIMITS, one_line_for=(PICTURE,)).fused.accepted


def test_portrait_only_leaves_the_rest_to_one_line():
    assert mp.portrait_only(data()) == (SOUND,)
    assert mp.portrait_only(data(clip=clip_of(orientation=mm.LANDSCAPE))) == mp.CHANNELS


@pytest.mark.parametrize("images,rule,accepted", [
    ((1, 1), mp.FILM_SIDE, False), ((2, 1), mp.FILM_SIDE, True), ((2, 1), mp.BOTH_SIDES, False),
    ((2, 2), mp.BOTH_SIDES, True), ((1, 1), mp.NO_RULE, True)])
def test_image_rules(images, rule, accepted):
    found = mp.pooled_answer(data([line(support=40)], images=images), LIMITS, rule)
    assert found.fused.accepted == accepted


def test_image_rule_is_for_portrait_only():
    wide = clip_of(orientation=mm.LANDSCAPE)
    found = mp.pooled_answer(data([line(support=40)], clip=wide, images=(1, 1)), LIMITS)
    assert found.fused.accepted


def test_the_existing_fusion_rule_decides():
    picture, heard = [line(support=40)], [sound(8, "film_b")]
    found = mp.pooled_answer(data(picture, heard), LIMITS).fused     # 4.0x against 1.8x
    assert (found.film, found.branch) == ("film_b", fusion.DISAGREE_AUDIO)


# --- the flag ---


def test_a_second_place_at_another_time_is_another_scene():
    lines = [line(support=20), line(start=294.0, at=(6.0, 9.0))]
    assert mp.other_scenes(lines, True, need_other_time=True) == [lines[1]]


def test_a_repeat_at_the_same_time_is_not():
    """Repeated music: the same clip seconds also match elsewhere in the film."""
    lines = [sound(200, at=(0.0, 10.0)), sound(30, start=300.0, at=(2.0, 8.0))]
    assert mp.other_scenes(lines, False, need_other_time=True) == []
    assert mp.other_scenes(lines, False, need_other_time=False) == [lines[1]]


def test_a_speed_error_is_not_another_scene():
    """A left-over line close to the main one at its own moment."""
    lines = [line(support=30, speed=1.2), line(start=98.0, speed=1.4, support=5, at=(8.0, 9.0))]
    assert abs(lines[0].start_s - lines[1].start_s) == 2.0
    assert mp.other_scenes(lines, True, need_other_time=False) == []


def test_flag_strength_per_channel():
    picture = [line(support=20), line(start=294.0, support=7, at=(6.0, 9.0))]
    heard = [sound(200), sound(50, start=294.0, at=(6.0, 9.0))]
    answer = mp.pooled_answer(data(picture, heard), LIMITS)
    assert mp.flag_strength(answer, PICTURE, True, True) == 7
    assert mp.flag_strength(answer, SOUND, True, True) == 0.05
    assert mp.flag_strength(mp.pooled_answer(data(picture[:1]), LIMITS), PICTURE, True, True) == 0


# --- what a user sees ---


def fused(film="film_a", start=100.0):
    return fusion.Fused(film, start, fusion.VIDEO_ONLY if film else fusion.NO_MATCH)


@pytest.mark.parametrize("answer,flagged,outcome", [
    (fused(), False, mp.RIGHT_TIME), (fused(start=304.0), False, mp.RIGHT_TIME),
    (fused(start=294.0), False, mp.MISLEADING), (fused(start=294.0), True, mp.SEVERAL),
    (fused("film_b"), True, mp.WRONG_FILM), (fused(None, None), True, mp.NO_MATCH)])
def test_outcomes_of_an_edit(answer, flagged, outcome):
    assert mp.user_outcome(clip_of(), answer, flagged) == outcome


def test_one_scene_is_judged_by_its_start():
    one = clip_of(((100.0, 0.0, 12.0),))
    assert mp.user_outcome(one, fused(start=101.9), False) == mp.RIGHT_TIME
    assert mp.user_outcome(one, fused(start=106.0), False) == mp.MISLEADING


def test_any_film_for_a_negative_is_a_wrong_film():
    assert mp.user_outcome(clip_of(in_catalogue=False), fused(), False) == mp.WRONG_FILM


def test_strict_tolerance():
    assert mp.inside_a_scene(clip_of(), "film_a", 99.9, 0.2)
    assert not mp.inside_a_scene(clip_of(), "film_a", 99.0, 0.2)
    assert not mp.inside_a_scene(clip_of(), "film_b", 100.0, 2.0)
