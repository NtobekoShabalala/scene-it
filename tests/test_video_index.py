"""Band lookup, paired-bin voting and a full index → query round trip."""

import shutil
import subprocess

import pytest

from sceneit import ingest, media, synthetic
from sceneit import video_index as vi
from sceneit.config import DEFAULT_SEED
from sceneit.distort import centred_offset, crop_width_for_height
from sceneit.video_fingerprint import FULL_FRAME_WINDOW

_FFMPEG_MISSING = shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None
_SKIP_FFMPEG = pytest.mark.skipif(_FFMPEG_MISSING, reason="ffmpeg/ffprobe not installed")

STORED_HASH = 0x9E37_79B9_7F4A_7C15  # top bit set: exercises the signed mapping

FILM_SECONDS = 12.0
CLIP_SECONDS = 4.0
CLIP_START_S = 5.0
SHIFTED_START_S = 5.1  # 0.1 s: half a frame at VIDEO_FPS = 5
SPED_UP = 1.15         # a speed between grid points, not the 1.25 the distortions use
SPEED_TOLERANCE = 0.02
ONE_FRAME_S = 1 / media.VIDEO_FPS


def _flip_bits(value, positions):
    for position in positions:
        value ^= 1 << position
    return value


def _bits_in_bands(counts):
    """Bit positions: counts[b] bits flipped inside band b (band 0 = top bits)."""
    positions = []
    for band_no, count in enumerate(counts):
        low = vi.BAND_BITS * (vi.BAND_COUNT - 1 - band_no)
        positions.extend(range(low, low + count))
    return positions


@pytest.fixture
def db(tmp_path):
    conn = vi.open_video_db(tmp_path / "video.db", create=True)
    yield conn
    conn.close()


# --- hash helpers ---------------------------------------------------------------


def test_signed_round_trip_with_top_bit_set():
    signed = vi.to_signed(STORED_HASH)
    assert signed < 0
    assert vi.to_unsigned(signed) == STORED_HASH


def test_bands_reassemble_the_hash():
    value = 0
    for band in vi.bands_of(STORED_HASH):
        value = (value << vi.BAND_BITS) | band
    assert value == STORED_HASH


def test_band_neighbours_count_for_radius_two():
    # 1 + 16 + C(16, 2) = 137 values within 2 bits of a 16-bit value.
    assert len(vi.band_neighbours(0x1234, radius=2)) == 137


def test_band_radius_keeps_no_miss_guarantee():
    assert (vi.BAND_RADIUS + 1) * vi.BAND_COUNT > vi.HAMMING_MAX


# --- band lookup ------------------------------------------------------------------


def test_lookup_finds_hash_at_hamming_max_spread_over_all_bands(db):
    vi._insert_rows(db, [("film", 7, FULL_FRAME_WINDOW, STORED_HASH)])
    query = _flip_bits(STORED_HASH, _bits_in_bands([2, 3, 2, 3]))
    assert vi.find_neighbours(db, query, portrait=False) == {("film", 7)}


def test_lookup_filters_hash_beyond_hamming_max(db):
    vi._insert_rows(db, [("film", 7, FULL_FRAME_WINDOW, STORED_HASH)])
    query = _flip_bits(STORED_HASH, _bits_in_bands([3, 3, 2, 3]))
    assert vi.find_neighbours(db, query, portrait=False) == set()


def test_portrait_query_sees_windows_only(db):
    vi._insert_rows(db, [
        ("film", 1, FULL_FRAME_WINDOW, STORED_HASH),
        ("film", 2, 3, STORED_HASH),
    ])
    assert vi.find_neighbours(db, STORED_HASH, portrait=True) == {("film", 2)}
    assert vi.find_neighbours(db, STORED_HASH, portrait=False) == {("film", 1)}


# --- round trip on a synthetic film -----------------------------------------------


