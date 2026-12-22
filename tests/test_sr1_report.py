"""scripts/sr1_report.py: outcomes, box errors, noise and the two strategies."""

from dataclasses import replace
from pathlib import Path

import pytest

from sr1_helpers import recording, sm

import find_video_box as fv
import measure_sr1 as m
import sr1_report as rep

Box = sm.Box


def row(r, version="V1", mode=m.PRESENT, film="", start=None, score=0.0, portrait=False,
        images_ok=True, several=False):
    accepted = film if images_ok and score >= (0.284246575342 if portrait else 0.075) else ""
    return m.AnswerRow(r.path, version, mode, *r.box, portrait, film, start, score, 3, images_ok,
                       accepted, start if accepted and not several else None, several and bool(accepted),
                       accepted, start if accepted and not several else None, several and bool(accepted),
                       "video_only" if accepted else "none", "", "[]")


def shown(r, **kwargs):
    return rep.Shown(r, row(r, **kwargs))


def cells(line):
    return line.strip().split(",")


# --- outcomes ---


def test_outcomes_are_evaluates_own():
    r = recording("D")
    out = [rep.outcome(shown(r, film=f, start=s, score=0.9, several=v), rep.PICTURE)
           for f, s, v in (("one_week", 31.0, False), ("one_week", 33.0, False),
                           ("one_week", 30.0, True), ("other", 30.0, False))]
    assert out == ["located", "correct", "several_scenes", "wrong_film"]
    outsider = recording("D", film="gertie", known=False)
    assert rep.outcome(shown(outsider, film="x", start=1.0, score=0.9), rep.PICTURE) == "false_accept"


def test_outcome_row_counts_and_shows_intervals():
    r, outsider = recording("D"), recording("D", film="gertie", known=False)
    line = rep.outcome_row("D,V1", [shown(r, film="one_week", start=30.0, score=0.9), shown(r),
                                    shown(outsider)], rep.PICTURE)
    parts = cells(line)
    assert parts[2] == "2" and parts[3].startswith("1/2 0.500[") and parts[-2] == "1"
    assert parts[-1].startswith("0/1 0.000[")


def test_totals_films_and_wrong_answers():
    r, unseen = recording("D"), recording("H")
    outsider = recording("E", film="gertie", known=False)
    some = [shown(r, film="one_week", start=30.0, score=0.9), shown(unseen),
            shown(outsider, film="one_week", start=1.0, score=0.08)]
    totals = {tuple(cells(x)[:3]): cells(x)[4][:3] for x in rep.totals_table(some)[1:]}
    assert totals["design", "V1", "picture"] == "1/1" and totals["all", "V1", "fused"] == "1/2"
    assert totals["unseen_layout", "V1", "picture"] == "0/1"
    assert rep.film_table(some)[1].startswith("  landscape,one_week,0/0 n/a,1/2")
    assert [cells(x)[:4] for x in rep.wrong_answer_table(some)[1:]] == [
        ["V1", "E_gertie_30.0s", answer, "one_week"] for answer in (rep.PICTURE, rep.FUSED)]


def test_expected_ranges_are_the_plans():
    assert set(rep.EXPECTED) == set(sm.LAYOUTS)
    assert all(low <= e <= high for v in rep.EXPECTED.values() for e, low, high in v.values())
    lines = rep.expectation_table([shown(recording("A"), version="V1")])
    assert "  A,V1,1,20 (14-27),0,NO" in lines and "  A,V0,0,1 (0-3),0,yes" in lines


# --- noise ---


def test_noise_ignores_answers_the_image_rule_stops():
    r = recording("A")
    stopped = shown(r, mode=m.HIDDEN, film="x", start=1.0, score=0.9, portrait=True, images_ok=False)
    passing = shown(r, mode=m.HIDDEN, film="y", start=1.0, score=0.1, portrait=True)
    right = shown(r, film="one_week", start=30.0, score=1.0, portrait=True)
    line, = [x for x in rep.noise_table([stopped, passing, right]) if x.startswith("  V1")]
    assert cells(line)[:7] == ["V1", "portrait", "true_film_hidden", "2", "0.1000", "0.2842", "0"]
    assert line.endswith("-> y")


