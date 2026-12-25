// Finding a film: with a sample, with a clip of one's own, by recording, and by looking for it.
import assert from "node:assert/strict";
import { clipOf, flows } from "./app.ts";

flows("Finding a film", {
  "a sample clip leads to its film, and is kept": async (visitor) => {
    await visitor.press(/^No clip handy\?/);
    await visitor.reads("Try one of these");
    await visitor.trySample("one-week");
    await visitor.reads("One Week");
    await visitor.sees("Your clip starts at 5:46");
    await visitor.press("Back");
    await visitor.reads("Recently found");
    await visitor.press(/^See all/);
    // The Library belongs to an account. What was found before it goes along.
    await visitor.joins("Thandi", "thandi@example.com");
    await visitor.page.getByRole("tab", { name: "History, 1" }).waitFor();
  },

  "a clip of several scenes has no start time": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.trySample("tears-of-steel");
    await visitor.reads("Tears of Steel");
    await visitor.sees(/Your clip cuts between scenes/);
  },

  "a film it doesn't know gets no name": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.trySample("gertie");
    await visitor.reads("No match");
    await visitor.press("Try another clip");
    await visitor.sees("Tap to scan");
  },

  "a clip of one's own is sent, and answered": async (visitor) => {
    visitor.matcherFinds("the_immigrant", 612);
    await visitor.choose(clipOf(5));
    await visitor.reads("The Immigrant");
    await visitor.sees("Your clip starts at 10:12");
    assert.equal(visitor.sent, 1);
  },

  "a clip that opens slowly shows at once that something is going on": async (visitor) => {
    // As on a phone that doesn't show a video's pictures before it plays.
    await visitor.page.evaluate(() => Object.defineProperty(HTMLMediaElement.prototype, "currentTime", { set: () => {}, get: () => 0 }));
    visitor.matcherFinds("the_immigrant", 612);
    await visitor.choose(clipOf(31));
    await visitor.page.getByText("Reading your clip").waitFor({ timeout: 1500 });
    await visitor.reads("That clip is too long");
    await visitor.press("Cancel");
    await visitor.choose(clipOf(5));
    await visitor.page.getByText("Reading your clip").waitFor({ timeout: 1500 });
    await visitor.press("Cancel");
    await visitor.sees("Tap to scan");
    const LATER_MS = 4500;
    await visitor.page.waitForTimeout(LATER_MS);
    assert.equal(visitor.sent, 0);
  },

  "a wrong answer can be taken away": async (visitor) => {
    visitor.matcherFinds("the_immigrant", 612);
    await visitor.choose(clipOf(5));
    await visitor.press(/^Wrong film\?/);
    await visitor.reads("Not The Immigrant?");
    await visitor.press("Remove this answer");
    await visitor.sees("No clip handy?");
  },

  "a clip that is too long or too short isn't sent": async (visitor) => {
    await visitor.choose(clipOf(31));
    await visitor.reads("That clip is too long");
    await visitor.press("Cancel");
    await visitor.choose(clipOf(2));
    await visitor.reads("That clip is too short");
    assert.equal(visitor.sent, 0);
  },

  "a picture isn't a clip": async (visitor) => {
    await visitor.choose({ name: "holiday.jpg", mimeType: "image/jpeg", buffer: Buffer.from("not a video") });
    await visitor.reads("That file isn’t a video");
  },

  "when today's clips are used up, there are samples": async (visitor) => {
    visitor.matcherRefuses("daily_limit");
    await visitor.choose(clipOf(5));
    await visitor.reads("That’s all for today");
    await visitor.press("Try a sample clip");
    await visitor.reads("Pick a sample clip");
    await visitor.trySample("one-week");
    await visitor.reads("One Week");
  },

  "a busy matcher is asked again": async (visitor) => {
    visitor.matcherRefuses("busy");
    await visitor.choose(clipOf(5));
    await visitor.reads("Another clip is being read");
    visitor.matcherFinds("big_buck_bunny", 240);
    await visitor.press("Try again");
    await visitor.reads("Big Buck Bunny");
    assert.equal(visitor.sent, 2);
  },

  "recording finds the film that is playing": async (visitor) => {
    await visitor.press("Tap to scan");
    await visitor.sees("Now open your video");
    await visitor.press("See the answer");
    await visitor.reads("One Week");
    await visitor.press("Back");
    await visitor.reads("Recently found");
  },

  "recording can be stopped": async (visitor) => {
    await visitor.press("Tap to scan");
    await visitor.press("Stop recording");
    await visitor.sees("Recording stopped");
    await visitor.press("Open SceneIt");
    await visitor.sees("Tap to scan");
  },

  "searching finds a film by a few letters": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.page.getByRole("searchbox", { name: "Search our catalogue" }).fill("skel");
    await visitor.reads("1 film");
    await visitor.press(/^The Skeleton Dance/);
    await visitor.reads("The Skeleton Dance");
  },

  "a keyword of an opened still leads to every film with it": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.page.getByRole("searchbox", { name: "Search our catalogue" }).fill("immigrant");
    await visitor.press(/^The Immigrant/);
    await visitor.press(/See more/);
    await visitor.press("Search for love");
    await visitor.reads("2 films");
    await visitor.press(/^Tears of Steel/);
    await visitor.reads("Tears of Steel");
  },

  "searching for nothing it knows has a way on": async (visitor) => {
    await visitor.press("Search our catalogue");
    await visitor.page.getByRole("searchbox", { name: "Search our catalogue" }).fill("zzz");
    await visitor.reads("Nothing fits “zzz”");
    await visitor.press(/^Show all 7 films/);
    await visitor.reads("Try one of these");
  },
});
