"""scripts/check_realworld_set.py: technical checks, plan adherence, freezing."""

import csv
import hashlib
import importlib.util
import math
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from import_ban import SCRIPTS, assert_never_reaches_matcher
from sceneit.manifest import MANIFEST_COLUMNS

_spec = importlib.util.spec_from_file_location("check_realworld_set",
                                               SCRIPTS / "check_realworld_set.py")
ck = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ck)
rp = ck.rp

SOURCE = ck.SourceInfo(True, ((640, 480),), [(30.0, 90.0), (120.0, 200.0)],
                       [(0.0, 90.0), (120.0, 200.0)])
PORTRAIT = ck.ClipInfo(12.0, (1080, 1920), 30.0, 5, -3.0)
LANDSCAPE = replace(PORTRAIT, size=(1920, 1080))


def make_row(recipe="R1", film="one_week", **changes):
    spec = rp.RECIPES[recipe]
    row = ck.Row(Path(f"data/realworld/clips/{film}_{recipe}.mp4"), film, 40.0, recipe,
                 film in rp.INDEXED_FILMS, "realworld", recipe,
                 0.8 if recipe == "R6" else 1.0, spec.orientation, spec.audio,
                 "dark" if spec.by_hand else "normal")
    return replace(row, **changes)


def all_rows():
    return [make_row(recipe, film) for group in rp.GROUPS
            for recipe, film in rp.assign_files(group, 1234).items()]


def plan_of(rows):
    return [rp.PlanRow(r.film_id, r.recipe, r.orientation, r.audio, 10.0, r.speed, 10.0,
                       None if rp.RECIPES[r.recipe].by_hand else r.true_start_s,
                       r.in_catalogue, "") for r in rows]


def test_never_reaches_the_matcher():
    assert_never_reaches_matcher("check_realworld_set.py")


# --- manifest reader ---


def write_manifest(path, rows, header=ck.REALWORLD_COLUMNS):
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for r in rows:
            writer.writerow([r.path, r.film_id, r.true_start_s, r.distortion_type,
                             str(r.in_catalogue).lower(), r.split, "unverified", r.recipe,
                             r.speed, r.orientation, r.audio, r.content, ""])


def test_columns_are_the_manifest_ones_then_the_extra_ones():
    assert ck.REALWORLD_COLUMNS == MANIFEST_COLUMNS + (
        "recipe", "speed", "orientation", "audio", "content", "notes")
    assert len(ck.REALWORLD_COLUMNS) == 13


def test_manifest_round_trip(tmp_path):
    path, rows = tmp_path / "m.csv", all_rows()
    write_manifest(path, rows)
    assert ck.load_realworld_manifest(path) == rows


def test_manifest_refuses_other_columns(tmp_path):
    path = tmp_path / "m.csv"
    for header in (MANIFEST_COLUMNS, ck.REALWORLD_COLUMNS[::-1], ck.REALWORLD_COLUMNS + ("x",)):
        write_manifest(path, [], header)
        with pytest.raises(AssertionError, match="manifest columns"):
            ck.load_realworld_manifest(path)


@pytest.mark.parametrize("changes", [{"true_start_s": "soon"}, {"speed": "fast"},
                                     {"true_start_s": "nan"}, {"speed": 0}])
def test_manifest_refuses_bad_numbers(tmp_path, changes):
    path = tmp_path / "m.csv"
    write_manifest(path, [make_row(**changes)])
    with pytest.raises((ValueError, AssertionError)):
        ck.load_realworld_manifest(path)


def test_blank_start_is_read_as_not_filled_in(tmp_path):
    path = tmp_path / "m.csv"
    write_manifest(path, [make_row(true_start_s=None)])
    assert ck.load_realworld_manifest(path)[0].true_start_s is None


# --- rows ---


def test_blank_start_names_the_row_and_the_fix():
    row = make_row("R2", true_start_s=None)
    assert ck.row_errors(row, True) == [
        "one_week_R2.mp4: true_start_seconds is blank; fill in the film time, in seconds, "
        "of the clip's first frame"]


def test_blank_content_names_the_row_and_the_allowed_tags():
    assert ck.content_errors(make_row("R8", content="")) == [
        "one_week_R8.mp4: content is blank; fill in one of title_card, held_still, dark, plain"]
    assert ck.content_errors(make_row("R1", content="")) == [
        "one_week_R1.mp4: content is blank; fill in one of title_card, held_still, dark, "
        "plain, normal"]


