"""Evaluation metrics must count, exclude and format queries exactly."""

import csv
from dataclasses import replace
from pathlib import Path

import pytest

from sceneit import evaluate, fusion, realworld, scenes
from sceneit.distort import SPEED_FACTOR
from sceneit.index import ConfirmInfo
from sceneit.voting import MAX_REFITS
from sceneit.evaluate import AUDIO, VIDEO, ManifestRow, PathResult, Proportion, QueryRecord

THRESHOLD = 0.1
# The same threshold on every path, so the counting tests stay simple.
THRESHOLDS = fusion.Thresholds(audio=THRESHOLD, landscape=THRESHOLD, portrait=THRESHOLD)


def _row(film="film_a", distortion="clean", in_catalogue=True, start=10.0):
    return ManifestRow(
        path=Path(f"data/distorted/{film}_{start}_{distortion}.mp4"),
        film_id=film,
        true_start_s=start,
        distortion_type=distortion,
        in_catalogue=in_catalogue,
        split="dev",
    )


def _result(returned="film_a", start=10.0, confidence=0.5, eligible=True, ms=100.0,
            speed=None, fit=None, tight_inliers=None, query_hashes=None, refits=None,
            pair_votes=None, confirm=None, line_valid=None):
    return PathResult(
        eligible=eligible,
        film=returned,
        start_s=start if returned else None,
        confidence=confidence,
        latency_ms=ms,
        speed=speed,
        fit=fit,
        refits=refits,
        tight_inliers=tight_inliers,
        query_hashes=query_hashes,
        pair_votes=pair_votes,
        confirm=confirm,
        # A returned film has a valid line unless the test says otherwise.
        line_valid=(returned is not None) if line_valid is None else line_valid,
    )


def _record(row, video=None, portrait=False, **audio):
    """A record whose audio result is built from **audio; video defaults to a miss."""
    if video is None:
        video = _result(returned=None, confidence=0.0)
    return QueryRecord(row=row, audio=_result(**audio), video=video, portrait=portrait)


def _classify(record):
    return evaluate.classify(record.row, evaluate.decide(record, AUDIO, THRESHOLDS))


# --- Wilson interval -------------------------------------------------------


def test_wilson_matches_hand_computed_value():
    low, high = evaluate.wilson_interval(8, 10)
    assert low == pytest.approx(0.4902, abs=1e-4)
    assert high == pytest.approx(0.9433, abs=1e-4)


def test_wilson_zero_successes_starts_at_zero():
    low, high = evaluate.wilson_interval(0, 10)
    assert low == 0.0
    assert high == pytest.approx(0.2775, abs=1e-4)


def test_wilson_all_successes_ends_at_one():
    low, high = evaluate.wilson_interval(10, 10)
    assert low == pytest.approx(0.7225, abs=1e-4)
    assert high == 1.0


def test_wilson_returns_none_when_n_is_zero():
    assert evaluate.wilson_interval(0, 0) is None


def test_format_proportion_with_n_zero_is_not_available():
    assert evaluate.format_proportion(Proportion(0, 0)) == "n/a"


def test_format_proportion_shows_value_and_interval():
    assert evaluate.format_proportion(Proportion(8, 10)) == "0.800[0.490-0.943]"


# --- classify ---------------------------------------------------------------


def test_classify_located_when_start_within_tolerance():
    record = _record(_row(start=10.0), start=10.0 + 1.9)
    assert _classify(record) == evaluate.LOCATED


def test_classify_film_correct_but_not_located_beyond_tolerance():
    record = _record(_row(start=10.0), start=10.0 + 2.1)
    assert _classify(record) == evaluate.CORRECT


def test_classify_located_at_exact_tolerance():
    record = _record(_row(start=10.0), start=10.0 + evaluate.START_TOLERANCE_S)
    assert _classify(record) == evaluate.LOCATED


def test_classify_wrong_film():
    record = _record(_row(), returned="film_b")
    assert _classify(record) == evaluate.WRONG_FILM


def test_classify_miss_below_threshold():
    record = _record(_row(), confidence=THRESHOLD / 2)
    assert _classify(record) == evaluate.MISS


def test_classify_miss_when_nothing_returned():
    record = _record(_row(), returned=None, confidence=None)
    assert _classify(record) == evaluate.MISS


def test_classify_false_accept():
    record = _record(_row(film="negative", in_catalogue=False))
    assert _classify(record) == evaluate.FALSE_ACCEPT


def test_classify_true_reject():
    record = _record(_row(film="negative", in_catalogue=False), confidence=0.0)
    assert _classify(record) == evaluate.TRUE_REJECT


def test_classify_no_audio_source_is_excluded_not_a_miss():
    record = _record(_row(), returned=None, confidence=None, eligible=False)
    assert _classify(record) == evaluate.INELIGIBLE


# --- summarise ---------------------------------------------------------------


