// Keeps the library and the history: always on this device, and in the account of whoever is signed in. The device has its
// own copy, so nothing here can lose a change: what can't be saved online now is tried again later. When two devices
// changed something, both changes stay (lib/kept.ts).
import { Overtaken, type Drawer } from "../account/accounts.ts";
import { TITLES } from "../catalogue/films.ts";
import { readDevice, writeDevice } from "../lib/device.ts";
import { joinFinds, toFinds } from "../lib/finds.ts";
import { EMPTY_KEPT, alike, merge, toKept, type Kept } from "../lib/kept.ts";
import { createStore } from "../lib/store.ts";
import { finds } from "./finds.ts";
import { library } from "./library.ts";

/** "opening": what the account holds isn't known yet. "waiting": the last changes are only on this device. */
export const keeping = createStore<"opening" | "saved" | "waiting">("saved");

/** What was found while nobody was signed in. It joins the history of whoever signs in next. */
const LOOSE_KEY = "sceneit.finds.v1";
/** This device's copy of the account. There is one, so whoever signs in next doesn't find somebody else's. */
const ACCOUNT_KEY = "sceneit.kept.v1";
/** Changes that never reached their account, because somebody else signed in here first. They wait for their owner. */
const BEHIND_KEY = "sceneit.behind.v1";
const previewKey = (owner: string) => `sceneit.library.v1.${owner}`;

/** Changes made in one go are saved together. */
const PAUSE_MS = 1_200;
const RETRY_MS = 20_000;
/** Coming back to the app after this long looks for what other devices changed. */
const FRESH_MS = 30_000;
/** Each time another device was faster, it starts over with that device's changes in it. */
const MOST_TRIES = 5;

interface Copy {
  owner: string;
  kept: Kept;
  /** What this device and the account last had in common, and which version that was. 0 is nothing yet. */
  base: Kept;
  version: number;
}

interface Open extends Omit<Copy, "kept"> {
  drawer: Drawer | null;
  /** When the account was last looked at. */
  seenAt: number;
  /** The account was written by a newer copy of this app, which knows films this one would drop. */
  newer: boolean;
}

let open: Open | null = null;
/** The stores are being filled from here, so nobody changed anything. */
let filling = false;
let timer: ReturnType<typeof setTimeout> | undefined;
let running: Promise<boolean> | null = null;

const now = (): Kept => ({ library: library.get(), finds: finds.get() });

function fill(kept: Kept): void {
  filling = true;
  library.set(kept.library);
  finds.set(kept.finds);
  filling = false;
}

function keepHere(): void {
  if (!open) writeDevice(LOOSE_KEY, finds.get());
  else if (open.drawer) writeDevice(ACCOUNT_KEY, { owner: open.owner, kept: now(), base: open.base, version: open.version } satisfies Copy);
  else writeDevice(previewKey(open.owner), now());
}

function copyOf(owner: string, drawer: Drawer | null): Copy {
  if (!drawer) return { owner, kept: toKept(readDevice(previewKey(owner))), base: EMPTY_KEPT, version: 0 };
  return [ACCOUNT_KEY, BEHIND_KEY].map(readCopy).find((copy) => copy?.owner === owner) ?? { owner, kept: EMPTY_KEPT, base: EMPTY_KEPT, version: 0 };
}

function readCopy(key: string): Copy | null {
  const raw = readDevice(key) as Partial<Copy> | null;
  if (!raw || typeof raw.owner !== "string" || typeof raw.version !== "number") return null;
  return { owner: raw.owner, kept: toKept(raw.kept), base: toKept(raw.base), version: raw.version };
}

/** The copy on this device is about to be somebody else's. */
function makeRoomFor(owner: string): void {
  const last = readCopy(ACCOUNT_KEY);
  if (last && last.owner !== owner && !alike(last.kept, last.base)) writeDevice(BEHIND_KEY, last);
  else if (readCopy(BEHIND_KEY)?.owner === owner) writeDevice(BEHIND_KEY, null);
}