def test_checks_that_need_a_start_skip_blank_rows():
    row = make_row("R1", true_start_s=None)
    assert ck.plan_errors([row], plan_of([make_row("R1")])) == []
    assert ck.source_span_errors(row, PORTRAIT, SOURCE) == []
    assert ck.overlap_errors([row, make_row("R3")], {
        row.path: PORTRAIT, make_row("R3").path: PORTRAIT}) == []


@pytest.mark.parametrize("recipe", list(rp.RECIPES))
def test_row_that_fits_its_recipe(recipe):
    assert ck.row_errors(make_row(recipe), True) == []


@pytest.mark.parametrize("changes", [
    {"distortion_type": "R2"}, {"split": "dev"}, {"in_catalogue": False},
    {"orientation": "landscape"}, {"audio": "muted"}, {"speed": 0.8}])
def test_row_that_does_not_fit(changes):
    assert len(ck.row_errors(make_row("R1", **changes), True)) == 1


def test_r6_speed_must_be_a_listed_one():
    assert ck.row_errors(make_row("R6", speed=1.5), True) == []
    assert ck.row_errors(make_row("R6", speed=1.25), True)
    assert ck.row_errors(make_row("R6", speed=1.0), True)


def test_audio_none_only_for_a_source_without_audio():
    assert ck.row_errors(make_row("R1", audio="none"), False) == []
    assert ck.row_errors(make_row("R1", audio="none"), True)
    assert ck.row_errors(make_row("R1", audio="original"), False)
    assert ck.row_errors(make_row("R2", audio="none"), False)  # R2 stays muted


def test_content_tag_is_required_and_known():
    assert ck.content_errors(make_row(content=""))
    assert ck.content_errors(make_row(content="sunny"))
    for content in ck.CONTENT:
        assert ck.content_errors(make_row("R1", content=content)) == []


@pytest.mark.parametrize("recipe", ["R2", "R8"])
def test_hand_picked_rows_need_hard_content(recipe):
    assert ck.content_errors(make_row(recipe, content="normal"))
    for content in ("title_card", "held_still", "dark", "plain"):
        assert ck.content_errors(make_row(recipe, content=content)) == []


def test_counts():
    rows = all_rows()
    assert ck.count_errors(rows) == []
    errors = ck.count_errors(rows[1:])
    assert any("71 rows, expected 72" in e for e in errors)
    assert any("0 clips, expected 1" in e for e in errors)
    errors = ck.count_errors(rows + rows[:1])
    assert any("listed 2 times" in e for e in errors)


def test_unknown_film_and_recipe():
    assert ck.unknown_errors([make_row()]) == []
    assert ck.unknown_errors([make_row(film_id="jaws")])
    assert ck.unknown_errors([make_row(recipe="R1", distortion_type="R1"), ]) == []
    assert ck.unknown_errors([replace(make_row(), recipe="R9")])


# --- plan adherence ---


def test_rows_that_follow_the_plan():
    rows = all_rows()
    assert ck.plan_errors(rows, plan_of(rows)) == []


def test_start_may_move_one_second_on_seeded_rows_only():
    row = make_row("R1")
    plan = plan_of([row])
    assert ck.plan_errors([replace(row, true_start_s=41.0)], plan) == []
    assert ck.plan_errors([replace(row, true_start_s=39.0)], plan) == []
    assert ck.plan_errors([replace(row, true_start_s=41.01)], plan)
    by_hand = make_row("R2")
    assert ck.plan_errors([replace(by_hand, true_start_s=800.0)], plan_of([by_hand])) == []


def test_speed_episode_and_recipe_must_match_the_plan():
    row = make_row("R6")
    assert ck.plan_errors([replace(row, speed=0.9)], plan_of([row]))
    felix = make_row("R1", "felix_cat_in_the_swim")
    other = replace(felix, film_id="felix_cat_lends_a_hand")
    assert any("plan has felix_cat_in_the_swim" in e
               for e in ck.plan_errors([other], plan_of([felix])))
    errors = ck.plan_errors([replace(row, recipe="R7")], plan_of([row]))
    assert len(errors) == 2  # R6 missing, R7 not planned


# --- clips ---


