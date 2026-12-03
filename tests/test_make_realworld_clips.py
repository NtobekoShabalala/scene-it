"""scripts/make_realworld_clips.py: seeded edits, filter graphs, music, notes."""

import importlib.util
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from import_ban import SCRIPTS, assert_never_reaches_matcher

_spec = importlib.util.spec_from_file_location("make_realworld_clips",
                                               SCRIPTS / "make_realworld_clips.py")
mk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mk)
ck, rp = mk.ck, mk.rp

SEEDS = range(200)
_SKIP_FFMPEG = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def make_row(recipe="R1", film="one_week", **changes):
    spec = rp.RECIPES[recipe]
    row = ck.Row(Path(f"data/realworld/clips/{film}_{recipe}.mp4"), film, 100.0, recipe,
                 film in rp.INDEXED_FILMS, "realworld", recipe,
                 0.8 if recipe == "R6" else 1.0, spec.orientation, spec.audio, "normal")
    return replace(row, **changes)


def make_job(recipe="R1", size=(640, 480), edit=None, span=10.0, **row_changes):
    row = make_row(recipe, **row_changes)
    edit = edit or mk.choose_edit(recipe, row.audio, np.random.default_rng(1))
    source = mk.Source(Path(f"data/raw/{row.film_id}.mp4"), size, 1000.0)
    return mk.Job(row, source, span, edit)


def edits(recipe, audio=None):
    audio = audio or rp.RECIPES[recipe].audio
    return [mk.choose_edit(recipe, audio, np.random.default_rng(seed)) for seed in SEEDS]


def test_never_reaches_the_matcher():
    assert_never_reaches_matcher("make_realworld_clips.py")


def test_distort_is_banned():
    from import_ban import BANNED
    assert "sceneit.distort" in BANNED


# --- seeded choices ---


@pytest.mark.parametrize("recipe", list(rp.RECIPES))
def test_same_seed_same_edit(recipe):
    first = mk.choose_edit(recipe, rp.RECIPES[recipe].audio, mk.clip_rng("x.mp4", 1234, "e"))
    again = mk.choose_edit(recipe, rp.RECIPES[recipe].audio, mk.clip_rng("x.mp4", 1234, "e"))
    assert first == again


@pytest.mark.parametrize("recipe", list(rp.RECIPES))
def test_seeds_vary_the_edit(recipe):
    assert len(set(edits(recipe))) > 1


def test_crf_stays_in_the_phone_range():
    crfs = {e.crf for recipe in rp.RECIPES for e in edits(recipe)}
    assert crfs == set(range(mk.CRF_RANGE[0], mk.CRF_RANGE[1] + 1))


def test_pan_crosses_enough_of_the_frame_both_ways():
    pans = [e.crop for e in edits("R1")]
    assert {mode for mode, _, _ in pans} == {"pan"}
    assert all(0.0 <= a <= 1.0 and 0.0 <= b <= 1.0 for _, a, b in pans)
    assert all(abs(b - a) >= mk.PAN_EXTENT[0] - 0.001 for _, a, b in pans)
    assert any(b > a for _, a, b in pans) and any(b < a for _, a, b in pans)


@pytest.mark.parametrize("recipe", ["R2", "R3", "R8"])
def test_static_crop_is_centred_or_clearly_off_centre(recipe):
    crops = [e.crop for e in edits(recipe)]
    assert all(a == b for _, a, b in crops)
    assert {mode for mode, _, _ in crops} == {"centre", "off_centre"}
    off = [a for mode, a, _ in crops if mode == "off_centre"]
    assert all(any(lo <= x <= hi for lo, hi in mk.OFF_CENTRE_RANGES) for x in off)
    assert min(off) < mk.CENTRE < max(off)
    assert all(a == mk.CENTRE for mode, a, _ in crops if mode == "centre")


def test_r3_light_filter_may_be_none():
    assert {e.light_filter for e in edits("R3")} == set(mk.LIGHT_FILTERS)


