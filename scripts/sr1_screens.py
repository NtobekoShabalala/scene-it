"""What an imitation phone screen looks like: geometry and overlays (task SR-1).

place() says where the clip sits and what fills the rest of the screen;
draw_look() draws the seeded parameters; overlay_picture() draws buttons, caption
and icons into a transparent picture. No video is touched here.

The drawings imitate common phone apps in general. No app's logo is copied.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

import make_realworld_clips as mr
import sr1_manifest as sm

Size = tuple[int, int]

# Screens (width, height). A: an iPhone recording as re-shared, set by the task.
# B: 9:20. C, G, H: 9:16 at 720 px, a common re-share size that keeps the set small.
REEL_SCREEN = (602, 1310)
SCREENS: dict[str, Size] = {
    "A": REEL_SCREEN, "A0": REEL_SCREEN, "B": (720, 1600), "C": (720, 1280),
    "D": REEL_SCREEN, "E": REEL_SCREEN, "F": REEL_SCREEN, "G": (720, 1280), "H": (720, 1280)}
REEL_HEIGHT = 1184        # the part of the reel screen that plays video; the app bar is below

BLURRED_LAYOUTS = ("E", "H")
OVERLAY_LAYOUTS = ("A", "B", "C", "D", "E")   # white overlays of a reel app
PAGE_LAYOUT = "F"
PROGRESS_LAYOUTS = OVERLAY_LAYOUTS

# Seeded ranges. "A little" variation, set by eye; none is tuned.
BAR_GREY = (10, 20)               # around the task's #0e0e0e = 14
BLACK_GREY = (0, 6)
PAGE_GREY = (248, 255)
ANDROID_BAR_PX = (240, 320)       # B: lower bar; a status strip fills the rest of 320 px
SHIFT_SHARE = 0.04                # D, E: up or down from the middle, share of the reel height
FILE_SHIFT_SHARE = 0.03           # G, H
PAGE_TOP_PX = (150, 230)          # F: header above the clip
# Blur strength as in the real-world clips: 20-40 px on a 1080 px wide frame.
BLUR_SIGMA_SHARE = (20 / 1080, 40 / 1080)
BUTTON_X = (0.905, 0.94)          # centre of the button column, share of the width
BUTTON_TOP = (0.50, 0.60)         # first button, share of the player height
BUTTON_SIZE = (0.055, 0.075)      # share of the width
BUTTON_GAP = (0.078, 0.092)       # between buttons, share of the player height
CAPTION_BOTTOM = (0.945, 0.965)   # last caption line, share of the player height
CAPTION_LETTER = (0.022, 0.027)   # letter height, share of the width
TOP_ICONS_Y = (0.045, 0.070)      # share of the player height
PROGRESS_FROM = (0.0, 0.5)        # share of the line that is filled at the start
PROGRESS_STEP = (0.15, 0.5)       # and how much is added over the 10 s
PROGRESS_PX = 4

WHITE, INK = 255, 30              # overlays on video, and text on a white page
OPAQUE = 255
TRACK_ALPHA = 90                  # the unfilled part of the progress line
FONT = cv2.FONT_HERSHEY_SIMPLEX
CHANNELS = 4                      # BGRA


@dataclass(frozen=True)
class Place:
    """Where the clip sits, and the flat areas around it."""

    screen: Size
    box: sm.Box
    player_h: int                          # height the overlays belong to
    ground: int                            # grey of the screen behind everything
    bars: tuple[tuple[int, int, int], ...]  # (top, height, grey) drawn over the ground
    above_fill: str
    below_fill: str


def draw_even(rng: np.random.Generator, low: int, high: int) -> int:
    return 2 * mr.draw_int(rng, (low // 2, high // 2))


def _shift(rng: np.random.Generator, height: int, share: float) -> int:
    reach = round(height * share)
    return int(rng.integers(-reach, reach + 1))


def _reel_place(layout: str, rng: np.random.Generator, shown_h: int) -> Place:
    """A, A0 (the clip fills the player), D and E (it sits in the middle of it)."""
    width, height = SCREENS[layout]
    bar = mr.draw_int(rng, BAR_GREY)
    bar_h = height - REEL_HEIGHT
    bars = ((REEL_HEIGHT, bar_h, bar),)
    bar_text = f"app bar {bar_h} px grey {bar}"
    if layout in ("A", "A0"):
        return Place((width, height), sm.Box(0, 0, width, REEL_HEIGHT), REEL_HEIGHT, bar, bars,
                     "", bar_text)
    black = mr.draw_int(rng, BLACK_GREY)
    around = "blurred copy" if layout in BLURRED_LAYOUTS else f"black grey {black}"
    y = mr.even((REEL_HEIGHT - shown_h) / 2 + _shift(rng, REEL_HEIGHT, SHIFT_SHARE))
    left = REEL_HEIGHT - y - shown_h
    return Place((width, height), sm.Box(0, y, width, shown_h), REEL_HEIGHT, black, bars, around,
                 f"{around} {left} px + {bar_text}")


def _android_place(rng: np.random.Generator) -> Place:
    """B: a 9:16 clip on a 9:20 screen leaves 320 px. The lower bar takes 240-320 of
    them; a status strip above the clip takes the rest."""
    width, height = SCREENS["B"]
    clip_h = width * 16 // 9
    free = height - clip_h
    below = draw_even(rng, *ANDROID_BAR_PX)
    above = free - below
    bar, strip = mr.draw_int(rng, BAR_GREY), mr.draw_int(rng, BLACK_GREY)
    bars = ((above + clip_h, below, bar),) + (((0, above, strip),) if above else ())
    return Place((width, height), sm.Box(0, above, width, clip_h), above + clip_h, bar, bars,
                 f"status strip {above} px grey {strip}" if above else "",
                 f"app bar {below} px grey {bar}")


def _file_place(layout: str, rng: np.random.Generator, shown_h: int) -> Place:
    """G and H: the clip in the middle of a 9:16 file."""
    width, height = SCREENS[layout]
    black = mr.draw_int(rng, BLACK_GREY)
    y = mr.even((height - shown_h) / 2 + _shift(rng, height, FILE_SHIFT_SHARE))
    around = "blurred copy" if layout in BLURRED_LAYOUTS else f"black grey {black}"
    return Place((width, height), sm.Box(0, y, width, shown_h), height, black, (), around, around)


def _page_place(rng: np.random.Generator, shown_h: int) -> Place:
    """F: a white page with the clip at full width."""
    width, height = SCREENS[PAGE_LAYOUT]
    grey, y = mr.draw_int(rng, PAGE_GREY), draw_even(rng, *PAGE_TOP_PX)
    return Place((width, height), sm.Box(0, y, width, shown_h), height, grey, (),
                 f"white page grey {grey}: header and name", f"white page grey {grey}: icons and text")


def place(layout: str, rng: np.random.Generator, source: Size) -> Place:
    """source: the clip's display size (square pixels)."""
    width, height = SCREENS[layout]
    shown_h = mr.even(width * source[1] / source[0])
    if layout in ("A", "A0", "D", "E"):
        return _reel_place(layout, rng, shown_h)
    if layout == "B":
        return _android_place(rng)
    if layout == "C":
        return Place((width, height), sm.Box(0, 0, width, height), height, 0, (), "", "")
    if layout == PAGE_LAYOUT:
        return _page_place(rng, shown_h)
    return _file_place(layout, rng, shown_h)


