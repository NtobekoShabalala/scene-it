#!/usr/bin/env python3
"""Task S-1 check: `sceneit serve` answers exactly as `sceneit query --json` does.

Run from the project root, with the service already running:

    .venv/bin/sceneit serve &
    .venv/bin/python scripts/check_serve_identity.py --url http://127.0.0.1:8765 --seed 1234

Draws CLIP_COUNT dev clips by seed: NEGATIVE_COUNT negatives, and positives of
as many different distortion types. Dev only: never test or real-world clips.
Each clip is uploaded to POST /query and also run through `sceneit query --json`
(the same venv's executable). Identical means:
  - the stream ends with an answer (or an error), whose data without `titles`
    equals the CLI's JSON;
  - `titles` names exactly the film_ids shown, with their ingest.FILM_TITLES;
  - the stage events come in query.STAGES order, starting with reading and
    ending with decision (an answer only).
Thresholds are the defaults on both sides.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import httpx
import numpy as np

from sceneit import ingest, query, serve
from sceneit.config import DEFAULT_SEED
from sceneit.manifest import MANIFEST_PATH, ManifestRow, load_manifest

CLIP_COUNT = 5        # set by the task
NEGATIVE_COUNT = 1    # the rest are positives, one per distortion type
SPLIT = "dev"
# A query takes about 1-3 s; a cold first one longer.
REQUEST_TIMEOUT_S = 120.0
SCENEIT = Path(sys.executable).with_name("sceneit")


def draw(rows: list[ManifestRow], count: int, seed: int) -> list[ManifestRow]:
    """NEGATIVE_COUNT negatives and count - NEGATIVE_COUNT positives of distinct
    distortion types, picked in a seeded shuffle; sorted by path."""
    assert all(row.split == SPLIT for row in rows), "dev clips only"
    rng = np.random.default_rng(seed)
    ordered = sorted(rows, key=lambda row: row.path.as_posix())
    shuffled = [ordered[i] for i in rng.permutation(len(ordered))]
    negatives = [row for row in shuffled if not row.in_catalogue][:NEGATIVE_COUNT]
    positives: dict[str, ManifestRow] = {}
    for row in shuffled:
        if row.in_catalogue and len(positives) < count - len(negatives):
            positives.setdefault(row.distortion_type, row)
    picked = negatives + list(positives.values())
    assert len(picked) == count, f"only {len(picked)} clips fit the rule"
    return sorted(picked, key=lambda row: row.path.as_posix())


def served_events(url: str, clip: Path) -> list[tuple[str, dict]]:
    with clip.open("rb") as fh:
        response = httpx.post(f"{url}/query", files={serve.UPLOAD_FIELD: (clip.name, fh)},
                              timeout=REQUEST_TIMEOUT_S)
    response.raise_for_status()
    return serve.parse_sse(response.text)


def cli_json(clip: Path) -> dict:
    result = subprocess.run([str(SCENEIT), "query", str(clip), "--json"],
                            capture_output=True, text=True)
    return json.loads(result.stdout)


def _shown_films(data: dict) -> set[str]:
    return {data[part]["film_id"] for part in ("fused", *query.PATHS)} - {None}


def problems(events: list[tuple[str, dict]], printed: dict) -> list[str]:
    """Why the served events differ from the CLI's JSON; [] if identical."""
    if not events:
        return ["no events"]
    (final, data), stages = events[-1], [d.get("stage") for n, d in events[:-1]]
    found = []
    if final not in (serve.EVENT_ANSWER, serve.EVENT_ERROR):
        found.append(f"last event is {final}")
    if any(name != serve.EVENT_STAGE for name, _ in events[:-1]):
        found.append("an event other than stage before the last")
    if stages != [stage for stage in query.STAGES if stage in stages] or (
            stages[:1] != [query.STAGE_READING]):
        found.append(f"stages out of order: {stages}")
    if final == serve.EVENT_ANSWER:
        if stages[-1:] != [query.STAGE_DECISION]:
            found.append(f"answer without the decision stage: {stages}")
        titles = data.get(serve.TITLES_KEY)
        if titles != {f: ingest.FILM_TITLES[f] for f in _shown_films(data)}:
            found.append(f"titles {titles}")
        data = {k: v for k, v in data.items() if k != serve.TITLES_KEY}
    if data != printed:
        found.append("data differs from `sceneit query --json`")
    return found


def _branch(events: list[tuple[str, dict]]) -> str:
    final, data = events[-1] if events else ("none", {})
    return data["fused"]["branch"] if final == serve.EVENT_ANSWER else data["error"]["code"]


def format_report(url: str, seed: int, checked: list[tuple[ManifestRow, str, list[str]]]) -> str:
    """checked: (row, branch or error code, problems)."""
    same = sum(not found for _, _, found in checked)
    lines = [f"url: {url}", f"seed: {seed}", f"identical: {same}/{len(checked)}",
             f"clips[{len(checked)}]{{clip,in_catalogue,distortion,branch,same}}:"]
    lines += [f"  {row.path.name},{str(row.in_catalogue).lower()},{row.distortion_type},"
              f"{branch},{'yes' if not found else 'NO: ' + '; '.join(found)}"
              for row, branch, found in checked]
    lines += ["help[1]:", "  Run `sceneit query <clip> --json`"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    try:
        rows = draw(load_manifest(MANIFEST_PATH, SPLIT), CLIP_COUNT, args.seed)
        checked = []
        for row in rows:
            print(row.path.name, file=sys.stderr)
            events = served_events(args.url, row.path)
            checked.append((row, _branch(events), problems(events, cli_json(row.path))))
    except (OSError, AssertionError, httpx.HTTPError, json.JSONDecodeError) as error:
        print(f"error: {error}")
        print("help[1]:\n  Start the service first: `sceneit serve`")
        return 1
    print(format_report(args.url, args.seed, checked), end="")
    return 0 if all(not found for _, _, found in checked) else 1


if __name__ == "__main__":
    sys.exit(main())