def test_r4_blur_and_r5_grade_come_from_their_sets():
    assert {e.blur_sigma for e in edits("R4")} <= set(range(mk.BLUR_SIGMA[0], mk.BLUR_SIGMA[1] + 1))
    assert {e.grade for e in edits("R5")} == set(mk.GRADES)


def test_r6_pitch_is_chosen_only_when_there_is_audio():
    assert {e.pitch_kept for e in edits("R6", rp.ORIGINAL)} == {True, False}
    assert {e.pitch_kept for e in edits("R6", rp.NO_AUDIO)} == {None}


def test_r7_watermark_sits_on_the_other_edge():
    for e in edits("R7"):
        assert e.caption[0] in mk.CAPTIONS and e.watermark[0] in mk.HANDLES
        assert e.watermark[1].split("_")[0] != e.caption[1]
        for value, bounds in zip(e.mild_eq, (mk.MILD_BRIGHTNESS, mk.MILD_CONTRAST,
                                             mk.MILD_SATURATION)):
            assert bounds[0] <= value <= bounds[1]


def test_recipes_choose_only_their_own_parameters():
    e = edits("R2")[0]
    assert (e.light_filter, e.blur_sigma, e.grade, e.pitch_kept, e.caption, e.music) == (
        None, None, None, None, None, None)


# --- filter graphs ---


def test_even_rounds_to_even_pixels():
    assert [mk.even(x) for x in (269.9, 271.0, 640.0, 0.4)] == [270, 272, 640, 2]


def test_static_crop_is_9_16_at_its_position():
    assert mk.crop_filter((640, 480), ("centre", 0.5, 0.5), 10.0) == "crop=270:480:185:0"
    assert mk.crop_filter((640, 480), ("off_centre", 0.1, 0.1), 10.0) == "crop=270:480:37:0"


def test_pan_moves_from_start_to_end_over_the_clip():
    text = mk.crop_filter((640, 480), ("pan", 1.0, 0.0), 12.6)
    assert text == "crop=270:480:x='370+(-370)*clip(t/12.6,0,1)':y=0"


@pytest.mark.parametrize("recipe", ["R1", "R2", "R3", "R8"])
def test_portrait_crops_fill_1080x1920(recipe):
    graph = mk.video_graph(make_job(recipe, size=(704, 480)))
    assert graph.startswith("[0:v]trim=start=2.000:end=12.000,setpts=PTS-STARTPTS,scale=704:480,setsar=1,crop=270:480")
    assert "scale=1080:1920,setsar=1" in graph and graph.endswith("fps=30,format=yuv420p[v]")
    assert ",," not in graph


def test_r3_light_filter_goes_into_the_graph():
    job = make_job("R3", edit=mk.Edit(crf=23, crop=("centre", 0.5, 0.5), light_filter="warm"))
    assert mk.LIGHT_FILTERS["warm"] in mk.video_graph(job)


def test_r4_puts_the_whole_picture_over_a_blur():
    graph = mk.video_graph(make_job("R4", edit=mk.Edit(crf=23, blur_sigma=31)))
    assert "split=2[back][front]" in graph and "gblur=sigma=31" in graph
    assert "force_original_aspect_ratio=increase" in graph and "crop=1080:1920" in graph
    assert "[front]scale=1080:-2" in graph and "overlay=(W-w)/2:(H-h)/2" in graph


def test_landscape_keeps_a_smaller_source_size():
    assert mk.landscape_frame((640, 480)) == ([], (640, 480))
    assert mk.landscape_frame((1920, 804)) == ([], (1920, 804))


def test_landscape_fits_and_pads_a_larger_source():
    filters, size = mk.landscape_frame((3840, 1600))
    assert size == mk.LANDSCAPE_MAX
    assert filters == ["scale=1920:800", "pad=1920:1080:(ow-iw)/2:(oh-ih)/2"]


def test_output_size_per_orientation():
    assert mk.output_size("R2", (368, 288)) == (1080, 1920)
    assert mk.output_size("R5", (368, 288)) == (368, 288)


