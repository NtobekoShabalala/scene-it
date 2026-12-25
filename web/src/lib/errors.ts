// What each error says to a person: what went wrong, and what to do about it. Pure; tested in errors.test.ts.
import type { ErrorCode, MatcherError } from "../api/types.ts";
import { bytesText, secondsText } from "./format.ts";

export interface ErrorCopy {
  title: string;
  text: string;
  /** "choose": pick another clip. "retry": try the same clip again. "sample": try one of ours. */
  action: "choose" | "retry" | "sample";
  /** A command to show, when the fix is to run one. */
  command?: string;
}

export interface ClipFacts {
  durationS?: number | null;
  sizeBytes?: number;
}

const START_COMMAND = ".venv/bin/sceneit serve";
const UNREACHABLE: ErrorCopy = {
  title: "SceneIt can’t be reached",
  text: "Check your connection and try again. If you are online, wait a few minutes first.",
  action: "retry",
};
const TRY_AGAIN = "Try again. If it keeps happening, export the clip once more.";

export function errorCopy(error: MatcherError, clip: ClipFacts = {}): ErrorCopy {
  // Rounded away from the limit, so a clip of 2.8 seconds isn't said to be 3 seconds long.
  const shortBy = clip.durationS ? `It runs for ${Math.floor(clip.durationS * 10) / 10} seconds. ` : "";
  const longBy = clip.durationS ? `It runs for ${secondsText(Math.ceil(clip.durationS))}. ` : "";
  const copy: Record<ErrorCode, ErrorCopy> = {
    too_short: {
      title: "That clip is too short",
      text: `${shortBy}SceneIt reads clips of 3 to 30 seconds, so export a longer piece of the scene and try again.`,
      action: "choose",
    },
    too_long: {
      title: "That clip is too long",
      text: `${longBy}SceneIt reads clips of 3 to 30 seconds, so trim it to the scene you want and try again.`,
      action: "choose",
    },
    unreadable: {
      title: "That file won’t open",
      text: "It may be damaged, or in a format SceneIt can’t read. Export it again as an MP4 and try that one.",
      action: "choose",
    },
    no_video: { title: "That file has no picture", text: "SceneIt needs a video clip. Sound on its own isn’t enough yet.", action: "choose" },
    not_a_video: { title: "That file isn’t a video", text: "Choose a video clip of 3 to 30 seconds, such as an MP4 or a MOV.", action: "choose" },
    too_large: {
      title: "That file is too large",
      text: `${clip.sizeBytes ? `It is ${bytesText(clip.sizeBytes)}. ` : ""}SceneIt takes files up to 200 MB. Export the clip again at a lower size.`,
      action: "choose",
    },
    cannot_shrink: {
      title: "That file is too large",
      text: `${clip.sizeBytes ? `It is ${bytesText(clip.sizeBytes)}, and t` : "T"}his browser couldn’t make it small enough to send. Export the clip below 4 MB, for example in 480p, and choose that one.`,
      action: "choose",
    },
    daily_limit: {
      title: "That’s all for today",
      text: "SceneIt can read about 100 clips a day, and today’s are used up. Come back tomorrow with yours, or try a sample clip now.",
      action: "sample",
    },
    visitor_limit: {
      title: "That’s a lot of clips at once",
      text: "SceneIt reads about 100 clips a day for everyone together. Wait ten minutes, then try this one again.",
      action: "retry",
    },
    busy: { title: "Another clip is being read", text: "SceneIt reads one clip at a time. Try again in a moment.", action: "retry" },
    offline: {
      title: "SceneIt can’t reach the matcher",
      text: "Start it on your Mac from the scene-it folder, then try again.",
      action: "retry",
      command: START_COMMAND,
    },
    unreachable: UNREACHABLE,
    unavailable: UNREACHABLE,
    not_allowed: UNREACHABLE,
    bad_upload: { title: "The clip didn’t arrive whole", text: TRY_AGAIN, action: "retry" },
    length_required: { title: "The clip didn’t arrive whole", text: TRY_AGAIN, action: "retry" },
    not_found: { title: "The clip went missing on the way", text: TRY_AGAIN, action: "retry" },
    bad_request: { title: "The matcher refused the clip", text: `It said: ${error.message}`, action: "retry" },
    t_out_of_range: { title: "That picture is outside the film", text: `The matcher said: ${error.message}`, action: "retry" },
    unknown_film: { title: "The matcher doesn’t know that film", text: `It said: ${error.message}`, action: "retry" },
    internal: {
      title: "The matcher failed on this clip",
      text: `It said: ${error.message}. ${TRY_AGAIN}`,
      action: "retry",
    },
  };
  return copy[error.code] ?? copy.internal;
}

/** Narrow an unknown thrown value to a MatcherError. */
export function asMatcherError(value: unknown): MatcherError {
  if (value && typeof value === "object" && "code" in value && typeof (value as MatcherError).code === "string") {
    const e = value as MatcherError;
    return { code: e.code, message: String(e.message ?? "") };
  }
  return { code: "internal", message: value instanceof Error ? value.message : String(value) };
}
