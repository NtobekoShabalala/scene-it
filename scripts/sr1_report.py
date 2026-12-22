#!/usr/bin/env python3
"""Every table of task SR-1, from the CSVs of scripts/measure_sr1.py. Queries nothing.

Run from the project root; each argument takes one CSV or all parts of a step:

    .venv/bin/python scripts/sr1_report.py --finder <csv...> --views <csv...> \\
        --edges <csv...> --harm <csv...> --dev-baseline reports/2026-12-22_1255_dev_queries.csv

Only --finder is needed for the box tables, so the finder can be judged by box error
before any matching. Every proportion shows its n and Wilson 95% interval.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import find_video_box as fv  # noqa: E402  (sibling scripts)
import measure_multiscene as ms  # noqa: E402
import measure_sr1 as m  # noqa: E402
import multiscene_report as msr  # noqa: E402
import sr1_manifest as sm  # noqa: E402
from realworld_plan import print_error, table  # noqa: E402
from sr1_manifest import Box  # noqa: E402

from sceneit import evaluate, fusion, query  # noqa: E402

PICTURE, FUSED = "picture", "fused"
LIMITS = m.LIMITS
PORTRAIT, LANDSCAPE = "portrait", "landscape"
OUTSIDER, HIDDEN_FILM = "outsider", "true_film_hidden"
RIGHT_EDGE_PERCENT = 1.0   # an edge counts as right within this share of the box (set by the task)

# Written before any query (data/sr1_plan.md, docs/experiments.md): right film of 35
# catalogue segments from the picture, as (expected, lowest, highest).
EXPECTED = {
    "A": {"V0": (1, 0, 3), "V1": (20, 14, 27), "V2": (24, 17, 31), "V3": (17, 10, 25),
          "V4": (28, 21, 33)},
    "A0": {"V0": (2, 0, 5), "V1": (22, 16, 29), "V3": (19, 12, 27)},
    "B": {"V0": (0, 0, 2), "V1": (27, 22, 32), "V3": (22, 15, 30)},
    "C": {"V0": (27, 22, 32), "V1": (27, 22, 32), "V3": (25, 19, 31)},
    "D": {"V0": (0, 0, 1), "V1": (34, 32, 35), "V3": (28, 22, 34)},
    "E": {"V0": (0, 0, 1), "V1": (34, 32, 35), "V3": (22, 13, 31)},
    "F": {"V0": (0, 0, 1), "V1": (35, 33, 35), "V3": (31, 26, 35)},
    "G": {"V0": (0, 0, 1), "V1": (35, 34, 35), "V3": (29, 23, 34)},
    "H": {"V0": (0, 0, 1), "V1": (35, 34, 35), "V3": (24, 15, 32)}}

Recordings = dict[str, sm.Recording]


@dataclass(frozen=True)
class Shown:
    """One query and the recording it is about."""

    r: sm.Recording
    row: m.AnswerRow


# ---------------------------------------------------------------------------
# Outcomes
# ---------------------------------------------------------------------------


def answer_of(row: m.AnswerRow, channel: str) -> tuple[str, float | None, bool]:
    """(film, start, several scenes) as decided from the picture, or with the sound."""
    if channel == PICTURE:
        return row.picture_film, row.picture_start_s, row.picture_several
    return row.fused_film, row.fused_start_s, row.fused_several


def outcome(s: Shown, channel: str) -> str:
    """evaluate's own name for what the user would see."""
    film, start, several = answer_of(s.row, channel)
    truth = evaluate.ManifestRow(Path(s.r.path), s.r.film_id, s.r.true_start_s, s.r.layout,
                                 s.r.in_catalogue, s.r.split)
    return evaluate.classify(truth, evaluate.Decision(True, film or None, start, bool(film),
                                                      several_scenes=several))


def right_film(s: Shown, channel: str = PICTURE) -> bool:
    return outcome(s, channel) in evaluate.RIGHT_FILM


def noise_score(row: m.AnswerRow) -> float:
    """What the picture could be accepted with: 0 when the two-film-images rule stops it."""
    return row.score if row.images_ok else 0.0


def threshold_of(row: m.AnswerRow) -> float:
    return LIMITS.portrait if row.portrait else LIMITS.landscape