def test_r5_grade_goes_into_the_graph():
    job = make_job("R5", edit=mk.Edit(crf=23, grade="sepia"))
    assert mk.video_graph(job) == (f"[0:v]trim=start=2.000:end=12.000,setpts=PTS-STARTPTS,scale=640:480,setsar=1,"
                                   f"{mk.GRADES['sepia']},fps=30,format=yuv420p[v]")


def test_r6_changes_the_picture_speed():
    assert "setpts=PTS/1.5" in mk.video_graph(make_job("R6", speed=1.5))


def test_r6_pitch_kept_uses_atempo():
    job = make_job("R6", edit=mk.Edit(crf=23, pitch_kept=True))
    assert mk.audio_graph(job) == "[0:a:0]atrim=start=2.000:end=12.000,asetpts=PTS-STARTPTS,atempo=0.8[a]"
    assert mk.audio_args(job, 1)[:2] == ["-map", "[a]"]


def test_r6_pitch_not_kept_plays_the_samples_faster():
    job = make_job("R6", edit=mk.Edit(crf=23, pitch_kept=False), speed=1.1)
    assert mk.audio_graph(job) == ("[0:a:0]atrim=start=2.000:end=12.000,asetpts=PTS-STARTPTS,"
                                   "aresample=44100,asetrate=48510,aresample=44100[a]")


def test_no_audio_and_muted_rows_get_no_audio_stream():
    silent = make_job("R6", film="the_immigrant", audio=rp.NO_AUDIO,
                      edit=mk.Edit(crf=23))
    assert mk.audio_graph(silent) == "" and mk.audio_args(silent, 1) == ["-an"]
    assert mk.audio_args(make_job("R2"), 1) == ["-an"]
    assert mk.audio_args(make_job("R8"), 1) == ["-an"]


def test_original_audio_is_cut_like_the_picture():
    job = make_job("R1")
    assert mk.audio_graph(job) == "[0:a:0]atrim=start=2.000:end=12.000,asetpts=PTS-STARTPTS[a]"
    args = mk.audio_args(job, 1)
    assert args[:2] == ["-map", "[a]"] and "aac" in args


@pytest.mark.parametrize("recipe", list(rp.RECIPES))
def test_every_graph_starts_with_the_exact_cut(recipe):
    assert mk.video_graph(make_job(recipe)).startswith("[0:v]trim=start=2.000:end=12.000,setpts=PTS-STARTPTS,")


def test_pre_roll_never_seeks_before_the_film_start():
    job = make_job("R2", true_start_s=0.5, span=3.0)
    assert job.pre_roll_s == 0.5
    assert mk.exact_cut(job) == "trim=start=0.500:end=3.500,setpts=PTS-STARTPTS"
    command = mk.ffmpeg_command(job, Path("out.mp4"))
    assert command[command.index("-ss") + 1] == "0.000"


def test_r7_overlays_the_text_picture():
    job = make_job("R7")
    graph = mk.video_graph(job)
    assert "[base][1:v]overlay=0:0,fps=30" in graph and "eq=brightness=" in graph


def test_command_seeks_early_and_reads_past_the_span():
    job = make_job("R5", edit=mk.Edit(crf=27, grade="night"), span=9.3)
    command = mk.ffmpeg_command(job, Path("out.mp4"))
    first_input = command.index("-i")
    assert command[first_input - 4:first_input + 2] == ["-ss", "98.000", "-t", "12.300", "-i",
                                                       "data/raw/one_week.mp4"]
    assert "trim=start=2.000:end=11.300," in command[command.index("-filter_complex") + 1]
    assert command[command.index("-crf") + 1] == "27" and "libx264" in command


def test_music_is_a_separate_input_mapped_as_the_audio():
    music = mk.Music("nosferatu", 400.0, 9.3, -20.0, -3.0)
    job = replace(make_job("R3", edit=mk.Edit(crf=23, crop=("centre", 0.5, 0.5), music=music)),
                  music_path=Path("data/raw/nosferatu.mp4"))
    command = mk.ffmpeg_command(job, Path("out.mp4"))
    second = [i for i, arg in enumerate(command) if arg == "-i"][1]
    assert command[second - 4:second + 2] == ["-ss", "400.000", "-t", "9.300", "-i",
                                              "data/raw/nosferatu.mp4"]
    assert command[command.index("-map", command.index("[v]")) + 1] == "1:a:0"


