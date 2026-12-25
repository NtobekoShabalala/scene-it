// One clip being read, from the moment it is chosen to its answer. The Home screen draws it.
import { MATCHER_URL, MAX_FILE_BYTES, MAX_UPLOAD_BYTES, queryClip, type StageListener } from "../api/client.ts";
import type { ClipAnswer, MatcherError, StageName } from "../api/types.ts";
import type { Sample } from "../catalogue/samples.ts";
import { outcomeOf, type Outcome } from "../lib/answer.ts";
import { isVideoFile, readClipPreview } from "../lib/clip.ts";
import { asMatcherError, errorCopy, type ClipFacts, type ErrorCopy } from "../lib/errors.ts";
import { follow, replay, type Reader } from "../lib/follow.ts";
import { createStore } from "../lib/store.ts";
import { clearStack } from "../stage/stage.ts";

/** What people see of their clip. */
export interface Clip {
  thumb: string | null;
  seconds: number | null;
  /** Where the clip can be played from, if it can. */
  video?: string | null;
}

/** What is being done: one of the matcher's stages, or the work this app does before it can send a clip. */
export type Step = StageName | "preparing";

export type Scan =
  | { k: "rest" }
  | { k: "reading"; clip: Clip; step: Step; stages: number }
  | { k: "done"; clip: Clip; outcome: Outcome }
  | { k: "trouble"; copy: ErrorCopy; again: (() => void) | null };

/** Uploading is only offered where a matcher can answer. */
export const CAN_UPLOAD = MATCHER_URL !== null;

const REST: Scan = { k: "rest" };
/** The matcher's own limits, with the 0.1 s it allows (docs/api.md, stream errors). */
const MIN_CLIP_S = 2.9;
const MAX_CLIP_S = 30.1;
/** Opening a clip is mostly quicker than this. When it isn't, the screen says that it is being read. */
const OPENS_MS = 300;

export const scan = createStore<Scan>(REST);
let running: AbortController | null = null;

export function restScan(): void {
  running?.abort();
  running = null;
  scan.set(REST);
}

function refuse(error: MatcherError, facts: ClipFacts = {}, again: (() => void) | null = null): void {
  const copy = errorCopy(error, facts);
  scan.set({ k: "trouble", copy, again: copy.action === "retry" ? again : null });
}

async function start(clip: Clip, read: Reader, facts: ClipFacts, again: () => void, step: Step = "reading"): Promise<void> {
  running?.abort();
  const mine = new AbortController();
  running = mine;
  clearStack();
  scan.set({ k: "reading", clip, step, stages: 0 });
  try {
    const answer = await follow(read, (stage) => {
      scan.set((was) => (was.k === "reading" ? { ...was, step: stage, stages: was.stages + 1 } : was));
    }, mine.signal);
    if (!mine.signal.aborted) scan.set({ k: "done", clip, outcome: outcomeOf(answer) });
  } catch (thrown) {
    if (!mine.signal.aborted) refuse(asMatcherError(thrown), facts, again);
  }
}

export function scanSample(sample: Sample): void {
  void start({ thumb: sample.thumb, seconds: sample.seconds, video: sample.video }, replay(sample), {}, () => scanSample(sample));
}

/** A clip that is too large to send is made smaller first. Few people need that, so its code is only fetched then. */
async function sendClip(file: File, onStage: StageListener, signal: AbortSignal): Promise<ClipAnswer> {
  if (file.size <= MAX_UPLOAD_BYTES) return queryClip(file, onStage, signal);
  const { CannotShrink, shrinkClip } = await import("../lib/shrink.ts");
  const small = await shrinkClip(file, MAX_UPLOAD_BYTES, signal).catch((error: unknown) => {
    throw error instanceof CannotShrink ? ({ code: "cannot_shrink", message: error.message } satisfies MatcherError) : error;
  });
  return queryClip(small, onStage, signal);
}

export async function scanFile(file: File): Promise<void> {
  if (!isVideoFile(file)) return refuse({ code: "not_a_video", message: "" });
  if (file.size > MAX_FILE_BYTES) return refuse({ code: "too_large", message: "" }, { sizeBytes: file.size });
  running?.abort();
  const mine = new AbortController();
  running = mine;
  const slow = window.setTimeout(() => {
    if (!mine.signal.aborted) scan.set({ k: "reading", clip: { thumb: null, seconds: null }, step: "reading", stages: 0 });
  }, OPENS_MS);
  const { durationS, thumb } = await readClipPreview(file);
  window.clearTimeout(slow);
  if (mine.signal.aborted) return;
  const facts = { durationS, sizeBytes: file.size };
  if (durationS !== null && durationS < MIN_CLIP_S) return refuse({ code: "too_short", message: "" }, facts);
  if (durationS !== null && durationS > MAX_CLIP_S) return refuse({ code: "too_long", message: "" }, facts);
  await start({ thumb, seconds: durationS }, (onStage, signal) => sendClip(file, onStage, signal), facts, () => void scanFile(file),
    file.size > MAX_UPLOAD_BYTES ? "preparing" : "reading");
}