def strength(row: m.AnswerRow) -> float:
    """Score as a multiple of its threshold, to compare a portrait and a landscape query."""
    return noise_score(row) / threshold_of(row)


def outcome_cells(known: list[str], outside: list[str]) -> str:
    """n, right film, right time, flagged, wrong film; then outsiders and those accepted."""
    cells = [msr.share(o in kinds for o in known) for kinds in (
        evaluate.RIGHT_FILM, (evaluate.LOCATED,), (evaluate.SEVERAL_SCENES,), (evaluate.WRONG_FILM,))]
    return ",".join([str(len(known)), *cells, str(len(outside)),
                     msr.share(o == evaluate.FALSE_ACCEPT for o in outside)])


def outcome_row(name: str, some: list[Shown], channel: str) -> str:
    return f"{name}," + outcome_cells([outcome(s, channel) for s in some if s.r.in_catalogue],
                                      [outcome(s, channel) for s in some if not s.r.in_catalogue])


OUTCOME_COLUMNS = ("n,right_film,right_time,flagged_several,wrong_film,outsiders,"
                   "outsiders_accepted")


def outcome_tables(shown: list[Shown]) -> list[str]:
    present = [s for s in shown if s.row.mode == m.PRESENT]
    lines = []
    for channel in (PICTURE, FUSED):
        lines += table(f"{channel}_by_layout", f"layout,view,{OUTCOME_COLUMNS}", [
            outcome_row(f"{layout},{version}", some, channel)
            for layout in sm.LAYOUTS for version in m.VERSIONS
            if (some := [s for s in present if s.r.layout == layout and s.row.version == version])])
    lines += table("picture_v3_by_group", f"group,layout,{OUTCOME_COLUMNS}", [
        outcome_row(f"{group},{layout}", some, PICTURE)
        for group in sm.GROUPS for layout in sm.LAYOUTS
        if (some := [s for s in present if s.row.version == m.V3 and s.r.group == group
                     and s.r.layout == layout])])
    return lines


def totals_table(shown: list[Shown]) -> list[str]:
    """All layouts together: what the finder was designed on, and what it had never seen."""
    present = [s for s in shown if s.row.mode == m.PRESENT]
    return table("totals_by_group", f"group,view,answer,{OUTCOME_COLUMNS}", [
        outcome_row(f"{group},{version},{channel}", some, channel)
        for group in (*sm.GROUPS, "all") for version in (m.V0, m.V1, m.V3)
        for channel in (PICTURE, FUSED)
        if (some := [s for s in present if s.row.version == version and group in (s.r.group, "all")])])


def film_table(shown: list[Shown]) -> list[str]:
    """Right film per catalogue film and shape of the video: does cutting a film's own
    border break the match?"""
    rows = []
    known = [s for s in shown if s.row.mode == m.PRESENT and s.r.in_catalogue]
    for shape, layouts in ((LANDSCAPE, "DEFGH"), (PORTRAIT, sm.PORTRAIT_LAYOUTS)):
        for film in sorted({s.r.film_id for s in known}):
            some = [s for s in known if s.r.film_id == film and s.r.layout in layouts]
            cells = [msr.share(right_film(s) for s in some if s.row.version == version)
                     for version in (m.V0, m.V1, m.V3)]
            rows.append(f"{shape},{film}," + ",".join(cells))
    return table("right_film_by_film", "video_shape,film,v0,v1,v3", rows)


def wrong_answer_table(shown: list[Shown]) -> list[str]:
    """Every accepted answer that names a film it should not, from the picture or fused."""
    rows = [f"{s.row.version},{Path(s.r.path).stem},{channel},{answer_of(s.row, channel)[0]},"
            f"{s.row.score:.4f},{threshold_of(s.row):.4f},{s.row.film_images}"
            for s in shown for channel in (PICTURE, FUSED) if s.row.mode == m.PRESENT
            and outcome(s, channel) in (evaluate.WRONG_FILM, evaluate.FALSE_ACCEPT)]
    return table("wrong_answers", "view,clip,answer,named,score,threshold,film_images", rows)


