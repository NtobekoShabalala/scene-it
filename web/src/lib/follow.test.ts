import { test } from "node:test";
import assert from "node:assert/strict";
import type { StageName } from "../api/types.ts";
import { SAMPLES } from "../catalogue/samples.ts";
import { follow, replay, type Reader } from "./follow.ts";

const signal = () => new AbortController().signal;
const quick = { ...SAMPLES[0], stages: [["reading", 0], ["sound", 2], ["decision", 4]] as [StageName, number][], answeredAt: 5 };

test("stages are shown in order and the answer comes last", async () => {
  const seen: string[] = [];
  const answer = await follow(replay(quick), (stage) => seen.push(stage), signal(), 5);
  assert.deepEqual(seen, ["reading", "sound", "decision"]);
  assert.equal(answer, quick.answer);
});

test("each stage keeps its time, even when they all come at once", async () => {
  const at: number[] = [];
  const burst: Reader = async (onStage) => {
    (["reading", "sound", "picture"] as StageName[]).forEach(onStage);
    return quick.answer;
  };
  await follow(burst, () => at.push(performance.now()), signal(), 30);
  assert.ok(at[1] - at[0] >= 25 && at[2] - at[1] >= 25, `shown at ${at.join(", ")}`);
});

test("a cancelled scan stops at once and shows nothing more", async () => {
  const stop = new AbortController();
  const seen: string[] = [];
  const running = follow(replay({ ...quick, answeredAt: 5000 }), (stage) => seen.push(stage), stop.signal, 1000);
  setTimeout(() => stop.abort(new Error("cancelled")), 20);
  await assert.rejects(running, /cancelled/);
  assert.deepEqual(seen, ["reading"]);
});

test("an error from the matcher comes through without waiting for the phrases", async () => {
  const broken: Reader = async (onStage) => {
    onStage("reading");
    throw { code: "too_short", message: "" };
  };
  await assert.rejects(follow(broken, () => undefined, signal(), 1000), { code: "too_short" });
});
