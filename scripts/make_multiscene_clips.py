#!/usr/bin/env python3
"""Make the multi-scene practice set: dev clips that cut between scenes (task MS-1).

Run from the project root:

    .venv/bin/python scripts/make_multiscene_clips.py --estimate  # size only
    .venv/bin/python scripts/make_multiscene_clips.py             # estimate, then make

Three groups (clip_specs): clips of 1, 2, 3, 4 and 6 scenes from one catalogue
film; clips mixing two catalogue films; clips of 2, 3, 4 and 6 scenes from the
dev negatives. Every one in portrait and landscape, with the films' own sound,
replaced music, or no sound. Half of the multi-scene clips follow film order and
half are shuffled.

Footage is at least CLEAR_MARGIN_S from every test segment and every real-world
clip. Only their times are read, from the CSVs; the clips are never opened.
data/raw/ is only read. The manifest (data/multiscene/manifest.csv, one row per
scene) is written before any clip. Existing clips are kept unless --rebuild.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply_distortions as ad  # noqa: E402  (sibling scripts)
import make_realworld_clips as mr  # noqa: E402
import multiscene_manifest as mm  # noqa: E402
import realworld_plan as rp  # noqa: E402
from build_clips import film_licence  # noqa: E402

from sceneit import distort, media  # noqa: E402
from sceneit.config import DEFAULT_SEED  # noqa: E402
from sceneit.fusion import START_TOLERANCE_S  # noqa: E402
from sceneit.ingest import CATALOGUE, CLIP_DURATION_SECONDS, INDEXED_FILMS, MARGIN_SECONDS  # noqa: E402
from sceneit.manifest import MANIFEST_PATH, load_manifest  # noqa: E402
from sceneit.realworld import MANIFEST_PATH as REALWORLD_MANIFEST  # noqa: E402
from sceneit.seeding import clip_rng  # noqa: E402

GENERATOR = "multiscene v1"
SCENE_STREAM, MUSIC_STREAM = "multiscene:scenes", "multiscene:music"

# The design, set by the task.
SCENE_COUNTS = (1, 2, 3, 4, 6)
NEGATIVE_SCENE_COUNTS = (2, 3, 4, 6)
SOUNDS = (mm.ORIGINAL, mm.REPLACED, mm.MUTED)
CLIP_LENGTH_S = (10.0, 15.0)
AUDIO_DIR = Path("data/audio")   # replacement music, as in the dev resound clips
CLEAR_MARGIN_S = 10.0   # from every test segment and real-world clip
MAX_SET_BYTES = 1_000_000_000

# Two-film clips: which film of the pair each scene comes from.
LAYOUTS = {"1+1": (0, 1), "2+2": (0, 1, 0, 1), "3+1": (0, 0, 1, 0)}
# Each film sits in two pairs. The order puts films of one shape next to each
# other, so 4 of the 7 pairs need no black bars.
PAIR_RING = ("big_buck_bunny", "tears_of_steel", "cosmos_laundromat", "one_week",
             "the_immigrant", "felix_busts_a_bubble", "the_skeleton_dance")
assert set(PAIR_RING) == set(INDEXED_FILMS)
DEV_NEGATIVES = tuple(f.film_id for f in CATALOGUE if f.negative_split == mm.SPLIT)

# Shortest scene. Editors rarely cut faster; also 5 frames at media.VIDEO_FPS.
MIN_SCENE_S = 1.0
LENGTH_STEP_S = 0.1     # lengths in whole tenths: a whole number of 30 fps frames
# Two scenes this close would be one scene to the matcher (fusion's tolerance).
MIN_SCENE_GAP_S = START_TOLERANCE_S
DRAW_TRIES = 2000       # the_skeleton_dance has 33 s of footage, so many draws fail

# Export. 720 px: a common re-post size; keeps the set small, and the matcher
# reads 72 px. Films are never enlarged.
MAX_HEIGHT = 720
CRF = 23                # x264's default
SAME_SHAPE_TOLERANCE = 0.02   # width/height ratios this close are one shape
WORKERS = 3             # ffmpeg runs at once: 8 GB machine
DECODER_THREADS = 2     # per input; a clip has up to 6 inputs
ENCODE_TIMEOUT_S = 300


@dataclass(frozen=True)
class Spec:
    """One clip of the design, before anything is drawn."""

    kind: str
    layout: str
    films: tuple[str, ...]   # one per scene, in clip order
    orientation: str
    audio: str
    shuffled: bool

    @property
    def path(self) -> Path:
        name = "+".join(dict.fromkeys(self.films))
        scenes = f"{self.layout}s" if len(set(self.films)) == 1 else self.layout
        return mm.CLIPS_DIR / f"{name}_{scenes}_{self.orientation}_{self.audio}.mp4"


@dataclass(frozen=True)
class Cut:
    """What mr.exact_cut needs: how early the seek went, and how much to keep."""

    pre_roll_s: float
    span_s: float


# ---------------------------------------------------------------------------
# The design (no randomness)
# ---------------------------------------------------------------------------


def one_film_specs(kind: str, films: tuple[str, ...], counts: tuple[int, ...]) -> list[Spec]:
    """films × counts × orientations × sounds; every other clip is shuffled."""
    return [Spec(kind, str(count), (film,) * count, orientation, sound,
                 count > 1 and (f + c + o + s) % 2 == 1)
            for f, film in enumerate(films) for c, count in enumerate(counts)
            for o, orientation in enumerate(mm.ORIENTATIONS) for s, sound in enumerate(SOUNDS)]


def two_film_specs() -> list[Spec]:
    """Neighbours on PAIR_RING × layouts × orientations; sound and order rotate."""
    specs = []
    for p, first in enumerate(PAIR_RING):
        pair = (first, PAIR_RING[(p + 1) % len(PAIR_RING)])
        for y, (layout, order) in enumerate(LAYOUTS.items()):
            for o, orientation in enumerate(mm.ORIENTATIONS):
                shuffled = len(order) > len(pair) and (p + y + o) % 2 == 1
                specs.append(Spec(mm.TWO_FILMS, layout, tuple(pair[i] for i in order),
                                  orientation, SOUNDS[(p + y + o) % len(SOUNDS)], shuffled))
    return specs


def clip_specs() -> list[Spec]:
    specs = (one_film_specs(mm.ONE_FILM, INDEXED_FILMS, SCENE_COUNTS) + two_film_specs()
             + one_film_specs(mm.NEGATIVE, DEV_NEGATIVES, NEGATIVE_SCENE_COUNTS))
    assert len({s.path for s in specs}) == len(specs)
    return specs


# ---------------------------------------------------------------------------
# Footage
# ---------------------------------------------------------------------------


def realworld_spans() -> dict[str, list[rp.Span]]:
    """film -> source span of every real-world clip, from its CSVs only."""
    spans = mr.source_spans(rp.load_plan(rp.PLAN_PATH))
    out: dict[str, list[rp.Span]] = {}
    for row in mr.ck.load_realworld_manifest(REALWORLD_MANIFEST):
        end = row.true_start_s + mr.span_of(row, spans)
        out.setdefault(row.film_id, []).append((row.true_start_s, end))
    return out


def test_spans() -> dict[str, list[rp.Span]]:
    out: dict[str, list[rp.Span]] = {}
    for row in load_manifest(MANIFEST_PATH, "test"):
        out.setdefault(row.film_id, []).append(
            (row.true_start_s, row.true_start_s + CLIP_DURATION_SECONDS))
    return out


test_spans.__test__ = False   # a helper, not a pytest test


def allowed_spans(end_s: float, taken: list[rp.Span]) -> list[rp.Span]:
    """[MARGIN_SECONDS, end_s] without anything within CLEAR_MARGIN_S of taken."""
    spans = [(MARGIN_SECONDS, end_s)]
    for start, end in taken:
        spans = rp.subtract_span(spans, (start - CLEAR_MARGIN_S, end + CLEAR_MARGIN_S))
    return spans


def too_close(scenes, taken: dict[str, list[rp.Span]]) -> list[mm.Scene]:
    """The scenes within CLEAR_MARGIN_S of a taken stretch of their film."""
    return [s for s in scenes for start, end in taken.get(s.film_id, [])
            if s.film_start_s < end + CLEAR_MARGIN_S - rp.FLOAT_SLACK_S
            and s.film_end_s > start - CLEAR_MARGIN_S + rp.FLOAT_SLACK_S]


# ---------------------------------------------------------------------------
# Seeded scenes
# ---------------------------------------------------------------------------


def draw_lengths(rng: np.random.Generator, count: int) -> list[float]:
    """count lengths of at least MIN_SCENE_S, in whole LENGTH_STEP_S, adding up to
    a clip length in CLIP_LENGTH_S."""
    low, high = (round(s / LENGTH_STEP_S) for s in CLIP_LENGTH_S)
    least = round(MIN_SCENE_S / LENGTH_STEP_S)
    spare = int(rng.integers(low, high + 1)) - count * least
    cuts = [0, *sorted(int(c) for c in rng.integers(0, spare + 1, size=count - 1)), spare]
    return [round((least + b - a) * LENGTH_STEP_S, 1) for a, b in zip(cuts, cuts[1:])]


def place_scenes(rng: np.random.Generator, spans: list[rp.Span],
                 lengths: list[float]) -> list[tuple[float, float]]:
    """(film start, length) per length, more than MIN_SCENE_GAP_S apart, by start.
    Longest first: it is the hardest to fit. PlanError when one does not fit."""
    placed = []
    for length in sorted(lengths, reverse=True):
        start = rp.place(rng, spans, length)
        spans = rp.subtract_span(spans, (start - MIN_SCENE_GAP_S, start + length + MIN_SCENE_GAP_S))
        placed.append((start, length))
    return sorted(placed)


def shuffle(rng: np.random.Generator, items: list) -> list:
    """items in a random order that is not the given one."""
    assert len(items) > 1, items
    while True:
        order = [int(i) for i in rng.permutation(len(items))]
        if order != sorted(order):
            return [items[i] for i in order]


def own_offsets(scenes: list[mm.Scene]) -> bool:
    """Every scene of a film has its own line: offsets differ by more than the gap."""
    return all(abs(a.offset_s - b.offset_s) > MIN_SCENE_GAP_S
               for a, b in combinations(scenes, 2) if a.film_id == b.film_id)


def try_scenes(spec: Spec, spans: dict[str, list[rp.Span]], rng: np.random.Generator) -> list[mm.Scene]:
    lengths = draw_lengths(rng, len(spec.films))
    queues = {}
    for film in dict.fromkeys(spec.films):
        wanted = [n for n, f in zip(lengths, spec.films) if f == film]
        placed = place_scenes(rng, spans[film], wanted)
        queues[film] = shuffle(rng, placed) if spec.shuffled and len(placed) > 1 else placed
    scenes, at = [], 0.0
    for film in spec.films:
        start, length = queues[film].pop(0)
        crop_x = round(float(rng.uniform()), 3) if spec.orientation == mm.PORTRAIT else None
        scenes.append(mm.Scene(film, start, at, round(at + length, 1), crop_x))
        at = scenes[-1].clip_to_s
    return scenes


def draw_scenes(spec: Spec, spans: dict[str, list[rp.Span]], seed: int) -> tuple[mm.Scene, ...]:
    """The clip's scenes: redrawn until they fit and each has its own line."""
    rng = clip_rng(spec.path.as_posix(), seed, SCENE_STREAM)
    for _ in range(DRAW_TRIES):
        try:
            scenes = try_scenes(spec, spans, rng)
        except rp.PlanError:
            continue
        if own_offsets(scenes):
            return tuple(scenes)
    raise rp.PlanError(f"{spec.path.name}: no scenes fit in {DRAW_TRIES} tries")


