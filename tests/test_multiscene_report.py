"""scripts/multiscene_report.py: the tables are counted from the measured lines."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import multiscene_report as rep  # noqa: E402

from sceneit import fusion  # noqa: E402

from test_multiscene_pooling import clip_of, line, sound  # noqa: E402

ms, mm, mp = rep.ms, rep.mm, rep.mp
EDIT = ((100.0, 0.0, 6.0), (300.0, 6.0, 12.0))
ONE = ((100.0, 0.0, 12.0),)
MISS = fusion.Fused(None, None, fusion.NO_MATCH)


def fused(film="film_a", start=100.0):
    return fusion.Fused(film, start, fusion.VIDEO_ONLY)


def data(name="a", scenes=EDIT, picture=(), hidden=(), heard=(), today=MISS, hashes=0,
         folder="multiscene", images=(5, 5), **clip):
    lines = {(mp.PICTURE, ms.PRESENT): list(picture), (mp.PICTURE, ms.HIDDEN): list(hidden),
             (mp.SOUND, ms.PRESENT): list(heard)}
    rows = {(mode, r.film): ms.FilmRow("x", mode, r.film, 9, *images)
            for (_, mode), some in lines.items() for r in some}
    row = ms.ClipRow("x", 12.0, True, 50, hashes, "", None, "", "", None, None, "", None, None,
                     None, 1.0)
    made = clip_of(scenes, path=Path(f"data/{folder}/{name}.mp4"), **clip)
    return rep.Data(made, row, lines, rows, today)


NEGATIVE = dict(kind=mm.NEGATIVE, in_catalogue=False)


def test_share_shows_n_and_the_interval():
    assert rep.share([True, False]) == "1/2 0.500[0.095-0.905]"
    assert rep.share([]) == "0/0 n/a"


def test_edit_slices_cover_every_label():
    clips = [data(), data("b", scenes=((300.0, 0.0, 6.0), (100.0, 6.0, 12.0)))]
    names = [name for name, _ in rep.edit_slices(clips)]
    assert names == ["all", "scenes=2", "orientation=portrait", "sound=muted", "order=film",
                     "order=shuffled"]


def test_baseline_counts_starts_outside_every_scene():
    clips = [data(today=fused()), data("b", today=fused(start=294.0)), data("c"),
             data("d", today=fused("film_b"))]
    right, wrong, strict, loose = rep.baseline_row("x", clips).split(",")[1:]
    assert [cell.split()[0] for cell in (right, wrong, strict, loose)] == ["2/4", "1/4", "1/2",
                                                                          "1/2"]


def test_noise_is_negatives_and_hidden_catalogue_clips():
    clips = [data("pos", picture=[line(support=40)], hidden=[line("film_b", support=20)]),
             data("neg", picture=[line("film_b", support=30)], **NEGATIVE),
             data("wide", picture=[line("film_b", support=50)], orientation=mm.LANDSCAPE,
                  **NEGATIVE)]
    found = rep.noise(clips, rep.PORTRAIT)
    assert [(n.clip, n.score, n.kind) for n in found] == [
        ("neg", 0.3, rep.NEGATIVE_EDIT), ("pos", 0.2, rep.HIDDEN_SET)]


def test_noise_kinds_tell_dev_clips_apart():
    assert rep.noise_kind(data(folder="distorted")) == rep.HIDDEN_DEV
    assert rep.noise_kind(data(folder="distorted", **NEGATIVE)) == rep.NEGATIVE_DEV


def test_comparison_threshold_is_the_margin_times_the_highest_noise():
    clips = [data("n", picture=[line(support=30)], hashes=9, heard=[sound(4)], **NEGATIVE),
             data("w", picture=[line(support=10)], orientation=mm.LANDSCAPE, **NEGATIVE)]
    limits = rep.noise_limits(clips)
    assert (limits.portrait, limits.landscape) == (pytest.approx(0.45), pytest.approx(0.3))
    assert limits.audio == pytest.approx(0.006)


def test_noise_after_the_image_rule():
    clips = [data("still", picture=[line(support=50)], images=(1, 1), **NEGATIVE),
             data("half", picture=[line(support=40)], images=(2, 1), **NEGATIVE),
             data("both", picture=[line(support=30)], images=(2, 2), **NEGATIVE)]
    tops = [rep.passing_noise(clips, rule)[0].clip
            for rule in (mp.NO_RULE, mp.FILM_SIDE, mp.BOTH_SIDES)]
    assert tops == ["still", "half", "both"]


def test_wrong_film_beside_the_right_one():
    d = data(picture=[line(support=40), line("film_b", support=10)])
    assert rep.right_score(d, rep.PORTRAIT) == 0.4
    assert rep.wrong_beside(d, rep.PORTRAIT) == 0.1


def test_image_table_reports_both_sides():
    clips = [data("one", picture=[line(support=40)], images=(2, 1)),
             data("gertie_the_dinosaur_706.9s_crop916o_x1", picture=[line(support=30)],
                  images=(1, 1), **NEGATIVE)]
    text = "\n".join(rep.image_table(clips))
    assert "right_edit,1,0/1 0.000[0.000-0.793],1/1 1.000[0.207-1.000]" in text
    assert "wrong,1,1/1" in text
    assert "gertie_pooled: film_a 0.300 frames=9 film_images=1 clip_images=1" in text


# --- the flag ---


def flagged(picture=0.0, heard=0.0, named=True, **kwargs):
    return rep.Flagged(data(**kwargs), picture, heard, named)


def test_raised_needs_either_channel():
    f = flagged(picture=4, heard=2 * rep.TODAY.audio)
    assert rep.raised(f, 4, None) and not rep.raised(f, 5, None)
    assert rep.raised(f, None, 2.0) and not rep.raised(f, None, 3.0)
    assert rep.raised(f, 5, 2.0) and not rep.raised(f, 5, 3.0)


def test_flag_table_counts_both_errors_separately():
    flags = [flagged(6, scenes=ONE), flagged(0, scenes=ONE), flagged(0), flagged(9),
             flagged(0, named=False)]
    named = rep.flag_table("t", flags, only_named=True)
    everyone = rep.flag_table("t", flags, only_named=False)
    assert named[1].startswith("  picture>=2,1/2 ") and ",1/2 " in named[1]
    assert everyone[1].startswith("  picture>=2,1/2 ") and ",2/3 " in everyone[1]


def test_sound_rows_count_only_clips_with_their_own_sound():
    flags = [flagged(heard=1.0, audio=mm.ORIGINAL, hashes=5), flagged(), flagged(audio=mm.REPLACED,
                                                                               hashes=5)]
    row, = [r for r in rep.flag_table("t", flags, True) if r.startswith("  sound>=1x")]
    assert row == "  sound>=1x,0/0 n/a,0/1 0.000[0.000-0.793]"


# --- what a user sees ---


def test_user_rows_compare_the_three_matchers():
    lines = [line(support=20), line(start=294.0, support=10, at=(6.0, 9.0))]
    d = data(picture=lines, today=fused(start=294.0))
    limits = fusion.Thresholds(0.002, 0.075, 0.5)
    today, now, strict, portrait = rep.user_rows("p,m", [d], limits, 2, 1.0)
    assert portrait.split(",")[2] == "portrait_pooled_todays"
    assert portrait.split(",")[3:] == now.split(",")[3:]
    order = list(mp.OUTCOMES)
    cells = [[c.split()[0] for c in row.split(",")[4:]] for row in (today, now, strict)]
    assert cells[0][order.index(mp.MISLEADING)] == "1/1"
    assert cells[1][order.index(mp.SEVERAL)] == "1/1"
    assert cells[2][order.index(mp.NO_MATCH)] == "1/1"


def test_two_films_both_clear():
    films = (mm.Scene("film_a", 100.0, 0, 6), mm.Scene("film_b", 50.0, 6, 12))
    d = data(picture=[line(support=30), line("film_b", support=25)])
    d = replace(d, clip=replace(d.clip, kind=mm.TWO_FILMS, scenes=films))
    assert rep.films_found(d, rep.TODAY) == {"film_a", "film_b"}
    assert rep.second_film_share(d) == pytest.approx(0.25 / 0.225)


def test_proposed_rule_flags_a_second_film():
    films = (mm.Scene("film_a", 100.0, 0, 6), mm.Scene("film_b", 50.0, 6, 12))
    d = data(picture=[line(support=30), line("film_b", support=25)])
    d = replace(d, clip=replace(d.clip, kind=mm.TWO_FILMS, scenes=films))
    assert rep.proposed_outcome(d, rep.TODAY, 2, 1.0) == mp.SEVERAL
    strict = replace(rep.TODAY, portrait=0.28)
    assert rep.proposed_outcome(d, strict, 2, 1.0) == mp.RIGHT_TIME      # film_b too weak


def test_proposed_rule_pools_no_sound():
    weak = [sound(2), replace(sound(2, start=300.0, at=(6.0, 9.0)), round_no=2)]
    d = data(heard=weak, hashes=1000)
    assert mp.pooled_answer(d, rep.TODAY).fused.accepted                 # 0.004 pooled
    assert rep.proposed_outcome(d, rep.TODAY, 2, 1.0) == mp.NO_MATCH     # 0.002 alone


# --- the check against the saved run ---


def record(**changes):
    out = {"video_film": "film_a", "video_start_s": "100.0", "video_confidence": "0.2",
           "video_other_films": "0.100000", "audio_a_confidence": "0.004",
           "audio_a_query_hashes": "1000"}
    return out | changes


def test_first_line_check():
    d = data(picture=[line()], heard=[sound(4)])
    assert rep.picture_agrees(d, record()) and rep.sound_agrees(d, record())
    assert not rep.picture_agrees(d, record(video_film="film_b"))
    assert not rep.picture_agrees(d, record(video_confidence="0.22"))
    exact = data(picture=[line(start=99.99951)])       # saved as 100.000
    assert rep.picture_agrees(exact, record(video_start_s="100.000"))
    assert not rep.picture_agrees(exact, record(video_start_s="100.001"))
    assert not rep.sound_agrees(d, record(audio_a_query_hashes="999"))


def test_a_clip_without_lines_agrees_with_a_one_frame_answer():
    assert rep.picture_agrees(data(), record(video_confidence="0.02"))
    assert not rep.picture_agrees(data(), record(video_confidence="0.2"))


def test_parts_are_joined_and_must_be_complete(tmp_path):
    clips, stems = [], []
    for name in "ab":
        made = data(name, picture=[line()]).clip
        path, stem = made.path.as_posix(), str(tmp_path / name)
        clips.append(made)
        stems.append(stem)
        row = replace(data().row, path=path, film="film_a", start_s=100.0, branch="agree")
        ms.write_rows(Path(stem + ms.CLIPS_SUFFIX), ms.ClipRow, [row])
        ms.write_rows(Path(stem + ms.LINES_SUFFIX), ms.LineRow, [line(path=path)])
        ms.write_rows(Path(stem + ms.FILMS_SUFFIX), ms.FilmRow, [])
    found = rep.load(stems, clips, None)
    assert [d.clip for d in found] == clips and found[0].today.film == "film_a"
    with pytest.raises(ValueError, match="1 of 2 clips measured, 0 twice"):
        rep.load(stems[:1], clips, None)
    with pytest.raises(ValueError, match="2 of 2 clips measured, 1 twice"):
        rep.load([*stems, stems[0]], clips, None)
