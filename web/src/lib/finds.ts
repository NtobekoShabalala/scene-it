// The films that clips turned out to be from, newest first. Pure; tested in kept.test.ts.
import { isFilmId, type FilmId } from "../catalogue/films.ts";

export interface Find {
  id: string;
  /** When it was found. */
  at: number;
  film: FilmId;
  startS: number | null;
}

/** Older finds make room for new ones. */
export const MOST_FINDS = 60;

/** Reads stored finds back, leaving out whatever this version doesn't know. */
export function toFinds(raw: unknown): Find[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((f) => f && typeof f.id === "string" && typeof f.at === "number" && isFilmId(f.film))
    .map((f) => ({ id: f.id, at: f.at, film: f.film, startS: typeof f.startS === "number" ? f.startS : null }));
}

/** Two lists of finds as one, each find once. */
export function joinFinds(a: Find[], b: Find[]): Find[] {
  const all = new Map([...b, ...a].map((find) => [find.id, find]));
  return [...all.values()].sort((x, y) => y.at - x.at).slice(0, MOST_FINDS);
}
