#!/usr/bin/env python3
"""Every MS-1 table, from measure_multiscene.py's CSVs. No queries.

Run from the project root:

    .venv/bin/python scripts/multiscene_report.py --multiscene reports/<stamp>_ms1_multiscene \\
        --dev reports/<stamp>_ms1_dev --dev-csv reports/<stamp>_dev_queries.csv

--dev-csv: the saved `sceneit evaluate --split dev` run that holds today's
answers for the dev clips; the measured first lines are checked against it.

Measure only: thresholds are today's, or THRESHOLD_MARGIN × the highest pooled
noise as a comparison. None is chosen here.

"Today" is the matcher MS-1 measured against, the one before task MS-2: one line
per path, with its own portrait threshold. So --dev-csv must be from before MS-2
(evaluate.csv_rule); a later CSV is refused.
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_multiscene as ms  # noqa: E402  (sibling scripts)
import multiscene_manifest as mm  # noqa: E402
import multiscene_pooling as mp  # noqa: E402
from realworld_plan import table  # noqa: E402

from sceneit import evaluate, fusion, query  # noqa: E402
from sceneit.fusion_thresholds import THRESHOLD_MARGIN  # noqa: E402

PORTRAIT, LANDSCAPE, SOUND = "picture_portrait", "picture_landscape", "sound"
GROUPS = (PORTRAIT, LANDSCAPE, SOUND)
TODAY = evaluate.ONE_LINE_RULE.thresholds
STRICT_TOLERANCE_S = 0.2    # one offset bin: the vote's own resolution

# Strengths a second scene is asked for, from "any" upwards. Shown, not chosen.
PICTURE_LEVELS = (2, 3, 5, 8, 10)               # frames (0.4 to 2 s at 5 fps)
SOUND_LEVELS = (0.5, 1.0, 2.0, 4.0)             # × today's audio threshold
MIN_TIMES_LEVELS = (2, 3, 5, 8)
LINE_LIMITS = (1, 2, 4, 6, 8)
# The saved CSV rounds scores to 6 decimals and starts to 3: half the last digit,
# plus float slack.
SCORE_ROUNDING = 0.5e-6 + 1e-9
START_ROUNDING_S = 0.5e-3 + 1e-9
EXPLORED_THRESHOLD = TODAY.portrait
GERTIE_CASE = "gertie_the_dinosaur_706.9s_crop916o_x"   # not its +grade+resound copy
WORST = 5

Data = mp.ClipData
Test = Callable[[Data], bool]


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def today_from_csv(path: Path) -> dict[str, tuple[dict[str, str], fusion.Fused]]:
    """clip path -> (CSV record, today's fused answer), judged as evaluate judged it."""
    evaluate.csv_rule(path, only=evaluate.ONE_LINE_RULE)
    out = {}
    with path.open(newline="") as fh:
        for r in csv.DictReader(fh):
            audio, video = (evaluate._path_result_from_csv(r, p, True)
                            for p in (query.AUDIO, query.VIDEO))
            out[r["path"]] = (r, query.fuse_results(audio, video, r["portrait"] == "true",
                                                    TODAY)[1])
    return out


def load(stems: list[str], clips: list[mm.MultiClip],
         today: dict[str, fusion.Fused] | None) -> list[Data]:
    """ClipData of every clip, from one run or from all its parts. A clip that is
    missing or measured twice is an error: the highest noise needs them all."""
    found = [d for stem in stems for d in load_run(stem, clips, today)]
    paths = [d.row.path for d in found]
    if sorted(paths) != sorted(c.path.as_posix() for c in clips):
        raise ValueError(f"{len(set(paths))} of {len(clips)} clips measured, "
                         f"{len(paths) - len(set(paths))} twice")
    return found


def load_run(stem: str, clips: list[mm.MultiClip],
             today: dict[str, fusion.Fused] | None) -> list[Data]:
    """ClipData per clip of one run. today None: the answers are in the clips CSV."""
    by_path = {c.path.as_posix(): c for c in clips}
    lines: dict[str, dict] = {}
    for r in ms.read_rows(Path(stem + ms.LINES_SUFFIX), ms.LineRow):
        lines.setdefault(r.path, {}).setdefault((r.channel, r.mode), []).append(r)
    images: dict[str, dict] = {}
    for r in ms.read_rows(Path(stem + ms.FILMS_SUFFIX), ms.FilmRow):
        images.setdefault(r.path, {})[(r.mode, r.film)] = r
    out = []
    for row in ms.read_rows(Path(stem + ms.CLIPS_SUFFIX), ms.ClipRow):
        fused = (today[row.path] if today is not None else
                 fusion.Fused(row.film or None, row.start_s, row.branch))
        out.append(Data(by_path[row.path], row, lines.get(row.path, {}), images.get(row.path, {}),
                        fused))
    return out


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def share(hits: Iterable[bool]) -> str:
    """'k/n p[low-high]' with the Wilson 95% interval."""
    hits = list(hits)
    p = evaluate.Proportion(sum(hits), len(hits))
    return f"{p.k}/{p.n} {evaluate.format_proportion(p)}"


def name_of(d: Data) -> str:
    return d.clip.path.stem


def is_edit(d: Data) -> bool:
    return len(d.clip.scenes) > 1


def is_one_film(d: Data) -> bool:
    return d.clip.kind == mm.ONE_FILM


def group_of(d: Data) -> str:
    return PORTRAIT if d.portrait else LANDSCAPE


def channel_of(group: str) -> str:
    return mp.SOUND if group == SOUND else mp.PICTURE


def in_group(d: Data, group: str) -> bool:
    """Sound: only clips that gave hashes. Picture: by orientation."""
    return d.row.hashes > 0 if group == SOUND else group_of(d) == group


def own_sound(d: Data) -> bool:
    return d.clip.audio == mm.ORIGINAL and d.row.hashes > 0


def threshold_of(limits: fusion.Thresholds, group: str) -> float:
    return {PORTRAIT: limits.portrait, LANDSCAPE: limits.landscape, SOUND: limits.audio}[group]


def pooled(d: Data, group: str, mode: str = ms.PRESENT, **options) -> mp.Pooled:
    return mp.pool(d.lines.get((channel_of(group), mode), []), d.portrait, **options)


def edit_slices(clips: list[Data]) -> list[tuple[str, list[Data]]]:
    """(name, clips) by scene count, orientation, sound and scene order."""
    parts: list[tuple[str, Callable[[Data], object]]] = [
        ("scenes", lambda d: len(d.clip.scenes)), ("orientation", lambda d: d.clip.orientation),
        ("sound", lambda d: d.clip.audio), ("order", lambda d: d.clip.order)]
    out = [("all", clips)]
    for part, key in parts:
        for value in sorted({key(d) for d in clips}, key=str):
            out.append((f"{part}={value}", [d for d in clips if key(d) == value]))
    return out


# ---------------------------------------------------------------------------
# Check: the first line is today's answer
# ---------------------------------------------------------------------------


def first_line(d: Data, channel: str, pass_no: int = 0) -> ms.LineRow | None:
    rows = [r for r in d.lines.get((channel, ms.PRESENT), [])
            if r.round_no == 1 and r.pass_no == pass_no]
    return rows[0] if rows else None


def _same(got: float, text: str, rounding: float = SCORE_ROUNDING) -> bool:
    return text != "" and abs(got - float(text)) <= rounding


def picture_agrees(d: Data, record: dict[str, str]) -> bool:
    """Film, start, confidence and other_films of the first picture line. A best
    line of one frame is not recorded, so then today's confidence must be 1 frame."""
    line = first_line(d, mp.PICTURE)
    if line is None:
        votes = float(record["video_confidence"] or 0) * d.row.frames
        return round(votes) < ms.MIN_FIT_TIMES
    return (line.film == record["video_film"] and _same(line.start_s, record["video_start_s"], START_ROUNDING_S)
            and _same(line.votes / line.total, record["video_confidence"])
            and _same(line.evidence_other / line.total, record["video_other_films"]))


def sound_agrees(d: Data, record: dict[str, str]) -> bool:
    """Step A's confidence and hash count."""
    line = first_line(d, mp.SOUND)
    if line is None:
        return not float(record["audio_a_confidence"] or 0)
    return (_same(line.tight / line.total, record["audio_a_confidence"])
            and line.total == int(record["audio_a_query_hashes"]))


def check_lines(dev: list[Data], records: dict[str, dict[str, str]]) -> list[str]:
    rows = []
    for name, agrees in (("picture", picture_agrees), ("sound_step_a", sound_agrees)):
        bad = [name_of(d) for d in dev if not agrees(d, records[d.row.path])]
        rows.append(f"{name},{len(dev) - len(bad)}/{len(dev)},{' '.join(bad[:WORST])}")
    return table("first_line_is_todays", "channel,equal,first_differences", rows)


def same_decision(d: Data) -> bool:
    """One line per channel, judged here, names the film today's matcher names. (The
    image rule is left to the pooled counts, so a one-image answer may differ.)"""
    fused = mp.pooled_answer(d, TODAY, one_line_for=mp.CHANNELS).fused
    return (fused.film or None) == (d.today.film if d.today.accepted else None)


def check_decisions(clips: list[Data]) -> list[str]:
    bad = [name_of(d) for d in clips if not same_decision(d)]
    return table("one_line_gives_todays_film", "equal,first_differences",
                 [f"{len(clips) - len(bad)}/{len(clips)},{' '.join(bad[:WORST])}"])


# ---------------------------------------------------------------------------
# Today's matcher
# ---------------------------------------------------------------------------


def right_film(d: Data, fused: fusion.Fused) -> bool:
    return fused.accepted and fused.film in d.clip.films


def outside(d: Data, tolerance_s: float) -> bool:
    return not mp.inside_a_scene(d.clip, d.today.film, d.today.start_s, tolerance_s)


def baseline_row(name: str, clips: list[Data]) -> str:
    right = [d for d in clips if right_film(d, d.today)]
    wrong = [d.today.accepted and not right_film(d, d.today) for d in clips]
    return ",".join([name, share(right_film(d, d.today) for d in clips), share(wrong),
                     share(outside(d, STRICT_TOLERANCE_S) for d in right),
                     share(outside(d, fusion.START_TOLERANCE_S) for d in right)])


def baseline_tables(clips: list[Data]) -> list[str]:
    head = "clips,right_film,wrong_film,start_outside_0.2s,start_outside_2s"
    single = [d for d in clips if is_one_film(d) and not is_edit(d)]
    edits = [d for d in clips if is_one_film(d) and is_edit(d)]
    lines = table("today_single_scene", head, [baseline_row("scenes=1", single)])
    lines += table("today_edits", head, [baseline_row(n, c) for n, c in edit_slices(edits)])
    lines += table("today_edits_by_film", head,
                   [baseline_row(f, [d for d in edits if d.clip.films == (f,)])
                    for f in sorted({d.clip.films[0] for d in edits})])
    negatives = [d for d in clips if d.clip.kind == mm.NEGATIVE]
    return lines + table("today_negative_edits", "clips,false_accept",
                         [f"{n},{share(d.today.accepted for d in c)}"
                          for n, c in edit_slices(negatives)])


# ---------------------------------------------------------------------------
# Right film against the best wrong film
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Noise:
    """One wrong-film score: a negative clip, or a catalogue clip with its film hidden."""

    score: float
    clip: str
    film: str
    kind: str


NEGATIVE_DEV, NEGATIVE_EDIT = "negative_dev", "negative_edit"
HIDDEN_DEV, HIDDEN_SET = "hidden_dev_single", "hidden_set"
NOISE_KINDS = (NEGATIVE_DEV, NEGATIVE_EDIT, HIDDEN_DEV, HIDDEN_SET)


def noise_kind(d: Data) -> str:
    from_dev = d.today is not None and d.clip.path.parts[1] == "distorted"
    if d.clip.in_catalogue:
        return HIDDEN_DEV if from_dev else HIDDEN_SET
    return NEGATIVE_DEV if from_dev else NEGATIVE_EDIT


def noise(clips: list[Data], group: str, **options) -> list[Noise]:
    """Every wrong-film score of a group, highest first."""
    out = []
    for d in clips:
        if in_group(d, group):
            mode = ms.HIDDEN if d.clip.in_catalogue else ms.PRESENT
            p = pooled(d, group, mode, **options)
            out.append(Noise(p.score, name_of(d), p.film or "-", noise_kind(d)))
    return sorted(out, key=lambda n: (-n.score, n.clip))


def right_score(d: Data, group: str, **options) -> float:
    return max((pooled(d, group, **options).scores.get(f, 0.0) for f in d.clip.films), default=0.0)


def wrong_beside(d: Data, group: str) -> float:
    """The best wrong film while the right one is in the index."""
    return max((s for f, s in pooled(d, group).scores.items() if f not in d.clip.films), default=0.0)


def noise_limits(clips: list[Data]) -> fusion.Thresholds:
    """THRESHOLD_MARGIN × the highest pooled noise per group: a comparison only."""
    top = {g: noise(clips, g)[0].score * THRESHOLD_MARGIN for g in GROUPS}
    return fusion.Thresholds(top[SOUND], top[LANDSCAPE], top[PORTRAIT])


def positives(clips: list[Data], group: str) -> list[Data]:
    """Catalogue clips of one film that this channel could match."""
    return [d for d in clips if is_one_film(d) and in_group(d, group)
            and (group != SOUND or own_sound(d))]


def score_tables(clips: list[Data]) -> list[str]:
    rows, worst, limits = [], [], noise_limits(clips)
    for g in GROUPS:
        wrong = noise(clips, g)
        for name, keep in (("single", lambda d: not is_edit(d)), ("edits", is_edit)):
            own = [d for d in positives(clips, g) if keep(d)]
            scores = sorted(right_score(d, g) for d in own)
            rows.append(f"{g},{name},{len(scores)},{scores[0]:.4f},{statistics.median(scores):.4f},"
                        f"{max(wrong_beside(d, g) for d in own):.4f},{wrong[0].score:.4f},"
                        f"{share(s > wrong[0].score for s in scores)}")
        for kind in NOISE_KINDS:
            some = [n for n in wrong if n.kind == kind]
            worst.append(f"{g},{kind},{len(some)},{some[0].score:.4f},{some[0].clip},{some[0].film}")
    lines = table("right_against_wrong", "group,clips,n,right_lowest,right_median,"
                  "wrong_beside_right,wrong_highest,right_above_every_wrong", rows)
    lines += table("highest_wrong", "group,kind,n,score,clip,film", worst)
    return lines + table("comparison_thresholds", "group,today,1.5x_pooled_noise",
                         [f"{g},{threshold_of(TODAY, g):g},{threshold_of(limits, g):.4f}"
                          for g in GROUPS])


def passing_noise(clips: list[Data], rule: str) -> list[Noise]:
    """Portrait wrong-film scores that the image rule lets through, highest first."""
    kept = []
    for d in clips:
        if in_group(d, PORTRAIT):
            mode = ms.HIDDEN if d.clip.in_catalogue else ms.PRESENT
            p = pooled(d, PORTRAIT, mode)
            if p.film and mp.images_ok(d, mode, p.film, rule):
                kept.append(Noise(p.score, name_of(d), p.film, noise_kind(d)))
    return sorted(kept, key=lambda n: (-n.score, n.clip))


def passing_table(clips: list[Data]) -> list[str]:
    """What the comparison threshold would be if noise counted after the image rule."""
    rows = []
    own = [d for d in positives(clips, PORTRAIT)]
    for rule in (mp.NO_RULE, mp.FILM_SIDE, mp.BOTH_SIDES):
        top = passing_noise(clips, rule)[0]
        limit = fusion.Thresholds(TODAY.audio, TODAY.landscape, top.score * THRESHOLD_MARGIN)
        rows.append(",".join([rule, f"{top.score:.4f}", top.clip, top.film, f"{limit.portrait:.4f}",
                              *(share(hit_at(d, PORTRAIT, limit, rule) for d in own if keep(d))
                                for keep in (is_edit, lambda d: not is_edit(d)))]))
    return table("portrait_noise_after_image_rule", "rule,wrong_highest,clip,film,1.5x,"
                 "edits_right_film,single_right_film", rows)


# ---------------------------------------------------------------------------
# One channel alone at both thresholds, and how the choices matter
# ---------------------------------------------------------------------------


def today_channel_hit(d: Data, group: str) -> bool:
    """Today's rule on the first line alone: score, validity and images."""
    return first_line_clears(d, group) and first_line_film(d, group) in d.clip.films


def first_line_film(d: Data, group: str) -> str:
    return (d.row.sound_film if group == SOUND else d.row.picture_film)


def first_line_clears(d: Data, group: str) -> bool:
    return first_line_film(d, group) != ""


def hit_at(d: Data, group: str, limits: fusion.Thresholds, rule: str = mp.FILM_SIDE,
           **options) -> bool:
    """Pooling names the right film on this channel alone."""
    p = pooled(d, group, **options)
    return (p.film in d.clip.films and p.score >= threshold_of(limits, group)
            and (group == SOUND or mp.images_ok(d, ms.PRESENT, p.film, rule)))


def channel_table(clips: list[Data], limits: fusion.Thresholds) -> list[str]:
    """The practice set's edits, one channel at a time."""
    rows = []
    for g in GROUPS:
        own = [d for d in positives(clips, g) if is_edit(d)]
        for name, some in edit_slices(own):
            if not name.startswith(("orientation", "sound")):
                rows.append(",".join([g, name, share(today_channel_hit(d, g) for d in some),
                                      share(hit_at(d, g, TODAY) for d in some),
                                      share(hit_at(d, g, limits) for d in some)]))
    return table("edits_one_channel", "group,clips,today,pooled_todays_threshold,"
                 "pooled_1.5x_noise", rows)


def variant_rows(clips: list[Data], group: str, name: str, **options) -> str:
    wrong = noise(clips, group, **options)
    limit = threshold_of(TODAY, group)
    own = [d for d in positives(clips, group) if is_edit(d)]
    return ",".join([group, name, f"{wrong[0].score:.4f}", wrong[0].clip,
                     share(n.score >= limit for n in wrong),
                     share(hit_at(d, group, TODAY, mp.NO_RULE, **options) for d in own)])


def variant_table(clips: list[Data]) -> list[str]:
    """How validity, the least frames per line and the number of lines change things."""
    rows = []
    for g in GROUPS:
        rows += [variant_rows(clips, g, f"validity={v}", validity=v) for v in mp.VALIDITY]
        rows += [variant_rows(clips, g, f"min_times={n}", min_times=n) for n in MIN_TIMES_LEVELS]
        rows += [variant_rows(clips, g, f"max_lines={n}", max_lines=n) for n in LINE_LIMITS]
    return table("pooling_variants", "group,variant,wrong_highest,by,wrong_at_todays_threshold,"
                 "edits_right_film", rows)


# ---------------------------------------------------------------------------
# The two-film-images rule
# ---------------------------------------------------------------------------


def image_table(clips: list[Data]) -> list[str]:
    """Portrait pooled answers at or above today's threshold, by what the rule does."""
    portrait = [d for d in clips if in_group(d, PORTRAIT)]
    kinds: dict[str, list[tuple[Data, ms.FilmRow]]] = {
        "right_single": [], "right_edit": [], "wrong": [], "wrong_hidden": []}
    for d in portrait:
        for mode in (ms.PRESENT, ms.HIDDEN):
            p = pooled(d, PORTRAIT, mode)
            if p.film is None or p.score < TODAY.portrait:
                continue
            right = d.clip.in_catalogue and p.film in d.clip.films
            kind = ("wrong_hidden" if mode == ms.HIDDEN else "wrong" if not right
                    else "right_edit" if is_edit(d) else "right_single")
            kinds[kind].append((d, d.images[(mode, p.film)]))
    rows = [",".join([kind, str(len(found)), share(r.film_images < 2 for _, r in found),
                      share(r.clip_images < 2 for _, r in found),
                      share(min(r.film_images, r.clip_images) < 2 for _, r in found)])
            for kind, found in kinds.items()]
    lines = table("image_rule_rejects", "pooled_answer_at_0.225,n,film_side,clip_side,either_side",
                  rows)
    return lines + gertie_lines(clips) + image_cases(kinds)


def image_cases(kinds) -> list[str]:
    """Every clip where one side has a single image."""
    cases = [f"{name_of(d)},{kind},{r.film},{r.frames},{r.film_images},{r.clip_images}"
             for kind, found in kinds.items() for d, r in found
             if min(r.film_images, r.clip_images) < 2]
    return table("image_rule_cases", "clip,answer,film,frames,film_images,clip_images", cases)


def gertie_lines(clips: list[Data]) -> list[str]:
    d, = [d for d in clips if name_of(d).startswith(GERTIE_CASE)]
    p = pooled(d, PORTRAIT)
    row = d.images[(ms.PRESENT, p.film)]
    lines = [f"{r.round_no},{r.film},{r.start_s:.2f},{r.speed:.3f},{r.support},"
             f"{mp.line_score(r, True):.3f},{r.first_s:.1f}-{r.last_s:.1f},{r.valid_whole},"
             f"{r.valid_stretched},{r.valid_own}"
             for r in d.lines[(mp.PICTURE, ms.PRESENT)]]
    return table("gertie_706.9s_crop916o", "round,film,start_s,speed,frames,score,voted_s,"
                 "valid_whole,valid_stretched,valid_own", lines) + [
        f"gertie_pooled: {p.film} {p.score:.3f} frames={row.frames} "
        f"film_images={row.film_images} clip_images={row.clip_images}"]


# ---------------------------------------------------------------------------
# One scene or an edit
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Flagged:
    """One clip's flag strengths, and whether the pooled answer named its film."""

    data: Data
    picture: float
    sound: float
    named: bool


def flag_strengths(clips: list[Data], limits: fusion.Thresholds, need_other_time: bool) -> list[Flagged]:
    out = []
    for d in clips:
        a = mp.pooled_answer(d, limits)
        picture, sound = (mp.flag_strength(a, c, d.portrait, need_other_time) for c in mp.CHANNELS)
        out.append(Flagged(d, picture, sound, right_film(d, a.fused)))
    return out


def raised(f: Flagged, frames: float | None, times: float | None) -> bool:
    """A second scene of at least `frames` in the picture, or `times` × the audio
    threshold in the sound. None: that channel is not asked."""
    return ((frames is not None and f.picture >= frames)
            or (times is not None and f.sound >= times * TODAY.audio))


FLAG_RULES = ([(f"picture>={n}", n, None) for n in PICTURE_LEVELS]
              + [(f"sound>={t:g}x", None, t) for t in SOUND_LEVELS]
              + [(f"either>={n}|{t:g}x", n, t) for n, t in
                 ((2, 0.5), (3, 1.0), (5, 1.0), (5, 2.0), (8, 4.0))])


def flag_table(name: str, flags: list[Flagged], only_named: bool) -> list[str]:
    """Both errors at each strength. Sound's own row counts clips with their own sound."""
    rows = []
    for rule, frames, times in FLAG_RULES:
        some = [f for f in flags if (f.named or not only_named)
                and (frames is not None or own_sound(f.data))]
        single = [f for f in some if not is_edit(f.data)]
        edits = [f for f in some if is_edit(f.data)]
        rows.append(",".join([rule, share(raised(f, frames, times) for f in single),
                              share(not raised(f, frames, times) for f in edits)]))
    return table(name, "flag,single_flagged,edit_not_flagged", rows)


def flag_slices(flags: list[Flagged], frames: float, times: float) -> list[str]:
    """Both errors at one strength, by speed change, film and scene count."""
    def label(f: Flagged) -> str:
        return f.data.clip.notes if f.data.clip.path.parts[1] == "distorted" else "set_1_scene"
    single = [f for f in flags if not is_edit(f.data) and f.named]
    edits = [f for f in flags if is_edit(f.data) and f.named]
    head = "clips,picture,sound,either"

    def cells(some: list[Flagged], want: bool) -> str:
        heard = [f for f in some if own_sound(f.data)]
        return ",".join([share(raised(f, frames, None) == want for f in some),
                         share(raised(f, None, times) == want for f in heard),
                         share(raised(f, frames, times) == want for f in some)])
    title = f"picture>={frames:g} sound>={times:g}x"
    lines = table("single_flagged_by_edit_type", head,
                  [f"{v},{cells([f for f in single if label(f) == v], True)}"
                   for v in sorted({label(f) for f in single})])
    lines += table("single_flagged_by_film", head,
                   [f"{v},{cells([f for f in single if f.data.clip.films[0] == v], True)}"
                    for v in sorted({f.data.clip.films[0] for f in single})])
    by_data = {id(f.data): f for f in edits}
    lines += table("edit_not_flagged", head,
                   [f"{n},{cells([by_data[id(d)] for d in c], False)}"
                    for n, c in edit_slices([f.data for f in edits])])
    return [f"flag_strength_shown: {title} (named clips; an illustration)"] + lines


# ---------------------------------------------------------------------------
# Two-film clips
# ---------------------------------------------------------------------------


def two_film_kind(d: Data) -> str:
    if d.portrait:
        return "portrait"
    return "landscape_same_shape" if d.clip.same_shape else "landscape_with_bars"


def films_found(d: Data, limits: fusion.Thresholds) -> set[str]:
    """Films shown in the clip whose own pooled score clears in any channel."""
    return {f for g in GROUPS if in_group(d, g) for f, s in pooled(d, g).scores.items()
            if f in d.clip.films and s >= threshold_of(limits, g)}


def second_film_share(d: Data, limits: fusion.Thresholds = TODAY) -> float:
    """The second film's best score ÷ its channel's threshold (0 when absent)."""
    best = 0.0
    for g in GROUPS:
        if in_group(d, g):
            ranked = sorted(pooled(d, g).scores.values(), reverse=True)
            best = max(best, ranked[1] / threshold_of(limits, g) if len(ranked) > 1 else 0.0)
    return best


def two_film_tables(clips: list[Data], limits: fusion.Thresholds) -> list[str]:
    mixed = [d for d in clips if d.clip.kind == mm.TWO_FILMS]
    parts = [("all", mixed)] + [(k, [d for d in mixed if two_film_kind(d) == k]) for k in
                                sorted({two_film_kind(d) for d in mixed})]
    parts += [(f"layout={v}", [d for d in mixed if d.clip.layout == v])
              for v in sorted({d.clip.layout for d in mixed})]
    parts += [(f"sound={v}", [d for d in mixed if d.clip.audio == v])
              for v in sorted({d.clip.audio for d in mixed})]
    rows = []
    for name, some in parts:
        answers = [mp.pooled_answer(d, TODAY).fused for d in some]
        rows.append(",".join([
            name, share(right_film(d, d.today) for d in some),
            share(right_film(d, a) for d, a in zip(some, answers)),
            share(a.accepted and a.film not in d.clip.films for d, a in zip(some, answers)),
            share(len(films_found(d, TODAY)) == 2 for d in some),
            share(len(films_found(d, limits)) == 2 for d in some)]))
    lines = table("two_film_clips", "clips,today_names_one,pooled_names_one,pooled_wrong_film,"
                  "both_films_clear_today,both_films_clear_1.5x_noise", rows)
    others = [("two_films", mixed), ("one_film_edits", [d for d in clips if is_one_film(d) and is_edit(d)]),
              ("one_film_single", [d for d in clips if is_one_film(d) and not is_edit(d)])]
    return lines + table("second_film_against_threshold", "clips,n,median,highest,at_or_above_1x",
                         [f"{n},{len(c)},{statistics.median(s):.2f},{max(s):.2f},"
                          f"{share(x >= 1 for x in s)}"
                          for n, c in others for s in [[second_film_share(d) for d in c]]])


# ---------------------------------------------------------------------------
# What a user would see
# ---------------------------------------------------------------------------


def outcome_cells(outcomes: list[str]) -> str:
    return ",".join(share(o == wanted for o in outcomes) for wanted in mp.OUTCOMES)


def user_rows(name: str, clips: list[Data], limits: fusion.Thresholds, frames: float,
              times: float) -> list[str]:
    """One cell: today; pooled at today's thresholds and at 1.5 × noise; and only the
    portrait picture pooled, at today's thresholds."""
    rows = [f"{name},today,{len(clips)},"
            + outcome_cells([mp.user_outcome(d.clip, d.today, False) for d in clips])]
    for label, use, single in (("pooled_todays", TODAY, None), ("pooled_1.5x_noise", limits, None),
                               ("portrait_pooled_todays", TODAY, mp.portrait_only)):
        found = []
        for d in clips:
            a = mp.pooled_answer(d, use, one_line_for=single(d) if single else ())
            f = Flagged(d, *(mp.flag_strength(a, c, d.portrait, True) for c in mp.CHANNELS), True)
            found.append(mp.user_outcome(d.clip, a.fused, raised(f, frames, times)))
        rows.append(f"{name},{label},{len(clips)},{outcome_cells(found)}")
    return rows


def user_tables(clips: list[Data], limits: fusion.Thresholds, frames: float,
                times: float) -> list[str]:
    head = f"orientation,sound,matcher,n,{','.join(mp.OUTCOMES)}"
    groups = (("user_sees_edits", lambda d: is_one_film(d) and is_edit(d)),
              ("user_sees_single_scene", lambda d: is_one_film(d) and not is_edit(d)),
              ("user_sees_two_films", lambda d: d.clip.kind == mm.TWO_FILMS),
              ("user_sees_negatives", lambda d: d.clip.kind == mm.NEGATIVE))
    lines = [f"several_scenes_shown_when: picture>={frames:g} frames or sound>={times:g}x "
             "(an illustration, not a choice)"]
    for title, keep in groups:
        rows = []
        for o in mm.ORIENTATIONS:
            for s in (mm.ORIGINAL, mm.REPLACED, mm.MUTED, mm.NO_AUDIO):
                some = [d for d in clips if keep(d) and d.clip.orientation == o and d.clip.audio == s]
                rows += user_rows(f"{o},{s}", some, limits, frames, times) if some else []
        rows += user_rows("all,all", [d for d in clips if keep(d)], limits, frames, times)
        lines += table(title, head, rows)
    return lines


# ---------------------------------------------------------------------------
# The rule proposed for MS-2, as a whole
# ---------------------------------------------------------------------------


def proposed_outcome(d: Data, limits: fusion.Thresholds, frames: float, times: float) -> str:
    """Film: only the portrait picture is pooled. "Several scenes": another scene in
    either channel, or a second film that clears its own threshold."""
    a = mp.pooled_answer(d, limits, one_line_for=mp.portrait_only(d))
    f = Flagged(d, *(mp.flag_strength(a, c, d.portrait, True) for c in mp.CHANNELS), True)
    several = raised(f, frames, times) or second_film_share(d, limits) >= 1
    return mp.user_outcome(d.clip, a.fused, several)


def proposal_table(clips: list[Data]) -> list[str]:
    """Two portrait thresholds (today's; 1.5 × the noise the image rule lets through)
    by three flag strengths. Shown for the choice in MS-2, which is not made here."""
    margin = passing_noise(clips, mp.FILM_SIDE)[0].score * THRESHOLD_MARGIN
    groups = (("edits", lambda d: is_one_film(d) and is_edit(d)),
              ("single_scene", lambda d: is_one_film(d) and not is_edit(d)),
              ("two_films", lambda d: d.clip.kind == mm.TWO_FILMS),
              ("negatives", lambda d: not d.clip.in_catalogue))
    rows = []
    for name, keep in groups:
        some = [d for d in clips if keep(d)]
        for portrait in (TODAY.portrait, margin):
            limits = fusion.Thresholds(TODAY.audio, TODAY.landscape, portrait)
            for frames in PICTURE_LEVELS[:3]:
                found = [proposed_outcome(d, limits, frames, 1.0) for d in some]
                rows.append(f"{name},{portrait:.4f},{frames},{len(some)},{outcome_cells(found)}")
    return table("proposed_rule", "clips,portrait_threshold,flag_frames,n," + ",".join(mp.OUTCOMES),
                 rows)


# ---------------------------------------------------------------------------
# The three expectations
# ---------------------------------------------------------------------------


def picture_only(d: Data) -> bool:
    return d.clip.audio in (mm.MUTED, mm.NO_AUDIO)


def expectation_table(set_clips: list[Data], everything: list[Data]) -> list[str]:
    edits = [d for d in set_clips if is_one_film(d) and is_edit(d)]
    silent = [d for d in edits if d.portrait and picture_only(d)]
    named = [d for d in edits if right_film(d, d.today)]
    top = noise(everything, PORTRAIT)[0]
    by_count = [
        f"picture-only portrait today with {n} scenes,-,"
        + share(right_film(d, d.today) for d in silent if len(d.clip.scenes) == n)
        for n in sorted({len(d.clip.scenes) for d in silent})]
    return table("expectations", "expectation,explored,here", [
        f"picture-only portrait today,8/30,{share(right_film(d, d.today) for d in silent)}",
        *by_count,
        "picture-only portrait pooled at 0.225,29/30,"
        + share(right_film(d, mp.pooled_answer(d, TODAY).fused) for d in silent),
        "the same without the image rule,-,"
        + share(right_film(d, mp.pooled_answer(d, TODAY, mp.NO_RULE).fused) for d in silent),
        f"highest wrong film portrait,0.22 gertie_706.9s crop916o,{top.score:.3f} {top.clip} -> {top.film}",
        f"start inside a shown scene (0.2 s),19/59,"
        f"{share(not outside(d, STRICT_TOLERANCE_S) for d in named)}",
        f"start inside a shown scene (2 s),19/59,"
        f"{share(not outside(d, fusion.START_TOLERANCE_S) for d in named)}"])


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def report(set_clips: list[Data], dev: list[Data], records, frames: float, times: float) -> list[str]:
    everything = set_clips + dev
    limits = noise_limits(everything)
    one_film = [d for d in everything if is_one_film(d)]
    agreed, flags = (flag_strengths(one_film, TODAY, need) for need in (False, True))
    lines = [evaluate.ONE_LINE_RULE.text(), f"clips: set={len(set_clips)} dev={len(dev)}"]
    lines += check_lines(dev, records) + check_decisions(everything) + baseline_tables(set_clips)
    lines += score_tables(everything) + passing_table(everything)
    lines += channel_table(set_clips, limits) + variant_table(everything) + image_table(everything)
    for name, found in (("other_place", agreed), ("other_place_and_time", flags)):
        lines += flag_table(f"flag_{name}_named_clips", found, True)
        lines += flag_table(f"flag_{name}_all_clips", found, False)
    lines += flag_slices(flags, frames, times) + two_film_tables(everything, limits)
    lines += user_tables(everything, limits, frames, times) + proposal_table(everything)
    return lines + expectation_table(set_clips, everything)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Report task MS-1 from its saved CSVs.")
    parser.add_argument("--multiscene", nargs="+", required=True, metavar="STEM",
                        help="stem(s) of the practice set's CSVs, one per part")
    parser.add_argument("--dev", nargs="+", required=True, metavar="STEM",
                        help="stem(s) of the dev clips' CSVs, one per part")
    parser.add_argument("--dev-csv", type=Path, required=True, help="saved dev evaluate CSV")
    parser.add_argument("--flag-frames", type=float, default=PICTURE_LEVELS[0])
    parser.add_argument("--flag-sound", type=float, default=SOUND_LEVELS[1])
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        saved = today_from_csv(args.dev_csv)
        set_clips = load(args.multiscene, ms.load_clips(ms.MULTISCENE), None)
        dev = load(args.dev, ms.load_clips(ms.DEV), {p: f for p, (_, f) in saved.items()})
    except (OSError, KeyError, ValueError) as exc:
        print(f"error: {exc}\nhelp[1]:\n  Run `.venv/bin/python scripts/measure_multiscene.py "
              "--clips <multiscene|dev>`")
        return 1
    records = {p: r for p, (r, _) in saved.items()}
    print("\n".join(report(set_clips, dev, records, args.flag_frames, args.flag_sound)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
