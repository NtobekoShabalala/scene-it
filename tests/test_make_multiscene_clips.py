"""scripts/make_multiscene_clips.py: the design, the seeded scenes and the ffmpeg cut."""

import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_multiscene_clips as mk  # noqa: E402

from sceneit import media  # noqa: E402
from sceneit.ingest import film_duration  # noqa: E402

mm, rp, mr = mk.mm, mk.rp, mk.mr
WIDE = {f: [(30.0, 500.0)] for f in (*mk.INDEXED_FILMS, *mk.DEV_NEGATIVES)}
NARROW = [(30.0, 35.0), (253.2, 281.3)]   # what the_skeleton_dance has left
_SKIP_FFMPEG = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def spec(films=("one_week",) * 3, shuffled=False, orientation=mm.PORTRAIT, audio=mm.MUTED):
    layout = str(len(films)) if len(set(films)) == 1 else "2+2"
    kind = mm.ONE_FILM if len(set(films)) == 1 else mm.TWO_FILMS
    return mk.Spec(kind, layout, films, orientation, audio, shuffled)


# --- the design ---


def test_design_counts():
    specs = mk.clip_specs()
    assert Counter(s.kind for s in specs) == {mm.ONE_FILM: 210, mm.TWO_FILMS: 42, mm.NEGATIVE: 96}
    one = Counter(len(s.films) for s in specs if s.kind == mm.ONE_FILM)
    assert one == {n: 42 for n in mk.SCENE_COUNTS}


def test_negatives_are_dev_only():
    assert set(mk.DEV_NEGATIVES) == {"caminandes_llamigos", "gertie_the_dinosaur",
                                     "night_of_the_living_dead", "mclintock"}


@pytest.mark.parametrize("kind,clips", [(mm.ONE_FILM, 168), (mm.TWO_FILMS, 28), (mm.NEGATIVE, 96)])
def test_half_of_each_multi_scene_group_is_shuffled(kind, clips):
    multi = [s for s in mk.clip_specs() if s.kind == kind and len(s.films) > len(set(s.films))]
    assert len(multi) == clips and sum(s.shuffled for s in multi) == clips // 2
    for part in (lambda s: s.orientation, lambda s: s.audio, lambda s: len(s.films)):
        for value in {part(s) for s in multi}:
            group = [s.shuffled for s in multi if part(s) == value]
            assert abs(sum(group) - len(group) / 2) <= 2, (kind, value)


def test_two_film_clips_use_every_film_and_sound_evenly():
    specs = mk.two_film_specs()
    assert Counter(s.audio for s in specs) == {sound: 14 for sound in mk.SOUNDS}
    assert Counter(f for s in specs for f in set(s.films)) == {f: 12 for f in mk.INDEXED_FILMS}
    assert all(len(set(s.films)) == 2 for s in specs)


# --- footage ---


def test_allowed_spans_keep_clear_of_taken_footage():
    spans = mk.allowed_spans(200.0, [(100.0, 110.0)])
    assert spans == [(30.0, 90.0), (120.0, 200.0)]


def test_too_close_catches_a_scene_near_taken_footage():
    taken = {"one_week": [(100.0, 110.0)]}
    near, clear = mm.Scene("one_week", 85.0, 0, 6.0), mm.Scene("one_week", 120.0, 0, 5.0)
    other = mm.Scene("the_immigrant", 100.0, 0, 5.0)
    assert mk.too_close([near, clear, other], taken) == [near]


# --- seeded scenes ---


@pytest.mark.parametrize("count", mk.SCENE_COUNTS)
def test_lengths_fill_a_10_to_15_s_clip(count):
    for seed in range(50):
        lengths = mk.draw_lengths(np.random.default_rng(seed), count)
        assert len(lengths) == count and min(lengths) >= mk.MIN_SCENE_S
        assert 10.0 - 1e-9 <= sum(lengths) <= 15.0 + 1e-9


@pytest.mark.parametrize("shuffled", [False, True])
@pytest.mark.parametrize("films", [("one_week",) * 6, ("one_week", "the_immigrant") * 2])
def test_scenes_follow_the_rules(films, shuffled):
    for seed in range(20):
        scenes = mk.draw_scenes(spec(films, shuffled), WIDE, seed)
        assert tuple(s.film_id for s in scenes) == films
        assert mm.scene_order(scenes) == (mm.SHUFFLED if shuffled else mm.FILM_ORDER)
        assert scenes[0].clip_from_s == 0
        assert all(a.clip_to_s == b.clip_from_s for a, b in zip(scenes, scenes[1:]))
        assert mk.own_offsets(list(scenes))
        for film in set(films):
            mine = sorted((s.film_start_s, s.film_end_s) for s in scenes if s.film_id == film)
            assert all(b[0] - a[1] > mk.MIN_SCENE_GAP_S for a, b in zip(mine, mine[1:]))


def test_six_scenes_fit_the_shortest_film():
    spans = {"the_skeleton_dance": NARROW}
    scenes = mk.draw_scenes(spec(("the_skeleton_dance",) * 6), spans, 1234)
    assert all(rp.inside_a_span(NARROW, s.film_start_s, s.film_end_s) for s in scenes)


def test_same_seed_same_scenes():
    assert mk.draw_scenes(spec(), WIDE, 1234) == mk.draw_scenes(spec(), WIDE, 1234)
    assert mk.draw_scenes(spec(), WIDE, 1234) != mk.draw_scenes(spec(), WIDE, 1235)


