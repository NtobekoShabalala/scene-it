// The identify flow as one state machine: ready -> processing -> result | error.
import { useCallback, useRef, useState } from "react";
import { MAX_UPLOAD_BYTES, queryClip } from "./api/client.ts";
import type { Film, MatcherError } from "./api/types.ts";
import { toResultView, type ResultView } from "./lib/answer.ts";
import { isVideoFile, readClipPreview, type ClipPreview } from "./lib/clip.ts";
import { asMatcherError, errorCopy } from "./lib/errors.ts";
import type { HistoryEntry } from "./lib/history.ts";
import { EMPTY_PROGRESS, addStage, finish, type StageProgress } from "./lib/stages.ts";

/** The matcher's own limits with its ±0.1 s tolerance (docs/api.md, stream errors). */
const MIN_CLIP_S = 2.9;
const MAX_CLIP_S = 30.1;

export type Phase =
  | { name: "ready" }
  | { name: "processing"; file: File; preview: ClipPreview; progress: StageProgress; startedAt: number; lastEventAt: number }
  | { name: "result"; file: File; preview: ClipPreview; view: ResultView }
  | { name: "error"; file: File | null; preview: ClipPreview | null; error: MatcherError };

const NO_PREVIEW: ClipPreview = { durationS: null, width: null, height: null, thumb: null };

/** Errors about the clip itself are worth a history row; matcher availability isn't. */
const CLIP_ERRORS = new Set(["too_short", "too_long", "unreadable", "no_video", "too_large", "not_a_video"]);

function historyEntry(file: File, preview: ClipPreview, outcome: ResultView | MatcherError): HistoryEntry {
  const base = { id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, at: Date.now(), fileName: file.name, thumb: preview.thumb };
  if ("code" in outcome) {
    return { ...base, kind: "error", headline: errorCopy(outcome, { durationS: preview.durationS, sizeBytes: file.size }).title.replace(/\.$/, ""), startS: null, fps: null, detail: "not searched" };
  }
  if (outcome.kind === "nomatch") return { ...base, kind: "nomatch", headline: "No match", startS: null, fps: null, detail: "" };
  return {
    ...base, kind: "match", headline: outcome.title, startS: outcome.startS, fps: outcome.fps,
    detail: outcome.status.replace(/^Match, /, ""),
  };
}

export function useIdentify(films: Film[], onHistory: (entry: HistoryEntry) => void) {
  const [phase, setPhase] = useState<Phase>({ name: "ready" });
  const abortRef = useRef<AbortController | null>(null);
  const filmsRef = useRef(films);
  filmsRef.current = films;

  const fail = useCallback((file: File | null, preview: ClipPreview | null, error: MatcherError) => {
    setPhase({ name: "error", file, preview, error });
    if (file && CLIP_ERRORS.has(error.code)) onHistory(historyEntry(file, preview ?? NO_PREVIEW, error));
  }, [onHistory]);

  const identify = useCallback(async (file: File) => {
    abortRef.current?.abort();
    if (!isVideoFile(file)) return fail(file, null, { code: "not_a_video", message: "" });
    if (file.size > MAX_UPLOAD_BYTES) return fail(file, null, { code: "too_large", message: "" });
    const preview = await readClipPreview(file);
    if (preview.durationS !== null && (preview.durationS < MIN_CLIP_S || preview.durationS > MAX_CLIP_S)) {
      return fail(file, preview, { code: preview.durationS < MIN_CLIP_S ? "too_short" : "too_long", message: "" });
    }
    const controller = new AbortController();
    abortRef.current = controller;
    const startedAt = performance.now();
    let lastServerMs = 0;
    let lastEventAt = startedAt;
    setPhase({ name: "processing", file, preview, progress: EMPTY_PROGRESS, startedAt, lastEventAt });
    try {
      const answer = await queryClip(file, (stage, elapsedMs) => {
        lastServerMs = elapsedMs;
        lastEventAt = performance.now();
        setPhase((p) => (p.name === "processing" && p.file === file
          ? { ...p, progress: addStage(p.progress, stage, elapsedMs), lastEventAt } : p));
      }, controller.signal);
      if (controller.signal.aborted) return;
      setPhase((p) => (p.name === "processing" ? { ...p, progress: finish(p.progress, lastServerMs + (performance.now() - lastEventAt)) } : p));
      const view = toResultView(answer, filmsRef.current);
      setPhase({ name: "result", file, preview, view });
      onHistory(historyEntry(file, preview, view));
    } catch (thrown) {
      if (controller.signal.aborted) return;
      fail(file, preview, asMatcherError(thrown));
    }
  }, [fail, onHistory]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    setPhase({ name: "ready" });
  }, []);

  const reset = useCallback(() => setPhase({ name: "ready" }), []);

  return { phase, identify, cancel, reset };
}
