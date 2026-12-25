// Moves people around the app. Every screen is a layer that stays in place under the next one, so going back finds it
// as it was. This file decides which layers are there, runs the move between two of them, and keeps the browser's
// history in step; Stage.tsx draws the layers.
import { flushSync } from "react-dom";
import type { FilmId, TitleId } from "../catalogue/films.ts";
import { calm } from "../lib/motion.ts";
import { HOME, TABS, fromHash, pageKey, titleFor, toHash, topPage, type Moment, type Nav, type Page, type Tab } from "../lib/nav.ts";
import { createStore } from "../lib/store.ts";
import { came, gate, session } from "../state/session.ts";
import { aside, deeper, fade, grow, nearer, shrink, slide, type Move } from "./moves.ts";

export interface View {
  nav: Nav;
  /** The layer being left, while a move runs. */
  leaving: string | null;
  /** Pages that were closed but are still moving out of sight. */
  closing: Page[];
}

const YOU: Nav = { tab: "you", stack: [] };

/** The library needs an account, also when it is opened by its address. */
function allowed(nav: Nav): Nav {
  if (nav.tab !== "library" || session.get().person) return nav;
  gate.set({ to: "library" });
  return YOU;
}

interface Kept { i: number; nav: Nav }

function kept(): Kept | null {
  const state = window.history.state as Partial<Kept> | null;
  return state && typeof state.i === "number" && state.nav ? { i: state.i, nav: state.nav } : null;
}

const first = kept();
let index = first?.i ?? 0;
// Someone who followed a link from an email, or comes back from Google, goes on where their account is.
export const view = createStore<View>({ nav: came ? YOU : allowed(first?.nav ?? fromHash(window.location.hash)), leaving: null, closing: [] });
if (view.get().nav.tab !== "you") gate.set(null);

const layers = new Map<string, HTMLElement>();
/** Where each page was opened from: its small picture, and what was pressed. */
const origins = new Map<string, { pic: HTMLElement | null; pressed: HTMLElement | null }>();
let sky: HTMLElement | null = null;
/** Ends the move that is running, at once. */
let settle: (() => void) | null = null;

export function setLayer(id: string, el: HTMLElement | null): void {
  if (el) layers.set(id, el);
  else layers.delete(id);
}

/** The empty layer above the screens in which pictures fly. */
export function setSky(el: HTMLElement | null): void {
  sky = el;
}

/** Search happens on the Home screen, so it has no layer of its own. */
export function layerOf(nav: Nav): string {
  const page = topPage(nav);
  if (!page) return nav.tab;
  return page.k === "search" ? "home" : page.key;
}

function record(nav: Nav, how: "push" | "replace"): void {
  try {
    if (how === "push") window.history.pushState({ i: ++index, nav }, "", toHash(nav));
    else window.history.replaceState({ i: index, nav }, "", toHash(nav));
  } catch {
    // Some embedded pages may not touch the history. The app's own back button still works.
    index = 0;
  }
}

/** Chrome can bring back an old "hidden" for a part that starts to move just after its layer was shown. */
function keepAwake(steps: Move["steps"]): () => void {
  const parts = steps.map(([el]) => el).filter((el): el is HTMLElement => el instanceof HTMLElement && !el.style.visibility);
  parts.forEach((el) => { el.style.visibility = "inherit"; });
  return () => parts.forEach((el) => { el.style.visibility = ""; });
}

type Planned = (a: HTMLElement, b: HTMLElement) => Move;

function show(nav: Nav, plan: Planned | null, done?: () => void): void {
  settle?.();
  const was = view.get().nav;
  const [from, to] = [layerOf(was), layerOf(nav)];
  const closing = was.stack.filter((page) => !nav.stack.some((p) => p.key === page.key));
  const moving = from !== to && plan !== null;
  flushSync(() => view.set({ nav, leaving: moving ? from : null, closing: moving ? closing : [] }));
  const finish = () => {
    if (moving) view.set({ nav, leaving: null, closing: [] });
    closing.forEach((page) => origins.delete(page.key));
    done?.();
  };
  const [a, b] = [layers.get(from), layers.get(to)];
  if (!moving || !a || !b) {
    finish();
    return;
  }
  const move = calm() ? fade(a, b) : plan(a, b);
  const sleep = keepAwake(move.steps.filter(([el]) => el !== a && el !== b));
  const runs = move.steps.map(([el, frames, options]) => el.animate(frames, { fill: "both", ...options }));
  const length = Math.max(...move.steps.map(([, , o]) => Number(o.duration ?? 0) + (o.delay ?? 0)));
  const end = () => {
    window.clearTimeout(timer);
    settle = null;
    flushSync(finish);
    move.end?.();
    runs.forEach((run) => run.cancel());
    sleep();
  };
  const timer = window.setTimeout(end, length + 30);
  settle = end;
}

