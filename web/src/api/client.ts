// Calls to the local matcher service (`sceneit serve`). The contract is docs/api.md.
import { SseParser } from "./sse.ts";
import type { ClipAnswer, FilmList, Health, MatcherError, StageName } from "./types.ts";

export const MATCHER_URL: string = import.meta.env?.VITE_MATCHER_URL ?? "http://127.0.0.1:8765";

/** docs/api.md: uploads above 200 MB are refused with 413. */
export const MAX_UPLOAD_BYTES = 200 * 1024 * 1024;

const HEALTH_TIMEOUT_MS = 3000;

function offline(): MatcherError {
  return { code: "offline", message: "The matcher did not answer at " + MATCHER_URL };
}

async function errorFromResponse(response: Response): Promise<MatcherError> {
  try {
    const body = (await response.json()) as { error?: MatcherError };
    if (body.error?.code) return body.error;
  } catch {
    // Fall through: the body was not the documented error JSON.
  }
  return { code: "internal", message: `HTTP ${response.status}` };
}

export async function getHealth(): Promise<Health | null> {
  try {
    const response = await fetch(`${MATCHER_URL}/health`, { signal: AbortSignal.timeout(HEALTH_TIMEOUT_MS) });
    if (!response.ok) return null;
    return (await response.json()) as Health;
  } catch {
    return null;
  }
}

export async function getFilms(): Promise<FilmList> {
  let response: Response;
  try {
    response = await fetch(`${MATCHER_URL}/films`);
  } catch {
    throw offline();
  }
  if (!response.ok) throw await errorFromResponse(response);
  return (await response.json()) as FilmList;
}

export function frameUrl(filmId: string, seconds: number): string {
  const t = Math.max(0, seconds).toFixed(3);
  return `${MATCHER_URL}/films/${encodeURIComponent(filmId)}/frame?t=${t}`;
}

export type StageListener = (stage: StageName, elapsedMs: number) => void;

/**
 * Upload one clip and follow the matcher's stages until its answer.
 * Resolves with the answer; rejects with a MatcherError (never anything else).
 */
export async function queryClip(file: File, onStage: StageListener, signal?: AbortSignal): Promise<ClipAnswer> {
  const body = new FormData();
  body.append("clip", file);
  let response: Response;
  try {
    response = await fetch(`${MATCHER_URL}/query`, { method: "POST", body, signal });
  } catch {
    throw offline();
  }
  if (!response.ok) throw await errorFromResponse(response);
  if (!response.body) throw { code: "internal", message: "The matcher sent no stream" } satisfies MatcherError;
  return readAnswer(response.body, onStage);
}

async function readAnswer(stream: ReadableStream<Uint8Array>, onStage: StageListener): Promise<ClipAnswer> {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  for (;;) {
    let chunk: ReadableStreamReadResult<string>;
    try {
      chunk = await reader.read();
    } catch {
      throw offline();
    }
    if (chunk.done) throw { code: "internal", message: "The stream ended without an answer" } satisfies MatcherError;
    for (const { event, data } of parser.push(chunk.value)) {
      if (event === "stage") {
        const stage = data as { stage: StageName; elapsed_ms: number };
        onStage(stage.stage, stage.elapsed_ms);
      } else if (event === "answer") {
        reader.cancel().catch(() => undefined);
        return data as ClipAnswer;
      } else if (event === "error") {
        throw (data as { error: MatcherError }).error;
      }
    }
  }
}
