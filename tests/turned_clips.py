"""Small lossless clips stored turned and flagged, as a phone stores upright video.

Each flagged copy, decoded the way its flag says, is the upright clip again.
"""

import subprocess
from pathlib import Path

# Flag in degrees → the filter that stores the picture the matching way round.
STORED_TURN = {90: "transpose=1", -90: "transpose=2", 180: "hflip,vflip"}

PORTRAIT, LANDSCAPE = (108, 192), (192, 108)
FRAMES_PER_SECOND = 10
LOSSLESS = ("-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p")


def _ffmpeg(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *map(str, args)], check=True)


def upright_clip(path: Path, size: tuple[int, int] = PORTRAIT, seconds: int = 1) -> Path:
    """A moving test picture with no two corners alike, so a wrong turn shows."""
    width, height = size
    _ffmpeg("-f", "lavfi", "-i", f"testsrc2=size={width}x{height}:rate={FRAMES_PER_SECOND}"
            f":duration={seconds}", *LOSSLESS, path)
    return path


def flagged_copy(upright: Path, angle: int) -> Path:
    """The upright clip stored turned, with the rotation flag that undoes the turn."""
    stored = upright.with_name(f"{upright.stem}_stored{angle}.mp4")
    flagged = upright.with_name(f"{upright.stem}_flag{angle}.mp4")
    _ffmpeg("-i", upright, "-vf", STORED_TURN[angle], *LOSSLESS, stored)
    _ffmpeg("-display_rotation", angle, "-i", stored, "-c", "copy", flagged)
    return flagged
