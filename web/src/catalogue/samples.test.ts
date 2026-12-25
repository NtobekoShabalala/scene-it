import { test } from "node:test";
import assert from "node:assert/strict";
import { outcomeOf } from "../lib/answer.ts";
import { isFilmId } from "./films.ts";
import { SAMPLES } from "./samples.ts";

test("a sample's stages begin at 0, come in order and end before its answer", () => {
  for (const { id, stages, answeredAt } of SAMPLES) {
    const times = [...stages.map(([, at]) => at), answeredAt];
    assert.equal(times[0], 0, id);
    assert.deepEqual(times, times.toSorted((a, b) => a - b), id);
  }
});

test("a sample leads to the film it was cut from, or to no match when that film isn't in the catalogue", () => {
  for (const { id, from, answer } of SAMPLES) {
    const outcome = outcomeOf(answer);
    assert.equal(outcome.kind === "match" ? outcome.film : null, isFilmId(from) ? from : null, id);
  }
});
