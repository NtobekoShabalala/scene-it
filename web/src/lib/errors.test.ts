import { test } from "node:test";
import assert from "node:assert/strict";
import { asMatcherError, errorCopy } from "./errors.ts";

test("too short names the real length when known", () => {
  assert.equal(errorCopy({ code: "too_short", message: "" }, { durationS: 1.84 }).title, "This clip is 1.8 seconds long.");
  assert.equal(errorCopy({ code: "too_short", message: "" }).title, "This clip is too short.");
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
