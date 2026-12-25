// Follows one clip from its first stage to the answer, whoever reads it: the matcher, or a saved answer played back.
import type { ClipAnswer, StageName } from "../api/types.ts";
import type { Sample } from "../catalogue/samples.ts";

export type Answer = Pick<ClipAnswer, "fused">;
export type Reader = (onStage: (stage: StageName) => void, signal: AbortSignal) => Promise<Answer>;

/** The least time a working phrase stays, so it can be read. Some stages take a few milliseconds. */
export const READ_MS = 950;

/** Waits, or gives up as soon as the scan is cancelled. */
export function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(signal.reason);
    const stop = () => {
      clearTimeout(timer);
      reject(signal.reason);
    };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", stop);
      resolve();
    }, Math.max(0, ms));
    signal.addEventListener("abort", stop, { once: true });
  });
}

export function replay(sample: Sample): Reader {
  return async (onStage, signal) => {
    let now = 0;
    for (const [stage, at] of sample.stages) {
      await wait(at - now, signal);
      now = at;
      onStage(stage);
    }
    await wait(sample.answeredAt - now, signal);
    return sample.answer;
  };
}

/** Shows the stages one at a time, in order, and gives the answer once each has had its time. */
export async function follow(read: Reader, show: (stage: StageName) => void, signal: AbortSignal, readMs = READ_MS): Promise<Answer> {
  let shown = Promise.resolve();
  const answer = await read((stage) => {
    shown = shown.then(() => {
      signal.throwIfAborted();
      show(stage);
      return wait(readMs, signal);
    });
    // Whoever waits for the answer hears about a cancelled scan; this copy of the news is not needed.
    shown.catch(() => undefined);
  }, signal);
  await shown;
  return answer;
}