def test_summarise_excludes_no_audio_clips_from_n():
    records = [
        _record(_row()),
        _record(_row(film="silent"), returned=None, confidence=None, eligible=False),
    ]
    clean = evaluate.summarise(records, AUDIO, THRESHOLDS)[0]
    assert clean.recall == Proportion(1, 1)


def test_summarise_film_and_located_recall_share_n():
    records = [
        _record(_row(start=10.0), start=10.5),   # located
        _record(_row(start=20.0), start=25.0),   # right film, 5 s off
        _record(_row(start=30.0), confidence=0.0),  # miss
        _record(_row(film="silent"), returned=None, confidence=None, eligible=False),
    ]
    clean = evaluate.summarise(records, AUDIO, THRESHOLDS)[0]
    assert clean.recall == Proportion(2, 3)
    assert clean.located == Proportion(1, 3)


def test_summarise_start_error_uses_correct_matches_only():
    records = [
        _record(_row(start=10.0), start=10.5),
        _record(_row(start=20.0), returned="film_b", start=99.0),
    ]
    clean = evaluate.summarise(records, AUDIO, THRESHOLDS)[0]
    assert clean.start_errors_s == (0.5,)
    assert clean.mean_start_error_s == pytest.approx(0.5)


def test_summarise_counts_wrong_film_and_false_accept_separately():
    records = [
        _record(_row(), returned="film_b"),
        _record(_row(film="negative", in_catalogue=False)),
        _record(_row(film="negative", in_catalogue=False), confidence=0.0),
    ]
    clean = evaluate.summarise(records, AUDIO, THRESHOLDS)[0]
    assert clean.wrong_film == Proportion(1, 1)
    assert clean.false_accept == Proportion(1, 2)


def test_summarise_orders_single_then_stacked_then_all():
    records = [
        _record(_row(distortion="speed125")),
        _record(_row(distortion="crop916c+speed125p")),
        _record(_row(distortion="clean")),
    ]
    names = [s.distortion for s in evaluate.summarise(records, AUDIO, THRESHOLDS)]
    assert names == ["clean", "speed125", "crop916c+speed125p", "all"]


def test_summarise_video_path_counts_the_no_audio_clip():
    silent_hit = _record(
        _row(film="silent"), returned=None, confidence=None, eligible=False,
        video=_result(returned="silent"),
    )
    assert evaluate.summarise([silent_hit], AUDIO, THRESHOLDS)[0].recall == Proportion(0, 0)
    assert evaluate.summarise([silent_hit], VIDEO, THRESHOLDS)[0].recall == Proportion(1, 1)


def test_median_latency_ignores_paths_not_queried():
    records = [
        _record(_row(), ms=10.0, video=_result(ms=None)),
        _record(_row(), ms=30.0, video=_result(ms=None)),
    ]
    assert evaluate.median_latency_ms(records, AUDIO) == 20.0
    assert evaluate.median_latency_ms(records, VIDEO) is None


def test_summarise_all_row_pools_every_query():
    records = [_record(_row(distortion="clean")), _record(_row(distortion="grade"))]
    pooled = evaluate.summarise(records, AUDIO, THRESHOLDS)[-1]
    assert pooled.recall == Proportion(2, 2)


# --- manifest and csv --------------------------------------------------------


def _write_manifest(path, rows, header=evaluate.MANIFEST_COLUMNS):
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(rows)


def test_load_manifest_keeps_only_requested_split(tmp_path):
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [
        ["a.mp4", "film_a", "1.5", "clean", "true", "dev", "cc"],
        ["b.mp4", "film_b", "2.0", "grade", "false", "test", "cc"],
    ])
    rows = evaluate.load_manifest(manifest, "dev")
    assert rows == [ManifestRow(Path("a.mp4"), "film_a", 1.5, "clean", True, "dev")]


def test_load_manifest_rejects_wrong_column_order(tmp_path):
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, [], header=("film_id", "path"))
    with pytest.raises(AssertionError):
        evaluate.load_manifest(manifest, "dev")


def test_write_queries_csv_header_and_blank_no_audio_fields(tmp_path):
    out = tmp_path / "reports" / "q.csv"
    records = [_record(_row(), returned=None, confidence=None, eligible=False)]
    evaluate.write_queries_csv(records, out, THRESHOLDS)
    with out.open(newline="") as fh:
        lines = list(csv.reader(fh))
    assert tuple(lines[0]) == evaluate.QUERY_CSV_COLUMNS
    audio_fields = slice(6, 9)  # after the 5 clip columns and portrait
    assert lines[1][audio_fields] == ["", "", ""]


