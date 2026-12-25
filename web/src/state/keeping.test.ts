import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";
import { Overtaken, type Drawer } from "../account/accounts.ts";
import { TITLES } from "../catalogue/films.ts";
import { toKept } from "../lib/kept.ts";

// A browser's storage, for as long as this file runs.
const kept = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", {
  value: { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) },
});
const { forget, keeping, openFor, settle } = await import("./keeping.ts");
const { library, saveFilm, unsaveFilm } = await import("./library.ts");
const { addFind, finds } = await import("./finds.ts");

/** An account in memory that works the way the real one is asked to. */
class Shelf implements Drawer {
  rows = new Map<string, { data: unknown; version: number }>();
  down = false;
  stores = 0;
  load = async (owner: string) => {
    if (this.down) throw new Error("down");
    return this.rows.get(owner) ?? null;
  };
  store = async (owner: string, data: object, version: number) => {
    if (this.down) throw new Error("down");
    this.stores++;
    if ((this.rows.get(owner)?.version ?? 0) !== version) throw new Overtaken();
    // Whatever goes through the network comes back as a copy.
    this.rows.set(owner, { data: JSON.parse(JSON.stringify(data)), version: version + 1 });
    return version + 1;
  };
  saved = (owner: string) => Object.keys(toKept(this.rows.get(owner)?.data).library.saved).sort();
}

const here = () => Object.keys(library.get().saved).sort();
let shelf = new Shelf();
beforeEach(() => {
  openFor(null, null);
  finds.set([]);
  kept.clear();
  shelf = new Shelf();
});

test("what someone saves is in their account, and on another device when they sign in there", async () => {
  openFor("sam", shelf);
  assert.equal(keeping.get(), "opening");
  await settle();
  saveFilm("one_week");
  assert.equal(await settle(), true);
  assert.deepEqual(shelf.saved("sam"), ["one_week"]);
  forget("sam");
  assert.deepEqual(here(), []);
  assert.equal(kept.get("sceneit.kept.v1"), undefined);
  openFor("sam", shelf);
  await settle();
  assert.deepEqual(here(), ["one_week"]);
  assert.equal(keeping.get(), "saved");
});

test("a film saved before the account was read joins what is there", async () => {
  shelf.rows.set("sam", { data: { library: { saved: { big_buck_bunny: 1 }, playlists: [] }, finds: [] }, version: 4 });
  openFor("sam", shelf);
  saveFilm("one_week");
  await settle();
  assert.deepEqual(here(), ["big_buck_bunny", "one_week"]);
  assert.deepEqual(shelf.saved("sam"), ["big_buck_bunny", "one_week"]);
  assert.equal(shelf.rows.get("sam")?.version, 5);
});

test("what was found before signing in joins the history, and leaves the device with it", async () => {
  addFind({ film: "one_week", startS: 3 } as Parameters<typeof addFind>[0]);
  assert.match(kept.get("sceneit.finds.v1") ?? "", /one_week/);
  openFor("sam", shelf);
  await settle();
  assert.equal(toKept(shelf.rows.get("sam")?.data).finds.length, 1);
  assert.equal(kept.get("sceneit.finds.v1"), undefined);
  forget("sam");
  assert.deepEqual(finds.get(), []);
});

test("another device was faster: both changes stay", async () => {
  openFor("sam", shelf);
  await settle();
  saveFilm("one_week");
  await settle();
  shelf.rows.set("sam", { data: { library: { saved: { one_week: 1, the_immigrant: 2 }, playlists: [] }, finds: [] }, version: 2 });
  unsaveFilm("one_week");
  assert.equal(await settle(), true);
  assert.deepEqual(here(), ["the_immigrant"]);
  assert.deepEqual(shelf.saved("sam"), ["the_immigrant"]);
});

test("without a connection the change waits here, also through a restart", async () => {
  openFor("sam", shelf);
  await settle();
  shelf.down = true;
  saveFilm("one_week");
  assert.equal(await settle(), false);
  assert.equal(keeping.get(), "waiting");
  const copy = kept.get("sceneit.kept.v1") ?? "";
  openFor(null, null);
  assert.deepEqual(here(), []);
  kept.set("sceneit.kept.v1", copy);
  shelf.down = false;
  openFor("sam", shelf);
  assert.deepEqual(here(), ["one_week"]);
  assert.equal(await settle(), true);
  assert.deepEqual(shelf.saved("sam"), ["one_week"]);
});

test("changes that were still waiting are there again after somebody else used this device", async () => {
  openFor("sam", shelf);
  await settle();
  shelf.down = true;
  saveFilm("one_week");
  await settle();
  // Sam's session ran out, so nobody signed out properly.
  const copy = kept.get("sceneit.kept.v1") ?? "";
  openFor(null, null);
  kept.set("sceneit.kept.v1", copy);
  shelf.down = false;
  openFor("kim", shelf);
  assert.deepEqual(here(), []);
  await settle();
  forget("kim");
  openFor("sam", shelf);
  assert.deepEqual(here(), ["one_week"]);
  await settle();
  assert.deepEqual(shelf.saved("sam"), ["one_week"]);
  assert.equal(kept.get("sceneit.behind.v1"), undefined);
});

test("nobody finds what somebody else left on this device", async () => {
  openFor("sam", shelf);
  await settle();
  saveFilm("one_week");
  await settle();
  openFor("kim", shelf);
  assert.deepEqual(here(), []);
  await settle();
  assert.deepEqual(shelf.saved("kim"), []);
  assert.doesNotMatch(kept.get("sceneit.kept.v1") ?? "", /one_week/);
});

test("someone else signs in while the last one's library is still on its way", async () => {
  shelf.rows.set("kim", { data: { library: { saved: { the_immigrant: 1 }, playlists: [] }, finds: [] }, version: 1 });
  openFor("sam", shelf);
  openFor("kim", shelf);
  await settle();
  assert.deepEqual(here(), ["the_immigrant"]);
  assert.equal(shelf.rows.has("sam"), false);
});

test("nothing changed: nothing is saved again", async () => {
  openFor("sam", shelf);
  await settle();
  saveFilm("one_week");
  await settle();
  const { stores } = shelf;
  await settle();
  openFor(null, null);
  openFor("sam", shelf);
  await settle();
  assert.equal(shelf.stores, stores);
});

test("an older copy of the app doesn't write over what a newer one saved", async () => {
  const data = { titles: TITLES.length + 1, library: { saved: { one_week: 1, a_film_from_later: 2 }, playlists: [] }, finds: [] };
  shelf.rows.set("sam", { data, version: 3 });
  openFor("sam", shelf);
  await settle();
  assert.deepEqual(here(), ["one_week"]);
  saveFilm("the_immigrant");
  assert.equal(await settle(), false);
  assert.equal(shelf.rows.get("sam")?.data, data);
});

test("in the preview each person's library stays on the device under their own name", () => {
  openFor("sam@example.com", null);
  saveFilm("one_week");
  openFor("kim@example.com", null);
  assert.deepEqual(here(), []);
  openFor("sam@example.com", null);
  assert.deepEqual(here(), ["one_week"]);
  forget("sam@example.com");
  openFor("sam@example.com", null);
  assert.deepEqual(here(), []);
});

test.after(() => openFor(null, null));
