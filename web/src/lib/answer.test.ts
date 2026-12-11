import { test } from "node:test";
import assert from "node:assert/strict";
import { toResultView } from "./answer.ts";
import type { ClipAnswer, Film } from "../api/types.ts";

const FILMS: Film[] = [
  { film_id: "big_buck_bunny", title: "Big Buck Bunny", duration_s: 634.6, fps: 30 },
  { film_id: "felix_busts_a_bubble", title: "Felix Busts a Bubble", duration_s: 400, fps: 29.97 },
];

const path = (o: Partial<ClipAnswer["audio"]>): ClipAnswer["audio"] => ({
  film_id: null, start_s: null, speed: null, score: 0, signal: "confidence", threshold: 0.0021525,
  clears: false, line_valid: true, film_images: null, ...o,
});

// The example answer from docs/api.md.
const AGREE: ClipAnswer = {
  clip: { duration_s: 10.0, portrait: false, has_audio: true },
  fused: { film_id: "big_buck_bunny", start_s: 29.99996, speed: 0.99997, branch: "agree", accepted: true },
  audio: path({ film_id: "big_buck_bunny", start_s: 29.99996, speed: 0.99997, score: 0.5351, clears: true }),
  video: path({ film_id: "big_buck_bunny", start_s: 29.89804, speed: 1.00061, score: 1.0, threshold: 0.075, clears: true, film_images: 2 }),
  titles: { big_buck_bunny: "Big Buck Bunny" },
};

test("an agreeing match names the film with its frame rate and both paths agree", () => {
  const view = toResultView(AGREE, FILMS);
  assert.equal(view.kind, "match");
  if (view.kind !== "match") return;
  assert.equal(view.title, "Big Buck Bunny");
  assert.equal(view.fps, 30);
  assert.equal(view.status, "Match, found by sound and picture");
  assert.ok(Math.abs(view.endS - 40) < 0.01);
  assert.deepEqual(view.evidence.map((e) => e.agrees), [true, true]);
});

test("a no-match never carries a film name", () => {
  const answer: ClipAnswer = {
    clip: { duration_s: 10, portrait: false, has_audio: true },
    fused: { film_id: null, start_s: null, speed: null, branch: "none", accepted: false },
    audio: path({ score: 0.0012 }),
    video: path({ score: 0.03, threshold: 0.075 }),
    titles: {},
  };
  const view = toResultView(answer, FILMS);
  assert.equal(view.kind, "nomatch");
  assert.ok(!JSON.stringify(view).includes("Bunny"));
  assert.equal(view.evidence[0].meter?.score, 0.0012);
});

test("sound only, picture at the same film but far away", () => {
  const answer: ClipAnswer = {
    clip: { duration_s: 10, portrait: true, has_audio: true },
    fused: { film_id: "felix_busts_a_bubble", start_s: 302.7, speed: 1.25, branch: "audio_only", accepted: true },
    audio: path({ film_id: "felix_busts_a_bubble", start_s: 302.7, speed: 1.25, score: 0.22, clears: true }),
    video: path({ film_id: "felix_busts_a_bubble", start_s: 218.7, speed: 1.2, score: 0.2, threshold: 0.075, clears: true, film_images: 3 }),
    titles: { felix_busts_a_bubble: "Felix Busts a Bubble" },
  };
  const view = toResultView(answer, FILMS);
  assert.equal(view.kind === "match" && view.status, "Match, found by sound");
  assert.equal(view.evidence[1].sentence, "Same film, but 84 seconds away.");
});

test("a portrait picture score over threshold that doesn't clear is the single-image case", () => {
  const answer: ClipAnswer = {
    clip: { duration_s: 4, portrait: true, has_audio: false },
    fused: { film_id: null, start_s: null, speed: null, branch: "none", accepted: false },
    audio: path({}),
    video: path({ score: 0.4, threshold: 0.075, clears: false, film_images: 1 }),
    titles: {},
  };
  const view = toResultView(answer, FILMS);
  assert.equal(view.evidence[0].meter, null);
  assert.match(view.evidence[1].sentence, /single still image/);
});

test("a clip without sound found by picture says so", () => {
  const answer: ClipAnswer = {
    ...AGREE,
    clip: { duration_s: 10, portrait: false, has_audio: false },
    fused: { ...AGREE.fused, branch: "video_only" },
    audio: path({}),
  };
  const view = toResultView(answer, FILMS);
  assert.equal(view.kind === "match" && view.foundBy, "Picture. Your clip has no sound.");
});
