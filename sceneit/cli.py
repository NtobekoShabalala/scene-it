"""Command-line interface for Scene-It.

Subcommands:

    sceneit query <clip> [--db PATH] [--video-db PATH]
                  [--threshold FLOAT] [--video-threshold FLOAT]
    sceneit evaluate --split {dev,test} [--milestone] [--seed N] [--db PATH]
                     [--video-db PATH] [--manifest PATH]
                     [--threshold FLOAT] [--video-threshold FLOAT]

Output follows the AXI format documented in AGENTS.md:
  stdout = data (the result, or `error:` plus `help[]`)
  stderr = progress only
  exit 0 = ok (including no-match), 1 = error, 2 = unknown flag or command
"""

from __future__ import annotations

import argparse
import random
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

from sceneit import evaluate, fusion
from sceneit.config import DEFAULT_SEED
from sceneit.audio_query import query_index
from sceneit.index import CONFIDENCE_THRESHOLD, DB_PATH, QueryResult, open_db
from sceneit.ingest import film_duration
from sceneit.video_index import (
    VIDEO_CONFIDENCE_THRESHOLD,
    VIDEO_DB_PATH,
    open_video_db,
    query_video_index,
)

HIT, MISS, NO_AUDIO = "hit", "miss", "no-audio"

_BUILD_HELP = {
    evaluate.AUDIO: "Run `scripts/build_index.py` to build the audio index",
    evaluate.VIDEO: "Run `scripts/build_video_index.py` to build the video index",
}


def _print_error(message: str, fix: str) -> int:
    """Print an AXI error with one help line; return exit code 1."""
    print(f"error: {message}")
    print("help[1]:")
    print(f"  {fix}")
    return 1


def _missing_index_error(args: argparse.Namespace) -> int | None:
    """Exit code 1 (after printing why) if either index file is missing."""
    for path_name, db in ((evaluate.AUDIO, args.db), (evaluate.VIDEO, args.video_db)):
        if not Path(db).exists():
            return _print_error(f"{path_name} index not found at {db}", _BUILD_HELP[path_name])
    return None


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


CONFIDENCE, OTHER_FILMS = "confidence", "other_films"


def _thresholds(args: argparse.Namespace) -> fusion.Thresholds:
    return fusion.Thresholds(audio=args.threshold, landscape=args.video_threshold,
                             portrait=args.portrait_threshold)


def _answer(path: str, result: QueryResult | None, portrait: bool,
            thresholds: fusion.Thresholds) -> fusion.PathAnswer:
    """The answer fusion judges (sceneit.fusion); NO_ANSWER without a result."""
    if result is None:
        return fusion.NO_ANSWER
    film = result.film_id
    start = result.start_s if film is not None else None
    if path == evaluate.AUDIO:
        return fusion.audio_answer(film, start, result.confidence, result.line_valid, thresholds)
    return fusion.video_answer(film, start, result.confidence, result.other_films,
                               result.line_valid, portrait, thresholds)


def _path_status(result: QueryResult | None, answer: fusion.PathAnswer, empty: str) -> str:
    """hit / miss for one path by the fusion rule; `empty` when it produced no hashes."""
    if result is None:
        return empty
    return HIT if answer.clears() else MISS


def _result_row(name: str, result: QueryResult | None, signal: str, threshold: float) -> str:
    """One path's answer, its score (signal) and threshold."""
    na = evaluate.NOT_AVAILABLE
    if result is None or result.film_id is None:
        score = na if result is None else f"{result.confidence:.4f}"
        return f"  {name},{na},{na},{score} ({signal}, threshold {threshold})"
    value = result.other_films if signal == OTHER_FILMS else result.confidence
    return (f"  {name},{result.film_id},{result.start_s:.3f},"
            f"{value:.4f} ({signal}, threshold {threshold})")


def _run_both_paths(args, clip: Path) -> tuple[QueryResult | None, QueryResult | None]:
    audio_conn = open_db(args.db, create=False)
    video_conn = open_video_db(args.video_db, create=False)
    try:
        return (query_index(audio_conn, clip, accept_threshold=_thresholds(args).audio),
                query_video_index(video_conn, clip))
    finally:
        audio_conn.close()
        video_conn.close()


def _query(args: argparse.Namespace) -> int:
    """Run the query subcommand.  Returns an exit code."""
    clip = Path(args.clip)
    if not clip.exists():
        return _print_error(f"clip not found: {clip}", "Provide a valid clip path")
    try:
        duration = film_duration(clip)
    except Exception as exc:
        return _print_error(f"cannot probe {clip.name}: {exc}", "Check that ffprobe is installed")
    missing = _missing_index_error(args)
    if missing is not None:
        return missing
    try:
        audio, video = _run_both_paths(args, clip)
        portrait = video is not None and evaluate.clip_is_portrait(clip)
    except Exception as exc:
        return _print_error(f"query failed: {exc}", "Run `sceneit evaluate --split dev`")

    thresholds = _thresholds(args)
    audio_answer = _answer(evaluate.AUDIO, audio, portrait, thresholds)
    video_answer = _answer(evaluate.VIDEO, video, portrait, thresholds)
    video_signal = OTHER_FILMS if portrait else CONFIDENCE
    print(f"query: {clip.name} ({duration:.1f} s)")
    print(f"paths: audio={_path_status(audio, audio_answer, NO_AUDIO)} "
          f"video={_path_status(video, video_answer, MISS)}")
    print("results[2]{path,film_id,start_s,score}:")
    print(_result_row(evaluate.AUDIO, audio, CONFIDENCE, thresholds.audio))
    print(_result_row(evaluate.VIDEO, video, video_signal, video_answer.threshold
                      if video is not None else thresholds.landscape))
    print("help[1]:")
    print("  Run `sceneit evaluate --split dev`")
    return 0