def test_csv_columns_have_one_block_per_path():
    assert evaluate.QUERY_CSV_COLUMNS[5] == "portrait"
    assert evaluate.QUERY_CSV_COLUMNS[6:] == (
        "audio_film", "audio_start_s", "audio_speed", "audio_fit", "audio_refits",
        "audio_confidence", "audio_latency_ms",
        "video_film", "video_start_s", "video_speed", "video_fit", "video_refits",
        "video_confidence", "video_latency_ms",
        "audio_tight_inliers", "audio_query_hashes", "audio_pair_votes",
    ) + evaluate.CONFIRM_CSV_COLUMNS + evaluate.FUSION_INPUT_CSV_COLUMNS + (
        "video_film_images", "several_scenes", "audio_lines", "video_lines")
    assert evaluate.FUSION_INPUT_CSV_COLUMNS == (
        "audio_line_valid", "video_line_valid", "video_other_films")
    assert evaluate.CONFIRM_CSV_COLUMNS[:3] == ("audio_route", "audio_search_rank", "audio_refine")


def test_write_queries_csv_never_overwrites(tmp_path):
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv([_record(_row())], out, THRESHOLDS)
    with pytest.raises(FileExistsError):
        evaluate.write_queries_csv([_record(_row())], out, THRESHOLDS)


def test_queries_csv_path_names_stamp_and_split():
    path = evaluate.queries_csv_path("dev", "2026-11-28_1432")
    assert path == Path("reports/2026-11-28_1432_dev_queries.csv")


def test_index_size_includes_wal_file(tmp_path):
    db = tmp_path / "index.db"
    db.write_bytes(b"x" * evaluate.BYTES_PER_MB)
    (tmp_path / "index.db-wal").write_bytes(b"x" * evaluate.BYTES_PER_MB)
    assert evaluate.index_size_mb(db) == pytest.approx(2.0)


# --- orientation -------------------------------------------------------------


def test_report_splits_false_accepts_by_orientation(tmp_path):
    negative = _row(film="negative", in_catalogue=False)
    accepted = replace(_result(returned="film_a"), other_films=0.5)  # portrait: other_films
    rejected = _result(returned="film_a", confidence=0.0)
    silent = dict(returned=None, confidence=None, eligible=False)    # audio out of the way
    records = [
        _record(negative, portrait=True, video=accepted, **silent),
        _record(negative, portrait=False, video=rejected, **silent),
    ]
    report = evaluate.format_report(
        "dev", 1234, THRESHOLDS, records,
        {AUDIO: None, VIDEO: None}, tmp_path / "q.csv",
    )
    lines = report.splitlines()
    start = lines.index("false_accept_by_orientation[2]{orientation,audio,video,fused}:")
    landscape = lines[start + 1].split(",", 1)[1]
    portrait = lines[start + 2].split(",", 1)[1]
    assert lines[start + 1].startswith("  landscape,")
    # columns: audio (n = 0), video, fused
    assert landscape == "n/a n=0,0.000[0.000-0.793] n=1,0.000[0.000-0.793] n=1"
    assert portrait == "n/a n=0,1.000[0.207-1.000] n=1,1.000[0.207-1.000] n=1"
    assert "  audio_index_mb: n/a" in lines


# --- read_queries_csv ----------------------------------------------------------


@pytest.fixture
def probes(monkeypatch):
    """No clip may be opened to read a saved CSV."""
    def opened(path):
        raise AssertionError(f"{path} was opened")
    monkeypatch.setattr(evaluate.media, "has_video", opened)
    monkeypatch.setattr(evaluate, "clip_is_portrait", opened)


def test_read_queries_csv_round_trip(tmp_path, probes):
    rows = [_row(start=10.0), _row(film="film_b", distortion="crop916c", start=20.0)]
    records = [
        _record(rows[0], start=10.25, confidence=0.5, ms=12.5, speed=1.00012,
                fit="fitted", refits=2, tight_inliers=40, query_hashes=80, pair_votes=44,
                video=_result(start=10.2, confidence=0.75, ms=30.5, speed=0.99876,
                              fit="rejected", refits=0)),
        _record(rows[1], portrait=True, returned=None, confidence=0.0, ms=7.5,
                video=_result(returned="film_b", start=20.0, confidence=0.25, ms=8.5)),
    ]
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv(records, out, THRESHOLDS)
    film_audio = {"film_a": True, "film_b": True}
    assert evaluate.read_queries_csv(out, rows, film_audio) == records


def test_read_queries_csv_accepts_experiment_2_columns(tmp_path, monkeypatch):
    """The one layout without an orientation column: only here the clip is probed."""
    monkeypatch.setattr(evaluate.media, "has_video", lambda path: True)
    monkeypatch.setattr(evaluate, "clip_is_portrait", lambda path: False)
    row = _row()
    out = tmp_path / "exp2.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.LEGACY_QUERY_CSV_COLUMNS)
        writer.writerow([row.path.as_posix(), "film_a", "10.000", "clean", "true",
                         "film_a", "10.000", "0.500000", "1.0",
                         "", "", "0.000000", "2.0"])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.audio.film == "film_a"
    assert record.video.film is None and record.video.confidence == 0.0
    assert record.portrait is False