@pytest.mark.parametrize("recipe,seconds,fits", [
    ("R1", 8.0, True), ("R1", 30.05, True), ("R1", 7.8, False), ("R1", 30.2, False),
    ("R2", 20.0, True), ("R2", 25.0, False),
    ("R8", 3.0, True), ("R8", 5.05, True), ("R8", 5.2, False), ("R8", 2.8, False)])
def test_duration(recipe, seconds, fits):
    info = replace(PORTRAIT, duration_s=seconds)
    assert (ck.duration_errors(make_row(recipe), info) == []) is fits


@pytest.mark.parametrize("speed,seconds,fits", [
    (1.5, 6.67, True), (0.8, 12.5, True), (1.5, 10.0, False), (0.8, 9.0, False)])
def test_r6_duration_is_judged_in_source_seconds(speed, seconds, fits):
    info = replace(LANDSCAPE, duration_s=seconds)
    assert (ck.duration_errors(make_row("R6", speed=speed), info) == []) is fits


@pytest.mark.parametrize("size,fits", [
    ((1920, 1080), True), ((640, 480), True), ((642, 480), True), ((1280, 720), False),
    ((1080, 1920), False)])
def test_landscape_size(size, fits):
    errors = ck.picture_errors(make_row("R5"), replace(PORTRAIT, size=size), SOURCE)
    assert (errors == []) is fits


def test_source_larger_than_the_export_size_is_not_allowed():
    assert ck.allowed_sizes("landscape", ((3840, 2160),)) == [(1920, 1080)]


def test_portrait_size_is_exact():
    assert ck.picture_errors(make_row("R1"), PORTRAIT, SOURCE) == []
    assert ck.picture_errors(make_row("R1"), replace(PORTRAIT, size=(720, 1280)), SOURCE)
    assert ck.picture_errors(make_row("R1"), LANDSCAPE, SOURCE)


def test_frame_rate_and_decoding():
    row = make_row("R1")
    assert ck.picture_errors(row, replace(PORTRAIT, fps=30000 / 1001), SOURCE) == []
    assert ck.picture_errors(row, replace(PORTRAIT, fps=25.0), SOURCE)
    assert ck.picture_errors(row, replace(PORTRAIT, frames_decoded=4), SOURCE)


@pytest.mark.parametrize("audio,peak,fits", [
    ("muted", None, True), ("muted", -math.inf, True), ("muted", -60.0, False),
    ("none", None, True), ("none", -math.inf, True), ("none", -60.0, False),
    ("original", -3.0, True), ("original", None, False), ("original", -math.inf, False),
    ("replaced", -3.0, True), ("replaced", None, False), ("replaced", -math.inf, False)])
def test_audio(audio, peak, fits):
    errors = ck.audio_errors(make_row(audio=audio), replace(PORTRAIT, peak_dbfs=peak))
    assert (errors == []) is fits


def test_positive_source_span_must_be_free():
    row = make_row(true_start_s=78.0)
    assert ck.source_span_errors(row, PORTRAIT, SOURCE) == []  # 78-90
    assert ck.source_span_errors(replace(row, true_start_s=79.0), PORTRAIT, SOURCE)
    fast = replace(row, speed=1.5)                             # 78-96 of the film
    assert ck.source_span_errors(fast, PORTRAIT, SOURCE)


def test_opening_is_for_title_cards_only():
    row = make_row("R2", true_start_s=5.0)
    assert ck.source_span_errors(row, PORTRAIT, SOURCE)
    assert ck.source_span_errors(replace(row, content="title_card"), PORTRAIT, SOURCE) == []


def test_negatives_have_no_free_span_check():
    assert ck.source_span_errors(make_row("R1", "nosferatu", true_start_s=1.0),
                                 PORTRAIT, SOURCE) == []


def overlap(rows, seconds=10.0):
    return ck.overlap_errors(rows, {r.path: replace(PORTRAIT, duration_s=seconds) for r in rows})


@pytest.mark.parametrize("film", ["one_week", "nosferatu"])
def test_clips_of_one_film_must_not_overlap(film):
    first, second = make_row("R1", film), make_row("R3", film)
    assert overlap([first, replace(second, true_start_s=50.0)]) == []
    assert len(overlap([first, replace(second, true_start_s=49.9)])) == 1