def expectation_table(shown: list[Shown]) -> list[str]:
    rows = []
    for layout, views in EXPECTED.items():
        for version, (expected, low, high) in views.items():
            some = [s for s in shown if s.row.mode == m.PRESENT and s.r.in_catalogue
                    and s.r.layout == layout and s.row.version == version]
            got = sum(right_film(s) for s in some)
            rows.append(f"{layout},{version},{len(some)},{expected} ({low}-{high}),{got},"
                        f"{'yes' if low <= got <= high else 'NO'}")
    return table("expected_right_film", "layout,view,n,expected,got,in_range", rows)


def shape_table(shown: list[Shown]) -> list[str]:
    """Layouts A and A0 per film: does filling the sides (V2) or fitting windows (V4) help?"""
    rows = []
    for layout in m.REEL_LAYOUTS:
        some = [s for s in shown if s.row.mode == m.PRESENT and s.r.layout == layout
                and s.r.in_catalogue]
        for film in (*sorted({s.r.film_id for s in some}), "all"):
            cells = [msr.share(right_film(s) for s in some if s.row.version == version
                               and film in (s.r.film_id, "all")) for version in (m.V1, m.V2, m.V4)]
            rows.append(f"{layout},{film}," + ",".join(cells))
    return table("reel_shape", "layout,film,v1,v2,v4", rows)


def carried_table(shown: list[Shown]) -> list[str]:
    """Fused answers with the right film: is that film also what the sound says alone, and
    what the picture says alone?"""
    rows = []
    for layout in sm.LAYOUTS:
        for version in (m.V0, m.V1, m.V3):
            some = [s for s in shown if s.row.mode == m.PRESENT and s.r.in_catalogue
                    and s.r.layout == layout and s.row.version == version]
            if some:
                kinds = Counter((s.row.sound_film == s.r.film_id, right_film(s))
                                for s in some if right_film(s, FUSED))
                rows.append(f"{layout},{version},{len(some)},{sum(kinds.values())},{kinds[True, True]},"
                            f"{kinds[True, False]},{kinds[False, True]},{kinds[False, False]}")
    return table("who_carries_the_fused_answer",
                 "layout,view,n,fused_right,both,sound_only,picture_only,neither", rows)


# ---------------------------------------------------------------------------
# Noise
# ---------------------------------------------------------------------------


def noise_kind(s: Shown) -> str | None:
    """Which kind of wrong answer this query can only give; None for a normal positive."""
    if not s.r.in_catalogue:
        return OUTSIDER
    return HIDDEN_FILM if s.row.mode == m.HIDDEN else None


def noise_table(shown: list[Shown]) -> list[str]:
    rows = []
    for version in m.VERSIONS:
        for portrait in (True, False):
            for kind in (OUTSIDER, HIDDEN_FILM):
                some = [s for s in shown if s.row.version == version and noise_kind(s) == kind
                        and s.row.portrait == portrait]
                if some:
                    top = max(some, key=lambda s: noise_score(s.row))
                    limit = threshold_of(top.row)
                    rows.append(f"{version},{PORTRAIT if portrait else LANDSCAPE},{kind},{len(some)},"
                                f"{noise_score(top.row):.4f},{limit:.4f},"
                                f"{sum(noise_score(s.row) >= limit for s in some)},"
                                f"{Path(top.r.path).stem} -> {top.row.film or '-'}")
    return table("highest_wrong_score", "view,shape,noise,n,highest,threshold,at_or_above,clip", rows)


@dataclass(frozen=True)
class Whole:
    """What today's matcher says about the whole clip, as the rules below need it."""

    picture_named: bool
    fused_named: bool
    strength: float


# When to use the finder's crop instead of the whole clip, once the finder gave a box.
RULES: dict[str, Callable[[Whole, float], bool]] = {
    "whole": lambda whole, crop_strength: False,
    "crop": lambda whole, crop_strength: True,
    "both": lambda whole, crop_strength: crop_strength > whole.strength,
    "if_no_picture": lambda whole, crop_strength: not whole.picture_named,
    "if_no_answer": lambda whole, crop_strength: not whole.fused_named}


def whole_of(row: m.AnswerRow) -> Whole:
    """With the true film hidden the sound was not asked: it then names no film either."""
    picture = bool(row.picture_film)
    return Whole(picture, picture if row.mode == m.HIDDEN else bool(row.fused_film), strength(row))