def test_read_queries_csv_pre_speed_columns_read_speed_as_none(tmp_path, probes):
    row = _row()
    out = tmp_path / "exp3.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.PRE_SPEED_QUERY_CSV_COLUMNS)
        writer.writerow([row.path.as_posix(), "film_a", "10.000", "clean", "true", "false",
                         "film_a", "10.000", "0.500000", "1.0",
                         "film_a", "10.200", "0.900000", "2.0"])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.audio.speed is None and record.video.speed is None
    assert record.audio.tight_inliers is None


def test_read_queries_csv_row_missing_from_manifest_fails(tmp_path, probes):
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv([_record(_row(film="film_a"))], out, THRESHOLDS)
    with pytest.raises(AssertionError, match="not in the manifest"):
        evaluate.read_queries_csv(out, [_row(film="other")], {"other": True})


# --- speed ---------------------------------------------------------------------


@pytest.mark.parametrize("distortion, expected", [
    ("clean", 1.0),
    ("crop916o+grade+resound", 1.0),
    ("speed125", SPEED_FACTOR),
    ("speed125p", SPEED_FACTOR),
    ("crop916c+speed125p", SPEED_FACTOR),
])
def test_true_speed_comes_from_distort(distortion, expected):
    assert evaluate.true_speed(distortion) == expected


def test_true_speed_refuses_unknown_speed_distortion():
    with pytest.raises(AssertionError):
        evaluate.true_speed("speed200")


def test_summarise_speed_error_over_film_correct_queries_only():
    records = [
        _record(_row(distortion="speed125p"), speed=1.20),
        _record(_row(distortion="speed125p"), speed=1.00, confidence=0.01),  # miss
        _record(_row(distortion="speed125p"), returned="film_b", speed=1.0),  # wrong film
    ]
    (summary, _) = evaluate.summarise(records, AUDIO, THRESHOLDS)
    assert summary.speed_errors == pytest.approx((SPEED_FACTOR - 1.20,))
    assert summary.mean_speed_error == pytest.approx(SPEED_FACTOR - 1.20)


def test_summarise_speed_error_skips_rows_without_speed():
    (summary, _) = evaluate.summarise([_record(_row(), speed=None)], AUDIO, THRESHOLDS)
    assert summary.speed_errors == ()
    assert summary.mean_speed_error is None


def test_report_speed_table_and_rejected_fits(tmp_path):
    records = [
        _record(_row(), speed=1.01, fit="fitted", refits=MAX_REFITS,
                video=_result(speed=0.98, fit="rejected", refits=0)),
    ]
    report = evaluate.format_report(
        "dev", 1234, THRESHOLDS, records,
        {AUDIO: None, VIDEO: None}, tmp_path / "q.csv",
    )
    lines = report.splitlines()
    start = lines.index("speed[2]{distortion,audio,video}:")
    assert lines[start + 1] == "  clean,0.0100 n=1,0.0200 n=1"
    assert lines[start + 2] == "  all,0.0100 n=1,0.0200 n=1"
    assert "  fit_rejected: audio=0 video=1" in lines
    assert "  refit_capped: audio=1 video=0" in lines


def test_read_queries_csv_exp4_columns_read_refits_as_none(tmp_path, probes):
    row = _row()
    out = tmp_path / "exp4.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.EXP4_QUERY_CSV_COLUMNS)
        writer.writerow([row.path.as_posix(), "film_a", "10.000", "clean", "true", "false",
                         "film_a", "10.000", "1.00000", "fitted", "0.500000", "1.0",
                         "film_a", "10.200", "1.00000", "fitted", "0.900000", "2.0",
                         "40", "80"])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.audio.refits is None and record.video.refits is None
    assert record.audio.speed == 1.0 and record.audio.tight_inliers == 40


def test_read_queries_csv_exp4b_columns_read_pair_votes_as_none(tmp_path, probes):
    row = _row()
    out = tmp_path / "exp4b.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.EXP4B_QUERY_CSV_COLUMNS)
        writer.writerow([row.path.as_posix(), "film_a", "10.000", "clean", "true", "false",
                         "film_a", "10.000", "1.00000", "fitted", "1", "0.500000", "1.0",
                         "film_a", "10.200", "1.00000", "fitted", "0", "0.900000", "2.0",
                         "40", "80"])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.audio.pair_votes is None
    assert record.audio.refits == 1 and record.audio.tight_inliers == 40


