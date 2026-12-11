import { test } from "node:test";
import assert from "node:assert/strict";
import { EMPTY_PROGRESS, addStage, currentStage, finish, stageRows } from "./stages.ts";

test("before any event every stage waits", () => {
  assert.deepEqual(stageRows(EMPTY_PROGRESS).map((r) => r.state), ["waiting", "waiting", "waiting", "waiting", "waiting"]);
  assert.equal(currentStage(EMPTY_PROGRESS), null);
});

test("a stage is done with its time when the next starts", () => {
  let p = addStage(EMPTY_PROGRESS, "reading", 0);
  p = addStage(p, "sound", 41);
  const rows = stageRows(p);
  assert.equal(rows[0].state, "done");
  assert.equal(rows[0].ms, 41);
  assert.equal(rows[1].state, "running");
  assert.equal(currentStage(p), "sound");
});

test("stages that never started before a later one are skipped with a reason", () => {
  let p = addStage(EMPTY_PROGRESS, "reading", 0);
  p = addStage(p, "picture", 30);
  const rows = stageRows(p);
  assert.equal(rows[1].state, "skipped");
  assert.equal(rows[1].skipReason, "No sound");
  assert.equal(rows[2].skipReason, "Not needed");
  assert.equal(rows[4].state, "waiting");
});

test("finishing closes the last stage", () => {
  let p = addStage(EMPTY_PROGRESS, "reading", 0);
  p = addStage(p, "sound", 40);
  p = addStage(p, "picture", 400);
  p = addStage(p, "decision", 900);
  p = finish(p, 905);
  const rows = stageRows(p);
  assert.equal(rows[4].state, "done");
  assert.equal(rows[4].ms, 5);
  assert.equal(currentStage(p), null);
});