# ---------------------------------------------------------------------------
# Clips
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Job:
    """One clip to make."""

    clip: mm.MultiClip
    music: tuple[Path, float] | None   # (track, start) for replaced sound


def same_shape(a: mr.Size, b: mr.Size) -> bool:
    return abs((a[0] / a[1]) / (b[0] / b[1]) - 1) <= SAME_SHAPE_TOLERANCE


def real_audio(spec: Spec, has_audio: dict[str, bool]) -> str:
    """'none' instead of 'original' when no film of the clip has a sound track."""
    if spec.audio == mm.ORIGINAL and not any(has_audio[f] for f in spec.films):
        return mm.NO_AUDIO
    return spec.audio


def make_job(spec: Spec, spans, sizes: dict[str, mr.Size], has_audio: dict[str, bool],
             tracks: dict[Path, float], seed: int) -> Job:
    scenes = draw_scenes(spec, spans, seed)
    music, notes = None, [f"{GENERATOR}: seed={seed}"]
    if spec.audio == mm.REPLACED:
        rng = clip_rng(spec.path.as_posix(), seed, MUSIC_STREAM)
        track, start = distort._select_track(rng, tracks, scenes[-1].clip_to_s)
        music = (track, round(start, mm.TIME_DECIMALS))
        notes.append(f"music={track.name} {music[1]}")
    films = list(dict.fromkeys(spec.films))
    shape = same_shape(*(sizes[f] for f in films)) if len(films) > 1 else None
    licence = " + ".join(dict.fromkeys(film_licence(f) for f in films))
    clip = mm.MultiClip(spec.path, spec.kind, spec.layout, spec.orientation,
                        real_audio(spec, has_audio), shape, spec.kind != mm.NEGATIVE, licence,
                        "; ".join(notes), scenes)
    assert clip.order == (mm.SHUFFLED if spec.shuffled else
                          mm.FILM_ORDER if len(scenes) > len(films) else mm.NO_ORDER), spec
    return Job(clip, music)