# --- music ---


NEGATIVES = [("nosferatu", 400.0, 410.0), ("felix_cat_in_the_swim", 100.0, 120.0)]
ENDS = {film: 600.0 for film in mk.MUSIC_FILMS}


def loud(film, start, length):
    return mk.Level(-20.0, -3.0, 0)


def test_music_films_are_the_negative_films():
    assert set(mk.MUSIC_FILMS) == {f for fs in rp.NEGATIVE_GROUPS.values() for f in fs}
    assert not set(mk.MUSIC_FILMS) & set(rp.INDEXED_FILMS)


def test_music_regions_keep_away_from_negative_clips():
    regions = mk.music_regions(ENDS, NEGATIVES)
    assert regions["nosferatu"] == [(30.0, 390.0), (420.0, 600.0)]
    assert regions["felix_cat_two_lip_time"] == [(30.0, 600.0)]


def test_music_excerpts_avoid_negative_spans_and_the_clips_own_film():
    regions = mk.music_regions(ENDS, NEGATIVES)
    for seed in SEEDS:
        m = mk.choose_music(np.random.default_rng(seed), "nosferatu", 20.0, regions, loud)
        assert m.film_id != "nosferatu"
        for film, start, end in NEGATIVES:
            if film == m.film_id:
                assert (m.start_s + m.length_s <= start - mk.MUSIC_MARGIN_S
                        or m.start_s >= end + mk.MUSIC_MARGIN_S)


def test_music_choice_is_seeded():
    regions = mk.music_regions(ENDS, NEGATIVES)
    picks = [mk.choose_music(np.random.default_rng(7), "x", 12.0, regions, loud) for _ in range(2)]
    assert picks[0] == picks[1]


def test_a_quiet_excerpt_is_drawn_again():
    regions = mk.music_regions(ENDS, NEGATIVES)
    calls = []

    def quiet_first(film, start, length):
        calls.append(start)
        return mk.Level(-60.0, -30.0, 0) if len(calls) == 1 else loud(film, start, length)
    m = mk.choose_music(np.random.default_rng(3), "x", 12.0, regions, quiet_first)
    assert len(calls) == 2 and m.start_s == calls[1]


def test_music_gives_up_after_the_last_try():
    regions = mk.music_regions(ENDS, NEGATIVES)
    with pytest.raises(rp.PlanError, match="music"):
        mk.choose_music(np.random.default_rng(3), "x", 12.0, regions,
                        lambda *_: mk.Level(-20.0, -3.0, 1))


def test_music_check_wants_sound_without_silences():
    assert mk.music_ok(mk.Level(-39.9, -3.0, 0))
    assert not mk.music_ok(mk.Level(-40.1, -3.0, 0))
    assert not mk.music_ok(mk.Level(-20.0, -3.0, 1))


def test_parse_level_reads_the_overall_values():
    stderr = ("[Parsed_silencedetect_0 @ 0x1] silence_start: 0\n"
              "[Parsed_silencedetect_0 @ 0x1] silence_end: 3 | silence_duration: 3\n"
              "[Parsed_astats_1 @ 0x2] Overall\n"
              "[Parsed_astats_1 @ 0x2] Peak level dB: -9.841615\n"
              "[Parsed_astats_1 @ 0x2] RMS level dB: -inf\n")
    level = mk.parse_level(stderr)
    assert level.silences == 1 and level.peak_dbfs == pytest.approx(-9.841615)
    assert level.rms_dbfs == -np.inf


def test_parse_level_refuses_output_without_statistics():
    with pytest.raises(RuntimeError):
        mk.parse_level("nothing here")


