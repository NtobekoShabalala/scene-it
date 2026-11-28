"""Evaluation metrics must count, exclude and format queries exactly."""

import csv
from pathlib import Path

import pytest

from sceneit import evaluate
from sceneit.evaluate import AUDIO, VIDEO, ManifestRow, PathResult, Proportion, QueryRecord

THRESHOLD = 0.1


def _row(film="film_a", distortion="clean", in_catalogue=True, start=10.0):
    return ManifestRow(
        path=Path(f"data/distorted/{film}_{start}_{distortion}.mp4"),
        film_id=film,
        true_start_s=start,
        distortion_type=distortion,
        in_catalogue=in_catalogue,
        split="dev",
    )


def _result(returned="film_a", start=10.0, confidence=0.5, eligible=True, ms=100.0):
    return PathResult(
        eligible=eligible,
        film=returned,
        start_s=start if returned else None,
        confidence=confidence,
        latency_ms=ms,
    )


def _record(row, video=None, **audio):
    """A record whose audio result is built from **audio; video defaults to a miss."""
    if video is None:
        video = _result(returned=None, confidence=0.0)
    return QueryRecord(row=row, audio=_result(**audio), video=video)


def _classify(record):
    return evaluate.classify(record.row, record.audio, THRESHOLD)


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


def test_classify_correct():
    assert _classify(_record(_row())) == evaluate.CORRECT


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
    clean = evaluate.summarise(records, AUDIO, THRESHOLD)[0]
    assert clean.recall == Proportion(1, 1)


def test_summarise_start_error_uses_correct_matches_only():
    records = [
        _record(_row(start=10.0), start=10.5),
        _record(_row(start=20.0), returned="film_b", start=99.0),
    ]
    clean = evaluate.summarise(records, AUDIO, THRESHOLD)[0]
    assert clean.start_errors_s == (0.5,)
    assert clean.mean_start_error_s == pytest.approx(0.5)


def test_summarise_counts_wrong_film_and_false_accept_separately():
    records = [
        _record(_row(), returned="film_b"),
        _record(_row(film="negative", in_catalogue=False)),
        _record(_row(film="negative", in_catalogue=False), confidence=0.0),
    ]
    clean = evaluate.summarise(records, AUDIO, THRESHOLD)[0]
    assert clean.wrong_film == Proportion(1, 1)
    assert clean.false_accept == Proportion(1, 2)


def test_summarise_orders_single_then_stacked_then_all():
    records = [
        _record(_row(distortion="speed125")),
        _record(_row(distortion="crop916c+speed125p")),
        _record(_row(distortion="clean")),
    ]
    names = [s.distortion for s in evaluate.summarise(records, AUDIO, THRESHOLD)]
    assert names == ["clean", "speed125", "crop916c+speed125p", "all"]


def test_summarise_video_path_counts_the_no_audio_clip():
    silent_hit = _record(
        _row(film="silent"), returned=None, confidence=None, eligible=False,
        video=_result(returned="silent"),
    )
    assert evaluate.summarise([silent_hit], AUDIO, THRESHOLD)[0].recall == Proportion(0, 0)
    assert evaluate.summarise([silent_hit], VIDEO, THRESHOLD)[0].recall == Proportion(1, 1)


def test_median_latency_ignores_paths_not_queried():
    records = [
        _record(_row(), ms=10.0, video=_result(ms=None)),
        _record(_row(), ms=30.0, video=_result(ms=None)),
    ]
    assert evaluate.median_latency_ms(records, AUDIO) == 20.0
    assert evaluate.median_latency_ms(records, VIDEO) is None


def test_summarise_all_row_pools_every_query():
    records = [_record(_row(distortion="clean")), _record(_row(distortion="grade"))]
    pooled = evaluate.summarise(records, AUDIO, THRESHOLD)[-1]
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
    evaluate.write_queries_csv(records, out)
    with out.open(newline="") as fh:
        lines = list(csv.reader(fh))
    assert tuple(lines[0]) == evaluate.QUERY_CSV_COLUMNS
    audio_fields = slice(5, 8)
    assert lines[1][audio_fields] == ["", "", ""]


def test_csv_columns_have_one_block_per_path():
    assert evaluate.QUERY_CSV_COLUMNS[5:] == (
        "audio_film", "audio_start_s", "audio_confidence", "audio_latency_ms",
        "video_film", "video_start_s", "video_confidence", "video_latency_ms",
    )


def test_write_queries_csv_never_overwrites(tmp_path):
    out = tmp_path / "q.csv"
    evaluate.write_queries_csv([_record(_row())], out)
    with pytest.raises(FileExistsError):
        evaluate.write_queries_csv([_record(_row())], out)


def test_queries_csv_path_names_stamp_and_split():
    path = evaluate.queries_csv_path("dev", "2026-11-28_1432")
    assert path == Path("reports/2026-11-28_1432_dev_queries.csv")


def test_index_size_includes_wal_file(tmp_path):
    db = tmp_path / "index.db"
    db.write_bytes(b"x" * evaluate.BYTES_PER_MB)
    (tmp_path / "index.db-wal").write_bytes(b"x" * evaluate.BYTES_PER_MB)
    assert evaluate.index_size_mb(db) == pytest.approx(2.0)
