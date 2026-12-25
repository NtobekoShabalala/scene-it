import { test } from "node:test";
import assert from "node:assert/strict";
import { withLeaving } from "./useFolding.ts";

test("a row that leaves stays where it was", () => {
  assert.deepEqual(withLeaving(["a", "b", "c", "d"], ["a", "c", "d"]), ["a", "b", "c", "d"]);
  assert.deepEqual(withLeaving(["a", "b"], ["b"]), ["a", "b"]);
  assert.deepEqual(withLeaving(["a", "b", "c"], ["a"]), ["a", "b", "c"]);
});

test("new rows take the place the new list gives them", () => {
  assert.deepEqual(withLeaving(["a", "c"], ["b", "a", "c"]), ["b", "a", "c"]);
  assert.deepEqual(withLeaving(["a"], ["b"]), ["a", "b"]);
});
