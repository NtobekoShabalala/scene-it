"""scripts/add_film_durations.py: verified backup, then the films table, idempotent."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

from sceneit.film_durations import DurationMismatchError, film_seconds

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
_spec = importlib.util.spec_from_file_location("add_film_durations",
                                               SCRIPTS / "add_film_durations.py")
afd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(afd)

DURATIONS = {"a": 100.25, "b": 3600.5}


@pytest.fixture
def old_index(tmp_path):
    """An index from before F3a: a hashes table, no films table."""
    db = tmp_path / "index.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE hashes (hash INTEGER, film_id TEXT, t_anchor INTEGER)")
        conn.executemany("INSERT INTO hashes VALUES (?, ?, ?)", [(1, "a", 2), (3, "b", 4)])
    return db


def test_migration_backs_up_then_adds_every_duration(old_index, tmp_path):
    result = afd.migrate(old_index, DURATIONS, "stamp", tmp_path / "backup")
    assert (result.added, result.skipped, result.tables_checked) == (2, 0, 1)
    with sqlite3.connect(result.backup) as backup:
        assert afd.table_row_counts(backup) == {"hashes": 2}
    with sqlite3.connect(old_index) as conn:
        assert {f: film_seconds(conn, f) for f in DURATIONS} == DURATIONS
        assert afd.table_row_counts(conn) == {"films": 2, "hashes": 2}


def test_rerun_skips_stored_films(old_index, tmp_path):
    afd.migrate(old_index, DURATIONS, "one", tmp_path / "backup")
    again = afd.migrate(old_index, DURATIONS, "two", tmp_path / "backup")
    assert (again.added, again.skipped) == (0, 2)


def test_a_different_stored_value_fails_and_changes_nothing(old_index, tmp_path):
    afd.migrate(old_index, {"a": 1.0}, "one", tmp_path / "backup")
    with pytest.raises(DurationMismatchError):
        afd.migrate(old_index, {"a": 2.0, "b": 3.0}, "two", tmp_path / "backup")
    with sqlite3.connect(old_index) as conn:
        assert afd.table_row_counts(conn)["films"] == 1


def test_an_existing_backup_is_never_overwritten(old_index, tmp_path):
    afd.migrate(old_index, DURATIONS, "same", tmp_path / "backup")
    with pytest.raises(AssertionError, match="backup already exists"):
        afd.migrate(old_index, DURATIONS, "same", tmp_path / "backup")


def test_report_shape(old_index, tmp_path):
    result = afd.migrate(old_index, DURATIONS, "stamp", tmp_path / "backup")
    lines = afd.format_report([result], DURATIONS).splitlines()
    assert lines[0] == "films: 2"
    assert lines[1] == "indexes[1]{db,backup,tables_checked,added,skipped}:"
    assert lines[2].endswith(",1,2,0")
    assert lines[3:6] == ["durations[2]{film_id,duration_s}:", "  a,100.25", "  b,3600.5"]
    assert lines[6] == "help[2]:"


def test_missing_index_is_an_error_line(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(afd, "raw_durations", lambda ids: DURATIONS)
    monkeypatch.setattr(sys, "argv", ["add_film_durations.py", "--db", str(tmp_path / "none.db")])
    assert afd.main() == 1
    out = capsys.readouterr().out
    assert out.startswith("error: index not found") and "help[1]:" in out