def test_overlap_uses_source_time_and_sees_past_the_neighbour():
    rows = [make_row("R6", speed=1.5), make_row("R1", true_start_s=52.0)]
    assert len(overlap(rows)) == 1  # 10 s at 1.5x covers 40-55
    long, short, late = (make_row("R1"), make_row("R8", true_start_s=42.0),
                         make_row("R3", true_start_s=60.0))
    infos = {long.path: replace(PORTRAIT, duration_s=30.0), short.path: replace(PORTRAIT, duration_s=4.0),
             late.path: PORTRAIT}
    assert len(ck.overlap_errors([long, short, late], infos)) == 2


def test_different_episodes_never_overlap():
    assert overlap([make_row("R1", "felix_cat_in_the_swim"),
                    make_row("R3", "felix_cat_lends_a_hand")]) == []


def test_four_long_clips_are_needed():
    infos = {Path(str(i)): replace(PORTRAIT, duration_s=20.0 + i) for i in range(4)}
    assert ck.long_clip_errors(infos) == []
    infos.popitem()
    assert ck.long_clip_errors(infos) == ["3 clips of 20-30 s, expected at least 4"]


# --- ffprobe, on small generated clips ---


def make_clip(path, audio=None, size="108x192"):
    command = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={size}:r=30:d=1"]
    if audio:
        command += ["-f", "lavfi", "-i", audio, "-c:a", "aac", "-t", "1"]
    subprocess.run(command + ["-pix_fmt", "yuv420p", str(path)], check=True)
    return path


@pytest.mark.parametrize("audio,check", [
    (None, lambda peak: peak is None),
    ("anullsrc=r=44100", lambda peak: peak < ck.SILENCE_DBFS),
    ("sine=r=44100", lambda peak: peak > -30.0)])
def test_probe_clip(tmp_path, audio, check):
    info = ck.probe_clip(make_clip(tmp_path / "c.mp4", audio))
    assert info.size == (108, 192) and info.fps == 30.0 and info.frames_decoded == 5
    assert info.duration_s == pytest.approx(1.0, abs=ck.DURATION_TOLERANCE_S)
    assert check(info.peak_dbfs)


def test_probe_all_reports_unreadable_misplaced_and_badly_named(tmp_path):
    (tmp_path / "broken.mp4").write_text("not a video")
    make_clip(tmp_path / "ok.mp4")
    rows = [make_row(path=p) for p in (tmp_path / "broken.mp4", tmp_path / "ok.mp4",
                                       tmp_path / "gone.mp4", tmp_path / "a b.mp4",
                                       tmp_path / "sub" / "c.mp4")]
    infos, errors = ck.probe_all(rows, tmp_path)
    assert list(infos) == [tmp_path / "ok.mp4"] and len(errors) == 4


def test_source_sizes_include_the_display_size(monkeypatch):
    monkeypatch.setattr(ck.media, "video_size", lambda path: (640, 480))
    for sar, sizes in (("11:10", ((640, 480), (704, 480))), ("1:1", ((640, 480),)),
                       ("N/A", ((640, 480),)), ("0:1", ((640, 480),))):
        monkeypatch.setattr(ck, "_ffprobe", lambda args, sar=sar: sar + "\n")
        assert ck.source_sizes(Path("f")) == sizes


def test_unlisted_files_are_reported(tmp_path):
    (tmp_path / "extra.mp4").write_text("x")
    (tmp_path / ".DS_Store").write_text("x")
    assert len(ck.unlisted_errors([], tmp_path)) == 1
    assert ck.unlisted_errors([make_row(path=tmp_path / "extra.mp4")], tmp_path) == []
    assert ck.unlisted_errors([], tmp_path / "gone") == []


# --- the command ---


@pytest.fixture
def ready_set(tmp_path, monkeypatch):
    """A complete set that passes: 72 small files, with ffprobe faked."""
    clips = tmp_path / "clips"
    clips.mkdir()
    rows = []
    for i, row in enumerate(all_rows()):
        path = clips / row.path.name
        path.write_bytes(str(i).encode())
        audio = rp.planned_audio(row.recipe, row.film_id != "the_immigrant")
        rows.append(replace(row, path=path, audio=audio, true_start_s=40.0 + 50 * int(row.recipe[1])))
    by_path = {r.path: r for r in rows}

    def fake_probe(path):
        row = by_path[path]
        seconds = {"R1": 25.0, "R6": 12.5, "R8": 4.0}.get(row.recipe, 10.0)
        size = rp.EXPORT_SIZES[row.orientation]
        return ck.ClipInfo(seconds, size, 30.0, 5,
                           -3.0 if row.audio in ("original", "replaced") else None)

    monkeypatch.setattr(ck, "probe_clip", fake_probe)
    monkeypatch.setattr(ck, "probe_source", lambda film, starts: replace(
        SOURCE, has_audio=film != "the_immigrant", spans=[(30.0, 900.0)]))
    monkeypatch.setattr(rp, "segment_starts_by_film", lambda: {})
    write_manifest(tmp_path / "manifest.csv", rows)
    rp.write_plan(plan_of(rows), tmp_path / "plan.csv")
    args = ["--manifest", str(tmp_path / "manifest.csv"), "--plan", str(tmp_path / "plan.csv"),
            "--clips", str(clips), "--checksums", str(tmp_path / "sums.txt")]
    return tmp_path, rows, args