# ---------------------------------------------------------------------------
# ffmpeg (graphs are plain strings)
# ---------------------------------------------------------------------------


def frame_size(clip: mm.MultiClip, sizes: dict[str, mr.Size]) -> mr.Size:
    """The clip's frame: the first film's shape (or 9:16), as tall as the shortest film."""
    height = mr.even(min(MAX_HEIGHT, *(sizes[f][1] for f in clip.films)))
    if clip.orientation == mm.PORTRAIT:
        return mr.crop_width(height), height
    first = sizes[clip.films[0]]
    return mr.even(height * first[0] / first[1]), height


def scene_picture(clip: mm.MultiClip, scene: mm.Scene, size: mr.Size, frame: mr.Size) -> str:
    """Crop (portrait), or fit with black bars when the film has another shape."""
    width, height = frame
    if clip.orientation == mm.PORTRAIT:
        crop = mr.crop_filter(size, ("fixed", scene.crop_x, scene.crop_x), scene.length_s)
        return f"{mr.square_pixels(size)},{crop},{mr.square_pixels(frame)}"
    if same_shape(size, frame):
        return mr.square_pixels(frame)
    return (f"{mr.square_pixels(size)},scale={width}:{height}:force_original_aspect_ratio="
            f"decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")


def pre_roll_s(scene: mm.Scene) -> float:
    return min(mr.SEEK_PRE_ROLL_S, scene.film_start_s)


