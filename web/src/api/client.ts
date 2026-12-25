// Calls to the matcher: `sceneit serve` on the Mac, or the one online (sceneit/online.py). The contract is docs/api.md.
import { SseParser } from "./sse.ts";
import type { ClipAnswer, MatcherError, StageName } from "./types.ts";

const LOCAL_URL = "http://127.0.0.1:8765";

const ownMac = ["127.0.0.1", "localhost"].includes(globalThis.location?.hostname);

const ONLINE_URL: string | null = import.meta.env?.VITE_MATCHER_URL || null;

/** Where the matcher answers. Null on a website that was built without an address: a public page can't reach the Mac. */
export const MATCHER_URL: string | null = ONLINE_URL ?? (ownMac ? LOCAL_URL : null);

/** The largest clip people can choose. */
export const MAX_FILE_BYTES = 200 * 1024 * 1024;

/** The largest that can be sent (docs/api.md): online that is 4.5 MB with the form around it, so larger clips are made smaller first. */
export const MAX_UPLOAD_BYTES = ONLINE_URL ? 4_400_000 : MAX_FILE_BYTES;

function offline(): MatcherError {
  return { code: ONLINE_URL ? "unreachable" : "offline", message: `The matcher did not answer at ${MATCHER_URL}` };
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

export type StageListener = (stage: StageName, elapsedMs: number) => void;

/**
 * Upload one clip and follow the matcher's stages until its answer.
 * Resolves with the answer; rejects with a MatcherError (never anything else).
 */
export async function queryClip(file: File, onStage: StageListener, signal?: AbortSignal): Promise<ClipAnswer> {
  if (MATCHER_URL === null) throw offline();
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