@pytest.fixture(scope="module")
def indexed_film(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("video_round_trip")
    film = synthetic.build_film(0, tmp / "film.mp4", seconds=FILM_SECONDS, seed=DEFAULT_SEED)
    conn = vi.open_video_db(tmp / "video.db", create=True)
    stats = vi.build_film_video_index(conn, "synthetic_0", film)
    yield tmp, film, conn, stats
    conn.close()


def _centre_crop(src, out):
    width, height = media.video_size(src)
    crop_w = crop_width_for_height(height)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
         "-vf", f"crop={crop_w}:{height}:{centred_offset(width, crop_w)}:0", str(out)],
        check=True, capture_output=True,
    )
    return out


@_SKIP_FFMPEG
def test_build_stats_count_every_frame(indexed_film):
    _, _, _, stats = indexed_film
    assert stats.frames == pytest.approx(FILM_SECONDS * media.VIDEO_FPS, abs=1)
    assert stats.hashes > 0


@_SKIP_FFMPEG
@pytest.mark.parametrize("start_s", [CLIP_START_S, SHIFTED_START_S])
def test_round_trip_landscape_clip(indexed_film, start_s):
    tmp, film, conn, _ = indexed_film
    clip = ingest.cut_clip(film, tmp / f"clip_{start_s}.mp4", start_s, CLIP_SECONDS)
    result = vi.query_video_index(conn, clip)
    assert result.film_id == "synthetic_0"
    assert abs(result.start_s - start_s) <= ONE_FRAME_S
    assert result.confidence > vi.VIDEO_CONFIDENCE_THRESHOLD


@_SKIP_FFMPEG
def test_round_trip_portrait_crop_matches_through_windows(indexed_film):
    tmp, film, conn, _ = indexed_film
    clip = ingest.cut_clip(film, tmp / "clip_portrait_src.mp4", CLIP_START_S, CLIP_SECONDS)
    portrait = _centre_crop(clip, tmp / "clip_portrait.mp4")
    result = vi.query_video_index(conn, portrait)
    assert result.film_id == "synthetic_0"
    assert abs(result.start_s - CLIP_START_S) <= ONE_FRAME_S


def _speed_up(src, out, speed):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
         "-vf", f"setpts=PTS/{speed}", "-an", str(out)],
        check=True, capture_output=True,
    )
    return out


@_SKIP_FFMPEG
def test_round_trip_sped_up_clip_recovers_speed_and_start(indexed_film):
    tmp, film, conn, _ = indexed_film
    clip = ingest.cut_clip(film, tmp / "clip_speed_src.mp4", CLIP_START_S, CLIP_SECONDS)
    fast = _speed_up(clip, tmp / "clip_speed.mp4", SPED_UP)
    result = vi.query_video_index(conn, fast)
    assert result.film_id == "synthetic_0"
    assert abs(result.speed - SPED_UP) <= SPEED_TOLERANCE
    assert abs(result.start_s - CLIP_START_S) <= ONE_FRAME_S


# --- window flag in the band index ------------------------------------------------


def test_band_rows_carry_window_flag(db):
    vi._insert_rows(db, [
        ("film", 1, FULL_FRAME_WINDOW, STORED_HASH),
        ("film", 1, 2, STORED_HASH),
    ])
    flags = db.execute(
        "SELECT h.window_no, b.is_window FROM bands b JOIN hashes h ON h.id = b.hash_id"
    ).fetchall()
    assert set(flags) == {(FULL_FRAME_WINDOW, 0), (2, 1)}
    assert len(flags) == 2 * vi.BAND_COUNT


def test_lookup_filters_window_flag_inside_the_band_index(db):
    plan = db.execute(
        "EXPLAIN QUERY PLAN " + vi._lookup_sql(3), (0, 0, 1, 2, 3)
    ).fetchall()
    band_step = next(row[-1] for row in plan if "idx_band" in row[-1])
    assert "is_window=?" in band_step
    assert "band_no=?" in band_step


def test_old_schema_index_is_refused(tmp_path):
    old = tmp_path / "old.db"
    conn = vi.sqlite3.connect(old)
    conn.executescript(
        "CREATE TABLE bands (band_no INTEGER, band_value INTEGER, hash_id INTEGER);"
    )
    conn.close()
    with pytest.raises(RuntimeError, match="old video index schema.*Rebuild"):
        vi.open_video_db(old)


def test_default_video_index_is_the_stride_4_file():
    assert vi.VIDEO_DB_PATH.name == "video_index_stride4.db"


