"""`sceneit evaluate` output shape, including the error and empty cases.

query_index and the source-audio probe are replaced with fakes, so these tests
need no ffmpeg and no real index.
"""

import csv
import sys

import pytest

from sceneit import cli, evaluate
from sceneit.index import QueryResult


def _write_manifest(path, rows):
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(evaluate.MANIFEST_COLUMNS)
        writer.writerows(rows)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A temp project dir with a two-row dev manifest and an empty 'index'."""
    monkeypatch.chdir(tmp_path)
    _write_manifest(tmp_path / "manifest.csv", [
        ["a.mp4", "film_a", "10.0", "clean", "true", "dev", "cc"],
        ["n.mp4", "negative", "5.0", "crop916c+speed125p", "false", "dev", "cc"],
    ])
    (tmp_path / "index.db").write_bytes(b"")
    fake_result = QueryResult(film_id="film_a", start_s=10.25, confidence=0.5)
    monkeypatch.setattr(evaluate, "query_index", lambda conn, path: fake_result)
    monkeypatch.setattr(
        evaluate, "source_has_audio", lambda ids: {i: True for i in ids}
    )
    monkeypatch.setattr(cli, "open_db", lambda path, create: _FakeConnection())
    return tmp_path


class _FakeConnection:
    def close(self):
        pass


def _run(monkeypatch, capsys, *argv):
    monkeypatch.setattr(sys, "argv", ["sceneit", *argv])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    return exit_info.value.code, capsys.readouterr().out


def test_evaluate_dev_output_shape(workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "evaluate", "--split", "dev",
        "--db", "index.db", "--manifest", "manifest.csv",
    )
    lines = out.splitlines()
    assert code == 0
    assert lines[0] == "evaluate: split=dev seed=1234 queries=2 threshold=0.005"
    assert lines[1] == "results[3]{distortion,n,audio,video,fused}:"
    assert lines[2] == "  clean,1,1.000[0.207-1.000],n/a,n/a"
    assert lines[3] == "  crop916c+speed125p,0,n/a,n/a,n/a"
    assert lines[5] == "failures[3]{distortion,wrong_film,false_accept,start_err_s}:"
    assert lines[6] == "  clean,0.000[0.000-0.793] n=1,n/a n=0,0.250"
    assert lines[7] == "  crop916c+speed125p,n/a n=0,1.000[0.207-1.000] n=1,n/a"
    assert "  positives: 1 (audio-eligible 1, no-audio 0)" in lines
    assert "  negatives: 1" in lines
    assert lines[-3] == "help[2]:"


def test_evaluate_writes_one_csv_row_per_query(workspace, monkeypatch, capsys):
    _run(
        monkeypatch, capsys, "evaluate", "--split", "dev",
        "--db", "index.db", "--manifest", "manifest.csv",
    )
    (csv_path,) = (workspace / "reports").glob("*_dev_queries.csv")
    with csv_path.open(newline="") as fh:
        assert len(list(csv.reader(fh))) == 3


def test_evaluate_refuses_test_split_without_milestone(workspace, monkeypatch, capsys):
    code, out = _run(monkeypatch, capsys, "evaluate", "--split", "test")
    assert code == 1
    assert out.startswith("error: test split is reported only at milestones\nhelp[1]:")


def test_evaluate_missing_index_is_an_error(workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "evaluate", "--split", "dev",
        "--db", "missing.db", "--manifest", "manifest.csv",
    )
    assert code == 1
    assert out.startswith("error: index not found at missing.db")


def test_evaluate_empty_split_is_explicit(workspace, monkeypatch, capsys):
    code, out = _run(
        monkeypatch, capsys, "evaluate", "--split", "test", "--milestone",
        "--db", "index.db", "--manifest", "manifest.csv",
    )
    assert code == 1
    assert out.startswith("error: queries: 0 in split=test of manifest.csv")


def test_evaluate_unknown_flag_exits_2(workspace, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["sceneit", "evaluate", "--split", "dev", "--bogus"])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 2