def draw_look(layout: str, rng: np.random.Generator) -> dict:
    """Every seeded choice of one clip besides its place, ready for the manifest."""
    look: dict = {"crf": mr.draw_int(rng, mr.CRF_RANGE)}
    if layout in BLURRED_LAYOUTS:
        look["blur_sigma"] = round(mr.draw_float(rng, BLUR_SIGMA_SHARE) * SCREENS[layout][0], 1)
    if layout in OVERLAY_LAYOUTS + (PAGE_LAYOUT,):
        look |= {"name": mr.pick(rng, mr.HANDLES), "caption": mr.pick(rng, mr.CAPTIONS),
                 "letter": mr.draw_float(rng, CAPTION_LETTER),
                 "button_size": mr.draw_float(rng, BUTTON_SIZE)}
    if layout in OVERLAY_LAYOUTS:
        look |= {"button_x": mr.draw_float(rng, BUTTON_X), "button_top": mr.draw_float(rng, BUTTON_TOP),
                 "button_gap": mr.draw_float(rng, BUTTON_GAP),
                 "caption_bottom": mr.draw_float(rng, CAPTION_BOTTOM),
                 "icons_y": mr.draw_float(rng, TOP_ICONS_Y)}
    if layout in PROGRESS_LAYOUTS:
        start = mr.draw_float(rng, PROGRESS_FROM)
        look["progress"] = [start, round(start + mr.draw_float(rng, PROGRESS_STEP), 3)]
    return look


