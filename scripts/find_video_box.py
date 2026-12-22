"""Find the playing video inside a screen recording (task SR-1, measure only).

find_box(clip) -> Found: a box, "the whole screen", or "not sure". Only a box crops.

Three cues, each of which also answers on its own:
1. change:  the block of rows, then columns, where enough pixels change over time;
2. borders: straight brightness steps that stay in place in nearly every frame;
3. sharp:   the block of rows with fine detail. A blurred copy has almost none.
Combined: take the changing block and move each edge to a straight border close by, or
else to the next one further out, because part of a film can stand still (a sky). An edge
at the edge of the screen stays there. When much of the changing block has no fine
detail, the sharp rows are tried first; they are only used if both their edges lie on a
straight border. That is what a clip over a blurred copy of itself looks like, and what a
film that is soft in places does not.

No shape is assumed (such as 9:16). The constants were set by eye. Only EDGE_SHARE was
changed (0.01 to 0.02), on sr1_manifest.design_set and the ordinary dev clips of the
same segments: no layout B or H, no held-out segment. It was picked by box error, never
by whether a film was found. The log is in docs/experiments.md (task SR-1).
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from sceneit import media
from sr1_manifest import Box

BOX, WHOLE, NOT_SURE = "box", "whole_screen", "not_sure"
VERDICTS = (BOX, WHOLE, NOT_SURE)
CHANGE, BORDERS, SHARP, COMBINED = "change", "borders", "sharp", "combined"
CUES = (CHANGE, BORDERS, SHARP, COMBINED)

# Frames to look at. 360 px on the short side puts one pixel at 0.3% of the width.
SAMPLE_FPS = 5
SHORT_SIDE_PX = 360

# Cue 1. A pixel changes when its grey level spreads this much over the clip (standard
# deviation): above compression noise, below nearly any motion.
CHANGE_STD_MIN = 4.0
CHANGE_LINE_SHARE = 0.30     # share of a row (or column) that must change
# Cue 2. A step between the two pixels before an edge and the two after it.
STEP_MIN = 8.0               # grey levels
STEP_PX = 2
BORDER_LINE_SHARE = 0.50     # share of the line that shows the step ...
BORDER_FRAME_SHARE = 0.80    # ... in at least this share of the frames
# Cue 3. Fine detail: distance from a slightly blurred copy of the frame.
DETAIL_SIGMA_PX = 1.5
DETAIL_MIN = 2.0             # grey levels, averaged over the frames
SHARP_LINE_SHARE = 0.15

GAP_SHARE = 0.06             # holes this tall are bridged (overlays, flat areas)
EDGE_SHARE = 0.02            # this close to the screen's edge is the screen's edge
SNAP_SHARE = 0.04            # how far an edge may move to reach a straight border
BLURRED_SHARE = 0.25         # the sharp rows are tried when this much of the changing block is not sharp
MIN_BOX_SHARE = 0.10         # of the screen: a smaller box is not believed
MAX_SHAPE = 3.0              # longest side : shortest side


@dataclass(frozen=True)
class Found:
    """One answer. box is None unless the verdict is BOX."""

    verdict: str
    box: Box | None = None

    def __post_init__(self) -> None:
        assert self.verdict in VERDICTS and (self.box is not None) == (self.verdict == BOX), self


Span = tuple[int, int]   # first row (or column) and the one after the last


# ---------------------------------------------------------------------------
# Frames
# ---------------------------------------------------------------------------


def sample_size(width: int, height: int) -> tuple[int, int]:
    """The size to look at: short side SHORT_SIDE_PX, never enlarged."""
    scale = min(1.0, SHORT_SIDE_PX / min(width, height))
    return max(1, round(width * scale)), max(1, round(height * scale))


def grey_frames(clip: Path | str) -> np.ndarray:
    """(frames, height, width) uint8. A clip is at most 30 s, so about 40 MB."""
    width, height = sample_size(*media.video_size(clip))
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(clip), "-map", "v:0", "-vf",
         f"fps={SAMPLE_FPS},scale={width}:{height}:flags=area,format=gray", "-f", "rawvideo",
         "pipe:1"], capture_output=True)
    if result.returncode != 0:
        raise media.DecodeError(f"{clip}: {result.stderr.decode(errors='replace').strip()}")
    return np.frombuffer(result.stdout, np.uint8).reshape(-1, height, width)


# ---------------------------------------------------------------------------
# Cue 1 and 3: a block of rows and columns
# ---------------------------------------------------------------------------


def change_map(frames: np.ndarray) -> np.ndarray:
    """True where a pixel's grey level changes over the clip."""
    return frames.std(axis=0, dtype=np.float32) >= CHANGE_STD_MIN


def detail_map(frames: np.ndarray) -> np.ndarray:
    """True where the frames have fine detail."""
    total = np.zeros(frames.shape[1:], np.float32)
    for frame in frames:
        grey = frame.astype(np.float32)
        total += np.abs(grey - cv2.GaussianBlur(grey, (0, 0), DETAIL_SIGMA_PX))
    return total / len(frames) >= DETAIL_MIN