def test_read_queries_csv_round_trips_confirm_info(tmp_path, probes):
    rows = [_row(start=10.0), _row(film="film_b", distortion="speed125", start=20.0)]
    a_won = ConfirmInfo(route="A", search_rank=None, refine="none", a_confidence=0.5,
                        a_tight_inliers=40, a_query_hashes=80)
    b_won = ConfirmInfo(route="B", search_rank=2, refine="kept", a_confidence=0.001,
                        a_tight_inliers=1, a_query_hashes=900, b_film="film_b", b_start_s=20.125,
                        b_speed=1.25012, b_confidence=0.25, b_tight_inliers=290,
                        b_query_hashes=1160, unrefined_start_s=20.5, unrefined_speed=1.24412,
                        unrefined_confidence=0.125)
    records = [
        _record(rows[0], start=10.25, confidence=0.5, speed=1.0, fit="fitted", refits=0,
                tight_inliers=40, query_hashes=80, pair_votes=44, confirm=a_won),
        _record(rows[1], returned="film_b", start=20.125, confidence=0.25, speed=1.25012,
                fit="fitted", refits=1, tight_inliers=290, query_hashes=1160, pair_votes=300,
                confirm=b_won),
    ]
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv(records, out, THRESHOLDS)
    assert evaluate.read_queries_csv(out, rows, {"film_a": True, "film_b": True}) == records


def test_read_queries_csv_exp4c_columns_read_confirm_as_none(tmp_path, probes):
    row = _row()
    out = tmp_path / "exp4c.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.EXP4C_QUERY_CSV_COLUMNS)
        writer.writerow([row.path.as_posix(), "film_a", "10.000", "clean", "true", "false",
                         "film_a", "10.000", "1.00000", "fitted", "1", "0.500000", "1.0",
                         "film_a", "10.200", "1.00000", "fitted", "0", "0.900000", "2.0",
                         "40", "80", "44"])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.audio.confirm is None and record.audio.pair_votes == 44


# --- clips whose audio gives no hashes (definition change, 2026-11-29) ---------


def test_no_hashes_counts_as_untested_in_and_out_of_catalogue():
    silent = _result(returned=None, confidence=None)               # queried, no hashes
    no_hits = _result(returned=None, confidence=0.0)               # hashes, no index hits
    assert evaluate.count_untested_audio(silent) == replace(silent, eligible=False, no_hashes=True)
    assert evaluate.count_untested_audio(no_hits) == no_hits
    not_queried = _result(returned=None, confidence=None, ms=None)
    assert evaluate.count_untested_audio(not_queried) == not_queried
    source_without_audio = _result(returned=None, confidence=None, eligible=False)
    assert evaluate.count_untested_audio(source_without_audio) == source_without_audio

    for in_catalogue in (True, False):
        record = QueryRecord(row=_row(in_catalogue=in_catalogue),
                             audio=evaluate.count_untested_audio(silent),
                             video=_result(), portrait=False)
        assert _classify(record) == evaluate.INELIGIBLE
        summary = evaluate.summarise([record], AUDIO, THRESHOLDS)[0]
        assert summary.recall.n == 0 and summary.false_accept.n == 0


def test_read_queries_csv_applies_the_no_hashes_rule(tmp_path, probes):
    rows = [_row(film="neg", in_catalogue=False, start=10.0),
            _row(film="neg", in_catalogue=False, start=30.0)]
    records = [_record(rows[0], returned=None, confidence=None),
               _record(rows[1], returned=None, confidence=0.0)]
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv(records, out, THRESHOLDS)
    back = evaluate.read_queries_csv(out, rows, {"neg": True})
    assert [r.audio.no_hashes for r in back] == [True, False]
    assert [r.audio.eligible for r in back] == [False, True]
    report = evaluate.format_report("dev", 1234, THRESHOLDS, back,
                                    {AUDIO: None, VIDEO: None}, out)
    assert "  audio_no_hashes: positives=0 negatives=1" in report.splitlines()


# --- fusion inputs (step F1) ---------------------------------------------------------


def test_read_queries_csv_round_trips_fusion_inputs(tmp_path, probes):
    rows = [_row(start=10.0), _row(film="film_b", distortion="crop916c", start=20.0)]
    records = [
        _record(rows[0], video=replace(_result(start=10.2, confidence=0.75),
                                       line_valid=True, other_films=0.4125, film_images=7)),
        _record(rows[1], portrait=True, returned=None, confidence=0.0,
                video=replace(_result(returned="film_b", start=20.0, confidence=0.25),
                              line_valid=False, other_films=0.0625, film_images=1)),
    ]
    records[0] = replace(records[0], audio=replace(records[0].audio, line_valid=True))
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv(records, out, THRESHOLDS)
    with out.open() as fh:
        header = fh.readline().strip().split(",")
    assert tuple(header[-7:]) == (evaluate.FUSION_INPUT_CSV_COLUMNS + ("video_film_images",)
                                  + evaluate.SCENES_CSV_COLUMNS)
    assert evaluate.read_queries_csv(out, rows, {"film_a": True, "film_b": True}) == records


