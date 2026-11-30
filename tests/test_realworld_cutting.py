"""scripts/realworld_cutting.py: manifest template, cutting list, timecodes."""

import csv
import importlib.util
from fractions import Fraction

import pytest

from import_ban import SCRIPTS, assert_never_reaches_matcher

_spec = importlib.util.spec_from_file_location("realworld_cutting",
                                               SCRIPTS / "realworld_cutting.py")
cut = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cut)
ck, rp = cut.ck, cut.rp

NTSC, FILM = Fraction(30000, 1001), Fraction(24000, 1001)


def planned(recipe="R1", film="one_week", start=100.0, speed=1.0, audio=None):
    spec = rp.RECIPES[recipe]
    return rp.PlanRow(film, recipe, spec.orientation, audio or spec.audio, 10.0 / speed, speed,
                      10.0, None if spec.by_hand else start, film in rp.INDEXED_FILMS, "")


@pytest.fixture(scope="module")
def plan():
    spans = {film: [(100.0 * i, 100.0 * i + 40.0) for i in range(1, 11)] for film in rp.GROUP_OF}
    return rp.build_plan(spans, {film: film != "the_immigrant" for film in rp.GROUP_OF}, 1234)


@pytest.fixture
def folder(plan, tmp_path, monkeypatch):
    """A folder with a plan, and film files faked."""
    rp.write_plan(plan, tmp_path / "plan.csv")
    monkeypatch.setattr(cut, "raw_film_path", lambda film: cut.Path(f"{film}.mp4"))
    monkeypatch.setattr(ck, "frame_rate", lambda path: Fraction(25))
    return tmp_path


def run(folder, *flags):
    return cut.main(["--plan", str(folder / "plan.csv"), "--out", str(folder / "cuts.csv"),
                     "--manifest", str(folder / "manifest.csv"),
                     "--clips", str(folder / "clips"), *flags])


def test_never_reaches_the_matcher():
    assert_never_reaches_matcher("realworld_cutting.py")


# --- times ---


@pytest.mark.parametrize("seconds,text", [
    (0.0, "00:00:00.000"), (59.9996, "00:01:00.000"), (476.258, "00:07:56.258"),
    (3661.5, "01:01:01.500")])
def test_clock(seconds, text):
    assert cut.clock(seconds) == text


@pytest.mark.parametrize("seconds,fps,text", [
    (0.0, 24, "00:00:00.00"), (1.5, 24, "00:00:01.12"), (1.52, 25, "00:00:01.13"),
    (3661.5, 30, "01:01:01.15"), (0.96, 25, "00:00:00.24"),
    (1.99, 24, "00:00:02.00")])  # the nearest frame is in the next second
def test_whole_rate_timecode(seconds, fps, text):
    assert cut.timecode(seconds, Fraction(fps)) == text


@pytest.mark.parametrize("frame,text", [
    (0, "00:00:00.00"), (1799, "00:00:59.29"), (1800, "00:01:00.02"), (3597, "00:01:59.29"),
    (3598, "00:02:00.02"), (17981, "00:09:59.29"), (17982, "00:10:00.00"),
    (17983, "00:10:00.01"), (17984, "00:10:00.02"), (107892, "01:00:00.00")])
def test_drop_frame_timecode(frame, text):
    assert cut.timecode(float(frame / NTSC), NTSC) == text