def test_shared_offsets_are_refused():
    scenes = [mm.Scene("one_week", 100.0, 0.0, 2.0), mm.Scene("one_week", 105.0, 5.0, 7.0)]
    assert not mk.own_offsets(scenes)
    assert mk.own_offsets([scenes[0], replace(scenes[1], film_id="the_immigrant")])


# --- frames and graphs ---


SIZES = {"one_week": (640, 480), "tears_of_steel": (640, 360), "big_buck_bunny": (1920, 1080),
         "cosmos_laundromat": (1920, 804)}


def clip_of(films, orientation=mm.LANDSCAPE, audio=mm.ORIGINAL):
    scenes = tuple(mm.Scene(f, 50.0 + 20 * i, 2.0 * i, 2.0 * i + 2, 0.5)
                   for i, f in enumerate(films))
    return mm.MultiClip(Path("x.mp4"), mm.TWO_FILMS, "1+1", orientation, audio, None, True, "", "",
                        scenes)


@pytest.mark.parametrize("films,orientation,size", [
    (("one_week",), mm.LANDSCAPE, (640, 480)),
    (("cosmos_laundromat",), mm.LANDSCAPE, (1720, 720)),
    (("big_buck_bunny",), mm.PORTRAIT, (404, 720)),
    (("big_buck_bunny", "tears_of_steel"), mm.LANDSCAPE, (640, 360)),
])
def test_frame_is_never_taller_than_any_film(films, orientation, size):
    assert mk.frame_size(clip_of(films, orientation), SIZES) == size


def test_bars_only_for_another_shape():
    graph = mk.filter_graph(clip_of(("big_buck_bunny", "tears_of_steel")), SIZES,
                            dict.fromkeys(SIZES, True))
    assert ",pad=" not in graph and graph.endswith("concat=n=2:v=1:a=1[v][a]")
    graph = mk.filter_graph(clip_of(("cosmos_laundromat", "one_week"), audio=mm.MUTED), SIZES,
                            dict.fromkeys(SIZES, True))
    assert graph.count(",pad=") == 1 and graph.endswith("concat=n=2:v=1:a=0[v]")


def test_a_silent_film_gets_silence_in_a_mixed_clip():
    has = {"one_week": True, "tears_of_steel": False}
    graph = mk.filter_graph(clip_of(("one_week", "tears_of_steel")), SIZES, has)
    assert graph.count("anullsrc") == 1 and "[0:a:0]" in graph and "[1:a:0]" not in graph


def test_original_sound_of_a_silent_film_is_recorded_as_none():
    asked = spec(audio=mm.ORIGINAL)
    assert mk.real_audio(asked, {"one_week": False}) == mm.NO_AUDIO
    assert mk.real_audio(asked, {"one_week": True}) == mm.ORIGINAL


# --- one real cut ---


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    """Two 12 s films whose brightness steps up by 20 every second."""
    out = {}
    for film, base in (("one_week", 20), ("the_immigrant", 30)):
        path = tmp_path_factory.mktemp("films") / f"{film}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=black:s=160x120:r=25:d=12", "-f", "lavfi", "-i",
                        "sine=frequency=440:d=12", "-vf",
                        f"geq=lum='{base}+16*floor(T)':cb=128:cr=128", "-c:v", "libx264",
                        "-c:a", "aac", str(path)], check=True)
        out[film] = mr.Source(path, (160, 120), 12.0)
    return out


@_SKIP_FFMPEG
@pytest.mark.parametrize("audio", [mm.ORIGINAL, mm.MUTED])
def test_the_cut_shows_the_right_film_seconds(sources, tmp_path, audio):
    scenes = (mm.Scene("one_week", 7.0, 0.0, 1.0), mm.Scene("the_immigrant", 3.0, 1.0, 2.0),
              mm.Scene("one_week", 1.0, 2.0, 3.0))
    clip = replace(clip_of(("one_week",), audio=audio), scenes=scenes)
    out = tmp_path / "clip.mp4"
    mk.make_clip(mk.Job(clip, None), sources, dict.fromkeys(sources, True), out)
    assert film_duration(out) == pytest.approx(3.0, abs=0.05)
    assert media.has_audio(out) == (audio == mm.ORIGINAL)
    frames = [float(f.mean()) for f in media.video_frames(out)]
    got = [np.mean(frames[5 * i + 1:5 * i + 4]) for i in range(3)]
    # Luma to RGB: (Y - 16) × 255 / 219.
    want = [(y - 16) * 255 / 219 for y in (20 + 16 * 7, 30 + 16 * 3, 20 + 16 * 1)]
    assert got == pytest.approx(want, abs=4)


# --- the manifest on disk ---


def test_a_changed_plan_needs_rebuild(tmp_path, monkeypatch):
    monkeypatch.setattr(mm, "MANIFEST_PATH", tmp_path / "manifest.csv")
    mk.write_manifest("one\n", rebuild=False)
    mk.write_manifest("one\n", rebuild=False)
    with pytest.raises(RuntimeError, match="--rebuild"):
        mk.write_manifest("two\n", rebuild=False)
    mk.write_manifest("two\n", rebuild=True)
    assert mm.MANIFEST_PATH.read_text() == "two\n"
