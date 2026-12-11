// What each error says to a person (design system, Notice). Pure; tested in errors.test.ts.
import type { ErrorCode, MatcherError } from "../api/types.ts";
import { bytesText } from "./format.ts";

export interface ErrorCopy {
  label: string;
  title: string;
  text: string;
  /** "choose": pick another clip. "retry": try the same clip again. */
  action: "choose" | "retry";
  /** A command to show, when the fix is to run one. */
  command?: string;
}

export interface ClipFacts {
  durationS?: number | null;
  sizeBytes?: number;
}

const START_COMMAND = ".venv/bin/sceneit serve";

function seconds(value: number): string {
  return `${Number(value.toFixed(1))} seconds`;
}

export function errorCopy(error: MatcherError, clip: ClipFacts = {}): ErrorCopy {
  const d = clip.durationS ?? null;
  const copy: Record<ErrorCode, ErrorCopy> = {
    too_short: {
      label: "Error, clip too short",
      title: d !== null ? `This clip is ${seconds(d)} long.` : "This clip is too short.",
      text: "Scene-It needs at least 3 seconds of a film to identify it. Export a longer piece of the same scene and try again.",
      action: "choose",
    },
    too_long: {
      label: "Error, clip too long",
      title: d !== null ? `This clip is ${seconds(d)} long.` : "This clip is too long.",
      text: "Scene-It reads up to 30 seconds. Trim it to the scene you want identified, then try again.",
      action: "choose",
    },
    unreadable: {
      label: "Error, unreadable file",
      title: "Scene-It can't read this file.",
      text: "It may be damaged, in a format the matcher can't open, or smaller than 72 pixels tall. Export it again as MP4 (H.264) and try again.",
      action: "choose",
    },
    no_video: {
      label: "Error, no picture",
      title: "This file has no picture.",
      text: "Scene-It needs a video clip. Sound-only files can't be identified yet.",
      action: "choose",
    },
    not_a_video: {
      label: "Error, not a video",
      title: "This isn't a video file.",
      text: "Choose a video clip, such as an MP4, MOV or WebM file.",
      action: "choose",
    },
    too_large: {
      label: "Error, file too large",
      title: clip.sizeBytes ? `This file is ${bytesText(clip.sizeBytes)}.` : "This file is too large.",
      text: "Scene-It accepts files up to 200 MB. A 30-second clip is usually far smaller: export it again at a lower size.",
      action: "choose",
    },
    busy: {
      label: "Error, matcher busy",
      title: "The matcher is busy with another clip.",
      text: "It handles one clip at a time. Try again in a moment.",
      action: "retry",
    },
    offline: {
      label: "Error, matcher offline",
      title: "The matcher isn't running.",
      text: "The app opened, but it can't reach the matcher on your Mac. Start it from the scene-it folder, then try again.",
      action: "retry",
      command: START_COMMAND,
    },
    bad_upload: { label: "Error, upload", title: "The upload didn't arrive whole.", text: "Try again. If it keeps happening, export the clip again.", action: "retry" },
    length_required: { label: "Error, upload", title: "The upload didn't arrive whole.", text: "Try again. If it keeps happening, export the clip again.", action: "retry" },
    bad_request: { label: "Error, request", title: "The matcher refused the request.", text: error.message, action: "retry" },
    t_out_of_range: { label: "Error, frame", title: "That frame is outside the film.", text: error.message, action: "retry" },
    unknown_film: { label: "Error, frame", title: "The matcher doesn't know that film.", text: error.message, action: "retry" },
    not_found: { label: "Error, upload", title: "The clip went missing on the way.", text: "Try again.", action: "retry" },
    internal: {
      label: "Error, inside the matcher",
      title: "The matcher failed on this clip.",
      text: `It said: ${error.message}. Try again; if it fails again, the matcher's terminal has the details.`,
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
