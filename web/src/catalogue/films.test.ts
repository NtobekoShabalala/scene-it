import assert from "node:assert/strict";
import test from "node:test";
import { FILMS, searchFilms } from "./films.ts";

const found = (query: string) => searchFilms(query).map((film) => film.id).sort();

test("a film is found by who made it, who is in it and what it is", () => {
  assert.deepEqual(found("blender"), ["big_buck_bunny", "cosmos_laundromat", "tears_of_steel"]);
  assert.deepEqual(found("Edna Purviance"), ["the_immigrant"]);
  assert.deepEqual(found("chaplin"), ["the_immigrant"]);
  assert.deepEqual(found("1920"), ["one_week"]);
});

test("every word has to fit, in any order", () => {
  assert.deepEqual(found("keaton  week"), ["one_week"]);
  assert.deepEqual(found("keaton blender"), []);
});

test("nothing typed is everything, and an unknown film is nothing", () => {
  assert.equal(searchFilms("  ").length, FILMS.length);
  assert.deepEqual(found("titanic"), []);
});