def strategies(shown: list[Shown]) -> dict[str, list[Shown]]:
    """rule -> the answer kept for every recording. A tie keeps the whole screen."""
    by_clip: dict[tuple[str, str], dict[str, Shown]] = {}
    for s in shown:
        by_clip.setdefault((s.r.path, s.row.mode), {})[s.row.version] = s
    return {name: [v[m.V3] if use_crop(whole_of(v[m.V0].row), strength(v[m.V3].row)) else v[m.V0]
                   for v in by_clip.values()] for name, use_crop in RULES.items()}


def strategy_tables(shown: list[Shown]) -> list[str]:
    rows, noise = [], []
    for name, picked in strategies(shown).items():
        rows += [outcome_row(f"{name},{channel}", [s for s in picked if s.row.mode == m.PRESENT],
                             channel) for channel in (PICTURE, FUSED)]
        for kind in (OUTSIDER, HIDDEN_FILM):
            values = [strength(s.row) for s in picked if noise_kind(s) == kind]
            noise.append(f"{name},{kind},{len(values)},{max(values, default=0):.3f},"
                         f"{sum(v >= 1 for v in values)}")
    return (table("strategies", f"strategy,answer,{OUTCOME_COLUMNS}", rows)
            + table("strategy_noise", "strategy,noise,n,highest_as_share_of_threshold,at_or_above",
                    noise))


# ---------------------------------------------------------------------------
# The finder's boxes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Checked:
    """One cue's answer on one recording."""

    r: sm.Recording
    row: m.FinderRow


def edge_errors(found: Box, true: Box) -> tuple[float, float, float, float]:
    """left, right, top, bottom, in % of the true box's width or height. Above 0: too much
    of the screen is kept; below 0: the video is cut."""
    return (100 * (true.x - found.x) / true.w,
            100 * (found.x + found.w - true.x - true.w) / true.w,
            100 * (true.y - found.y) / true.h,
            100 * (found.y + found.h - true.y - true.h) / true.h)


def overlap(a: Box, b: Box) -> float:
    """Shared area ÷ area of the two together (1 = the same box)."""
    wide = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x))
    high = max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
    shared = wide * high
    return shared / (a.w * a.h + b.w * b.h - shared)


def right_box(found: Box, r: sm.Recording) -> bool:
    """Every edge within RIGHT_EDGE_PERCENT of the full frame or, for the three films with
    borders of their own, of the inner picture. The user's rule: neither is preferred."""
    full, inner = edge_errors(found, r.box), edge_errors(found, r.inner)
    return all(abs(a) <= RIGHT_EDGE_PERCENT
               or (r.film_id in sm.BORDER_FILMS and abs(b) <= RIGHT_EDGE_PERCENT)
               for a, b in zip(full, inner))


def verdict_cells(some: list[Checked]) -> str:
    """n, right box, wrong box, whole screen, not sure. Where the video fills the screen
    (layout C) "the whole screen" is the right box."""
    kinds = Counter()
    for c in some:
        whole_is_right = c.row.verdict == fv.WHOLE and c.r.box == c.r.screen
        if c.row.verdict == fv.BOX or whole_is_right:
            kinds["right" if whole_is_right or right_box(c.row.box, c.r) else "wrong"] += 1
        else:
            kinds[c.row.verdict] += 1
    right = evaluate.Proportion(kinds["right"], len(some))
    return (f"{len(some)},{right.k}/{right.n} {evaluate.format_proportion(right)},{kinds['wrong']},"
            f"{kinds[fv.WHOLE]},{kinds[fv.NOT_SURE]}")


VERDICT_COLUMNS = "n,right_box,wrong_box,whole_screen,not_sure"


def right_box_table(checked: list[Checked]) -> list[str]:
    """The combined answer, per group and layout, then per group and film."""
    rows = []
    for group in sm.GROUPS:
        some = [c for c in checked if c.row.cue == fv.COMBINED and c.r.group == group]
        parts = [(name, [c for c in some if c.r.layout == name]) for name in sm.LAYOUTS]
        parts += [(film, [c for c in some if c.r.film_id == film])
                  for film in sorted({c.r.film_id for c in some})]
        rows += [f"{group},{name},{verdict_cells(part)}" for name, part in [*parts, ("all", some)]
                 if part]
    return table("right_boxes", f"group,layout_or_film,{VERDICT_COLUMNS}", rows)