# ---------------------------------------------------------------------------
# Drawing (BGRA; grey is one of WHITE and INK)
# ---------------------------------------------------------------------------


def _colour(grey: int, alpha: int = OPAQUE) -> tuple[int, int, int, int]:
    return grey, grey, grey, alpha


def _line_px(size: float) -> int:
    return max(2, round(size / 12))


def put_text(image: np.ndarray, text: str, left: float, bottom: float, letter_px: float,
             grey: int) -> None:
    """text with letters letter_px tall, starting at (left, bottom)."""
    (_, unit), _ = cv2.getTextSize("A", FONT, 1.0, 1)
    thickness = max(1, round(letter_px / 9))
    cv2.putText(image, text, (round(left), round(bottom)), FONT, letter_px / unit, _colour(grey),
                thickness, cv2.LINE_AA)


def draw_heart(image: np.ndarray, x: float, y: float, size: float, grey: int) -> None:
    t = np.linspace(0, 2 * np.pi, 40)
    outline = np.stack([16 * np.sin(t) ** 3,
                        -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))])
    points = np.round(outline.T * size / 32 + (x, y)).astype(np.int32)
    cv2.polylines(image, [points], True, _colour(grey), _line_px(size), cv2.LINE_AA)


def draw_bubble(image: np.ndarray, x: float, y: float, size: float, grey: int) -> None:
    centre, radius = (round(x), round(y)), round(size * 0.45)
    cv2.circle(image, centre, radius, _colour(grey), _line_px(size), cv2.LINE_AA)
    tail = np.array([(x + radius * 0.4, y + radius * 0.9), (x + radius * 1.1, y + radius * 1.1),
                     (x + radius * 0.9, y + radius * 0.4)]).round().astype(np.int32)
    cv2.polylines(image, [tail], False, _colour(grey), _line_px(size), cv2.LINE_AA)


def draw_plane(image: np.ndarray, x: float, y: float, size: float, grey: int) -> None:
    half = size / 2
    points = np.array([(x - half, y - half * 0.8), (x + half, y - half * 0.8), (x, y + half),
                       (x - half * 0.15, y)]).round().astype(np.int32)
    cv2.polylines(image, [points], True, _colour(grey), _line_px(size), cv2.LINE_AA)


def draw_dots(image: np.ndarray, x: float, y: float, size: float, grey: int) -> None:
    for step in (-1, 0, 1):
        cv2.circle(image, (round(x + step * size * 0.3), round(y)), max(2, round(size * 0.08)),
                   _colour(grey), cv2.FILLED, cv2.LINE_AA)


def draw_camera(image: np.ndarray, x: float, y: float, size: float, grey: int) -> None:
    half = size / 2
    cv2.rectangle(image, (round(x - half), round(y - half * 0.7)),
                  (round(x + half), round(y + half * 0.7)), _colour(grey), _line_px(size), cv2.LINE_AA)
    cv2.circle(image, (round(x), round(y)), round(size * 0.2), _colour(grey), _line_px(size), cv2.LINE_AA)