function smallPicture(pressed: HTMLElement | null): HTMLElement | null {
  if (!pressed) return null;
  if (pressed.matches("[data-pic]")) return pressed;
  return (pressed.closest("[data-row]") ?? pressed).querySelector<HTMLElement>("[data-pic]");
}

/** How a page comes in: from the side, out of the picture that was pressed, or up from below. */
function opening(page: Page): Planned {
  return (a, b) => {
    if (page.k === "playlist") return aside(a, b, false);
    return (sky && grow(a, b, origins.get(page.key)?.pic ?? null, sky)) || deeper(a, b);
  };
}

function closingOf(page: Page): Planned {
  return (a, b) => {
    if (page.k === "playlist") return aside(a, b, true);
    return (sky && shrink(a, b, origins.get(page.key)?.pic ?? null, sky)) || nearer(a, b);
  };
}

function openPage(page: Page, pressed: HTMLElement | null, base: Nav = view.get().nav): void {
  origins.set(page.key, { pic: smallPicture(pressed), pressed });
  const nav = { ...base, stack: [...base.stack, page] };
  record(nav, "push");
  show(nav, opening(page), focusPage);
}

/** Puts the keyboard, and whoever is read to, on the page that is open. */
export function focusPage(): void {
  layers.get(layerOf(view.get().nav))?.focus({ preventScroll: true });
}

/** Opens a film's page. `pressed` is what was tapped: the picture in it grows into the page. */
export function openFilm(film: FilmId, options: { moment?: Moment; from?: HTMLElement | null } = {}): void {
  openPage({ k: "film", key: pageKey(), film, ...(options.moment && { moment: options.moment }) }, options.from ?? null);
}

export function openNoMatch(thumb: string | null, from: HTMLElement | null): void {
  openPage({ k: "nomatch", key: pageKey(), thumb }, from);
}

export function openPlaylist(id: string, from: HTMLElement | null): void {
  openPage({ k: "playlist", key: pageKey(), id }, from);
}

/** The page that is open shows something else, as a new step in the history. It stays in place, so there is no move to run. */
function turn(page: Page): void {
  const { nav } = view.get();
  const next = { ...nav, stack: [...nav.stack.slice(0, -1), page] };
  record(next, "push");
  show(next, null);
}

/** Opens the search on Home. From a page about a clip that wasn't found, that page is done with. */
export function openSearch(q = ""): void {
  const { nav } = view.get();
  const page = topPage(nav);
  if (page?.k === "search") turn({ k: "search", key: page.key, q });
  else openPage({ k: "search", key: pageKey(), q }, null, page?.k === "nomatch" ? HOME : nav);
}

/** What was typed goes into the address, without a new step in the history for every letter. */
export function keepQuery(q: string): void {
  const { nav, ...rest } = view.get();
  const page = topPage(nav);
  if (page?.k !== "search") return;
  const next = { ...nav, stack: [...nav.stack.slice(0, -1), { ...page, q }] };
  view.set({ ...rest, nav: next });
  record(next, "replace");
}

/** Opens a picture on the globe. */
export function openStill(still: number): void {
  const page = topPage(view.get().nav);
  if (page?.k === "search") turn({ ...page, still });
}

/** Goes to a place the browser's history names. Which way it moves follows from where people are now. */
function travel(next: Nav): void {
  const was = view.get().nav;
  const [page, coming] = [topPage(was), topPage(next)];
  const way = Math.sign(TABS.indexOf(next.tab) - TABS.indexOf(was.tab));
  if (way) {
    show(next, (a, b) => slide(a, b, way));
  } else if (page && next.stack.length < was.stack.length) {
    const pressed = origins.get(page.key)?.pressed;
    show(next, closingOf(page), () => pressed?.isConnected && pressed.focus({ preventScroll: true }));
  } else {
    show(next, coming ? opening(coming) : nearer);
  }
}