# ---------------------------------------------------------------------------
# evaluate
# ---------------------------------------------------------------------------


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)


def _evaluate_input_error(args: argparse.Namespace) -> int | None:
    """Return exit code 1 (after printing why) if evaluate cannot start."""
    if args.split == "test" and not args.milestone:
        return _print_error(
            "test split is reported only at milestones",
            "Run `sceneit evaluate --split test --milestone`",
        )
    if not Path(args.manifest).exists():
        return _print_error(
            f"manifest not found at {args.manifest}",
            "Run `scripts/build_clips.py` then `scripts/apply_distortions.py`",
        )
    return _missing_index_error(args)


def _run_split(args: argparse.Namespace, rows) -> list[evaluate.QueryRecord]:
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    audio_conn = open_db(args.db, create=False)
    video_conn = open_video_db(args.video_db, create=False)
    try:
        return evaluate.run_queries(audio_conn, video_conn, rows, film_audio,
                                    audio_threshold=_thresholds(args).audio)
    finally:
        audio_conn.close()
        video_conn.close()


def _evaluate(args: argparse.Namespace) -> int:
    """Run the evaluate subcommand.  Returns an exit code."""
    input_error = _evaluate_input_error(args)
    if input_error is not None:
        return input_error
    rows = evaluate.load_manifest(args.manifest, args.split)
    if not rows:
        return _print_error(
            f"queries: 0 in split={args.split} of {args.manifest}",
            "Run `scripts/apply_distortions.py` to populate the manifest",
        )
    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    csv_path = evaluate.queries_csv_path(args.split, stamp)
    if csv_path.exists():
        return _print_error(f"{csv_path} already exists", "Re-run in a minute")

    _seed_everything(args.seed)
    records = _run_split(args, rows)
    evaluate.write_queries_csv(records, csv_path)
    thresholds = _thresholds(args)
    index_mb = {
        evaluate.AUDIO: evaluate.index_size_mb(args.db),
        evaluate.VIDEO: evaluate.index_size_mb(args.video_db),
    }
    print(evaluate.format_report(
        args.split, args.seed, thresholds, records, index_mb, csv_path,
    ), end="")
    return 0


# ---------------------------------------------------------------------------
# argument parsing
# ---------------------------------------------------------------------------


def _add_index_arguments(parser: argparse.ArgumentParser) -> None:
    """--db, --video-db and both thresholds, shared by query and evaluate."""
    parser.add_argument("--db", default=str(DB_PATH), help=f"audio index (default: {DB_PATH})")
    parser.add_argument(
        "--video-db", default=str(VIDEO_DB_PATH), help=f"video index (default: {VIDEO_DB_PATH})"
    )
    parser.add_argument(
        "--threshold", default=CONFIDENCE_THRESHOLD, type=float,
        help=f"audio confidence threshold (default: {CONFIDENCE_THRESHOLD})",
    )
    parser.add_argument(
        "--video-threshold", default=VIDEO_CONFIDENCE_THRESHOLD, type=float,
        help=f"landscape video confidence threshold (default: {VIDEO_CONFIDENCE_THRESHOLD})",
    )
    parser.add_argument(
        "--portrait-threshold", default=fusion.DEFAULT_THRESHOLDS.portrait, type=float,
        help="portrait video other_films threshold "
             f"(default: {fusion.DEFAULT_THRESHOLDS.portrait})",
    )


def _add_evaluate_parser(sub: argparse._SubParsersAction) -> None:
    e = sub.add_parser("evaluate", help="Run every manifest query in a split.")
    e.add_argument("--split", required=True, choices=["dev", "test"])
    e.add_argument(
        "--milestone",
        action="store_true",
        help="Required with --split test: test numbers are reported at milestones only.",
    )
    e.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"(default: {DEFAULT_SEED})")
    e.add_argument(
        "--manifest",
        default=str(evaluate.MANIFEST_PATH),
        help=f"(default: {evaluate.MANIFEST_PATH})",
    )
    _add_index_arguments(e)


def _add_query_parser(sub: argparse._SubParsersAction) -> None:
    q = sub.add_parser("query", help="Query the audio and video indexes with a clip.")
    q.add_argument("clip", help="Path to the query clip.")
    _add_index_arguments(q)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sceneit",
        description="Find the source film of a short distorted clip.",
    )
    sub = parser.add_subparsers(dest="command")
    _add_evaluate_parser(sub)
    _add_query_parser(sub)

    args = parser.parse_args()

    if args.command == "query":
        sys.exit(_query(args))
    elif args.command == "evaluate":
        sys.exit(_evaluate(args))
    else:
        parser.print_help()
        sys.exit(2)
