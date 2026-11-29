"""Shared pytest fixtures."""

import numpy as np
import pytest

from sceneit.config import DEFAULT_SEED


@pytest.fixture
def rng() -> np.random.Generator:
    """A seeded numpy generator, identical on every run."""
    return np.random.default_rng(DEFAULT_SEED)


@pytest.fixture
def film_seconds(monkeypatch):
    """Seed ingest's per-process film-duration cache for films not in data/raw/.

    Synthetic test films have no raw file to probe; call
    film_seconds({"film_id": seconds}) before querying. Restored after the test.
    """
    from sceneit import ingest

    def seed(durations: dict[str, float]) -> None:
        for film_id, seconds in durations.items():
            monkeypatch.setitem(ingest._FILM_SECONDS, film_id, seconds)
    return seed