def test_read_queries_csv_exp5_layout_reads_fusion_inputs_as_none(tmp_path, probes):
    row = _row()
    out = tmp_path / "exp5.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.EXP5_QUERY_CSV_COLUMNS)
        cells = {c: "" for c in evaluate.EXP5_QUERY_CSV_COLUMNS}
        cells.update({"path": row.path.as_posix(), "film_id": "film_a", "true_start": "10.000",
                      "distortion_type": "clean", "in_catalogue": "true", "portrait": "false",
                      "audio_film": "film_a", "audio_start_s": "10.000",
                      "audio_confidence": "0.5", "audio_latency_ms": "1.0",
                      "video_latency_ms": "1.0", "video_confidence": "0.0"})
        writer.writerow([cells[c] for c in evaluate.EXP5_QUERY_CSV_COLUMNS])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.audio.line_valid is None and record.video.other_films is None


def test_read_queries_csv_exp6_layout_is_judged_without_the_film_image_rule(tmp_path, probes):
    row = _row()
    out = tmp_path / "exp6.csv"
    with out.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.EXP6_QUERY_CSV_COLUMNS)
        cells = {c: "" for c in evaluate.EXP6_QUERY_CSV_COLUMNS}
        cells.update({"path": row.path.as_posix(), "film_id": "film_a", "true_start": "10.000",
                      "distortion_type": "clean", "in_catalogue": "true", "portrait": "true",
                      "video_film": "film_a", "video_start_s": "10.000",
                      "video_confidence": "0.5", "video_latency_ms": "1.0",
                      "video_line_valid": "true", "video_other_films": "0.9"})
        writer.writerow([cells[c] for c in evaluate.EXP6_QUERY_CSV_COLUMNS])
    (record,) = evaluate.read_queries_csv(out, [row], {"film_a": True})
    assert record.video.film_images is None
    assert evaluate.decide(replace(record, portrait=True), VIDEO, THRESHOLDS).accepted


def test_a_one_image_portrait_answer_is_a_miss_and_its_noise_score_is_unchanged():
    video = replace(_result(start=10.0), other_films=0.9, film_images=1)
    record = _record(_row(), portrait=True, returned=None, confidence=0.0, video=video)
    assert evaluate.classify(record.row, evaluate.decide(record, VIDEO, THRESHOLDS)) == evaluate.MISS
    # thresholds are set from this score; the rule must not lower them
    assert evaluate.judged_score(record, VIDEO) == 0.9


# --- fused (experiment 6) --------------------------------------------------------------


def test_fused_is_always_eligible_and_counts_video_only_answers():
    # the_immigrant-like clip: no audio source, video clears.
    record = _record(_row(), returned=None, confidence=None, eligible=False,
                     video=_result(start=10.0, confidence=0.5))
    assert _classify(record) == evaluate.INELIGIBLE
    fused = evaluate.decide(record, evaluate.FUSED, THRESHOLDS)
    assert fused.eligible and fused.branch == fusion.VIDEO_ONLY
    assert evaluate.summarise([record], evaluate.FUSED, THRESHOLDS)[0].located == Proportion(1, 1)


def test_untested_audio_is_fused_but_stays_out_of_the_audio_column():
    """the_immigrant with replaced music that matches an indexed film (task D-1)."""
    record = _record(_row(), returned="film_b", start=50.0, eligible=False)
    assert evaluate.decide(record, evaluate.FUSED, THRESHOLDS).branch == fusion.AUDIO_ONLY
    fused = evaluate.summarise([record], evaluate.FUSED, THRESHOLDS)[0]
    assert fused.wrong_film == Proportion(1, 1)
    audio = evaluate.summarise([record], AUDIO, THRESHOLDS)[0]
    assert _classify(record) == evaluate.INELIGIBLE
    assert audio.recall.n == audio.wrong_film.n == audio.false_accept.n == 0
    assert evaluate.judged_score(record, AUDIO) is None   # no noise sample


def test_fused_false_accept_and_invalid_lines():
    negative = _row(film="negative", in_catalogue=False)
    both = _record(negative, video=_result(start=10.2))
    invalid = _record(negative, line_valid=False,
                      video=_result(start=10.2, line_valid=False))
    clean = evaluate.summarise([both, invalid], evaluate.FUSED, THRESHOLDS)[0]
    assert clean.false_accept == Proportion(1, 2)
    assert evaluate.decide(invalid, evaluate.FUSED, THRESHOLDS).branch == fusion.NO_MATCH


def test_report_lists_branches_failures_and_disagreements(tmp_path):
    right = _row(film="film_a", start=10.0)
    records = [
        # both clear, disagree: audio right (0.5/0.1 = 5), video names film_b (0.2/0.1 = 2)
        _record(right, video=_result(returned="film_b", start=50.0, confidence=0.2)),
        # audio only, wrong film
        _record(_row(film="film_a", start=30.0), returned="film_c",
                video=_result(returned=None, confidence=0.0)),
    ]
    lines = evaluate.format_report("dev", 1234, THRESHOLDS, records,
                                   {AUDIO: None, VIDEO: None}, tmp_path / "q.csv").splitlines()
    start = lines.index("fusion_branches[6]{branch,n}:")
    assert lines[start + 1:start + 7] == ["  audio_only,1", "  video_only,0", "  agree,0",
                                          "  disagree_audio,1", "  disagree_video,0", "  none,0"]
    assert "  video,film_a_10.0_clean.mp4,film_a,film_b,50.0" in lines
    assert "  fused,film_a_30.0_clean.mp4,film_a,film_c,10.0" in lines
    d = lines.index("fused_disagreements[1]{clip,branch,audio,video,right}:")
    assert lines[d + 1] == ("  film_a_10.0_clean.mp4,disagree_audio,film_a@10.0/0.5000,"
                            "film_b@50.0/0.2000,audio")


