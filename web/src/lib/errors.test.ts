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

test("every documented code has copy", () => {
  const codes = ["bad_upload", "bad_request", "t_out_of_range", "unknown_film", "length_required", "too_large", "busy",
    "not_found", "unreadable", "no_video", "too_short", "too_long", "internal", "offline", "not_a_video"] as const;
  for (const code of codes) assert.ok(errorCopy({ code, message: "m" }).title.length > 0, code);
});

test("unknown thrown values become internal errors", () => {
  assert.equal(asMatcherError(new Error("boom")).code, "internal");
  assert.equal(asMatcherError({ code: "busy", message: "x" }).code, "busy");
});
