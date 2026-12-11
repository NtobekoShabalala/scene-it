import { test } from "node:test";
import assert from "node:assert/strict";
import { SseParser } from "./sse.ts";

const STREAM =
  'event: stage\ndata: {"stage": "reading", "elapsed_ms": 1.5}\n\n' +
  'event: stage\ndata: {"stage": "sound", "elapsed_ms": 40.2}\n\n' +
  'event: answer\ndata: {"fused": {"accepted": false}}\n\n';

test("parses a whole stream in order", () => {
  const events = new SseParser().push(STREAM);
  assert.deepEqual(events.map((e) => e.event), ["stage", "stage", "answer"]);
  assert.deepEqual(events[1].data, { stage: "sound", elapsed_ms: 40.2 });
});

test("an event split across chunks at every position gives the same events", () => {
  for (let cut = 1; cut < STREAM.length; cut++) {
    const parser = new SseParser();
    const events = [...parser.push(STREAM.slice(0, cut)), ...parser.push(STREAM.slice(cut))];
    assert.equal(events.length, 3, `cut at ${cut}`);
    assert.deepEqual(events[2].data, { fused: { accepted: false } });
  }
});

test("an incomplete event waits for its blank line", () => {
  const parser = new SseParser();
  assert.deepEqual(parser.push('event: stage\ndata: {"stage": "picture", "elapsed_ms": 2}\n'), []);
  assert.equal(parser.push("\n").length, 1);
});

test("CRLF line endings are accepted", () => {
  const events = new SseParser().push('event: error\r\ndata: {"error": {"code": "too_short", "message": "x"}}\r\n\r\n');
  assert.equal(events[0].event, "error");
});