export function back(): void {
  const { nav } = view.get();
  if (index > 0) {
    window.history.back();
    return;
  }
  const next = nav.stack.length > 0 ? { ...nav, stack: nav.stack.slice(0, -1) } : HOME;
  record(next, "replace");
  travel(next);
}

export function openTab(tab: Tab): void {
  const was = view.get().nav;
  const wanted = allowed({ tab, stack: [] });
  if (wanted.tab !== "you") gate.set(null);
  if (wanted.tab === was.tab && was.stack.length === 0) {
    toTop(was.tab);
    return;
  }
  record(wanted, "push");
  travel(wanted);
}

/** Tapping the tab you are on takes its page back to the top. */
function toTop(tab: Tab): void {
  layers.get(tab)?.querySelectorAll(".scroll").forEach((el) => el.scrollTo({ top: 0, behavior: calm() ? "auto" : "smooth" }));
}

/** A scan always starts from Home, with nothing on top. */
export function clearStack(): void {
  const was = view.get().nav;
  if (was.tab === "home" && was.stack.length === 0) return;
  record(HOME, "push");
  show(HOME, layerOf(was) === "home" ? null : nearer);
}

// ---- accounts: anything that needs one leads to the third tab, and from there back to where it was asked for

export function askToSignIn(film: TitleId): void {
  gate.set({ to: "film", film, from: view.get().nav });
  if (layerOf(view.get().nav) === "you") return;
  record(YOU, "push");
  show(YOU, (a, b) => slide(a, b, 1));
}

/** The move to make once the browser has gone back past the sign-in page. */
let returning: ((nav: Nav) => void) | null = null;

/** Back to where an account was asked for, leaving no sign-in page behind in the history. `pic` is the picture of the
    film on that page. */
export function leaveDoor(pic: HTMLElement | null): void {
  const reason = gate.get();
  gate.set(null);
  if (reason?.to === "library") {
    const shelf: Nav = { tab: "library", stack: [] };
    record(shelf, "replace");
    travel(shelf);
  }
  if (reason?.to !== "film") return;
  const go = (nav: Nav) => show(nav, (a, b) => (sky && grow(a, b, pic, sky)) || slide(a, b, -1));
  if (index > 0) {
    returning = go;
    window.history.back();
  } else {
    record(reason.from, "replace");
    go(reason.from);
  }
}

/** Someone signed out: the library's pages in the history are no longer theirs to see. */
export function onSignedOut(): void {
  record(YOU, "replace");
}

// Signed out somewhere else, or the account is gone: the library can't stay open.
session.subscribe(() => {
  const { nav } = view.get();
  if (session.get().person || nav.tab !== "library") return;
  const door = allowed(nav);
  record(door, "replace");
  travel(door);
});

// ---- the browser's own back button

/** What lies over the screens now, the last one on top, and how to close it. */
const covers: (() => void)[] = [];
/** The browser is on its way back to the page that lies under a cover. */
let staying = false;

/** Going back closes this first, and the page under it stays. Returns what to call when it closes by itself. */
export function cover(close: () => void): () => void {
  covers.push(close);
  return () => { covers.splice(covers.indexOf(close), 1); };
}

window.addEventListener("popstate", () => {
  if (staying) {
    staying = false;
    return;
  }
  const to = kept();
  const steps = to ? index - to.i : 0;
  const close = returning ? undefined : covers.at(-1);
  close?.();
  if (close && steps > 0) {
    staying = true;
    window.history.go(steps);
    return;
  }
  // A place without a number is new: somebody changed the address by hand.
  index = to?.i ?? index + 1;
  const nav = allowed(to?.nav ?? fromHash(window.location.hash));
  if (!to) record(nav, "replace");
  if (nav.tab !== "you") gate.set(null);
  const go = returning ?? travel;
  returning = null;
  go(nav);
});
record(view.get().nav, "replace");

const nameTab = () => { document.title = titleFor(view.get().nav); };
view.subscribe(nameTab);
nameTab();
