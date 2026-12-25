// What a person saved, and the playlists they sorted it into. A playlist made from a filter keeps that filter as its
// rule and fills itself with matching films as they are saved. Pure; tested in library.test.ts.
import { TITLES, isTitleId, titleOf, type Title, type TitleId } from "../catalogue/films.ts";

export const LENGTHS = [
  { name: "Under 10 min", from: 0, below: 10 },
  { name: "10 to 20 min", from: 10, below: 20 },
  { name: "Over 20 min", from: 20, below: Infinity },
] as const;

export interface Rule {
  genre?: string;
  director?: string;
  /** The name of one of LENGTHS. */
  length?: string;
}

export interface Playlist {
  id: string;
  name: string;
  /** Put in by hand. */
  films: TitleId[];
  rule?: Rule;
  /** Whether the rule is adding films right now. */
  auto: boolean;
  /** Films the rule would add, but that were taken out by hand. */
  without: TitleId[];
}

export interface Library {
  /** The Watchlist: each saved film and when it was saved. */
  saved: Partial<Record<TitleId, number>>;
  /** Newest first. */
  playlists: Playlist[];
}

export const EMPTY_LIBRARY: Library = { saved: {}, playlists: [] };
export const PLAYLIST_NAME_MAX = 40;

export function fits(title: Title, rule: Rule): boolean {
  if (rule.genre && !title.genres.includes(rule.genre)) return false;
  if (rule.director && !title.directors.includes(rule.director)) return false;
  if (rule.length) {
    const band = LENGTHS.find((l) => l.name === rule.length);
    if (!band || title.minutes === null || title.minutes < band.from || title.minutes >= band.below) return false;
  }
  return true;
}

export function ruleName(rule: Rule): string {
  return [rule.genre, rule.director, rule.length].filter(Boolean).join(", ");
}

/** The director a playlist is for, when it is for one. */
export function directorOf(playlist: Playlist): string | null {
  const rule = playlist.rule;
  return rule?.director && !rule.genre && !rule.length ? rule.director : null;
}

export function isSaved(library: Library, film: TitleId): boolean {
  return library.saved[film] !== undefined;
}

/** Saved films, the last one first. */
export function savedFilms(library: Library): TitleId[] {
  return TITLES.map((t) => t.id)
    .filter((id) => isSaved(library, id))
    .sort((a, b) => (library.saved[b] ?? 0) - (library.saved[a] ?? 0));
}

function filledIn(playlist: Playlist, film: TitleId): boolean {
  return playlist.auto && playlist.rule !== undefined && !playlist.without.includes(film) && fits(titleOf(film), playlist.rule);
}

export function filmsIn(library: Library, playlist: Playlist): TitleId[] {
  return savedFilms(library).filter((film) => playlist.films.includes(film) || filledIn(playlist, film));
}

/** Whether a film is there because of the rule, not because someone put it there. */
export function addedByRule(playlist: Playlist, film: TitleId): boolean {
  return filledIn(playlist, film) && !playlist.films.includes(film);
}

export function save(library: Library, film: TitleId, at: number): Library {
  return isSaved(library, film) ? library : { ...library, saved: { ...library.saved, [film]: at } };
}

/** Taking a film out of the Watchlist takes it out of every playlist too. */
export function unsave(library: Library, film: TitleId): Library {
  const { [film]: _gone, ...saved } = library.saved;
  return { saved, playlists: library.playlists.map((p) => ({ ...p, films: p.films.filter((f) => f !== film) })) };
}

function change(library: Library, id: string, next: (playlist: Playlist) => Playlist): Library {
  return { ...library, playlists: library.playlists.map((p) => (p.id === id ? next(p) : p)) };
}

/** Puts a film in a playlist, saving it first if need be, or takes it out. */
export function toggleIn(library: Library, id: string, film: TitleId, at: number): Library {
  const kept = save(library, film, at);
  return change(kept, id, (p) => {
    const isIn = filmsIn(kept, p).includes(film);
    const without = p.without.filter((f) => f !== film);
    return isIn
      ? { ...p, films: p.films.filter((f) => f !== film), without: p.rule ? [...without, film] : without }
      : { ...p, films: [...p.films, film], without };
  });
}

export function addPlaylist(library: Library, playlist: { id: string; name: string; films?: TitleId[]; rule?: Rule }): Library {
  const made: Playlist = { films: [], without: [], auto: playlist.rule !== undefined, ...playlist };
  return { ...library, playlists: [made, ...library.playlists] };
}

export function removePlaylist(library: Library, id: string): Library {
  return { ...library, playlists: library.playlists.filter((p) => p.id !== id) };
}

/** Turning the rule off keeps the films it had added. */
export function setAuto(library: Library, id: string, auto: boolean): Library {
  return change(library, id, (p) => ({ ...p, auto, films: auto ? p.films : filmsIn(library, p) }));
}

/** "Saved to Watchlist", or to the playlists it is in. */
export function whereSaved(library: Library, film: TitleId): string {
  const lists = library.playlists.filter((p) => filmsIn(library, p).includes(film));
  if (lists.length === 0) return "Saved to Watchlist";
  return `Saved to ${lists.length === 1 ? lists[0].name : `${lists.length} playlists`}`;
}

/** The picture on each playlist, a different one for each where that is possible. */
export function coversOf(library: Library): Map<string, TitleId | null> {
  const used = new Set<TitleId>();
  return new Map(library.playlists.map((p) => {
    const films = filmsIn(library, p);
    const cover = films.find((f) => !used.has(f)) ?? films[0] ?? null;
    if (cover) used.add(cover);
    return [p.id, cover];
  }));
}

/** Total length, or null when one of them has no known length. */
export function minutesIn(films: TitleId[]): number | null {
  const lengths = films.map((f) => titleOf(f).minutes);
  return lengths.length > 0 && lengths.every((m) => m !== null) ? lengths.reduce<number>((a, m) => a + (m ?? 0), 0) : null;
}

/** A rule is one to three words; anything else in it is not one of this app's. */
function toRule(raw: unknown): Rule | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const { genre, director, length } = raw as Record<string, unknown>;
  const rule = Object.fromEntries(Object.entries({ genre, director, length }).filter(([, word]) => typeof word === "string")) as Rule;
  return Object.keys(rule).length > 0 ? rule : undefined;
}

/** Reads a stored library back, leaving out whatever this version doesn't know. */
export function toLibrary(raw: unknown): Library {
  if (!raw || typeof raw !== "object") return EMPTY_LIBRARY;
  const { saved, playlists } = raw as { saved?: unknown; playlists?: unknown };
  const known = (list: unknown): TitleId[] => (Array.isArray(list) ? list.filter((f): f is TitleId => typeof f === "string" && isTitleId(f)) : []);
  return {
    saved: Object.fromEntries(Object.entries(saved && typeof saved === "object" ? saved : {}).filter(([id, at]) => isTitleId(id) && typeof at === "number")),
    playlists: (Array.isArray(playlists) ? playlists : [])
      .filter((p) => p && typeof p.id === "string" && typeof p.name === "string")
      .map((p) => {
        const rule = toRule(p.rule);
        return { id: p.id, name: p.name, films: known(p.films), without: known(p.without), auto: p.auto === true, ...(rule && { rule }) };
      }),
  };
}
