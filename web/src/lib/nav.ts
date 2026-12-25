// Where someone is in the app: one of three tabs, with any number of pages open on top of it. The address after the #
// says the same, so a page can be opened directly and the browser's back button works. Pure; tested in nav.test.ts.
import { isFilmId, titleOf, type FilmId } from "../catalogue/films.ts";

export type Tab = "home" | "library" | "you";
export const TABS: Tab[] = ["home", "library", "you"];

/** What is known about the clip that led to a film. */
export interface Moment {
  /** Seconds into the film; null when the clip cuts between scenes. */
  startS: number | null;
  /** The find in the History that it belongs to. */
  find?: string;
}

export type Page =
  | { k: "film"; key: string; film: FilmId; moment?: Moment }
  | { k: "nomatch"; key: string; thumb?: string | null }
  /** `still`: the picture on the globe that is open, by its number in STILLS. */
  | { k: "search"; key: string; q: string; still?: number }
  | { k: "playlist"; key: string; id: string };

export interface Nav {
  tab: Tab;
  stack: Page[];
}

export const HOME: Nav = { tab: "home", stack: [] };

let made = 0;
/** A name for one opened page, so the same film can be open twice. */
export function pageKey(): string {
  return `${Date.now().toString(36)}-${made++}`;
}

export function topPage(nav: Nav): Page | null {
  return nav.stack[nav.stack.length - 1] ?? null;
}

const TAB_PATH: Record<Tab, string> = { home: "#/", library: "#/library", you: "#/you" };

export function toHash(nav: Nav): string {
  const page = topPage(nav);
  if (!page) return TAB_PATH[nav.tab];
  switch (page.k) {
    case "film": {
      const at = page.moment === undefined ? "" : page.moment.startS === null ? "?scenes" : `?at=${Math.floor(page.moment.startS)}`;
      return `#/film/${page.film}${at}`;
    }
    case "nomatch":
      return "#/no-match";
    case "search":
      return page.q ? `#/search?q=${encodeURIComponent(page.q)}` : "#/search";
    case "playlist":
      return `#/library/${encodeURIComponent(page.id)}`;
  }
}

const TAB_TITLE: Record<Tab, string | null> = { home: null, library: "Library", you: "Account" };

/** Home's title is what search engines show, so it says what SceneIt does. index.html starts with the same one. */
const HOME_TITLE = "SceneIt | Find the film a clip is from";

/** What the browser's tab and its history call this place. */
export function titleFor(nav: Nav): string {
  const page = topPage(nav);
  const names = { search: () => "Search", nomatch: () => "No match", playlist: () => "Playlist" };
  const name = !page ? TAB_TITLE[nav.tab] : page.k === "film" ? titleOf(page.film).title : names[page.k]();
  return name ? `${name} | SceneIt` : HOME_TITLE;
}

/** An address someone typed can hold a broken % code. */
function decoded(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}

export function fromHash(hash: string): Nav {
  const [path, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [first = "", second = ""] = path.split("/");
  const params = new URLSearchParams(query);
  const open = (tab: Tab, page: Page): Nav => ({ tab, stack: [page] });
  if (first === "film" && isFilmId(second)) {
    const at = Number(params.get("at"));
    const moment: Moment | undefined = params.has("scenes") ? { startS: null } : params.has("at") && at >= 0 ? { startS: at } : undefined;
    return open("home", { k: "film", key: pageKey(), film: second, ...(moment && { moment }) });
  }
  if (first === "search") return open("home", { k: "search", key: pageKey(), q: params.get("q") ?? "" });
  if (first === "library") return second ? open("library", { k: "playlist", key: pageKey(), id: decoded(second) }) : { tab: "library", stack: [] };
  if (first === "you") return { tab: "you", stack: [] };
  return HOME;
}
