// Opens the built app in a real browser, the way a visitor does. The *.flow.ts files beside this one use it.
// Nothing here leaves this computer: the matcher's answers are written below, and every other address is refused.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { after, before, describe, test } from "node:test";
import type { Browser, BrowserType, Locator, Page } from "playwright";
import { preview, type PreviewServer } from "vite";
import type { MatcherError } from "../src/api/types.ts";
import { SAMPLES } from "../src/catalogue/samples.ts";

/** Where `npm run flows` puts the app it builds for these tests. */
const BUILT = "node_modules/.flows";
const MATCHER = "https://matcher.test";
const WAIT_MS = 12_000;

const phone = (width: number, height: number) => ({ viewport: { width, height }, isMobile: true, hasTouch: true });
export const SIZES = {
  phone: phone(390, 844),
  "small phone": phone(320, 568),
  computer: { viewport: { width: 1280, height: 800 } },
};
export type Size = keyof typeof SIZES;
export const EVERY_SIZE = Object.keys(SIZES) as Size[];

function findChromium(): BrowserType | null {
  try {
    return createRequire(import.meta.url)("playwright").chromium;
  } catch {
    return null;
  }
}

const chromium = findChromium();
const MISSING = "Playwright isn't installed. Install it with: npm install --save-dev playwright && npx playwright install chromium";

export class Visitor {
  readonly page: Page;
  readonly errors: string[] = [];
  /** How many clips the app sent to the matcher. */
  sent = 0;
  private answer: string = "";

  constructor(page: Page) {
    this.page = page;
    page.setDefaultTimeout(WAIT_MS);
    page.on("pageerror", (error) => this.errors.push(String(error)));
    page.on("console", (message) => {
      // What the tests refuse to load is reported, too. That is their own doing.
      if (message.type() === "error" && !message.text().startsWith("Failed to load resource")) this.errors.push(message.text());
    });
  }

  async arrive(home: string): Promise<void> {
    await this.page.route((url) => url.origin !== new URL(home).origin, (route) => route.abort());
    await this.page.route(`${MATCHER}/query`, (route) => {
      this.sent++;
      return route.fulfill({ contentType: "text/event-stream", headers: { "access-control-allow-origin": "*" }, body: this.answer });
    });
    await this.page.goto(home);
    await this.sees("Tap to scan");
  }

  /** From now on the matcher finds this film, or nothing. */
  matcherFinds(film: string | null, startS: number | null = null): void {
    const fused = { film_id: film, start_s: startS, speed: 1, branch: film ? "agree" : "none", accepted: film !== null, several_scenes: false };
    this.answer = 'event: stage\ndata: {"stage":"reading","elapsed_ms":0}\n\n' + `event: answer\ndata: ${JSON.stringify({ fused })}\n\n`;
  }

  matcherRefuses(code: MatcherError["code"]): void {
    this.answer = `event: error\ndata: ${JSON.stringify({ error: { code, message: "" } })}\n\n`;
  }

  /** A button that can be used now: what waits beside or under the open page is switched off with `inert`. */
  button(name: string | RegExp): Locator {
    return this.page.getByRole("button", { name, exact: true }).and(this.page.locator(":not([inert] *)")).first();
  }

  async press(name: string | RegExp): Promise<void> {
    await this.button(name).click();
  }

  async tab(name: string): Promise<void> {
    await this.page.getByRole("navigation", { name: "Main" }).getByRole("button", { name, exact: true }).click();
  }

  /** Waits until these words are on the screen. */
  async sees(words: string | RegExp): Promise<void> {
    await this.page.getByText(words, { exact: typeof words === "string" }).filter({ visible: true }).first().waitFor();
  }

  async reads(title: string): Promise<void> {
    await this.page.getByRole("heading", { name: title, exact: true }).first().waitFor();
  }

  async write(label: string, words: string): Promise<void> {
    await this.page.getByLabel(label, { exact: true }).filter({ visible: true }).first().fill(words);
  }

  async choose(clip: { name: string; mimeType: string; buffer: Buffer }): Promise<void> {
    await this.page.locator('input[type="file"]').setInputFiles(clip);
  }

  async trySample(id: string): Promise<void> {
    const number = SAMPLES.findIndex((sample) => sample.id === id) + 1;
    await this.press(new RegExp(`^Try sample clip ${number}:`));
  }

  /** Makes an account, beginning at the form for it. The accounts of this build take any six digits. */
  async joins(name: string, email: string): Promise<void> {
    await this.write("First name", name);
    await this.write("Email", email);
    await this.write("Password", "a long password");
    await this.sendForm("Create account");
    await this.reads("Check your email");
    await this.typeCode("123456");
  }

  /** Presses the button that sends a form off. A form can have others with the same words. */
  async sendForm(name: string): Promise<void> {
    await this.page.locator('button[type="submit"]').and(this.page.getByRole("button", { name, exact: true })).click();
  }

  async typeCode(digits: string): Promise<void> {
    await this.page.locator('input[autocomplete="one-time-code"]').pressSequentially(digits);
  }

  /** How far the page can be pushed sideways, which it never should. */
  async sideways(): Promise<number> {
    return this.page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  }
}

/** A clip as far as a browser can tell: silence of this length, under a video's name. It is enough, as nobody looks at it. */
export function clipOf(seconds: number) {
  const RATE = 8000;
  const HEAD = 44;
  const buffer = Buffer.alloc(HEAD + seconds * RATE, 128);
  buffer.write("RIFF", 0);
  buffer.writeUInt32LE(buffer.length - 8, 4);
  buffer.write("WAVEfmt ", 8);
  buffer.writeUInt32LE(16, 16);
  [1, 1].forEach((value, i) => buffer.writeUInt16LE(value, 20 + 2 * i));
  [RATE, RATE].forEach((value, i) => buffer.writeUInt32LE(value, 24 + 4 * i));
  [1, 8].forEach((value, i) => buffer.writeUInt16LE(value, 32 + 2 * i));
  buffer.write("data", 36);
  buffer.writeUInt32LE(buffer.length - HEAD, 40);
  return { name: "clip.mp4", mimeType: "video/mp4", buffer };
}

type Flow = (visitor: Visitor) => Promise<void>;

/** Runs these flows, each with a new visitor who was never here before, once for every size. */
export function flows(about: string, list: Record<string, Flow | { sizes: Size[]; flow: Flow }>): void {
  describe(about, { skip: chromium ? false : MISSING, concurrency: 6 }, () => {
    let site: PreviewServer;
    let browser: Browser;
    before(async () => {
      site = await preview({ mode: "flows", logLevel: "error", build: { outDir: BUILT }, preview: { port: 0, strictPort: false } });
      browser = await chromium!.launch();
    });
    after(async () => {
      await browser?.close();
      await site?.close();
    });
    for (const [name, entry] of Object.entries(list)) {
      const { sizes, flow } = typeof entry === "function" ? { sizes: EVERY_SIZE, flow: entry } : entry;
      for (const size of sizes) {
        test(`${name} (${size})`, async () => {
          const context = await browser.newContext({ ...SIZES[size], serviceWorkers: "block" });
          try {
            const visitor = new Visitor(await context.newPage());
            await visitor.arrive(site.resolvedUrls!.local[0]);
            await flow(visitor);
            assert.equal(await visitor.sideways(), 0, "the page can be pushed sideways");
            assert.deepEqual(visitor.errors, []);
          } finally {
            await context.close();
          }
        });
      }
    }
  });
}
