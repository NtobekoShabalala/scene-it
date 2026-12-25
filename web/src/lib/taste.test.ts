import assert from "node:assert/strict";
import test from "node:test";
import { tasteOf, watchNext } from "./taste.ts";

test("nothing is said before five films are saved", () => {
  assert.equal(tasteOf(["one_week", "the_immigrant", "felix_busts_a_bubble", "the_skeleton_dance"]), null);
});

test("silent comedy, when at least half are", () => {
  const taste = tasteOf(["one_week", "the_immigrant", "cosmos_laundromat", "the_skeleton_dance", "felix_busts_a_bubble"]);
  assert.equal(taste?.kind, "silent comedy");
  assert.equal(taste?.films.length, 3);
  assert.deepEqual(taste?.decade, { start: 1920, count: 3 });
  assert.equal(taste?.minutes, 14);
});

test("the biggest kind wins when none reaches half", () => {
  const taste = tasteOf(["tears_of_steel", "cosmos_laundromat", "elephants_dream", "big_buck_bunny", "one_week"]);
  assert.equal(taste?.kind, "animation");
  assert.equal(taste?.decade, null);
});

test("suggestions that follow from someone's own films come first", () => {
  assert.equal(watchNext(["cosmos_laundromat"])[0].id, "elephants_dream");
  assert.equal(watchNext([])[0].id, "le_squelette_joyeux");
});
