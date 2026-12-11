import { test } from "node:test";
import assert from "node:assert/strict";
import { clockText, ratioText, speedSentence, timecodeLabel, timecodeText } from "./format.ts";

test("timecode counts frames into the second at the film's frame rate", () => {
  assert.equal(timecodeText(309.6, 24), "00:05:09:14");
  assert.equal(timecodeText(402.7, 24), "00:06:42:16");
  assert.equal(timecodeText(218.444, 30), "00:03:38:13");
  assert.equal(timecodeText(3725.999, 29.97), "01:02:05:29");
});

test("timecode without a frame rate shows hundredths", () => {
  assert.equal(timecodeText(309.6, null), "00:05:09.60");
});

test("timecode never goes negative", () => {
  assert.equal(timecodeText(-0.2, 24), "00:00:00:00");
});

test("timecode label is spoken words", () => {
  assert.equal(timecodeLabel(309.6, 24), "5 minutes 9 seconds, frame 14");
});

test("film clock for lengths", () => {
  assert.equal(clockText(634.6), "10:34");
  assert.equal(clockText(3725), "1:02:05");
});

test("speed sentence", () => {
  assert.equal(speedSentence(1.002).lead, "Your clip plays at the film's speed");
  const fast = speedSentence(1.2502);
  assert.equal(fast.value + fast.tail, "1.25× faster than the film");
  assert.equal(speedSentence(0.8).tail, " slower than the film");
});

test("ratio text", () => {
  assert.equal(ratioText(0.22, 0.005, true), "44× over");
  assert.equal(ratioText(0.15, 0.075, true), "2.0× over");
  assert.equal(ratioText(0.0012, 0.005, false), "below");
});
