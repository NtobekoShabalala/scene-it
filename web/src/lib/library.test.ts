import assert from "node:assert/strict";
import test from "node:test";
import {
  EMPTY_LIBRARY, addPlaylist, addedByRule, coversOf, directorOf, filmsIn, fits, isSaved, minutesIn, removePlaylist, ruleName, save, savedFilms,
  setAuto, toLibrary, toggleIn, unsave, whereSaved, type Library,
} from "./library.ts";
import { titleOf } from "../catalogue/films.ts";

const THREE = (["one_week", "the_immigrant", "the_skeleton_dance"] as const).reduce<Library>((l, film, i) => save(l, film, i + 1), EMPTY_LIBRARY);
const get = (l: Library, id: string) => {
  const found = l.playlists.find((p) => p.id === id);
  assert.ok(found, id);
  return found;
};

test("the Watchlist shows the last saved film first, and saving twice changes nothing", () => {
  assert.deepEqual(savedFilms(THREE), ["the_skeleton_dance", "the_immigrant", "one_week"]);
  assert.equal(save(THREE, "one_week", 99), THREE);
});

test("filters work together", () => {
  assert.ok(fits(titleOf("one_week"), { genre: "Silent", director: "Buster Keaton", length: "Over 20 min" }));
  assert.ok(!fits(titleOf("one_week"), { genre: "Silent", director: "Walt Disney" }));
  assert.ok(!fits(titleOf("felix_in_the_swim"), { length: "Under 10 min" }), "a film with no known length fits no length");
  assert.equal(ruleName({ genre: "Comedy", length: "Under 10 min" }), "Comedy, Under 10 min");
});

test("a director playlist fills itself as their films are saved", () => {
  let l = addPlaylist(THREE, { id: "otto", name: "Otto Messmer", rule: { director: "Otto Messmer" } });
  assert.equal(directorOf(get(l, "otto")), "Otto Messmer");
  assert.deepEqual(filmsIn(l, get(l, "otto")), []);
  l = save(l, "felix_busts_a_bubble", 4);
  assert.deepEqual(filmsIn(l, get(l, "otto")), ["felix_busts_a_bubble"]);
  assert.ok(addedByRule(get(l, "otto"), "felix_busts_a_bubble"));
});

test("a film taken out by hand stays out, and can be put back", () => {
  let l = addPlaylist(THREE, { id: "silent", name: "Silent", rule: { genre: "Silent" } });
  l = toggleIn(l, "silent", "one_week", 5);
  assert.deepEqual(filmsIn(l, get(l, "silent")), ["the_immigrant"]);
  l = toggleIn(l, "silent", "one_week", 6);
  assert.deepEqual(filmsIn(l, get(l, "silent")), ["the_immigrant", "one_week"]);
});

test("putting a film in a playlist saves it", () => {
  const l = toggleIn(addPlaylist(EMPTY_LIBRARY, { id: "a", name: "A" }), "a", "big_buck_bunny", 1);
  assert.ok(isSaved(l, "big_buck_bunny"));
  assert.deepEqual(filmsIn(l, get(l, "a")), ["big_buck_bunny"]);
});

test("taking a film off the Watchlist takes it out of every playlist", () => {
  let l = addPlaylist(THREE, { id: "a", name: "A", films: ["one_week"] });
  l = save(unsave(l, "one_week"), "one_week", 9);
  assert.deepEqual(filmsIn(l, get(l, "a")), []);
});

test("turning a rule off keeps what it had added, and adds nothing more", () => {
  let l = setAuto(addPlaylist(THREE, { id: "s", name: "S", rule: { genre: "Silent" } }), "s", false);
  l = save(l, "felix_busts_a_bubble", 8);
  assert.deepEqual(filmsIn(l, get(l, "s")), ["the_immigrant", "one_week"]);
});

test("where a film was saved", () => {
  assert.equal(whereSaved(THREE, "one_week"), "Saved to Watchlist");
  let l = addPlaylist(THREE, { id: "a", name: "Rainy day laughs", films: ["one_week"] });
  assert.equal(whereSaved(l, "one_week"), "Saved to Rainy day laughs");
  l = addPlaylist(l, { id: "b", name: "B", films: ["one_week"] });
  assert.equal(whereSaved(l, "one_week"), "Saved to 2 playlists");
  assert.equal(removePlaylist(l, "b").playlists.length, 1);
});

test("playlists next to each other get different pictures where they can", () => {
  let l = addPlaylist(THREE, { id: "a", name: "A", films: ["one_week", "the_immigrant"] });
  l = addPlaylist(l, { id: "b", name: "B", films: ["one_week", "the_immigrant"] });
  assert.equal(new Set(coversOf(l).values()).size, 2);
});

test("a total length only when every length is known", () => {
  assert.equal(minutesIn(["one_week", "the_immigrant"]), 46);
  assert.equal(minutesIn(["one_week", "felix_in_the_swim"]), null);
  assert.equal(minutesIn([]), null);
});

test("a stored library comes back whole, without anything unknown", () => {
  const l = addPlaylist(THREE, { id: "a", name: "A", films: ["one_week"], rule: { genre: "Silent" } });
  assert.deepEqual(toLibrary(JSON.parse(JSON.stringify(l))), l);
  assert.deepEqual(toLibrary({ saved: { gone_film: 3, one_week: 1 }, playlists: [{ id: 4 }, null] }), { saved: { one_week: 1 }, playlists: [] });
  assert.deepEqual(toLibrary("nonsense"), EMPTY_LIBRARY);
  const odd = (rule: unknown) => toLibrary({ playlists: [{ id: "a", name: "A", rule }] }).playlists[0].rule;
  assert.deepEqual([odd({ genre: { a: 1 } }), odd("Silent"), odd({ genre: "Silent", more: 1 })], [undefined, undefined, { genre: "Silent" }]);
});