def replaced_rows():
    rows = []
    for group, films in rp.GROUPS.items():
        for recipe in ("R2", "R3", "R5"):
            film = films[0]
            rows.append(make_row(recipe, film, true_start_s=200.0 + 50 * len(rows)))
    return rows


def test_plan_jobs_gives_music_only_to_replaced_rows_without_overlap():
    rows = replaced_rows()
    plan = [rp.PlanRow(r.film_id, r.recipe, r.orientation, r.audio, 25.0, 1.0, 25.0,
                       r.true_start_s, r.in_catalogue, "") for r in rows]
    sources = {f: mk.Source(Path(f"{f}.mp4"), (640, 480), 600.0)
               for f in {r.film_id for r in rows} | set(mk.MUSIC_FILMS)}
    jobs = mk.plan_jobs(rows, plan, sources, 1234, loud)
    assert [j.row for j in jobs] == rows
    music = [j.edit.music for j in jobs if j.edit.music]
    assert len(music) == sum(r.audio == rp.REPLACED for r in rows)
    negatives = mk.negative_spans(rows, mk.source_spans(plan))
    for i, m in enumerate(music):
        assert m.length_s == 25.0
        for other in music[i + 1:]:
            if other.film_id == m.film_id:
                assert (other.start_s >= m.start_s + m.length_s
                        or m.start_s >= other.start_s + other.length_s)
        for film, start, end in negatives:
            if film == m.film_id:
                assert (m.start_s + m.length_s <= start - mk.MUSIC_MARGIN_S
                        or m.start_s >= end + mk.MUSIC_MARGIN_S)
    assert all(j.music_path == sources[j.edit.music.film_id].path for j in jobs if j.edit.music)


# --- notes ---


FULL_EDIT = mk.Edit(crf=26, crop=("pan", 0.12, 0.87), light_filter="warm", blur_sigma=31,
                    grade="sepia", pitch_kept=False, caption=("wait for it...", "top"),
                    watermark=("@username", "bottom_right"), mild_eq=(0.021, 1.043, 1.089),
                    music=mk.Music("nosferatu", 1234.5, 12.3, -21.44, -3.06))


def test_notes_hold_every_parameter_in_a_fixed_order():
    assert mk.notes_text(FULL_EDIT, 1234) == (
        "gen v1: seed=1234; crf=26; crop=pan x=0.120->0.870; filter=warm; blur_sigma=31; "
        "grade=sepia; pitch=not_kept; caption=wait for it... (top); "
        "watermark=@username (bottom_right); "
        "mild_eq=brightness 0.021 contrast 1.043 saturation 1.089; "
        "music=nosferatu 1234.500+12.300s rms=-21.4dBFS peak=-3.1dBFS")


def test_static_crop_notes_one_position():
    edit = mk.Edit(crf=23, crop=("off_centre", 0.214, 0.214))
    assert mk.notes_text(edit, 1234) == "gen v1: seed=1234; crf=23; crop=off_centre x=0.214"


def test_texts_cannot_break_the_notes_format():
    for text in mk.CAPTIONS + mk.HANDLES:
        assert mk.PARAM_JOIN.strip() not in text and mk.NOTES_JOIN.strip() not in text


def test_merged_notes_keep_a_hand_note_and_replace_their_own_part():
    hand = "hand-content pick (chat, 2026-11-30): picture statistics + visual check"
    once = mk.merged_notes(hand, "gen v1: seed=1; crf=23")
    assert once == f"{hand} | gen v1: seed=1; crf=23"
    assert mk.merged_notes(once, "gen v1: seed=1; crf=24") == f"{hand} | gen v1: seed=1; crf=24"
    assert mk.merged_notes("", "gen v1: a") == "gen v1: a"
    assert mk.merged_notes("gen v1: old", "gen v1: new") == "gen v1: new"


def manifest_text():
    header = ",".join(ck.REALWORLD_COLUMNS)
    return (f"{header}\n"
            "data/realworld/clips/a_R1.mp4,a,98.100,R1,true,realworld,unverified,R1,1.0,"
            "portrait,original,normal,\n"
            "data/realworld/clips/a_R2.mp4,a,12.000,R2,true,realworld,unverified,R2,1.0,"
            'portrait,muted,dark,"hand, note"\n')


