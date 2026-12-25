import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import test from "node:test";
import { HOME, fromHash, titleFor, toHash, topPage, type Nav, type Page } from "./nav.ts";

const at = (page: Page, tab: Nav["tab"] = "home"): Nav => ({ tab, stack: [page] });

test("every place has an address that leads back to it", () => {
  const places: Nav[] = [
    HOME,
    { tab: "library", stack: [] },
    { tab: "you", stack: [] },
    at({ k: "film", key: "a", film: "one_week" }),
    at({ k: "film", key: "a", film: "one_week", moment: { startS: 347 } }),
    at({ k: "film", key: "a", film: "one_week", moment: { startS: 0 } }),
    at({ k: "film", key: "a", film: "tears_of_steel", moment: { startS: null } }),
    at({ k: "search", key: "a", q: "New York" }),
    at({ k: "playlist", key: "a", id: "rainy day" }, "library"),
  ];
  for (const place of places) {
    const back = fromHash(toHash(place));
    assert.deepEqual({ ...back, stack: back.stack.map((p) => ({ ...p, key: "a" })) }, place, toHash(place));
  }
});

test("an address that means nothing leads Home", () => {
  for (const hash of ["", "#/", "#/film/metropolis", "#/nowhere", "#/no-match"]) assert.deepEqual(fromHash(hash), HOME, hash);
});

test("the page starts with the title that Home gives it", () => {
  const page = readFileSync(new URL("../../index.html", import.meta.url), "utf8");
  assert.ok(page.includes(`<title>${titleFor(HOME)}</title>`));
});

test("the browser's tab says where someone is", () => {
  assert.equal(titleFor(HOME), "SceneIt | Find the film a clip is from");
  assert.equal(titleFor({ tab: "library", stack: [] }), "Library | SceneIt");
  assert.equal(titleFor(at({ k: "film", key: "a", film: "one_week" })), "One Week | SceneIt");
  assert.equal(titleFor(at({ k: "playlist", key: "a", id: "b" }, "library")), "Playlist | SceneIt");
});

test("the last page opened is the one on top", () => {
  assert.equal(topPage(HOME), null);
  assert.equal(topPage({ tab: "home", stack: [{ k: "search", key: "a", q: "" }, { k: "nomatch", key: "b" }] })?.key, "b");
});