BUTTONS = (draw_heart, draw_bubble, draw_plane, draw_dots)
BUTTON_COUNTS = ("12.4K", "318", "", "")   # numbers under the first two


def _draw_buttons(image: np.ndarray, look: dict, width: int, player_h: int) -> None:
    size, x = look["button_size"] * width, look["button_x"] * width
    for n, (draw, count) in enumerate(zip(BUTTONS, BUTTON_COUNTS)):
        y = (look["button_top"] + n * look["button_gap"]) * player_h
        draw(image, x, y, size, WHITE)
        if count:
            put_text(image, count, x - size * 0.55, y + size * 1.15, size * 0.28, WHITE)


def _draw_caption(image: np.ndarray, look: dict, width: int, player_h: int) -> None:
    """Lower left: a round picture and the name, then the caption."""
    letter, left = look["letter"] * width, width * 0.04
    bottom = look["caption_bottom"] * player_h
    put_text(image, look["caption"], left, bottom, letter, WHITE)
    name_y, radius = bottom - letter * 3, letter * 1.5
    cv2.circle(image, (round(left + radius), round(name_y - letter / 2)), round(radius),
               _colour(WHITE), cv2.FILLED, cv2.LINE_AA)
    put_text(image, look["name"], left + radius * 2.6, name_y, letter, WHITE)


def _draw_top(image: np.ndarray, look: dict, width: int, player_h: int) -> None:
    """Clock and battery, then the app's own row: a title and a camera."""
    letter, y = look["letter"] * width, look["icons_y"] * player_h
    put_text(image, "9:41", width * 0.08, y - letter * 1.6, letter * 0.9, WHITE)
    cv2.rectangle(image, (round(width * 0.87), round(y - letter * 2.5)),
                  (round(width * 0.93), round(y - letter * 1.6)), _colour(WHITE), cv2.FILLED)
    put_text(image, "Reels", width * 0.04, y + letter * 1.2, letter * 1.5, WHITE)
    draw_camera(image, width * 0.92, y + letter * 0.6, look["button_size"] * width, WHITE)


def _draw_page(image: np.ndarray, look: dict, box: sm.Box) -> None:
    """F: name row above the clip; icons, likes and caption below it."""
    letter, left, size = look["letter"] * box.w, box.w * 0.04, look["button_size"] * box.w
    put_text(image, "9:41", box.w * 0.08, letter * 2.4, letter * 0.9, INK)
    name_y, radius = box.y - letter * 2, letter * 1.5
    cv2.circle(image, (round(left + radius), round(name_y - letter / 2)), round(radius),
               _colour(INK), _line_px(size), cv2.LINE_AA)
    put_text(image, look["name"], left + radius * 2.6, name_y, letter, INK)
    row_y = box.y + box.h + size
    for n, draw in enumerate(BUTTONS):
        draw(image, left + size * (0.6 + 1.6 * n), row_y, size, INK)
    for n, text in enumerate(("12,418 likes", f"{look['name']} {look['caption']}",
                              "View all 318 comments", "2 days ago")):
        put_text(image, text, left, row_y + size * 1.4 + letter * 2.2 * n, letter, INK)


def overlay_picture(layout: str, where: Place, look: dict) -> np.ndarray | None:
    """A transparent BGRA picture of the screen with everything that stands still, or
    None for a layout without overlays."""
    width, height = where.screen
    image = np.zeros((height, width, CHANNELS), np.uint8)
    if layout == PAGE_LAYOUT:
        _draw_page(image, look, where.box)
        return image
    if layout not in OVERLAY_LAYOUTS:
        return None
    top = progress_top(where)
    cv2.rectangle(image, (0, top), (width - 1, top + PROGRESS_PX - 1), _colour(WHITE, TRACK_ALPHA),
                  cv2.FILLED)
    _draw_buttons(image, look, width, where.player_h)
    _draw_caption(image, look, width, where.player_h)
    _draw_top(image, look, width, where.player_h)
    return image


def progress_top(where: Place) -> int:
    """The progress line runs along the lower edge of the player."""
    return where.player_h - PROGRESS_PX