def longest_block(on: np.ndarray) -> Span | None:
    """The longest run of True, with holes of at most GAP_SHARE bridged."""
    where = np.flatnonzero(on)
    if not len(where):
        return None
    breaks = np.flatnonzero(np.diff(where) > GAP_SHARE * len(on) + 1)
    starts = [where[0], *where[breaks + 1]]
    ends = [*where[breaks], where[-1]]
    first, last = max(zip(starts, ends), key=lambda run: run[1] - run[0])
    return int(first), int(last) + 1


def block_of(mask: np.ndarray, share: float) -> Box | None:
    """Rows where at least share of the pixels are on, then the same for columns."""
    rows = longest_block(mask.mean(axis=1) >= share)
    if rows is None:
        return None
    columns = longest_block(mask[rows[0]:rows[1]].mean(axis=0) >= share)
    if columns is None:
        return None
    return Box(columns[0], rows[0], columns[1] - columns[0], rows[1] - rows[0])


# ---------------------------------------------------------------------------
# Cue 2: straight borders that stay
# ---------------------------------------------------------------------------


RISES, FALLS, EITHER = range(3)


def border_strengths(frames: np.ndarray) -> np.ndarray:
    """(3, height + 1): how much of the line shows a step at every edge between rows, in
    at least BORDER_FRAME_SHARE of the frames. RISES: it gets brighter going down, FALLS:
    darker, EITHER: one or the other. Over a blurred copy of itself a clip's edge is
    brighter in some places and darker in others, so only EITHER sees the whole line.
    For columns, pass the frames transposed."""
    count, height, _ = frames.shape
    out = np.zeros((3, height + 1), np.float32)
    if height < 2 * STEP_PX:
        return out
    shares = np.empty((3, count, height - 2 * STEP_PX + 1), np.float32)
    for n, frame in enumerate(frames):
        sums = np.cumsum(np.pad(frame.astype(np.float32), ((1, 0), (0, 0))), axis=0)
        means = (sums[STEP_PX:] - sums[:-STEP_PX]) / STEP_PX     # of rows i to i + STEP_PX
        step = means[STEP_PX:] - means[:-STEP_PX]
        shares[RISES, n] = (step >= STEP_MIN).mean(axis=1)
        shares[FALLS, n] = (step <= -STEP_MIN).mean(axis=1)
        shares[EITHER, n] = (np.abs(step) >= STEP_MIN).mean(axis=1)
    out[:, STEP_PX:height - STEP_PX + 1] = np.quantile(shares, 1 - BORDER_FRAME_SHARE, axis=1)
    return out


def border_pair(strengths: np.ndarray) -> Span | None:
    """The block between two opposite steps, the strongest pair; with steps of one kind
    only, the larger side of the strongest. None without any border."""
    size = strengths.shape[1] - 1
    best = strengths[[RISES, FALLS]].max(axis=0)
    if best.max() < BORDER_LINE_SHARE:
        return None
    pairs = []
    for first, second in ((RISES, FALLS), (FALLS, RISES)):
        for top in np.flatnonzero(strengths[first] >= BORDER_LINE_SHARE):
            for bottom in np.flatnonzero(strengths[second] >= BORDER_LINE_SHARE):
                if bottom - top >= MIN_BOX_SHARE * size:
                    pairs.append((strengths[first, top] + strengths[second, bottom],
                                  int(top), int(bottom)))
    if pairs:
        return max(pairs)[1:]
    edge = int(best.argmax())
    return (0, edge) if edge >= size - edge else (edge, size)


def across(frames: np.ndarray) -> np.ndarray:
    return frames.transpose(0, 2, 1)


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


def believable(box: Box, width: int, height: int) -> bool:
    shape = max(box.w, box.h) / max(1, min(box.w, box.h))
    return box.w * box.h >= MIN_BOX_SHARE * width * height and shape <= MAX_SHAPE


def answer(box: Box | None, width: int, height: int) -> Found:
    """A box as a verdict: edges near the screen's edge are the screen's edge."""
    if box is None or not believable(box, width, height):
        return Found(NOT_SURE)
    left, right = to_screen_edge((box.x, box.x + box.w), width)
    top, bottom = to_screen_edge((box.y, box.y + box.h), height)
    if (left, top, right, bottom) == (0, 0, width, height):
        return Found(WHOLE)
    return Found(BOX, Box(left, top, right - left, bottom - top))


def to_screen_edge(span: Span, size: int) -> Span:
    first, last = span
    return (0 if first <= EDGE_SHARE * size else first,
            size if last >= size - EDGE_SHARE * size else last)


def middle_of_ties(values: np.ndarray) -> int:
    """Where the highest value is; the middle one when several side by side are equal.
    A clear edge also shows as a full line 1 or 2 pixels to either side of it."""
    first = last = int(values.argmax())
    while first > 0 and values[first - 1] == values[last]:
        first -= 1
    while last < len(values) - 1 and values[last + 1] == values[first]:
        last += 1
    return round((first + last) / 2)


