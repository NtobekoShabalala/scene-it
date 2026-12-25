import assert from "node:assert/strict";
import test from "node:test";
import type { FilmId } from "../catalogue/films.ts";
import { MOST_FINDS, joinFinds, toFinds, type Find } from "./finds.ts";
import { EMPTY_KEPT, alike, merge, toKept, type Kept } from "./kept.ts";
import { addPlaylist, save, toggleIn, unsave } from "./library.ts";

const find = (id: string, at: number, film: FilmId = "one_week"): Find => ({ id, at, film, startS: 12 });
const withLibrary = (kept: Kept, change: (library: Kept["library"]) => Kept["library"]): Kept => ({ ...kept, library: change(kept.library) });

const START: Kept = {
  library: addPlaylist(save(save(EMPTY_KEPT.library, "one_week", 1), "big_buck_bunny", 2), { id: "p", name: "Sunday" }),
  finds: [find("a", 1)],
};

test("what a database gives back is the same, in whatever order", () => {
  assert.equal(alike({ a: 1, b: [1, { c: 2, d: 3 }] }, { b: [1, { d: 3, c: 2 }], a: 1 }), true);
  assert.equal(alike({ a: 1 }, { a: 1, b: undefined }), true);
  assert.equal(alike([1, 2], [2, 1]), false);
  assert.equal(alike({ 0: "x" }, ["x"]), false);
  assert.deepEqual(toKept(JSON.parse(JSON.stringify(START))), START);
});

test("a stored library reads back, also from before there was a history in it", () => {
  assert.deepEqual(toKept(START.library).library, START.library);
  for (const odd of [null, 3, "x", [], { library: 4, finds: { a: 1 } }]) assert.deepEqual(toKept(odd), EMPTY_KEPT);
  assert.deepEqual(toFinds([{ id: "a", at: 1, film: "no such film" }, { id: "b" }, null]), []);
});

test("nothing changed here: the account's version is taken", () => {
  const theirs = withLibrary(START, (l) => unsave(save(l, "the_immigrant", 5), "one_week"));
  assert.ok(alike(merge(START, START, theirs), theirs));
});

test("changed on two devices: both changes stay", () => {
  const mine = withLibrary({ ...START, finds: [find("mine", 9), ...START.finds] }, (l) => save(l, "gertie_the_dinosaur", 4));
  const theirs = withLibrary({ ...START, finds: [find("theirs", 8), ...START.finds] }, (l) => addPlaylist(unsave(l, "big_buck_bunny"), { id: "q", name: "Silent" }));
  const both = merge(START, mine, theirs);
  assert.deepEqual(Object.keys(both.library.saved).sort(), ["gertie_the_dinosaur", "one_week"]);
  assert.deepEqual(both.library.playlists.map((p) => p.id), ["q", "p"]);
  assert.deepEqual(both.finds.map((f) => f.id), ["mine", "theirs", "a"]);
});

test("one playlist changed on two devices keeps what each did to it", () => {
  const start = withLibrary(START, (l) => toggleIn(save(l, "the_immigrant", 3), "p", "one_week", 3));
  const mine = withLibrary(start, (l) => toggleIn(l, "p", "big_buck_bunny", 4));
  const theirs = withLibrary(start, (l) => {
    const next = toggleIn(toggleIn(l, "p", "the_immigrant", 4), "p", "one_week", 4);
    return { ...next, playlists: next.playlists.map((p) => ({ ...p, name: "Sunday night" })) };
  });
  for (const both of [merge(start, mine, theirs), merge(start, theirs, mine)]) {
    const [playlist] = both.library.playlists;
    assert.equal(playlist.name, "Sunday night");
    assert.deepEqual([...playlist.films].sort(), ["big_buck_bunny", "the_immigrant"]);
  }
});

test("a playlist changed here and deleted there stays, and one deleted here goes", () => {
  const changed = withLibrary(START, (l) => toggleIn(l, "p", "one_week", 3));
  const without = withLibrary(START, (l) => ({ ...l, playlists: [] }));
  assert.deepEqual(merge(START, changed, without).library.playlists[0].films, ["one_week"]);
  assert.deepEqual(merge(START, without, START).library.playlists, []);
  assert.deepEqual(merge(START, START, without).library.playlists, []);
});

test("a library made before signing in joins the one in the account", () => {
  const here: Kept = { library: save(EMPTY_KEPT.library, "the_immigrant", 7), finds: [find("here", 7)] };
  const both = merge(EMPTY_KEPT, here, START);
  assert.deepEqual(Object.keys(both.library.saved).sort(), ["big_buck_bunny", "one_week", "the_immigrant"]);
  assert.deepEqual(both.finds.map((f) => f.id), ["here", "a"]);
});

test("finds join once each, newest first, and the oldest make room", () => {
  assert.deepEqual(joinFinds([find("a", 1), find("b", 3)], [find("a", 1), find("c", 2)]).map((f) => f.id), ["b", "c", "a"]);
  const many = Array.from({ length: MOST_FINDS + 5 }, (_, i) => find(`${i}`, i));
  assert.equal(joinFinds(many, []).length, MOST_FINDS);
  assert.equal(joinFinds(many, [])[0].id, `${MOST_FINDS + 4}`);
});