def box_kind(row: m.FinderRow, r: sm.Recording) -> str:
    """The finder's answer in one word, for asking whether the film was found with it."""
    if row.verdict == fv.NOT_SURE:
        return "not_sure"
    if row.verdict == fv.WHOLE:
        return "whole_screen_right" if r.box == r.screen else "whole_screen_wrong"
    if max(map(abs, edge_errors(row.box, r.box))) <= RIGHT_EDGE_PERCENT:
        return "full_frame"
    return "border_cut_off" if right_box(row.box, r) else "wrong_box"


def found_by_box_table(shown: list[Shown], rows: list[m.FinderRow]) -> list[str]:
    """Right film from the true box and from the found box, by what the finder answered."""
    kinds = {row.path: row for row in rows if row.cue == fv.COMBINED and row.kind == m.RECORDING}
    groups: dict[tuple[str, str], dict[str, list[bool]]] = {}
    for s in shown:
        if s.r.in_catalogue and s.row.mode == m.PRESENT and s.row.version in (m.V1, m.V3):
            shape = PORTRAIT if s.r.layout in sm.PORTRAIT_LAYOUTS else LANDSCAPE
            cell = groups.setdefault((box_kind(kinds[s.r.path], s.r), shape), {m.V1: [], m.V3: []})
            cell[s.row.version].append(right_film(s))
    return table("right_film_by_box", "finder_answer,video_shape,n,true_box,found_box", [
        f"{kind},{shape},{len(cell[m.V1])},{msr.share(cell[m.V1])},{msr.share(cell[m.V3])}"
        for (kind, shape), cell in sorted(groups.items())])


FULL_FRAME, INNER_PICTURE = "full_frame", "inner_picture"
BOX_COLUMNS = ("n,box,whole_screen,not_sure,left,right,top,bottom,worst_edge_median,"
               "worst_edge_p90,overlap_median,overlap_min")


def box_cells(some: list[Checked], against: str = FULL_FRAME) -> str:
    """Verdict counts, then the errors of the answers that are a box: the median size of
    each edge's error, the worst edge per clip, and the overlap."""
    counts = [sum(c.row.verdict == v for c in some) for v in fv.VERDICTS]
    pairs = [(c.row.box, c.r.box if against == FULL_FRAME else c.r.inner)
             for c in some if c.row.verdict == fv.BOX]
    if not pairs:
        return ",".join([str(len(some)), *map(str, counts)] + ["-"] * 8)
    errors = np.abs([edge_errors(*p) for p in pairs])
    worst, shared = errors.max(axis=1), [overlap(*p) for p in pairs]
    values = [*np.median(errors, axis=0), np.median(worst), np.quantile(worst, 0.9)]
    return ",".join([str(len(some)), *map(str, counts), *(f"{v:.1f}%" for v in values),
                     f"{np.median(shared):.3f}", f"{min(shared):.3f}"])


def layout_rows(checked: list[Checked], cue: str, group: str) -> list[str]:
    return [f"{group},{cue},{layout},{box_cells(some)}" for layout in sm.LAYOUTS
            if (some := [c for c in checked if c.row.cue == cue and c.r.group == group
                         and c.r.layout == layout])]


def border_rows(checked: list[Checked]) -> list[str]:
    """The three films with borders of their own, against both boxes; totals with and
    without them. The combined cue only."""
    rows = []
    for group in sm.GROUPS:
        some = [c for c in checked if c.row.cue == fv.COMBINED and c.r.group == group]
        bordered = [c for c in some if c.r.film_id in sm.BORDER_FILMS]
        for film in sm.BORDER_FILMS:
            rows += [f"{group},{film},{against},"
                     + box_cells([c for c in bordered if c.r.film_id == film], against)
                     for against in (FULL_FRAME, INNER_PICTURE)]
        rows += [f"{group},the_three_films,{against},{box_cells(bordered, against)}"
                 for against in (FULL_FRAME, INNER_PICTURE)]
        rows.append(f"{group},all_films,{FULL_FRAME},{box_cells(some)}")
        rows.append(f"{group},without_the_three,{FULL_FRAME},"
                    + box_cells([c for c in some if c.r.film_id not in sm.BORDER_FILMS]))
    return [r for r in rows if r.split(",")[3] != "0"]