def scene_video(n: int, clip: mm.MultiClip, scene: mm.Scene, size: mr.Size, frame: mr.Size) -> str:
    """Input n -> [vn]: the exact cut, the picture, then an exact number of frames."""
    cut = mr.exact_cut(Cut(pre_roll_s(scene), scene.length_s))
    frames = round(scene.length_s * rp.EXPORT_FPS)
    return (f"[{n}:v:0]{cut},{scene_picture(clip, scene, size, frame)},{mr.finish()},"
            f"tpad=stop_mode=clone:stop_duration=1,trim=end_frame={frames},setpts=PTS-STARTPTS[v{n}]")


def scene_audio(n: int, scene: mm.Scene, has_audio: bool) -> str:
    """Input n -> [an]: the scene's own sound, or silence for a film without any."""
    end = f"atrim=end={scene.length_s:.3f}"
    if not has_audio:
        return f"anullsrc=r={mr.AUDIO_RATE_HZ}:cl=stereo,{end}[a{n}]"
    cut = mr.exact_cut(Cut(pre_roll_s(scene), scene.length_s), audio=True)
    return (f"[{n}:a:0]{cut},aformat=sample_fmts=fltp:sample_rates={mr.AUDIO_RATE_HZ}:"
            f"channel_layouts=stereo,apad=whole_dur={scene.length_s:.3f},{end}[a{n}]")


