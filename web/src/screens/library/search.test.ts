import { test } from "node:test";
import assert from "node:assert/strict";
import { EMPTY_LIBRARY, addPlaylist, save } from "../../lib/library.ts";
import { searchLibrary, split, wordsOf } from "./search.ts";

const library = addPlaylist(save(save(EMPTY_LIBRARY, "one_week", 1), "felix_in_the_swim", 2), { id: "a", name: "Otto Messmer" });
const finds = [{ film: "felix_busts_a_bubble" as const, at: 50 }, { film: "one_week" as const, at: 40 }];
const names = (query: string) => searchLibrary(library, finds, query).films.map((hit) => hit.film).sort();

test("only films that were saved or found turn up", () => {
  assert.deepEqual(names(""), ["felix_busts_a_bubble", "felix_in_the_swim", "one_week"]);
  assert.deepEqual(names("rabbit"), []);
});

test("every word has to fit, in any order", () => {
  assert.deepEqual(names("messmer felix"), ["felix_busts_a_bubble", "felix_in_the_swim"]);
  assert.deepEqual(names("felix keaton"), []);
});

test("the line under the title is the one that matched", () => {
  const line = (query: string) => searchLibrary(library, finds, query).films.find((hit) => hit.film === "one_week")?.line;
  assert.equal(line("cline"), "Buster Keaton, Edward F. Cline");
  assert.equal(line("1920"), "Comedy, Silent, 1920");
  assert.equal(line("week"), "Buster Keaton");
});

test("playlists are searched by name", () => {
  assert.equal(searchLibrary(library, finds, "otto").playlists.length, 1);
  assert.equal(searchLibrary(library, finds, "rainy").playlists.length, 0);
});

test("the matched part is cut out as it is written", () => {
  assert.deepEqual(split("Otto Messmer", wordsOf(" mess ")), ["Otto ", "Mess", "mer"]);
  assert.deepEqual(split("One Week", []), ["One Week", "", ""]);
});
