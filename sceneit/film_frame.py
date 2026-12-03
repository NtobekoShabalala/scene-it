"""One still frame of a film as a JPEG, for the GUI's "matched frame" (`sceneit serve`).

This is a display picture, not part of matching: nothing here reads or writes
an index. AGENTS.md forbids timestamp seeks for the descriptor decode, where a
keyframe seek would corrupt the index; for one display still, decoding a
24-minute film from its start would take minutes. So the frame is found with an
input seek FRAME_PRE_ROLL_S early, then an exact `trim` on the decoded frames
(the RW-3 seek fix), and tests compare it with a sequential decode.

Times are seconds from the film's first frame, as ffmpeg counts them for the
index's decode too (both from the file's start_time). The JPEG at t is the
first source frame whose timestamp is at or after t (t to the millisecond),
tested against a sequential decode of every frame.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

# Widest JPEG served. Enough for the GUI's matched-frame panel; the source is
# never upscaled (see frame_filter).
FRAME_MAX_WIDTH_PX = 640

# How far before t the input seek lands. Why 2 s: the RW-3 fix in
# scripts/make_realworld_clips.py (SEEK_PRE_ROLL_S), where a plain input seek
# on felix_busts_a_bubble.mpg (DVD MPEG-2) landed up to 0.30 s late. The
# package cannot import a script, so the value is repeated here.
FRAME_PRE_ROLL_S = 2.0

# ffmpeg's mjpeg quality scale, 2 (best) to 31 (worst). 3 is near-lossless to
# the eye at a fraction of a PNG's size.
JPEG_QUALITY = 3

# Times are passed to ffmpeg to the millisecond.
TIME_DECIMALS = 3


# What ffmpeg (9.1) prints when the trim leaves no frame to encode: t is past
# the last frame. It then exits with an error, as it cannot open the encoder.
NO_FRAME_MARKER = "received no packets"


class NoFrameError(RuntimeError):
    """ffmpeg found no frame at or after t (t is past the last frame)."""


def frame_filter(trim_s: float, max_width: int) -> str:
    """trim to the frame, then scale to display pixels, at most max_width wide.

    The width is min(max_width, display width, stored width) and the height
    follows the display aspect (dar), so non-square pixels (felix: 720×480 at
    SAR 8:9) come out as 640×480, and neither side is ever upscaled. Both sides
    are rounded down to even.
    """
    width = f"trunc(min({max_width},min(iw*sar,iw))/2)*2"
    height = "trunc(ow/dar/2)*2"
    return (f"trim=start={trim_s:.{TIME_DECIMALS}f},"
            f"scale=w='{width}':h='{height}',setsar=1")


def frame_command(film_path: Path | str, t_s: float, max_width: int) -> list[str]:
    """The ffmpeg command that writes the frame at t_s as one JPEG to stdout."""
    assert t_s >= 0, t_s
    seek_s = max(0.0, t_s - FRAME_PRE_ROLL_S)
    return [
        "ffmpeg", "-v", "error", "-nostdin",
        "-ss", f"{seek_s:.{TIME_DECIMALS}f}",
        "-i", str(film_path),
        "-map", "v:0",
        "-vf", frame_filter(t_s - seek_s, max_width),
        "-frames:v", "1",
        "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", str(JPEG_QUALITY),
        "pipe:1",
    ]


def film_frame_jpeg(film_path: Path | str, t_s: float,
                    max_width: int = FRAME_MAX_WIDTH_PX) -> bytes:
    """The JPEG of film_path's frame at t_s seconds.

    Raises NoFrameError when t_s is past the film's last frame (a film's
    duration can run past it), RuntimeError if ffmpeg fails.
    """
    result = subprocess.run(frame_command(film_path, t_s, max_width), capture_output=True)
    if result.returncode == 0 and result.stdout:
        return result.stdout
    stderr = result.stderr.decode(errors="replace").strip()
    if result.returncode == 0 or NO_FRAME_MARKER in stderr:
        raise NoFrameError(f"no frame at or after {t_s} s in {Path(film_path).name}")
    raise RuntimeError(f"ffmpeg frame grab failed for {film_path} at {t_s} s: {stderr}")
