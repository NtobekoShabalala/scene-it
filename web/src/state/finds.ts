// The films that clips turned out to be from: "Recently found" and the Library's History. Where they are kept is up to
// keeping.ts.
import type { Match } from "../lib/answer.ts";
import { MOST_FINDS, type Find } from "../lib/finds.ts";
import { createStore } from "../lib/store.ts";

/** Newest first. */
export const finds = createStore<Find[]>([]);

export function addFind(match: Match): Find {
  const at = Date.now();
  const find: Find = { id: `${at.toString(36)}-${match.film}`, at, film: match.film, startS: match.startS };
  finds.set((was) => [find, ...was].slice(0, MOST_FINDS));
  return find;
}

export function removeFind(id: string): void {
  finds.set((was) => was.filter((f) => f.id !== id));
}
