// Getting around: the browser's own back button, a keyboard without a mouse, links from elsewhere, and no way sideways.
import assert from "node:assert/strict";
import { flows, type Visitor } from "./app.ts";

const back = (visitor: Visitor) => visitor.page.evaluate(() => history.back());

/** What the keyboard is on. */
const focused = (visitor: Visitor) => visitor.page.evaluate(() => {
  const on = document.activeElement;
  return on?.getAttribute("aria-label") ?? on?.textContent?.trim() ?? "";
});

/** Presses Tab until the keyboard is on something with this name. */
async function tabTo(visitor: Visitor, name: RegExp): Promise<void> {
  const MOST = 40;
  for (let i = 0; i < MOST; i++) {
    await visitor.page.keyboard.press("Tab");
    if (name.test(await focused(visitor))) return;
  }
  assert.fail(`the keyboard never came to ${name}`);
}

flows("Getting around", {
  "the browser's back button goes back one page at a time": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.trySample("one-week");
    await visitor.reads("One Week");
    await visitor.press(/^The Immigrant/);
    await visitor.reads("The Immigrant");
    await back(visitor);
    await visitor.sees("Your clip starts at 5:46");
    await back(visitor);
    await visitor.reads("Recently found");
  },

  "going back closes what lies over a page first": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.trySample("one-week");
    await visitor.reads("One Week");
    await visitor.press(/^Wrong film\?/);
    await visitor.reads("Not One Week?");
    await back(visitor);
    await visitor.page.getByRole("dialog", { name: "Wrong film?" }).waitFor({ state: "hidden" });
    await visitor.sees("Your clip starts at 5:46");
    await back(visitor);
    await visitor.reads("Recently found");
    await visitor.press("Tap to scan");
    await visitor.sees("Now open your video");
    await back(visitor);
    await visitor.page.getByRole("dialog", { name: "SceneIt is recording" }).waitFor({ state: "detached" });
    await visitor.reads("Recently found");
  },

  "a link opens its film, and back leads to Home": async (visitor) => {
    await visitor.page.goto(`${visitor.page.url().split("#")[0]}#/film/cosmos_laundromat`);
    await visitor.page.reload();
    await visitor.reads("Cosmos Laundromat");
    await visitor.press("Back");
    await visitor.sees("Tap to scan");
  },

  "a link to nothing leads to Home": async (visitor) => {
    await visitor.page.goto(`${visitor.page.url().split("#")[0]}#/film/jaws`);
    await visitor.page.reload();
    await visitor.sees("Tap to scan");
  },

  "a film is found with only a keyboard": {
    sizes: ["computer"],
    flow: async (visitor) => {
      const { keyboard } = visitor.page;
      await tabTo(visitor, /^Search our catalogue$/);
      await keyboard.press("Enter");
      await tabTo(visitor, /^Try sample clip 1/);
      await keyboard.press("Enter");
      await visitor.reads("One Week");
      await tabTo(visitor, /^Save to Watchlist$/);
      await tabTo(visitor, /^Wrong film\?/);
      await keyboard.press("Enter");
      await visitor.reads("Not One Week?");
      await keyboard.press("Escape");
      await visitor.page.waitForFunction(() => document.activeElement?.textContent?.startsWith("Wrong film?"));
    },
  },

  "recording stops with Escape": {
    sizes: ["computer"],
    flow: async (visitor) => {
      await tabTo(visitor, /^Tap to scan$/);
      await visitor.page.keyboard.press("Enter");
      await visitor.sees("Now open your video");
      await visitor.page.keyboard.press("Escape");
      await visitor.page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "Tap to scan");
    },
  },

  "every page fits the screen": async (visitor) => {
    const home = visitor.page.url().split("#")[0];
    const OPENS_MS = 900;
    for (const place of ["search", "film/tears_of_steel?scenes", "film/felix_busts_a_bubble?at=303", "library", "you"]) {
      await visitor.page.goto(`${home}#/${place}`);
      await visitor.page.waitForTimeout(OPENS_MS);
      assert.equal(await visitor.sideways(), 0, `${place} can be pushed sideways`);
    }
  },

  "the pages about SceneIt and privacy open": async (visitor) => {
    const home = visitor.page.url().split("#")[0];
    for (const place of ["about", "privacy"]) {
      await visitor.page.goto(`${home}${place}.html`);
      await visitor.page.getByRole("heading", { level: 1 }).waitFor();
      assert.equal(await visitor.sideways(), 0, `${place} can be pushed sideways`);
    }
  },
});
