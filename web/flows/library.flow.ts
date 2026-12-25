// Keeping films: the film's page, the Watchlist and its playlists, and the History.
import assert from "node:assert/strict";
import { flows, type Visitor } from "./app.ts";

const THANDI = ["Thandi", "thandi@example.com"] as const;

/** Opens a film's page the way a link to it does. */
const openFilm = (visitor: Visitor, film: string) => visitor.page.evaluate((to) => { location.hash = to; }, `#/film/${film}`);

/** Saves a first film, which asks for an account, and comes back to the film. */
async function savesFirst(visitor: Visitor, film: string, title: string): Promise<void> {
  await openFilm(visitor, film);
  await visitor.press("Save to Watchlist");
  await visitor.joins(...THANDI);
  await visitor.reads(title);
  await visitor.press("Saved to Watchlist");
  await visitor.press("Done");
}

async function savesAnother(visitor: Visitor, film: string): Promise<void> {
  await openFilm(visitor, film);
  await visitor.press("Save to Watchlist");
  await visitor.press("Done");
}

flows("Keeping films", {
  "a film's page keeps the details under See more": async (visitor) => {
    await openFilm(visitor, "one_week");
    await visitor.reads("One Week");
    assert.equal(await visitor.button("Search for storm").isVisible(), false);
    await visitor.press(/See more/);
    await visitor.sees("Buster Keaton,");
    await visitor.press("Search for storm");
    await visitor.reads("1 film");
  },

  "a film can be watched where it is free": async (visitor) => {
    await openFilm(visitor, "one_week");
    const link = visitor.page.getByRole("link", { name: "Stream One Week on Internet Archive, free" });
    assert.match((await link.getAttribute("href"))!, /^https:\/\/archive\.org\//);
    assert.equal(await link.getAttribute("target"), "_blank");
  },

  "saving asks for an account, and then the film is saved": async (visitor) => {
    await savesFirst(visitor, "one_week", "One Week");
    await visitor.tab("Library");
    await visitor.page.getByRole("tab", { name: "Watchlist, 1" }).waitFor();
    await visitor.press(/^One Week/);
    await visitor.press("Saved to Watchlist");
    await visitor.page.getByRole("checkbox", { name: /^Watchlist/ }).click();
    await visitor.press("Done");
    await visitor.press("Save to Watchlist");
  },

  "a playlist of one's own": async (visitor) => {
    await savesFirst(visitor, "one_week", "One Week");
    await visitor.tab("Library");
    await visitor.press("New");
    await visitor.write("Name", "Rainy days");
    await visitor.press("Create");
    await visitor.press("Add One Week to a playlist");
    await visitor.page.getByRole("checkbox", { name: /^Rainy days/ }).click();
    await visitor.press("Done");
    await visitor.press(/^Rainy days/);
    await visitor.sees("1 film, 22 min");
    await visitor.press("Delete playlist");
    await visitor.reads("Delete Rainy days?");
    await visitor.page.getByRole("alertdialog").getByRole("button", { name: "Delete playlist" }).click();
    await visitor.sees("Sort saved films into lists of your own.");
    await visitor.page.getByRole("tab", { name: "Watchlist, 1" }).waitFor();
  },

  "a filter becomes a playlist that fills itself": async (visitor) => {
    await savesFirst(visitor, "one_week", "One Week");
    await savesAnother(visitor, "big_buck_bunny");
    await visitor.tab("Library");
    await visitor.press("Filter by genre");
    await visitor.press(/^Silent/);
    await visitor.reads("1 of 2 films");
    await visitor.press("Make playlist");
    await savesAnother(visitor, "the_immigrant");
    await visitor.tab("Library");
    await visitor.press(/^Silent\s*2 films/);
    await visitor.reads("Silent");
    await visitor.sees("2 films, 46 min");
  },

  "a search of the Library finds what was saved": async (visitor) => {
    await savesFirst(visitor, "the_skeleton_dance", "The Skeleton Dance");
    await visitor.tab("Library");
    await visitor.press("Search your library");
    await visitor.page.getByRole("searchbox", { name: "Search your library" }).fill("disney");
    await visitor.press(/^The Skeleton Dance/);
    await visitor.reads("The Skeleton Dance");
  },

  "an empty Library says what goes there": async (visitor) => {
    await visitor.tab("Library");
    await visitor.joins(...THANDI);
    await visitor.reads("Nothing saved yet");
    assert.equal(await visitor.button("Search your library").isVisible(), false);
    await visitor.page.getByRole("tab", { name: "History, 0" }).click();
    await visitor.reads("Nothing found yet");
    await visitor.press("Scan a clip");
    await visitor.sees("Tap to scan");
  },
});
