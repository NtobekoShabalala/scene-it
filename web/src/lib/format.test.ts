import assert from "node:assert/strict";
import test from "node:test";
import { bytesText, clockText, countText, dayGroup, daysAgo, secondsText, timeText, whenText } from "./format.ts";

test("moments in a film", () => {
  assert.equal(clockText(347.9), "5:47");
  assert.equal(clockText(9), "0:09");
  assert.equal(clockText(5025), "1:23:45");
  assert.equal(clockText(-3), "0:00");
});

test("counting", () => {
  assert.equal(secondsText(8.2), "8 seconds");
  assert.equal(secondsText(0.4), "1 second");
  assert.equal(countText(1, "film"), "1 film");
  assert.equal(countText(0, "film"), "0 films");
});

test("file sizes", () => {
  assert.equal(bytesText(200 * 1024 * 1024), "200.0 MB");
  assert.equal(bytesText(10), "1 KB");
});

const NOW = new Date(2026, 11, 25, 0, 41).getTime();

test("days follow the calendar, not 24 hours", () => {
  assert.equal(daysAgo(new Date(2026, 11, 24, 23, 50).getTime(), NOW), 1);
  assert.equal(daysAgo(new Date(2026, 11, 25, 0, 2).getTime(), NOW), 0);
});

test("finds are grouped by day, then by week", () => {
  const on = (day: number, month = 11) => dayGroup(new Date(2026, month, day, 12).getTime(), NOW);
  assert.equal(on(25), "Today");
  assert.equal(on(24), "Yesterday");
  assert.equal(on(19), "This week");
  assert.equal(on(18), "Last week");
  assert.equal(on(1), "Earlier");
});

test("the time is written the way people there write it", () => {
  assert.match(timeText(new Date(2026, 11, 24, 14, 58).getTime(), "en-US"), /^2:58\sPM$/);
  assert.equal(timeText(new Date(2026, 11, 24, 14, 58).getTime(), "en-ZA"), "14:58");
});

test("when something was found", () => {
  assert.equal(whenText(NOW, NOW, "en-GB"), "Today, 00:41");
  assert.equal(whenText(new Date(2026, 11, 24, 21, 30).getTime(), NOW, "en-GB"), "Yesterday, 21:30");
  assert.equal(whenText(new Date(2026, 11, 18, 21, 30).getTime(), NOW, "en-GB"), "Fri 18 Dec");
});