def test_drop_frame_follows_the_clock_and_never_repeats_a_label():
    labels = []
    for frame in range(0, 144_000):  # 80 minutes
        label = cut._drop_frame_label(frame)
        labels.append(label)
        assert abs(label / 30 - float(frame / NTSC)) < 0.1
        second, part = divmod(label, 30)
        assert not (second % 60 == 0 and second // 60 % 10 and part < 2)  # dropped labels
    assert len(set(labels)) == len(labels)


def test_23_976_is_non_drop():
    assert cut.timecode(float(1440 / FILM), FILM) == "00:01:00.00"  # 60.06 s of clock time
    assert cut.timecode(300.0, FILM) == "00:04:59.17"


def test_rate_names():
    assert [cut.rate_name(f) for f in (Fraction(24), Fraction(25), NTSC, FILM)] == [
        "24", "25", "29.97 drop-frame", "23.976 non-drop"]


def test_negative_times_are_refused():
    for convert in (cut.clock, lambda s: cut.timecode(s, NTSC)):
        with pytest.raises(AssertionError):
            convert(-0.1)


# --- template ---


def test_template_fills_what_the_plan_knows(folder, plan, capsys):
    assert run(folder, "--template") == 0
    assert "content on 72 rows, true_start_seconds on 18" in capsys.readouterr().out
    with (folder / "manifest.csv").open(newline="") as fh:
        reader = csv.DictReader(fh)
        assert tuple(reader.fieldnames) == ck.REALWORLD_COLUMNS
        records = list(reader)
    assert len(records) == 72 and (folder / "clips").is_dir()
    for record, row in zip(records, plan):
        assert record["path"] == f"data/realworld/clips/{row.film_id}_{row.recipe}.mp4"
        assert record["distortion_type"] == record["recipe"] == row.recipe
        assert (record["film_id"], record["audio"], record["orientation"]) == (
            row.film_id, row.audio, row.orientation)
        assert float(record["speed"]) == row.speed
        assert record["in_catalogue"] == ("true" if row.in_catalogue else "false")
        assert (record["split"], record["licence"]) == ("realworld", "unverified")
        assert record["content"] == record["notes"] == ""
        blank = row.recipe in ("R2", "R8")
        assert record["true_start_seconds"] == ("" if blank else str(row.true_start_seconds))
    assert sum(r["audio"] == "none" for r in records) == 4


def test_template_reads_back_and_follows_the_plan(folder, plan):
    run(folder, "--template")
    rows = ck.load_realworld_manifest(folder / "manifest.csv")
    assert ck.unknown_errors(rows) == ck.count_errors(rows) == ck.plan_errors(rows, plan) == []
    assert all(ck.SAFE_NAME.fullmatch(r.name) for r in rows)
    errors = [e for r in rows for e in ck.row_errors(r, r.film_id != "the_immigrant")]
    assert len(errors) == 90 and all("is blank; fill in" in e for e in errors)


def test_template_never_replaces_a_manifest(folder, capsys):
    (folder / "manifest.csv").write_text("my edits")
    assert run(folder, "--template") == 1
    out = capsys.readouterr().out
    assert out.startswith("error: ") and "already exists" in out and "help[1]:" in out
    assert (folder / "manifest.csv").read_text() == "my edits"
    assert not (folder / "clips").exists()


# --- cutting list ---


def test_every_recipe_and_audio_has_a_line():
    assert set(cut.EDITS) == set(rp.RECIPES)
    assert set(cut.AUDIO_STEPS) == {"original", "muted", "replaced", "none"}


def test_what_to_do():
    assert cut.what_to_do(planned("R1")) == (
        "portrait 9:16 crop with a slow pan (keyframed), keep audio")
    assert cut.what_to_do(planned("R7", audio="none")).endswith("film has no audio: leave silent")
    r6 = cut.what_to_do(planned("R6", speed=0.8))
    assert "change speed to 0.8x" in r6 and "pitch" in r6
    assert "pitch" not in cut.what_to_do(planned("R6", speed=0.8, audio="none"))


@pytest.mark.parametrize("recipe", ["R2", "R8"])
def test_hand_picked_rows_say_what_to_pick_and_have_no_times(recipe):
    row = cut.cutting_row(planned(recipe), "one_week.mp4", Fraction(25))
    assert row.what_to_do.endswith(
        "pick: title card, held-still, dark or plain, inside a free span (see --spans)")
    assert (row.start_clock, row.end_clock, row.start_tc, row.end_tc, row.start_s,
            row.end_s) == ("",) * 6


def test_end_is_in_film_time_whatever_the_speed():
    row = cut.cutting_row(planned("R6", speed=0.8), "one_week.mp4", Fraction(25))
    assert (row.start_s, row.end_s) == ("100.000", "110.000")
    assert (row.start_clock, row.end_clock) == ("00:01:40.000", "00:01:50.000")
    assert (row.start_tc, row.end_tc, row.tc_rate) == ("00:01:40.00", "00:01:50.00", "25")
    assert (row.target_length_s, row.speed) == ("12.5", "0.8")


def test_clock_columns_come_right_after_the_file():
    assert cut.CUT_COLUMNS[:3] == ("file", "start_clock", "end_clock")
    assert cut.CUT_COLUMNS.index("end_clock") < cut.CUT_COLUMNS.index("start_tc")


def test_list_is_printed_as_written_and_can_be_rewritten(folder, plan, capsys):
    assert run(folder) == 0
    out, text = capsys.readouterr().out, (folder / "cuts.csv").read_text()
    lines = text.splitlines()
    assert lines[0] == ",".join(cut.CUT_COLUMNS) and len(lines) == 73
    assert f"cuts[72]{{{lines[0]}}}:" in out
    assert all(f"  {line}\n" in out for line in lines[1:])
    assert "total: 72 clips (18 to pick by hand)" in out and "help[2]:" in out
    records = list(csv.DictReader(lines))
    assert [r["file"] for r in records] == [f"{r.film_id}_{r.recipe}.mp4" for r in plan]
    assert run(folder) == 0
    assert (folder / "cuts.csv").read_text() == text
    assert not (folder / "manifest.csv").exists()


def test_missing_plan_or_film_is_an_error(folder, monkeypatch, capsys):
    def missing(film):
        raise FileNotFoundError(f"No raw film found for {film!r}")
    monkeypatch.setattr(cut, "raw_film_path", missing)
    assert run(folder) == 1
    assert "error: No raw film found" in capsys.readouterr().out
    (folder / "plan.csv").unlink()
    for flags in ((), ("--template",)):
        assert run(folder, *flags) == 1
        assert capsys.readouterr().out.startswith("error: ")


def test_unknown_flag_exits_2():
    with pytest.raises(SystemExit) as exc:
        cut.main(["--nope"])
    assert exc.value.code == 2
