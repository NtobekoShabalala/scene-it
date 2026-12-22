"""Command-line interface for Scene-It.

Subcommands:

    sceneit query <clip> [--db PATH] [--video-db PATH]
                  [--threshold FLOAT] [--video-threshold FLOAT]
                  [--portrait-threshold FLOAT] [--json]
    sceneit evaluate --split {dev,test,realworld} [--milestone] [--sealed]
                     [--seed N] [--db PATH] [--video-db PATH] [--manifest PATH]
                     [--threshold FLOAT] [--video-threshold FLOAT]
                     [--portrait-threshold FLOAT]
    sceneit serve [--host 127.0.0.1] [--port 8765] [--cors-origin URL ...]
                  [--db PATH] [--video-db PATH] [--threshold FLOAT]
                  [--video-threshold FLOAT] [--portrait-threshold FLOAT]

Output follows the AXI format documented in AGENTS.md:
  stdout = data (the result, or `error:` plus `help[]`)
  stderr = progress only
  query --json = one JSON object instead (query.answer_to_dict, error_to_dict)
  serve = startup lines on stdout, then the HTTP service (docs/api.md)
  exit 0 = ok (including no-match), 1 = error, 2 = unknown flag or command
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType

import numpy as np

from sceneit import evaluate, fusion, query, realworld
from sceneit.config import DEFAULT_SEED, SERVE_CORS_ORIGINS, SERVE_HOST, SERVE_PORT
from sceneit.index import CONFIDENCE_THRESHOLD, DB_PATH, open_db
from sceneit.video_index import (
    VIDEO_CONFIDENCE_THRESHOLD,
    VIDEO_DB_PATH,
    open_video_db,
)
from sceneit.voting import MAX_CLIP_S

HIT, MISS, NO_AUDIO = "hit", "miss", "no-audio"

# Printed in place of the start time of a clip that has no single one.
SEVERAL_SCENES = "edit of several scenes"

_BUILD_HELP = {
    evaluate.AUDIO: "Run `scripts/build_index.py` to build the audio index",
    evaluate.VIDEO: "Run `scripts/build_video_index.py` to build the video index",
}

# A `query` error that is not about the clip (the clip's own: query.CLIP_ERROR_CODES;
# any other failure: query.INTERNAL).
INDEX_MISSING = "index_missing"

_LENGTH_HELP = f"Provide a clip of {query.MIN_CLIP_S:g}-{MAX_CLIP_S:g} s"
_CLIP_HELP = {
    query.NOT_FOUND: "Provide a valid clip path",
    query.UNREADABLE: "Check the file with `ffprobe <clip>`",
    query.NO_VIDEO: "Provide a clip with a video stream",
    query.TOO_SHORT: _LENGTH_HELP,
    query.TOO_LONG: _LENGTH_HELP,
}
assert set(_CLIP_HELP) == set(query.CLIP_ERROR_CODES)


def _print_error(message: str, fix: str, problems: list[str] | None = None) -> int:
    """Print an AXI error, its problems if any, and one help line; return exit code 1."""
    print(f"error: {message}")
    if problems:
        print(f"problems[{len(problems)}]:")
        for problem in problems:
            print(f"  {problem}")
    print("help[1]:")
    print(f"  {fix}")
    return 1


def _missing_index(args: argparse.Namespace) -> tuple[str, str] | None:
    """(message, fix) if either index file is missing."""
    for path_name, db in ((evaluate.AUDIO, args.db), (evaluate.VIDEO, args.video_db)):
        if not Path(db).exists():
            return f"{path_name} index not found at {db}", _BUILD_HELP[path_name]
    return None


def _thresholds(args: argparse.Namespace) -> fusion.Thresholds:
    return fusion.Thresholds(audio=args.threshold, landscape=args.video_threshold,
                             portrait=args.portrait_threshold)


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


def _print_query_error(args: argparse.Namespace, code: str, message: str, fix: str) -> int:
    """The error as JSON (--json) or AXI; return exit code 1."""
    if args.json:
        print(json.dumps(query.error_to_dict(code, message)))
        return 1
    return _print_error(message, fix)


def _match_lines(answer: query.ClipAnswer) -> list[str]:
    """The decision. Without a match: the best score, never a film name."""
    score, threshold = query.shown_score(answer)
    fused = answer.fused
    if not fused.accepted:
        return [f"matches: 0 (best confidence {score:.4f}, threshold {threshold})"]
    start, speed = ((SEVERAL_SCENES, evaluate.NOT_AVAILABLE) if fused.several_scenes else
                    (f"{fused.start_s:.3f}", f"{fused.speed:.4f}"))
    return ["matches: 1", f"film_id: {fused.film_id}", f"start_s: {start}",
            f"speed: {speed}", f"confidence: {score:.4f} (threshold {threshold})"]


def _audio_status(report: query.PathReport) -> str:
    """no-audio also covers a silent track: no hashes, so nothing to score."""
    if report.score is None:
        return NO_AUDIO
    return HIT if report.clears else MISS


def _result_row(name: str, report: query.PathReport) -> str:
    """One path's score, signal and threshold (video: also its film images); its
    film and start if the report shows them (query.PathReport)."""
    na = evaluate.NOT_AVAILABLE
    film = na if report.film_id is None else report.film_id
    start = na if report.start_s is None else f"{report.start_s:.3f}"
    score = na if report.score is None else f"{report.score:.4f}"
    images = "" if report.film_images is None else f", film_images {report.film_images}"
    return (f"  {name},{film},{start},{score} "
            f"({report.signal}, threshold {report.threshold}{images})")


def _format_answer(clip_name: str, answer: query.ClipAnswer) -> str:
    """The AXI output of `sceneit query`: decision, paths, per-path table, help."""
    return "\n".join([
        f"query: {clip_name} ({answer.clip.duration_s:.1f} s)",
        *_match_lines(answer),
        f"paths: audio={_audio_status(answer.audio)} "
        f"video={HIT if answer.video.clears else MISS}",
        f"decided_by: {answer.fused.branch}",
        f"results[{len(query.PATHS)}]{{path,film_id,start_s,score}}:",
        *(_result_row(name, answer.path(name)) for name in query.PATHS),
        "help[1]:",
        "  Run `sceneit evaluate --split dev`",
    ])


def _run_query_clip(args: argparse.Namespace) -> query.ClipAnswer:
    audio_conn = open_db(args.db, create=False)
    video_conn = open_video_db(args.video_db, create=False)
    try:
        return query.query_clip(args.clip, audio_conn, video_conn, _thresholds(args))
    finally:
        audio_conn.close()
        video_conn.close()


def _query(args: argparse.Namespace) -> int:
    """Run the query subcommand.  Returns an exit code."""
    missing = _missing_index(args)
    if missing is not None:
        return _print_query_error(args, INDEX_MISSING, *missing)
    try:
        answer = _run_query_clip(args)
    except query.ClipError as error:
        return _print_query_error(args, error.code, str(error), _CLIP_HELP[error.code])
    except Exception as error:
        return _print_query_error(args, query.INTERNAL, query.internal_message(error),
                                  "Check that ffmpeg and ffprobe are installed")
    if args.json:
        print(json.dumps(query.answer_to_dict(answer)))
    else:
        print(_format_answer(Path(args.clip).name, answer))
    return 0


# ---------------------------------------------------------------------------
# evaluate
# ---------------------------------------------------------------------------


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)


def _split_flag_error(args: argparse.Namespace) -> int | None:
    """Exit code 1 if the split is held back and its flag is missing (or misused)."""
    if args.split == "test" and not args.milestone:
        return _print_error(
            "test split is reported only at milestones",
            "Run `sceneit evaluate --split test --milestone`",
        )
    if args.split == realworld.SPLIT and not args.sealed:
        return _print_error(
            "realworld split is queried once, as pre-registered",
            "Run `sceneit evaluate --split realworld --sealed --seed <seed>`",
        )
    if args.sealed and args.split != realworld.SPLIT:
        return _print_error(
            f"--sealed is for --split realworld only, not {args.split}",
            f"Run `sceneit evaluate --split {args.split}`",
        )
    return None


def _realworld_spent() -> list[Path]:
    """Query CSVs of earlier real-world runs: one existing means the set is spent."""
    return sorted(evaluate.REPORTS_DIR.glob(f"*_{realworld.SPLIT}_queries.csv"))


def _seal_error(manifest: Path) -> int | None:
    """Exit code 1 unless the frozen real-world set is unchanged and unqueried."""
    try:
        rows = realworld.load_realworld_manifest(manifest)
    except (AssertionError, ValueError, KeyError) as error:
        return _print_error(f"{manifest} unreadable: {error}",
                            f"Restore it: `git checkout -- {manifest}`")
    problems = realworld.seal_errors(realworld.CHECKSUMS_PATH, manifest, rows)
    if problems:
        return _print_error(
            f"real-world set does not match {realworld.CHECKSUMS_PATH}",
            f"Restore the frozen files; check with `shasum -a 256 -c {realworld.CHECKSUMS_PATH}`",
            problems)
    spent = _realworld_spent()
    if spent:
        return _print_error(
            f"real-world set is spent: already queried ({spent[0].as_posix()})",
            "Report from that CSV: `scripts/realworld_report.py <queries_csv> --split realworld`")
    return None


def _evaluate_input_error(args: argparse.Namespace, manifest: Path) -> int | None:
    """Return exit code 1 (after printing why) if evaluate cannot start."""
    flag_error = _split_flag_error(args)
    if flag_error is not None:
        return flag_error
    if not manifest.exists():
        return _print_error(
            f"manifest not found at {manifest}",
            "Run `scripts/build_clips.py` then `scripts/apply_distortions.py`",
        )
    if args.split == realworld.SPLIT:
        seal_error = _seal_error(manifest)
        if seal_error is not None:
            return seal_error
    missing = _missing_index(args)
    return None if missing is None else _print_error(*missing)


def _run_split(args: argparse.Namespace, rows) -> list[evaluate.QueryRecord]:
    film_audio = evaluate.source_has_audio(row.film_id for row in rows)
    audio_conn = open_db(args.db, create=False)
    video_conn = open_video_db(args.video_db, create=False)
    try:
        return evaluate.run_queries(audio_conn, video_conn, rows, film_audio,
                                    thresholds=_thresholds(args))
    finally:
        audio_conn.close()
        video_conn.close()


def _evaluate(args: argparse.Namespace) -> int:
    """Run the evaluate subcommand.  Returns an exit code."""
    manifest = Path(args.manifest or evaluate.default_manifest(args.split))
    input_error = _evaluate_input_error(args, manifest)
    if input_error is not None:
        return input_error
    rows = evaluate.load_split(manifest, args.split)
    if not rows:
        return _print_error(
            f"queries: 0 in split={args.split} of {manifest}",
            "Run `scripts/apply_distortions.py` to populate the manifest",
        )
    stamp = datetime.now().strftime(evaluate.REPORT_STAMP_FORMAT)
    csv_path = evaluate.queries_csv_path(args.split, stamp)
    if csv_path.exists():
        return _print_error(f"{csv_path} already exists", "Re-run in a minute")

    _seed_everything(args.seed)
    records = _run_split(args, rows)
    labels = evaluate.realworld_labels(manifest) if args.split == realworld.SPLIT else None
    thresholds = _thresholds(args)
    evaluate.write_queries_csv(records, csv_path, thresholds, labels)
    index_mb = {
        evaluate.AUDIO: evaluate.index_size_mb(args.db),
        evaluate.VIDEO: evaluate.index_size_mb(args.video_db),
    }
    print(evaluate.format_report(
        args.split, args.seed, thresholds, records, index_mb, csv_path,
    ), end="")
    return 0


# ---------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------

# Hosts that only this machine can reach.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})


def _serve_input_error(args: argparse.Namespace, origins: tuple[str, ...],
                       serve: ModuleType) -> int | None:
    """Exit code 1 (after printing why) if the service cannot start; serve is
    the sceneit.serve module, imported by the caller."""
    missing = _missing_index(args)
    if missing is not None:
        return _print_error(*missing)
    foreign = [origin for origin in origins if not serve.is_local_origin(origin)]
    if foreign:
        return _print_error(f"CORS origin is not on this machine: {foreign[0]}",
                            "Pass `--cors-origin http://localhost:<port>`")
    problem = serve.port_problem(args.host, args.port)
    if problem is not None:
        return _print_error(f"cannot listen on {args.host}:{args.port}: {problem}",
                            "Run `sceneit serve --port <port>`")
    return None


def _serve(args: argparse.Namespace) -> int:
    """Run the serve subcommand until Ctrl-C.  Returns an exit code."""
    from sceneit import serve   # here, so that query and evaluate never load FastAPI

    origins = tuple(args.cors_origin) if args.cors_origin else SERVE_CORS_ORIGINS
    input_error = _serve_input_error(args, origins, serve)
    if input_error is not None:
        return input_error
    settings = serve.ServeSettings(audio_db=Path(args.db), video_db=Path(args.video_db),
                                   thresholds=_thresholds(args), cors_origins=origins)
    try:
        app = serve.create_app(settings)
    except serve.ServeSetupError as error:
        return _print_error(error.message, error.fix)
    if args.host not in LOOPBACK_HOSTS:
        print(f"warning: --host {args.host} accepts connections from other machines",
              file=sys.stderr)
    print(serve.startup_text(app.state.service, args.host, args.port), flush=True)
    serve.run(app, args.host, args.port)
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
    e.add_argument("--split", required=True, choices=["dev", "test", realworld.SPLIT])
    e.add_argument(
        "--milestone",
        action="store_true",
        help="Required with --split test: test numbers are reported at milestones only.",
    )
    e.add_argument(
        "--sealed",
        action="store_true",
        help="Required with --split realworld: the frozen set is queried once, as "
             "pre-registered; refused if any checksum differs or it was queried before.",
    )
    e.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"(default: {DEFAULT_SEED})")
    e.add_argument(
        "--manifest",
        default=None,
        help=f"(default: {evaluate.MANIFEST_PATH}; realworld: {realworld.MANIFEST_PATH})",
    )
    _add_index_arguments(e)


def _add_query_parser(sub: argparse._SubParsersAction) -> None:
    q = sub.add_parser("query", help="Query the audio and video indexes with a clip.")
    q.add_argument("clip", help="Path to the query clip.")
    q.add_argument("--json", action="store_true", help="Print one JSON object.")
    _add_index_arguments(q)


def _add_serve_parser(sub: argparse._SubParsersAction) -> None:
    s = sub.add_parser("serve", help="Serve the matcher to the GUI over local HTTP "
                                     "(see docs/api.md).")
    s.add_argument("--host", default=SERVE_HOST, help=f"(default: {SERVE_HOST})")
    s.add_argument("--port", default=SERVE_PORT, type=int, help=f"(default: {SERVE_PORT})")
    s.add_argument("--cors-origin", action="append", default=None, metavar="URL",
                   help="a local origin allowed to call the service; repeat for more "
                        f"(default: {' '.join(SERVE_CORS_ORIGINS)})")
    _add_index_arguments(s)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sceneit",
        description="Find the source film of a short distorted clip.",
    )
    sub = parser.add_subparsers(dest="command")
    _add_evaluate_parser(sub)
    _add_query_parser(sub)
    _add_serve_parser(sub)

    args = parser.parse_args()

    if args.command == "query":
        sys.exit(_query(args))
    elif args.command == "evaluate":
        sys.exit(_evaluate(args))
    elif args.command == "serve":
        sys.exit(_serve(args))
    else:
        parser.print_help()
        sys.exit(2)