def test_v4_noise_is_listed():
    s = shown(recording("A"), version="V4", mode=m.HIDDEN, film="x", start=1.0, score=0.2, portrait=True)
    assert any(x.startswith("  V4,portrait,true_film_hidden,1,0.2000") for x in rep.noise_table([s]))


def kept(whole, crop):
    return {name: some[0].row.version for name, some in rep.strategies([whole, crop]).items()}


def test_rules_for_using_the_crop():
    r = recording("D")
    weak = shown(r, version="V0", film="x", start=1.0, score=0.2, portrait=True)     # 0.7 of its limit
    crop = shown(r, version="V3", film="one_week", start=30.0, score=0.15)           # 2.0 of its limit
    assert kept(weak, crop) == {"whole": "V0", "crop": "V3", "both": "V3", "if_no_picture": "V3",
                                "if_no_answer": "V3"}
    named = shown(r, version="V0", film="one_week", start=30.0, score=0.1)           # 1.3 of its limit
    assert kept(named, crop) == {"whole": "V0", "crop": "V3", "both": "V3", "if_no_picture": "V0",
                                 "if_no_answer": "V0"}
    by_sound = rep.Shown(r, replace(weak.row, fused_film="one_week"))
    assert kept(by_sound, crop)["if_no_picture"] == "V3"
    assert kept(by_sound, crop)["if_no_answer"] == "V0"
    assert kept(shown(r, version="V0"), shown(r, version="V3"))["both"] == "V0"      # a tie


def test_right_film_by_what_the_finder_answered():
    borders = (0.05, 0.05, 0.05, 0.05)
    r = recording("D", film="the_immigrant", borders=borders)
    cut, exact = checked(r, box=r.inner).row, checked(r).row
    assert (rep.box_kind(cut, r), rep.box_kind(exact, r)) == ("border_cut_off", "full_frame")
    c = recording("C")
    assert rep.box_kind(checked(c, fv.WHOLE).row, c) == "whole_screen_right"
    assert rep.box_kind(checked(r, fv.WHOLE).row, r) == "whole_screen_wrong"
    lines = rep.found_by_box_table(
        [shown(r, film="the_immigrant", start=30.0, score=0.9), shown(r, version="V3")], [cut])
    assert lines[1].startswith("  border_cut_off,landscape,1,1/1") and ",0/1" in lines[1]


# --- boxes ---


def test_edge_errors_are_signed_shares_of_the_true_box():
    true = Box(0, 100, 600, 400)
    assert rep.edge_errors(true, true) == (0, 0, 0, 0)
    assert rep.edge_errors(Box(6, 96, 600, 400), true) == pytest.approx((-1.0, 1.0, 1.0, -1.0))


def test_overlap():
    assert rep.overlap(Box(0, 0, 10, 10), Box(0, 0, 10, 10)) == 1
    assert rep.overlap(Box(0, 0, 10, 10), Box(0, 5, 10, 10)) == pytest.approx(1 / 3)
    assert rep.overlap(Box(0, 0, 10, 10), Box(20, 0, 10, 10)) == 0


def checked(r, verdict=fv.BOX, box=None, cue=fv.COMBINED):
    box = (box or r.box) if verdict == fv.BOX else (None,) * 4
    return rep.Checked(r, m.FinderRow(r.path, m.RECORDING, cue, verdict, *box, 0.1))


def test_whole_screen_and_not_sure_are_counted_apart():
    r = recording("D")
    some = [checked(r), checked(r, fv.WHOLE), checked(r, fv.NOT_SURE), checked(r, fv.NOT_SURE)]
    assert cells(rep.box_cells(some))[:4] == ["4", "1", "1", "2"]
    assert cells(rep.box_cells(some[1:]))[4:] == ["-"] * 8


def test_border_films_are_measured_against_both_boxes_and_totalled_apart():
    borders = (0.05, 0.05, 0.05, 0.05)
    bordered = recording("D", film="the_immigrant", borders=borders)
    plain = recording("D", film="big_buck_bunny")
    rows = {tuple(line.split(",")[1:3]): line.split(",") for line in rep.border_rows(
        [checked(bordered, box=bordered.inner), checked(plain)])}
    assert rows["the_immigrant", rep.INNER_PICTURE][11] == "0.0%"
    assert float(rows["the_immigrant", rep.FULL_FRAME][11][:-1]) == pytest.approx(5, abs=0.5)
    assert rows["all_films", rep.FULL_FRAME][3] == "2"
    assert rows["without_the_three", rep.FULL_FRAME][3] == "1"
    assert rows["the_three_films", rep.FULL_FRAME][3] == "1"