def finder_tables(recordings: Recordings, rows: list[m.FinderRow]) -> list[str]:
    checked = [Checked(recordings[row.path], row) for row in rows if row.kind == m.RECORDING]
    lines = right_box_table(checked) + table("finder", f"group,cue,layout,{BOX_COLUMNS}",
                  [line for group in sm.GROUPS for cue in reversed(fv.CUES)
                   for line in layout_rows(checked, cue, group)])
    return lines + table("films_with_borders", f"group,film,against,{BOX_COLUMNS}",
                         border_rows(checked))


def crop_table(rows: list[m.FinderRow], recordings: Recordings) -> list[str]:
    """Ordinary dev clips: what the finder answers, per film and half."""
    halves = {(r.film_id, r.true_start_s): r.half for r in recordings.values()}
    truth = {r.path.as_posix(): r for r in evaluate.load_manifest(evaluate.MANIFEST_PATH, sm.SPLIT)}
    clips = [(truth[r.path], r) for r in rows if r.kind == m.DEV_CLIP and r.cue == fv.COMBINED]
    out = []
    for film in (*sorted({t.film_id for t, _ in clips}), "all"):
        for half in (sm.DESIGN, sm.HELD_OUT):
            some = [r for t, r in clips if film in (t.film_id, "all")
                    and halves[t.film_id, t.true_start_s] == half]
            counts = [sum(r.verdict == v for r in some) for v in fv.VERDICTS]
            out.append(f"{film},{half},{len(some)}," + ",".join(map(str, counts)))
    return table("dev_clips_cropped", "film,half,n,box,whole_screen,not_sure", out)


# ---------------------------------------------------------------------------
# Moved edges, and harm on ordinary clips
# ---------------------------------------------------------------------------


def edge_table(edges: list[Shown], shown: list[Shown]) -> list[str]:
    """Right film after moving one edge, next to the true box on the same clips."""
    still = {s.r.path: right_film(s) for s in shown
             if s.row.version == m.V1 and s.row.mode == m.PRESENT}
    rows = []
    for layout in sm.LAYOUTS:
        some = [s for s in edges if s.r.layout == layout]
        for move in dict.fromkeys(s.row.version for s in some):
            moved = [s for s in some if s.row.version == move]
            before = msr.share(still[s.r.path] for s in moved) if still else "-"
            rows.append(f"{layout},{move},{len(moved)},{before},"
                        + msr.share(right_film(s) for s in moved))
    return table("moved_edges", "layout,edge_and_percent,n,true_box,moved", rows)


def record_strength(record: evaluate.QueryRecord) -> float:
    """strength() of a saved dev answer: today's whole clip."""
    portrait = bool(record.portrait)
    answer = query.path_answer(query.VIDEO, record.video, portrait, LIMITS)
    score = query.judged_score(answer.score, answer.line_valid) if answer.images_ok else 0.0
    return score / (LIMITS.portrait if portrait else LIMITS.landscape)


def saved_outcome(record: evaluate.QueryRecord, channel: str) -> str:
    path = evaluate.VIDEO if channel == PICTURE else evaluate.FUSED
    return evaluate.classify(record.row, evaluate.decide(record, path, LIMITS))


def cropped_outcome(record: evaluate.QueryRecord, row: m.AnswerRow, channel: str) -> str:
    film, start, several = answer_of(row, channel)
    return evaluate.classify(record.row, evaluate.Decision(True, film or None, start, bool(film),
                                                           several_scenes=several))


def whole_of_record(record: evaluate.QueryRecord) -> Whole:
    named = [evaluate.decide(record, path, LIMITS).accepted
             for path in (evaluate.VIDEO, evaluate.FUSED)]
    return Whole(*named, record_strength(record))