# --- window numbers and exclude_films (step F0) -----------------------------------


def test_neighbour_windows_report_each_matching_window(db):
    vi._insert_rows(db, [("film", 2, 3, STORED_HASH), ("film", 2, 4, STORED_HASH),
                         ("other", 9, 1, STORED_HASH)])
    assert vi.find_neighbour_windows(db, STORED_HASH, portrait=True) == {
        ("film", 2, 3), ("film", 2, 4), ("other", 9, 1)}
    assert vi.find_neighbours(db, STORED_HASH, portrait=True) == {("film", 2), ("other", 9)}


@_SKIP_FFMPEG
def test_video_exclusion_drops_the_film_and_default_is_unchanged(indexed_film):
    tmp, film, conn, _ = indexed_film
    clip = ingest.cut_clip(film, tmp / "clip_exclude.mp4", CLIP_START_S, CLIP_SECONDS)
    plain = vi.query_video_index(conn, clip)
    assert vi.query_video_index(conn, clip, vi.NO_EXCLUSION) == plain
    lookup = vi.video_lookup(conn, clip)
    assert len(lookup.matches) > 0
    assert all(w == (FULL_FRAME_WINDOW,) for w in lookup.windows)   # landscape clip
    excluded = vi.query_video_index(conn, clip, frozenset({"synthetic_0"}))
    assert excluded.film_id is None and excluded.confidence == 0.0


def test_other_film_matches_counts_only_other_films_on_voting_frames():
    from sceneit.voting import FIT_LINE, LineVote, build_matches
    # Frames 0 and 1 vote for film "a" on the line start = 10 s; frame 2 matches "a"
    # off the line (not a voting frame). Frame 0 also matches "a" elsewhere (free)
    # and "b" twice; frame 1 matches "c" once.
    rows = [
        ("a", 0.0, 10.0, 0), ("a", 0.0, 50.0, 0), ("b", 0.0, 3.0, 0), ("b", 0.0, 7.0, 0),
        ("a", 0.2, 10.2, 1), ("c", 0.2, 1.0, 1),
        ("a", 0.4, 90.0, 2), ("b", 0.4, 2.0, 2),
    ]
    matches = build_matches(*zip(*rows))
    line = LineVote(film_id="a", start_s=10.0, speed=1.0, votes=2, fit=FIT_LINE)
    assert vi.other_film_matches(matches, line) == (2, 1)


# --- film images (experiment 7) --------------------------------------------------

IMAGE_A, IMAGE_B = 0, (1 << 64) - 1   # 64 bits apart: never one image


def _lookup(rows):
    """rows: (film, query time, film time, voter, distance, window, stored hash)."""
    from sceneit.voting import build_matches
    return vi.VideoLookup(
        build_matches(*zip(*(r[:4] for r in rows))), tuple((r[5],) for r in rows),
        tuple(vi.BestWindow(*r[4:]) for r in rows), hashable=len({r[3] for r in rows}))


def _film_images(rows, start_s=10.0):
    from sceneit.voting import FIT_LINE, LineVote
    return vi.count_film_images(_lookup(rows), LineVote("a", start_s, 1.0, 2, FIT_LINE))


def test_one_still_picture_is_one_film_image():
    rows = [("a", 0.2 * n, 10.0 + 0.2 * n, n, 8, 1, IMAGE_A ^ n) for n in range(4)]  # near-equal
    assert _film_images(rows) == 1


def test_two_pictures_are_two_film_images():
    assert _film_images([("a", 0.0, 10.0, 0, 5, 1, IMAGE_A),
                         ("a", 0.2, 10.2, 1, 5, 1, IMAGE_B)]) == 2


def test_film_images_count_only_the_lines_film_near_the_line():
    assert _film_images([("a", 0.0, 10.0, 0, 5, 1, IMAGE_A),
                         ("a", 0.2, 50.0, 1, 0, 1, IMAGE_B),    # off the line
                         ("b", 0.4, 10.4, 2, 0, 1, IMAGE_B)]) == 1
    assert _film_images([("a", 0.0, 50.0, 0, 5, 1, IMAGE_A)]) == 0   # no voting frame


