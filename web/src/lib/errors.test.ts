import { test } from "node:test";
import assert from "node:assert/strict";
import { asMatcherError, errorCopy } from "./errors.ts";

test("a clip of the wrong length says how long it is, when that is known", () => {
  assert.match(errorCopy({ code: "too_long", message: "" }, { durationS: 72 }).text, /^It runs for 1 minute 12 seconds\. SceneIt reads/);
  assert.match(errorCopy({ code: "too_short", message: "" }, { durationS: 2.86 }).text, /^It runs for 2\.8 seconds\./);
  assert.match(errorCopy({ code: "too_short", message: "" }).text, /^SceneIt reads clips of 3 to 30 seconds/);
});

test("offline shows the start command and offers a retry", () => {
  const copy = errorCopy({ code: "offline", message: "" });
  assert.equal(copy.command, ".venv/bin/sceneit serve");
  assert.equal(copy.action, "retry");
});

test("on the website nobody is told to start a matcher, and a full day leads to the sample clips", () => {
  for (const code of ["unreachable", "unavailable", "not_allowed", "daily_limit", "visitor_limit", "internal"] as const) {
    const copy = errorCopy({ code, message: "m" });
    assert.equal(copy.command, undefined, code);
    assert.doesNotMatch(copy.text, /Mac|window/, code);
  }
  assert.equal(errorCopy({ code: "daily_limit", message: "" }).action, "sample");
});

test("a clip this browser can’t make smaller says how large it is", () => {
  assert.match(errorCopy({ code: "cannot_shrink", message: "" }, { sizeBytes: 23_000_000 }).text, /^It is 21.9 MB, and this browser couldn’t/);
  assert.match(errorCopy({ code: "cannot_shrink", message: "" }).text, /^This browser couldn’t/);
});

test("every documented code has copy", () => {
  const codes = ["bad_upload", "bad_request", "t_out_of_range", "unknown_film", "length_required", "too_large", "busy",
    "not_found", "unreadable", "no_video", "too_short", "too_long", "internal", "offline", "not_a_video",
    "not_allowed", "daily_limit", "visitor_limit", "unavailable", "unreachable", "cannot_shrink"] as const;
  for (const code of codes) assert.ok(errorCopy({ code, message: "m" }).title.length > 0, code);
});

test("unknown thrown values become internal errors", () => {
  assert.equal(asMatcherError(new Error("boom")).code, "internal");
  assert.equal(asMatcherError({ code: "busy", message: "x" }).code, "busy");
});