def test_judged_score_is_the_fused_score_with_rejections_as_zero():
    def rec(video, portrait):
        return QueryRecord(row=_row(in_catalogue=False), audio=_result(returned=None, eligible=False),
                           video=video, portrait=portrait)
    ok = PathResult(True, "f", 1.0, 0.4, 5.0, line_valid=True, other_films=0.15)
    assert evaluate.judged_score(rec(ok, False), VIDEO) == 0.4          # landscape: confidence
    assert evaluate.judged_score(rec(ok, True), VIDEO) == 0.15          # portrait: other_films
    bad = PathResult(True, "f", 1.0, 0.4, 5.0, line_valid=False, other_films=0.15)
    assert evaluate.judged_score(rec(bad, True), VIDEO) == 0.0          # invalid line
    none = PathResult(True, None, None, 0.0, 5.0)
    assert evaluate.judged_score(rec(none, False), VIDEO) == 0.0        # no film
    assert evaluate.judged_score(rec(ok, False), AUDIO) is None         # never saw the clip


# --- real-world split (task RW-4) -----------------------------------------------


def _realworld_row(start=12.5, recipe="R6", speed=0.8):
    return realworld.Row(Path(f"data/realworld/clips/{recipe}_a.mp4"), "film_a", start, recipe,
                         True, realworld.SPLIT, recipe, speed, "landscape", "original", "plain")


def test_realworld_row_keeps_the_recipe_and_the_manifest_speed():
    row = evaluate.realworld_row(_realworld_row())
    assert row == ManifestRow(Path("data/realworld/clips/R6_a.mp4"), "film_a", 12.5, "R6",
                              True, realworld.SPLIT, 0.8)


def test_realworld_row_refuses_a_row_without_a_start():
    with pytest.raises(AssertionError):
        evaluate.realworld_row(_realworld_row(start=None))


def test_load_split_reads_the_realworld_manifest(tmp_path):
    path = tmp_path / "manifest.csv"
    with path.open("w", newline="") as fh:
        csv.writer(fh).writerows([realworld.REALWORLD_COLUMNS, [
            "data/realworld/clips/R6_a.mp4", "film_a", "12.500", "R6", "true", "realworld",
            "cc", "R6", "0.8", "landscape", "original", "plain", "notes"]])
    assert evaluate.load_split(path, realworld.SPLIT) == [evaluate.realworld_row(_realworld_row())]
    assert evaluate.realworld_labels(path) == {
        "data/realworld/clips/R6_a.mp4": ("R6", "landscape", "original", "plain")}


def test_default_manifest_per_split():
    assert evaluate.default_manifest("dev") == evaluate.MANIFEST_PATH
    assert evaluate.default_manifest(realworld.SPLIT) == realworld.MANIFEST_PATH


def test_row_speed_prefers_the_manifest_speed():
    assert evaluate.row_speed(_row(distortion="speed125p")) == SPEED_FACTOR
    assert evaluate.row_speed(evaluate.realworld_row(_realworld_row())) == 0.8


def test_speed_error_of_a_realworld_clip_is_against_its_manifest_speed():
    row = evaluate.realworld_row(_realworld_row(start=10.0))
    (summary, _) = evaluate.summarise([_record(row, speed=0.81)], AUDIO, THRESHOLDS)
    assert summary.speed_errors == pytest.approx((0.01,))


def test_queries_csv_with_realworld_labels_round_trips(tmp_path, probes):
    row = evaluate.realworld_row(_realworld_row(start=10.0))
    records = [_record(row, speed=0.8)]
    labels = {row.path.as_posix(): ("R6", "landscape", "original", "plain")}
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv(records, out, THRESHOLDS, labels)
    with out.open(newline="") as fh:
        header, values = list(csv.reader(fh))
    assert tuple(header) == evaluate.REALWORLD_QUERY_CSV_COLUMNS
    assert values[-4:] == ["R6", "landscape", "original", "plain"]
    assert evaluate.read_queries_csv(out, [row], {"film_a": True}) == records