def test_a_voting_frame_lands_on_its_closest_match_then_the_lower_frame_then_window():
    first = ("a", 0.0, 10.0, 0, 5, 1, IMAGE_A)
    closest = ("a", 0.2, 10.2, 1, 4, 9, IMAGE_A)
    assert _film_images([first, closest, ("a", 0.2, 10.0, 1, 5, 1, IMAGE_B)]) == 1
    tied_later_frame = ("a", 0.2, 10.4, 1, 4, 1, IMAGE_B)
    assert _film_images([first, tied_later_frame, closest]) == 1
    assert vi._best_window(7, {3: (2, IMAGE_B), 2: (2, IMAGE_A), 1: (9, 5)}) == vi.BestWindow(
        2, 2, IMAGE_A)


def test_neighbour_hashes_carry_distance_and_unsigned_hash(db):
    vi._insert_rows(db, [("film", 2, 3, STORED_HASH)])
    query = _flip_bits(STORED_HASH, [0, 20])
    assert vi.neighbour_hashes(db, query, portrait=True) == {("film", 2, 3): (2, STORED_HASH)}


@_SKIP_FFMPEG
def test_query_result_carries_other_films_and_line_validity(indexed_film):
    tmp, film, conn, _ = indexed_film
    clip = ingest.cut_clip(film, tmp / "clip_fusion_inputs.mp4", CLIP_START_S, CLIP_SECONDS)
    result = vi.query_video_index(conn, clip)
    assert result.line_valid is True                 # one film indexed: nothing elsewhere
    assert result.other_frames == (0,) * len(result.other_frames)
    assert 1 <= result.film_images <= len(result.other_frames)
    assert result.other_films == pytest.approx(len(result.other_frames) / (CLIP_SECONDS * 5),
                                               rel=0.05)


# --- all the clip's lines (task MS-2) ---------------------------------------------

EDIT_FILM_S = 500.0


def _scene_rows(film, film_start, first_frame, frames, image=IMAGE_A):
    return [(film, n * ONE_FRAME_S, film_start + (n - first_frame) * ONE_FRAME_S, n, 5, 1, image)
            for n in range(first_frame, first_frame + frames)]


def _edit_result(monkeypatch, portrait, *scenes_of_rows):
    monkeypatch.setattr(vi, "film_seconds", lambda conn, film: EDIT_FILM_S)
    rows = [r for rows in scenes_of_rows for r in rows]
    from dataclasses import replace
    return vi.result_with_scenes(None, replace(_lookup(rows), portrait=portrait))


def test_a_portrait_edit_is_named_by_all_its_scenes_together(monkeypatch):
    """film_b has the longest scene; film_a has more over its two scenes."""
    scenes = (_scene_rows("film_b", 50.0, 0, 8), _scene_rows("film_a", 100.0, 8, 6, IMAGE_A),
              _scene_rows("film_a", 300.0, 14, 6, IMAGE_B))
    portrait = _edit_result(monkeypatch, True, *scenes)
    assert portrait.film_id == "film_a" and portrait.other_films == pytest.approx(12 / 20)
    assert portrait.film_images == 2       # one picture per scene, counted together
    assert portrait.confidence == pytest.approx(6 / 20)     # still its best line's share
    landscape = _edit_result(monkeypatch, False, *scenes)
    assert landscape.film_id == "film_b" and landscape.confidence == pytest.approx(8 / 20)
    assert len(portrait.lines) == len(landscape.lines) == 3


def test_a_single_scene_is_answered_as_by_one_line(monkeypatch):
    rows = _scene_rows("film_a", 100.0, 0, 10)
    result = _edit_result(monkeypatch, True, rows)
    assert (result.film_id, result.confidence, result.other_films) == ("film_a", 1.0, 1.0)
    assert result.start_s == pytest.approx(100.0) and len(result.lines) == 1


def test_one_frame_is_no_portrait_line_but_landscape_keeps_todays_answer(monkeypatch):
    frame = [("film_a", 0.0, 100.0, 0, 5, 1, IMAGE_A)]
    assert _edit_result(monkeypatch, True, frame).film_id is None
    assert _edit_result(monkeypatch, False, frame).film_id == "film_a"