def snapped(edge: int, lines: np.ndarray) -> int | None:
    """The strongest straight border within SNAP_SHARE of edge; None if there is none.
    lines: how much of each line shows a step (border_strengths, EITHER)."""
    size = len(lines) - 1
    reach = max(1, round(SNAP_SHARE * size))
    low = max(0, edge - reach)
    near = lines[low:min(size, edge + reach) + 1]
    return low + middle_of_ties(near) if near.max() >= BORDER_LINE_SHARE else None


def next_outwards(edge: int, lines: np.ndarray, upwards: bool) -> int | None:
    """The first straight border beyond edge, towards 0 or towards the end."""
    where = np.flatnonzero(lines >= BORDER_LINE_SHARE)
    beyond = where[where < edge][::-1] if upwards else where[where > edge]
    return snapped(int(beyond[0]), lines) if len(beyond) else None


def settle(span: Span, lines: np.ndarray, outwards: bool) -> Span | None:
    """Each edge moved to a straight border: one close by, else (outwards) the next one
    further out. An edge at the screen's edge stays. None when an edge inside the screen
    finds no straight border: then nothing is sure."""
    size, out = len(lines) - 1, []
    for edge, at_screen in zip(to_screen_edge(span, size), (0, size)):
        found = edge if edge == at_screen else snapped(edge, lines)
        if found is None and outwards:
            found = next_outwards(edge, lines, upwards=at_screen == 0)
        if found is None:
            return None
        out.append(found)
    return (out[0], out[1]) if out[1] > out[0] else None


def boxed(frames: np.ndarray, block: Box, lines: np.ndarray, outwards: bool) -> Found:
    """block with every edge settled on a straight border. lines: of the whole frames."""
    vertical = settle((block.y, block.y + block.h), lines, outwards)
    if vertical is None:
        return Found(NOT_SURE)
    band = frames[:, vertical[0]:vertical[1]]
    sides = settle((block.x, block.x + block.w), border_strengths(across(band))[EITHER], outwards)
    if sides is None:
        return Found(NOT_SURE)
    return answer(Box(sides[0], vertical[0], sides[1] - sides[0], vertical[1] - vertical[0]),
                  frames.shape[2], frames.shape[1])


def detail_is_missing(change: Box, sharp: Box) -> bool:
    """Much of the changing block has no fine detail. It may be a blurred copy, or a film
    that is soft in places."""
    top, bottom = max(change.y, sharp.y), min(change.y + change.h, sharp.y + sharp.h)
    shared = max(0, bottom - top)
    return shared > 0 and 1 - shared / change.h >= BLURRED_SHARE


def combined(frames: np.ndarray, change: Box | None, sharp: Box | None,
             lines: np.ndarray) -> Found:
    """lines: border_strengths of the whole frames, EITHER."""
    if change is None:
        return Found(NOT_SURE)
    if sharp is not None and detail_is_missing(change, sharp):
        clip = boxed(frames, Box(change.x, sharp.y, change.w, sharp.h), lines, outwards=False)
        if clip.verdict == BOX:
            return clip
    return boxed(frames, change, lines, outwards=True)


def borders_alone(frames: np.ndarray, rows: np.ndarray) -> Found:
    """Cue 2 by itself. No straight border anywhere means the whole screen."""
    height, width = frames.shape[1:]
    vertical = border_pair(rows) or (0, height)
    sides = border_pair(border_strengths(across(frames[:, vertical[0]:vertical[1]]))) or (0, width)
    return answer(Box(sides[0], vertical[0], sides[1] - sides[0], vertical[1] - vertical[0]),
                  width, height)


def find_in_frames(frames: np.ndarray) -> dict[str, Found]:
    """Every cue's own answer and the combined one, in pixels of the frames given."""
    height, width = frames.shape[1:]
    change = block_of(change_map(frames), CHANGE_LINE_SHARE)
    sharp = block_of(detail_map(frames), SHARP_LINE_SHARE)
    rows = border_strengths(frames)
    return {CHANGE: answer(change, width, height), BORDERS: borders_alone(frames, rows),
            SHARP: answer(sharp, width, height), COMBINED: combined(frames, change, sharp, rows[EITHER])}


def to_even(value: float) -> int:
    """Nearest even pixel: the colour planes of a clip are stored at half size."""
    return 2 * round(value / 2)


def scaled_up(found: Found, seen: tuple[int, int], screen: tuple[int, int]) -> Found:
    """An answer on frames of size seen, in even pixels of the screen."""
    if found.box is None:
        return found
    (seen_w, seen_h), (width, height), b = seen, screen, found.box
    left, right = (min(width, to_even(v * width / seen_w)) for v in (b.x, b.x + b.w))
    top, bottom = (min(height, to_even(v * height / seen_h)) for v in (b.y, b.y + b.h))
    return Found(BOX, Box(left, top, right - left, bottom - top))


def find_box(clip: Path | str) -> dict[str, Found]:
    """Every cue's answer for a clip, in the clip's own pixels."""
    frames = grey_frames(clip)
    seen = frames.shape[2], frames.shape[1]
    return {cue: scaled_up(found, seen, media.video_size(clip))
            for cue, found in find_in_frames(frames).items()}