def test_a_good_set_passes_and_writes_nothing_without_freeze(ready_set, capsys):
    folder, _, args = ready_set
    assert ck.main(args) == 0
    out = capsys.readouterr().out
    for text in ("rows: 72 (expected 72)", "long_clips: 9", "counts[9]{group,n,recipes}:",
                 "content[5]{category,n}:", "checks: all passed", "help[1]:"):
        assert text in out
    assert not (folder / "sums.txt").exists()


def test_freeze_writes_sorted_checksums_with_the_plan(ready_set):
    folder, rows, args = ready_set
    assert ck.main(args + ["--freeze"]) == 0
    lines = (folder / "sums.txt").read_text().splitlines()
    paths = [line.split("  ")[1] for line in lines]
    assert len(lines) == 74 and paths == sorted(paths)
    assert (folder / "plan.csv").as_posix() in paths
    assert (folder / "manifest.csv").as_posix() in paths
    for line in lines:
        digest, path = line.split("  ")
        assert digest == hashlib.sha256(Path(path).read_bytes()).hexdigest()


def test_freeze_is_refused_when_a_check_fails(ready_set, capsys):
    folder, rows, args = ready_set
    rows[0].path.unlink()
    assert ck.main(args + ["--freeze"]) == 1
    out = capsys.readouterr().out
    assert "file not found" in out and "errors: " in out and "help[1]:" in out
    assert not (folder / "sums.txt").exists()


def test_freeze_is_refused_when_the_start_left_the_plan(ready_set, capsys):
    folder, rows, args = ready_set
    write_manifest(folder / "manifest.csv",
                   [replace(rows[0], true_start_s=rows[0].true_start_s + 1.5)] + rows[1:])
    assert ck.main(args + ["--freeze"]) == 1
    assert "plan has" in capsys.readouterr().out
    assert not (folder / "sums.txt").exists()


def test_every_blank_is_listed_and_stops_the_freeze(ready_set, capsys):
    folder, rows, args = ready_set
    write_manifest(folder / "manifest.csv", [
        replace(r, content="", true_start_s=None if r.recipe in ("R2", "R8") else r.true_start_s)
        for r in rows])
    assert ck.main(args + ["--freeze"]) == 1
    out = capsys.readouterr().out
    assert out.count("true_start_seconds is blank") == 18
    assert out.count("content is blank") == 72
    assert "errors: 90\n" in out
    assert not (folder / "sums.txt").exists()


def test_frozen_set_cannot_be_frozen_again(ready_set, capsys):
    folder, _, args = ready_set
    (folder / "sums.txt").write_text("frozen")
    assert ck.main(args + ["--freeze"]) == 1
    assert "already frozen" in capsys.readouterr().out
    assert (folder / "sums.txt").read_text() == "frozen"


def test_missing_files_and_wrong_columns_are_errors(ready_set, capsys):
    folder, _, args = ready_set
    (folder / "manifest.csv").write_text("a,b\n")
    assert ck.main(args) == 1
    assert capsys.readouterr().out.startswith("error: manifest columns")
    (folder / "plan.csv").unlink()
    assert ck.main(args) == 1
    assert capsys.readouterr().out.startswith("error: ")


def test_empty_manifest_is_explicit(ready_set, capsys):
    folder, _, args = ready_set
    write_manifest(folder / "manifest.csv", [])
    assert ck.main(args) == 1
    out = capsys.readouterr().out
    assert "rows: 0 (expected 72)" in out and "error: 0 rows, expected 72" in out


def test_unknown_flag_exits_2():
    with pytest.raises(SystemExit) as exc:
        ck.main(["--nope"])
    assert exc.value.code == 2