def test_without_film_images_switches_off_the_two_film_images_rule():
    held_still = replace(_result(start=10.0), other_films=0.9, film_images=1)
    record = _record(_row(), video=held_still, portrait=True, returned=None)
    (off,) = evaluate.without_film_images([record])
    assert not evaluate.decide(record, VIDEO, THRESHOLDS).accepted
    assert evaluate.decide(off, VIDEO, THRESHOLDS).accepted
    assert off.video.film_images is None and record.video.film_images == 1
    assert replace(off, video=record.video) == record


# --- several scenes (task MS-2) -------------------------------------------------


def _line(film="film_a", start=10.0, at=(0.0, 4.0), voters=10, evidence=0.05):
    return scenes.SceneLine(film, start, 1.0, voters, evidence, *at)


EDIT_LINES = (_line(), _line(start=300.0, at=(6.0, 9.0), voters=5))


def _edit(row=None, **video):
    """A silent clip whose picture shows two scenes of film_a."""
    return _record(row or _row(), returned=None, confidence=0.0,
                   video=replace(_result(**video), lines=EDIT_LINES))


def test_an_edit_counts_as_the_right_film_but_not_the_right_time():
    located = _record(_row(), video=_result())
    for path in (VIDEO, evaluate.FUSED):
        group = evaluate.summarise_group("x", [_edit(), located], path, THRESHOLDS)
        assert (group.recall, group.located, group.flagged) == (
            Proportion(2, 2), Proportion(1, 2), Proportion(1, 2))
        assert len(group.start_errors_s) == 1     # an edit gives no start to be wrong about


def test_no_path_of_an_edit_gives_a_start_or_a_speed():
    record = _edit(speed=1.0)
    for path in (VIDEO, evaluate.FUSED):
        decision = evaluate.decide(record, path, THRESHOLDS)
        assert decision.accepted and decision.several_scenes
        assert (decision.film, decision.start_s, decision.speed) == ("film_a", None, None)
    assert evaluate.fused_answer(record, THRESHOLDS).start_s is None


def test_a_flag_never_hides_a_wrong_film_or_a_false_accept():
    for row, outcome in ((_row(film="film_z"), evaluate.WRONG_FILM),
                         (_row(film="film_z", in_catalogue=False), evaluate.FALSE_ACCEPT)):
        record = _edit(row)
        decision = evaluate.decide(record, evaluate.FUSED, THRESHOLDS)
        assert decision.several_scenes and evaluate.classify(row, decision) == outcome
        report = evaluate._named_failures([record], THRESHOLDS)
        assert f"  fused,{row.path.name},film_z,film_a,n/a" in report


def test_the_report_has_its_own_table_for_flagged_clips(tmp_path):
    lines = evaluate.format_report("dev", 1234, THRESHOLDS, [_edit()],
                                   {AUDIO: None, VIDEO: None}, tmp_path / "q.csv").splitlines()
    start = lines.index("flagged_several_scenes[2]{distortion,audio_n,audio,video_n,video,"
                        "fused_n,fused}:")
    assert lines[start + 1] == "  clean,1,0.000[0.000-0.793],1,1.000[0.207-1.000],1,1.000[0.207-1.000]"


def test_lines_survive_the_csv_and_the_flag_is_written(tmp_path, probes):
    record = _edit()
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv([record], out, THRESHOLDS)
    with out.open(newline="") as fh:
        saved, = csv.DictReader(fh)
    assert saved["several_scenes"] == "true" and saved["audio_lines"] == "[]"
    (back,) = evaluate.read_queries_csv(out, [record.row], {"film_a": True})
    assert back == record and back.video.lines == EDIT_LINES


# --- which rule a saved CSV is judged by ----------------------------------------


def _header_only(path, columns):
    with path.open("w", newline="") as fh:
        csv.writer(fh).writerow(columns)
    return path


@pytest.mark.parametrize("columns", evaluate.ONE_LINE_LAYOUTS)
def test_a_csv_from_before_ms2_keeps_its_threshold(tmp_path, columns):
    rule = evaluate.csv_rule(_header_only(tmp_path / "q.csv", columns))
    assert rule.thresholds == fusion.ONE_LINE_THRESHOLDS
    assert rule.text().endswith("portrait threshold 0.225")


@pytest.mark.parametrize("columns", evaluate.CURRENT_LAYOUTS)
def test_a_new_csv_is_judged_by_the_added_up_threshold(tmp_path, columns):
    rule = evaluate.csv_rule(_header_only(tmp_path / "q.csv", columns))
    assert rule.thresholds == fusion.DEFAULT_THRESHOLDS


def test_a_csv_of_the_wrong_kind_is_refused(tmp_path):
    old = _header_only(tmp_path / "old.csv", evaluate.EXP7_QUERY_CSV_COLUMNS)
    with pytest.raises(ValueError, match="needed: portrait lines added up"):
        evaluate.csv_rule(old, only=evaluate.ALL_LINES_RULE)
    with pytest.raises(ValueError, match="not a queries CSV"):
        evaluate.csv_rule(_header_only(tmp_path / "x.csv", ("a", "b")))
