import assert from "node:assert/strict";
import test from "node:test";
import type { ClipAnswer, PathResult } from "../api/types.ts";
import { outcomeOf } from "./answer.ts";

const path = (over: Partial<PathResult> = {}): PathResult => ({
  film_id: null, start_s: null, speed: null, score: 0, signal: "confidence", threshold: 0.1, clears: false, line_valid: false, film_images: null, ...over,
});

const answer = (fused: Partial<ClipAnswer["fused"]>): ClipAnswer => ({
  clip: { duration_s: 10, portrait: false, has_audio: true },
  fused: { film_id: null, start_s: null, speed: null, branch: "none", accepted: false, several_scenes: false, ...fused },
  audio: path(),
  video: path(),
  titles: {},
});

test("a match names its film and where the clip starts", () => {
  const found = outcomeOf(answer({ film_id: "one_week", start_s: 347.2, speed: 1, branch: "agree", accepted: true }));
  assert.deepEqual(found, { kind: "match", film: "one_week", startS: 347.2 });
});

test("a clip that starts at the very beginning keeps its zero", () => {
  const found = outcomeOf(answer({ film_id: "one_week", start_s: 0, speed: 1, branch: "agree", accepted: true }));
  assert.deepEqual(found, { kind: "match", film: "one_week", startS: 0 });
});

test("an edit of several scenes is a match without a start", () => {
  const found = outcomeOf(answer({ film_id: "tears_of_steel", branch: "video_only", accepted: true, several_scenes: true }));
  assert.deepEqual(found, { kind: "match", film: "tears_of_steel", startS: null });
});

test("a runner-up is never named", () => {
  assert.deepEqual(outcomeOf(answer({ film_id: "one_week", start_s: 12, accepted: false })), { kind: "none" });
  assert.deepEqual(outcomeOf(answer({})), { kind: "none" });
});

test("a film this app has no page for counts as no match", () => {
  assert.deepEqual(outcomeOf(answer({ film_id: "metropolis", start_s: 12, accepted: true })), { kind: "none" });
});
