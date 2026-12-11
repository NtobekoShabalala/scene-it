// Number formatting for the screens. Pure functions, tested in format.test.ts.

/** A speed within this fraction of 1.0 is reported as "the film's speed" (design system, Verdict). */
export const SAME_SPEED_TOLERANCE = 0.005;

const pad = (n: number, width = 2) => String(n).padStart(width, "0");

export interface Timecode {
  hours: string;
  minutes: string;
  seconds: string;
  /** Frame within the second, or hundredths when the frame rate is unknown. */
  frames: string;
  /** True when `frames` holds hundredths of a second (no known fps). */
  hundredths: boolean;
}

/**
 * Seconds to HH:MM:SS:FF. The frame field counts frames into the current second at the
 * film's average frame rate (29.97 gives 0-29). Without a frame rate it is hundredths.
 */
export function toTimecode(totalSeconds: number, fps: number | null): Timecode {
  const safe = Math.max(0, totalSeconds);
  const whole = Math.floor(safe);
  const fraction = safe - whole;
  const hasFps = fps !== null && Number.isFinite(fps) && fps > 0;
  const frames = hasFps
    ? Math.min(Math.floor(fraction * (fps as number) + 1e-6), Math.ceil(fps as number) - 1)
    : Math.min(Math.floor(fraction * 100 + 1e-6), 99);
  return {
    hours: pad(Math.floor(whole / 3600)),
    minutes: pad(Math.floor((whole % 3600) / 60)),
    seconds: pad(whole % 60),
    frames: pad(frames),
    hundredths: !hasFps,
  };
}

export function timecodeText(totalSeconds: number, fps: number | null): string {
  const tc = toTimecode(totalSeconds, fps);
  const sep = tc.hundredths ? "." : ":";
  return `${tc.hours}:${tc.minutes}:${tc.seconds}${sep}${tc.frames}`;
}

/** Spoken form for screen readers: "5 minutes 9 seconds, frame 14". */
export function timecodeLabel(totalSeconds: number, fps: number | null): string {
  const tc = toTimecode(totalSeconds, fps);
  const parts: string[] = [];
  const h = Number(tc.hours);
  const m = Number(tc.minutes);
  if (h) parts.push(`${h} hour${h === 1 ? "" : "s"}`);
  if (h || m) parts.push(`${m} minute${m === 1 ? "" : "s"}`);
  const s = Number(tc.seconds);
  parts.push(`${s} second${s === 1 ? "" : "s"}`);
  return tc.hundredths ? parts.join(" ") : `${parts.join(" ")}, frame ${Number(tc.frames)}`;
}

/** Film-length clock for the sync strip and catalogue: 634.6 -> "10:34". */
export function clockText(totalSeconds: number): string {
  const whole = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(whole / 3600);
  const m = Math.floor((whole % 3600) / 60);
  const s = whole % 60;
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

export function secondsText(seconds: number, decimals = 2): string {
  return `${seconds.toFixed(decimals)} s`;
}

export function fpsText(fps: number): string {
  return `${Number(fps.toFixed(3))} fps`;
}

/** The speed row: "plays at the film's speed" / "plays 1.25× faster" / "plays 0.80× slower". */
export function speedSentence(speed: number): { lead: string; value: string; tail: string } {
  if (Math.abs(speed - 1) <= SAME_SPEED_TOLERANCE) return { lead: "Your clip plays at the film's speed", value: "", tail: "" };
  const value = `${speed.toFixed(2)}×`;
  return { lead: "Your clip plays ", value, tail: speed > 1 ? " faster than the film" : " slower than the film" };
}

/** Score against threshold, in words: "44× over" or "below". */
export function ratioText(score: number, threshold: number, clears: boolean): string {
  if (!clears) return "below";
  if (threshold <= 0) return "over";
  const ratio = score / threshold;
  return ratio >= 10 ? `${Math.round(ratio)}× over` : `${ratio.toFixed(1)}× over`;
}

export function scoreText(score: number): string {
  if (score === 0) return "0";
  return score >= 0.01 ? score.toFixed(2) : score.toPrecision(2);
}

export function bytesText(bytes: number): string {
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