def test_updated_manifest_changes_only_the_notes():
    new = mk.updated_manifest(manifest_text(), {"data/realworld/clips/a_R1.mp4": "gen v1: x",
                                                "data/realworld/clips/a_R2.mp4": "gen v1: y"})
    old_lines, new_lines = manifest_text().splitlines(), new.splitlines()
    assert new_lines[0] == old_lines[0] and "\r" not in new
    assert new_lines[1] == old_lines[1] + "gen v1: x"
    assert new_lines[2] == old_lines[2].replace('"hand, note"', '"hand, note | gen v1: y"')


def test_updated_manifest_refuses_other_rows():
    with pytest.raises(AssertionError):
        mk.updated_manifest(manifest_text(), {"data/realworld/clips/a_R1.mp4": "gen v1: x"})


# --- text overlay, guards ---


def test_text_overlay_draws_caption_and_a_fainter_watermark():
    edit = mk.Edit(crf=23, caption=("watch till the end", "top"),
                   watermark=("@username", "bottom_right"))
    image = mk.text_overlay((640, 480), edit)
    assert image.shape == (480, 640, 4)
    alpha = image[:, :, 3]
    assert alpha[:120].max() == mk.OPAQUE
    assert 0 < alpha[360:, 320:].max() <= mk.WATERMARK_ALPHA
    assert alpha[360:, :200].max() == 0


def test_output_never_goes_into_raw():
    with pytest.raises(AssertionError):
        mk.assert_outside_raw(Path("data/raw/x.mp4"))
    mk.assert_outside_raw(Path("data/realworld/clips/x.mp4"))


# --- every graph runs in ffmpeg (synthetic 3 s source) ---


@pytest.fixture(scope="module")
def synthetic_sources(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sources")
    film, music = folder / "film.mp4", folder / "music.mp4"
    for path, video in ((film, "testsrc=size=640x480:rate=25:duration=3"),
                        (music, "testsrc=size=64x48:rate=25:duration=3")):
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                        video, "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                        "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path)], check=True)
    return film, music


def ffprobe(path, *args):
    return subprocess.run(["ffprobe", "-v", "error", *args, "-of", "default=nw=1", str(path)],
                          capture_output=True, text=True, check=True).stdout


def probe(path):
    """(video size, frame rate and duration; number of audio streams)."""
    video = ffprobe(path, "-select_streams", "v:0", "-show_entries",
                    "stream=width,height,avg_frame_rate,start_time:format=duration")
    audio = ffprobe(path, "-show_entries", "stream=codec_type")
    return dict(line.split("=", 1) for line in video.split()), audio.count("codec_type=audio")


@_SKIP_FFMPEG
@pytest.mark.parametrize("recipe", list(rp.RECIPES))
def test_each_recipe_runs_in_ffmpeg(recipe, synthetic_sources, tmp_path):
    film, music_path = synthetic_sources
    row = make_row(recipe, path=tmp_path / f"film_{recipe}.mp4", true_start_s=0.5)
    edit = mk.choose_edit(recipe, row.audio, np.random.default_rng(5))
    if row.audio == rp.REPLACED:
        edit = replace(edit, music=mk.Music("music", 0.2, 2.0, -20.0, -3.0))
    job = mk.Job(row, mk.Source(film, (640, 480), 3.0), 2.0, edit, music_path)
    mk.make_clip(job, tmp_path)
    fields, audio_streams = probe(row.path)
    assert (int(fields["width"]), int(fields["height"])) == mk.output_size(recipe, (640, 480))
    assert fields["avg_frame_rate"] == "30/1"
    assert float(fields["start_time"]) <= 1 / 30 + 0.001  # the first frame is not late
    assert float(fields["duration"]) == pytest.approx(2.0 / row.speed, abs=0.1)
    assert audio_streams == (row.audio in (rp.ORIGINAL, rp.REPLACED))
    assert not list(tmp_path.glob(".*part*"))