def filter_graph(clip: mm.MultiClip, sizes, has_audio: dict[str, bool]) -> str:
    """Every scene, then concat into [v] (and [a] for the films' own sound)."""
    frame = frame_size(clip, sizes)
    parts = [scene_video(n, clip, s, sizes[s.film_id], frame) for n, s in enumerate(clip.scenes)]
    own_sound = clip.audio == mm.ORIGINAL
    if own_sound:
        parts += [scene_audio(n, s, has_audio[s.film_id]) for n, s in enumerate(clip.scenes)]
    pads = "".join(f"[v{n}]" + (f"[a{n}]" if own_sound else "") for n in range(len(clip.scenes)))
    out = "[v][a]" if own_sound else "[v]"
    return ";".join(parts + [f"{pads}concat=n={len(clip.scenes)}:v=1:a={int(own_sound)}{out}"])


def ffmpeg_command(job: Job, sources: dict[str, mr.Source], has_audio, out: Path) -> list[str]:
    clip = job.clip
    command = ["ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
    for scene in clip.scenes:
        pre = pre_roll_s(scene)
        command += ["-threads", str(DECODER_THREADS), "-ss", f"{scene.film_start_s - pre:.3f}",
                    "-t", f"{pre + scene.length_s + mr.READ_SLACK_S:.3f}",
                    "-i", str(sources[scene.film_id].path)]
    if job.music:
        command += ["-ss", f"{job.music[1]:.3f}", "-t", f"{clip.length_s:.3f}",
                    "-i", str(job.music[0])]
    graph = filter_graph(clip, {f: s.size for f, s in sources.items()}, has_audio)
    command += ["-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-preset",
                mr.X264_PRESET, "-crf", str(CRF)]
    if job.music or clip.audio == mm.ORIGINAL:
        mapped = f"{len(clip.scenes)}:a:0" if job.music else "[a]"
        command += ["-map", mapped, "-c:a", "aac", "-b:a", mr.AUDIO_BITRATE,
                    "-ar", str(mr.AUDIO_RATE_HZ), "-ac", str(mr.AUDIO_CHANNELS)]
    return command + ["-movflags", "+faststart", str(out)]


def make_clip(job: Job, sources, has_audio, out: Path) -> int:
    """Encode via a hidden part file, so a failed run leaves no clip. Returns the size."""
    mr.assert_outside_raw(out)
    part = out.with_name(f".{out.stem}.part.mp4")
    result = subprocess.run(ffmpeg_command(job, sources, has_audio, part), capture_output=True,
                            text=True, timeout=ENCODE_TIMEOUT_S)
    if result.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg failed on {out.name}: {result.stderr.strip()}")
    part.replace(out)
    return out.stat().st_size


# ---------------------------------------------------------------------------
# Size and running
# ---------------------------------------------------------------------------


def sample_jobs(jobs: list[Job]) -> dict[tuple[str, str], Job]:
    """(first film, orientation) -> its first clip: what the estimate encodes."""
    out: dict[tuple[str, str], Job] = {}
    for job in jobs:
        out.setdefault((job.clip.films[0], job.clip.orientation), job)
    return out


def estimate_bytes(jobs: list[Job], sources, has_audio) -> float:
    """Encode one clip per film and orientation; scale its bytes per second up."""
    sample = sample_jobs(jobs)
    with tempfile.TemporaryDirectory() as temp, ThreadPoolExecutor(WORKERS) as pool:
        sizes = pool.map(lambda j: make_clip(j, sources, has_audio, Path(temp) / j.clip.path.name),
                         sample.values())
        rate = {key: size / job.clip.length_s for (key, job), size in zip(sample.items(), sizes)}
    return sum(rate[(j.clip.films[0], j.clip.orientation)] * j.clip.length_s for j in jobs)


def make_all(jobs: list[Job], sources, has_audio, rebuild: bool) -> int:
    """Make the missing clips (every clip with rebuild); returns how many were made."""
    todo = [j for j in jobs if rebuild or not j.clip.path.exists()]
    mm.CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(WORKERS) as pool:
        try:
            for n, _ in enumerate(pool.map(
                    lambda j: make_clip(j, sources, has_audio, j.clip.path), todo), 1):
                if n % 50 == 0:
                    print(f"  [{n}/{len(todo)}]", file=sys.stderr)
                if mr.set_bytes(mm.CLIPS_DIR) > MAX_SET_BYTES:
                    raise RuntimeError(f"{mm.CLIPS_DIR} passed {MAX_SET_BYTES / 1e6:.0f} MB; stopped")
        except Exception:
            pool.shutdown(cancel_futures=True)
            raise
    return len(todo)


def plan_jobs(sources: dict[str, mr.Source], has_audio: dict[str, bool], seed: int) -> list[Job]:
    realworld, test = realworld_spans(), test_spans()
    taken = {f: realworld.get(f, []) + test.get(f, []) for f in sources}
    spans = {f: allowed_spans(s.end_s, taken[f]) for f, s in sources.items()}
    tracks = ad._load_track_durations(AUDIO_DIR)
    sizes = {f: s.size for f, s in sources.items()}
    jobs = [make_job(spec, spans, sizes, has_audio, tracks, seed) for spec in clip_specs()]
    close = [s for j in jobs for s in too_close(j.clip.scenes, taken)]
    assert not close, f"{len(close)} scenes too close to test or real-world footage: {close[:3]}"
    return jobs


def write_manifest(text: str, rebuild: bool) -> None:
    """Refuse to change the manifest under clips that were made from another one."""
    path = mm.MANIFEST_PATH
    if path.exists() and path.read_text() != text and not rebuild:
        raise RuntimeError(f"{path} was written from another plan; pass --rebuild to replace the set")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def summary_lines(jobs: list[Job]) -> list[str]:
    clips = [j.clip for j in jobs]
    rows = [f"{kind},{len(k)},{sum(len(c.scenes) for c in k)},"
            + ",".join(str(sum(c.order == o for c in k))
                       for o in (mm.FILM_ORDER, mm.SHUFFLED, mm.NO_ORDER))
            for kind in mm.KINDS for k in [[c for c in clips if c.kind == kind]]]
    return rp.table("clips", "kind,clips,scenes,film_order,shuffled,no_order", rows)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Make the multi-scene practice set.")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--estimate", action="store_true", help="print the size estimate, make nothing")
    parser.add_argument("--rebuild", action="store_true", help="make existing clips again")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        films = (*INDEXED_FILMS, *DEV_NEGATIVES)
        sources = {f: mr.load_source(f) for f in films}
        has_audio = {f: media.has_audio(s.path) for f, s in sources.items()}
        jobs = plan_jobs(sources, has_audio, args.seed)
        estimate = estimate_bytes(jobs, sources, has_audio)
        lines = [f"multiscene: {mm.SET_DIR} seed={args.seed}", *summary_lines(jobs),
                 f"estimate_mb: {estimate / 1e6:.0f} (limit {MAX_SET_BYTES / 1e6:.0f})"]
        if estimate > MAX_SET_BYTES:
            raise RuntimeError(f"estimated {estimate / 1e6:.0f} MB is over the limit")
        if not args.estimate:
            write_manifest(mm.manifest_text([j.clip for j in jobs]), args.rebuild)
            made = make_all(jobs, sources, has_audio, args.rebuild)
            lines += [f"made: {made}", f"skipped: {len(jobs) - made}",
                      f"set_mb: {mr.set_bytes(mm.CLIPS_DIR) / 1e6:.1f}"]
    except (OSError, ValueError, AssertionError, RuntimeError, rp.PlanError) as exc:
        return rp.print_error(str(exc), "Fix the cause, then run this again (made clips are kept)")
    print("\n".join(lines + ["help[1]:", "  Run `.venv/bin/python scripts/measure_multiscene.py`"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
