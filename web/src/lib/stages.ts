// Tracks the matcher's stage events (docs/api.md) into the five rows on the processing screen.
// An event marks the START of a stage, so a stage is done when a later one starts.
// Pure; tested in stages.test.ts.
import type { StageName } from "../api/types.ts";

export const STAGE_ORDER: StageName[] = ["reading", "sound", "speed_check", "picture", "decision"];

export const STAGE_TITLES: Record<StageName, { row: string; headline: string }> = {
  reading: { row: "Reading the clip", headline: "Reading the clip." },
  sound: { row: "Listening to the sound", headline: "Listening to the sound." },
  speed_check: { row: "Checking the speed", headline: "Checking the speed." },
  picture: { row: "Looking at the picture", headline: "Looking at the picture." },
  decision: { row: "Deciding", headline: "Deciding." },
};

export type StageState = "waiting" | "running" | "done" | "skipped";

export interface StageRow {
  stage: StageName;
  state: StageState;
  /** Milliseconds the stage took, when done. */
  ms: number | null;
  /** Why it was skipped, when skipped. */
  skipReason: string | null;
}

export interface StageProgress {
  started: { stage: StageName; elapsedMs: number }[];
  finishedMs: number | null;
}

export const EMPTY_PROGRESS: StageProgress = { started: [], finishedMs: null };

export function addStage(progress: StageProgress, stage: StageName, elapsedMs: number): StageProgress {
  return { ...progress, started: [...progress.started, { stage, elapsedMs }] };
}

export function finish(progress: StageProgress, elapsedMs: number): StageProgress {
  return { ...progress, finishedMs: elapsedMs };
}

const SKIP_REASONS: Partial<Record<StageName, string>> = { sound: "No sound", speed_check: "Not needed" };

export function stageRows(progress: StageProgress): StageRow[] {
  const startedAt = new Map(progress.started.map((s) => [s.stage, s.elapsedMs]));
  const lastIndex = Math.max(-1, ...progress.started.map((s) => STAGE_ORDER.indexOf(s.stage)));
  return STAGE_ORDER.map((stage, index) => {
    const start = startedAt.get(stage);
    if (start === undefined) {
      const passed = index < lastIndex;
      return { stage, state: passed ? "skipped" : "waiting", ms: null, skipReason: passed ? (SKIP_REASONS[stage] ?? "Skipped") : null };
    }
    const next = progress.started.find((s) => STAGE_ORDER.indexOf(s.stage) > index);
    const end = next?.elapsedMs ?? progress.finishedMs;
    if (end === null || end === undefined) return { stage, state: "running", ms: null, skipReason: null };
    return { stage, state: "done", ms: Math.max(0, end - start), skipReason: null };
  });
}

/** The stage now running, for the big headline; null before the first event. */
export function currentStage(progress: StageProgress): StageName | null {
  const last = progress.started[progress.started.length - 1];
  return progress.finishedMs === null && last ? last.stage : null;
}