def dev_records(baseline: Path) -> dict[str, evaluate.QueryRecord]:
    """Today's saved answers on all dev clips, judged by today's rule."""
    clips = evaluate.load_manifest(evaluate.MANIFEST_PATH, sm.SPLIT)
    evaluate.csv_rule(baseline, only=evaluate.ALL_LINES_RULE)
    return {r.row.path.as_posix(): r for r in evaluate.read_queries_csv(
        baseline, clips, evaluate.source_has_audio(r.film_id for r in clips))}


def harm_tables(harm: list[m.AnswerRow], records: dict[str, evaluate.QueryRecord]) -> list[str]:
    """Ordinary dev clips under every rule. harm: the clips the finder gives a box."""
    totals, changed, by_film = [], [], Counter()
    for channel in (PICTURE, FUSED):
        for name, use_crop in RULES.items():
            used = {row.path: row for row in harm
                    if use_crop(whole_of_record(records[row.path]), strength(row))}
            after = {path: cropped_outcome(record, used[path], channel) if path in used
                     else saved_outcome(record, channel) for path, record in records.items()}
            totals.append(f"{name},{channel}," + outcome_cells(
                [o for path, o in after.items() if records[path].row.in_catalogue],
                [o for path, o in after.items() if not records[path].row.in_catalogue]))
            for path in used:
                before, film = saved_outcome(records[path], channel), records[path].row.film_id
                by_film[film, name, channel, "asked"] += 1
                if before != after[path]:
                    by_film[film, name, channel, "changed"] += 1
                    changed.append(f"{name},{channel},{Path(path).stem},{before},{after[path]}")
    groups = sorted({key[:3] for key in by_film})
    return (table("ordinary_clips", f"strategy,answer,{OUTCOME_COLUMNS}", totals)
            + table("harm_by_film", "film,strategy,answer,crop_used,changed", [
                f"{film},{name},{channel},{by_film[film, name, channel, 'asked']},"
                f"{by_film[film, name, channel, 'changed']}" for film, name, channel in groups])
            + table("changed_decisions", "strategy,answer,clip,before,after", changed))


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def load(paths: Iterable[Path], cls) -> list:
    return [row for path in paths for row in ms.read_rows(path, cls)]


def join(recordings: Recordings, rows: list[m.AnswerRow]) -> list[Shown]:
    return [Shown(recordings[row.path], row) for row in rows]


def views_tables(shown: list[Shown]) -> list[str]:
    parts: tuple[Callable[[list[Shown]], list[str]], ...] = (
        expectation_table, totals_table, outcome_tables, carried_table, film_table, shape_table,
        noise_table, wrong_answer_table, strategy_tables)
    return [line for part in parts for line in part(shown)]


def report(args: argparse.Namespace, recordings: Recordings) -> list[str]:
    lines = [f"recordings: {len(recordings)}",
             f"thresholds: audio={LIMITS.audio} landscape={LIMITS.landscape} "
             f"portrait={LIMITS.portrait} film_images={fusion.MIN_FILM_IMAGES}"]
    shown = join(recordings, load(args.views, m.AnswerRow))
    if shown:
        lines += views_tables(shown)
    if args.finder:
        rows = load(args.finder, m.FinderRow)
        lines += found_by_box_table(shown, rows) if shown else []
        lines += finder_tables(recordings, rows) + crop_table(rows, recordings)
    if args.edges:
        lines += edge_table(join(recordings, load(args.edges, m.AnswerRow)), shown)
    if args.harm:
        lines += harm_tables(load(args.harm, m.AnswerRow), dev_records(args.dev_baseline))
    return lines


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Tables of the screen-recording measurement.")
    for name in ("finder", "views", "edges", "harm"):
        parser.add_argument(f"--{name}", type=Path, nargs="+", default=[], metavar="CSV")
    parser.add_argument("--dev-baseline", type=Path, help="today's saved dev answers, for --harm")
    args = parser.parse_args(argv)
    if args.harm and args.dev_baseline is None:
        parser.error("--harm needs --dev-baseline <csv>")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        recordings = {r.path: r for r in ms.read_rows(sm.MANIFEST_PATH, sm.Recording)}
        lines = report(args, recordings)
    except (OSError, KeyError, ValueError, AssertionError) as exc:
        return print_error(str(exc), "Pass the CSVs scripts/measure_sr1.py wrote")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