const inA = (ms: number) => {
  clearTimeout(timer);
  timer = setTimeout(() => void settle(), ms);
};

/** Opens what someone keeps, or puts it away when nobody is signed in. */
export function openFor(owner: string | null, drawer: Drawer | null): void {
  if (owner === (open?.owner ?? null)) return;
  clearTimeout(timer);
  const loose = toFinds(readDevice(LOOSE_KEY));
  if (owner === null) {
    open = null;
    fill({ ...EMPTY_KEPT, finds: loose });
    keeping.set("saved");
    return;
  }
  const { kept, base, version } = copyOf(owner, drawer);
  open = { owner, drawer, base, version, seenAt: 0, newer: false };
  fill({ ...kept, finds: joinFinds(kept.finds, loose) });
  writeDevice(LOOSE_KEY, null);
  if (drawer) makeRoomFor(owner);
  keepHere();
  keeping.set(drawer && version === 0 ? "opening" : "saved");
  void settle();
}

/** Deletes what this device holds of someone. */
export function forget(owner: string): void {
  if (open?.owner === owner) openFor(null, null);
  writeDevice(previewKey(owner), null);
  writeDevice(ACCOUNT_KEY, null);
  if (readCopy(BEHIND_KEY)?.owner === owner) writeDevice(BEHIND_KEY, null);
}

/** Brings what other devices changed together with what was changed here. */
async function look(at: Open, drawer: Drawer): Promise<void> {
  const got = await drawer.load(at.owner);
  if (open !== at) return;
  const theirs = got ? toKept(got.data) : EMPTY_KEPT;
  // Nothing there although something was: what is here is all that is left of it.
  const next = merge(got ? at.base : EMPTY_KEPT, now(), theirs);
  at.newer = Number((got?.data as { titles?: unknown } | undefined)?.titles ?? 0) > TITLES.length;
  at.base = theirs;
  at.version = got?.version ?? 0;
  at.seenAt = Date.now();
  if (!alike(next, now())) fill(next);
  keepHere();
}

async function work(): Promise<boolean> {
  const at = open;
  if (!at?.drawer) return true;
  try {
    for (let tries = 0; tries < MOST_TRIES; tries++) {
      if (at.seenAt === 0) await look(at, at.drawer);
      if (open !== at) return true;
      const kept = now();
      if (alike(kept, at.base)) {
        keeping.set("saved");
        return true;
      }
      if (at.newer) break;
      try {
        const version = await at.drawer.store(at.owner, { titles: TITLES.length, ...kept }, at.version);
        if (open !== at) return true;
        at.version = version;
        at.base = kept;
        keepHere();
      } catch (thrown) {
        if (!(thrown instanceof Overtaken)) throw thrown;
        at.seenAt = 0;
      }
    }
  } catch {
    // It can't be reached, or it says no. Either way the copy on this device is safe.
  }
  if (open === at) {
    keeping.set("waiting");
    inA(RETRY_MS);
  }
  return false;
}

async function workForWhoeverIsHere(): Promise<boolean> {
  for (;;) {
    const at = open;
    const done = await work();
    // Someone else signed in while this was on its way.
    if (open === at) return done;
  }
}

/** Saves what is waiting. True once the account holds everything. */
export function settle(): Promise<boolean> {
  clearTimeout(timer);
  running ??= workForWhoeverIsHere().finally(() => { running = null; });
  return running;
}

function changed(): void {
  if (filling) return;
  keepHere();
  if (open?.drawer) inA(PAUSE_MS);
}
library.subscribe(changed);
finds.subscribe(changed);
fill({ ...EMPTY_KEPT, finds: toFinds(readDevice(LOOSE_KEY)) });

/** Saves at once when the app is left, and looks again when someone comes back to it. */
export function keepWatching(): void {
  window.addEventListener("online", () => void settle());
  document.addEventListener("visibilitychange", () => {
    if (!open?.drawer) return;
    if (document.visibilityState === "visible" && Date.now() - open.seenAt > FRESH_MS) open.seenAt = 0;
    void settle();
  });
}
