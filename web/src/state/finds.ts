// The films that clips turned out to be from: "Recently found" and the Library's History. Kept on this device.
import { isFilmId, type FilmId } from "../catalogue/films.ts";
import { readDevice, writeDevice } from "../lib/device.ts";
import type { Match } from "../lib/answer.ts";
import { createStore } from "../lib/store.ts";

const KEY = "sceneit.finds.v1";
const MOST = 60;

export interface Find {
  id: string;
  /** When it was found. */
  at: number;
  film: FilmId;
  startS: number | null;
}

function stored(): Find[] {
  const raw = readDevice(KEY);
  if (!Array.isArray(raw)) return [];
  return raw.filter((f) => f && typeof f.id === "string" && typeof f.at === "number" && isFilmId(f.film)) as Find[];
}

/** Newest first. */
export const finds = createStore<Find[]>(stored());
finds.subscribe(() => writeDevice(KEY, finds.get()));

export function addFind(match: Match): Find {
  const at = Date.now();
  const find: Find = { id: `${at.toString(36)}-${match.film}`, at, film: match.film, startS: match.startS };
  finds.set((was) => [find, ...was].slice(0, MOST));
  return find;
}

export function removeFind(id: string): void {
  finds.set((was) => was.filter((f) => f.id !== id));
}
