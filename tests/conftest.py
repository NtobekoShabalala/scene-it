"""Shared pytest fixtures."""

import sqlite3

import numpy as np
import pytest

from sceneit.config import DEFAULT_SEED
from sceneit.film_durations import create_films_table, store_film_seconds


@pytest.fixture
def rng() -> np.random.Generator:
    """A seeded numpy generator, identical on every run."""
    return np.random.default_rng(DEFAULT_SEED)


@pytest.fixture
def films_conn():
    """films_conn({"film_id": seconds}): an in-memory database holding only a
    films table, for line validity on hand-made results. Indexes built from
    real files store their films' durations themselves."""
    opened = []

    def make(durations: dict[str, float]) -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        create_films_table(conn)
        for film_id, seconds in durations.items():
            store_film_seconds(conn, film_id, seconds)
        opened.append(conn)
        return conn
    yield make
    for conn in opened:
        conn.close()