def test_unseen_layouts_are_their_own_group():
    r = recording("B")
    lines = rep.finder_tables({r.path: r}, [checked(r).row])
    assert any(line.startswith("  unseen_layout,combined,B,1,1,0,0") for line in lines)
    assert not any(line.startswith("  design,") for line in lines)


def test_moved_edges_sit_next_to_the_true_box():
    r = recording("C")
    good = dict(film="one_week", start=30.0, score=0.9, portrait=True)
    lines = rep.edge_table([shown(r, version="left-4", portrait=True)], [shown(r, **good)])
    assert lines[1].startswith("  C,left-4,1,1/1 1.000[") and ",0/1 0.000[" in lines[1]


# --- added for stage 2 ---


def test_a_right_edge_is_within_one_percent_of_either_box_for_the_three_films_only():
    borders = (0.05, 0.05, 0.05, 0.05)
    film = recording("D", film="the_immigrant", borders=borders)
    mixed = Box(film.box.x, film.inner.y, film.inner.x + film.inner.w, film.inner.h)
    assert rep.right_box(film.box, film) and rep.right_box(film.inner, film)
    assert rep.right_box(mixed, film)       # each edge is judged on its own
    outsider = recording("D", film="night_of_the_living_dead", borders=borders, known=False)
    assert rep.right_box(outsider.box, outsider) and not rep.right_box(outsider.inner, outsider)
    b = film.box
    assert not rep.right_box(Box(b.x, b.y - 10, b.w, b.h + 10), film)    # 2% of 452 px


def test_the_whole_screen_is_the_right_box_only_when_the_video_fills_it():
    c, d = recording("C"), recording("D")
    assert rep.verdict_cells([checked(c, fv.WHOLE)]).startswith("1,1/1")
    assert rep.verdict_cells([checked(d, fv.WHOLE)]).endswith(",0,1,0")
    assert rep.verdict_cells([checked(d, box=Box(0, 0, 602, 1184))]).endswith(",1,0,0")
    assert rep.verdict_cells([checked(d, fv.NOT_SURE)]).endswith(",0,0,1")


def test_who_carries_the_fused_answer():
    r = recording("D")
    base = row(r, version="V0", film="one_week", start=30.0, score=0.9)
    by_both = replace(base, sound_film="one_week")
    by_sound = replace(by_both, picture_film="")
    by_picture = replace(base, sound_film="")
    line, = [x for x in rep.carried_table([rep.Shown(r, x) for x in (by_both, by_sound, by_picture)])
             if x.startswith("  D")]
    assert line == "  D,V0,3,3,1,1,1,0"


def saved(film="one_week", known=True, answer=None, confidence=0.0):
    """A saved landscape dev answer without sound."""
    truth = rep.evaluate.ManifestRow(Path(f"{film}.mp4"), film, 30.0, "clean", known, "dev")
    video = rep.query.PathResult(True, answer, 30.0 if answer else None, confidence, 0.0,
                                 line_valid=True, other_films=confidence, film_images=5)
    return rep.evaluate.QueryRecord(truth, m.NO_SOUND, video, False)


def test_ordinary_clips_today_cropped_and_both():
    """The crop loses a film the whole clip finds: 'both' keeps the whole clip's answer."""
    record = saved(answer="one_week", confidence=0.6)
    lost = replace(row(recording("D")), path="one_week.mp4")
    lines = rep.harm_tables([lost], {"one_week.mp4": record})
    totals = {tuple(cells(x)[:2]): cells(x)[3][:3] for x in lines[1:11]}
    for answer in (rep.PICTURE, rep.FUSED):
        assert [totals[name, answer] for name in rep.RULES] == ["1/1", "0/1", "1/1", "1/1", "1/1"]
    assert "  crop,picture,one_week,located,miss" in lines
    assert not any(x.startswith(("  both,", "  if_no")) and "located" in x for x in lines)
    assert rep.record_strength(record) == pytest.approx(0.6 / 0.075)
