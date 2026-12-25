// Everything an account keeps, and how two devices' changes to it become one. Pure; tested in kept.test.ts.
import type { TitleId } from "../catalogue/films.ts";
import { joinFinds, toFinds, type Find } from "./finds.ts";
import { EMPTY_LIBRARY, toLibrary, type Library, type Playlist } from "./library.ts";

export interface Kept {
  library: Library;
  finds: Find[];
}

export const EMPTY_KEPT: Kept = { library: EMPTY_LIBRARY, finds: [] };

/** Reads it back from the device or the account, leaving out whatever this version doesn't know. */
export function toKept(raw: unknown): Kept {
  const { library, finds } = (raw && typeof raw === "object" ? raw : {}) as { library?: unknown; finds?: unknown };
  // Before there was a history in it, the library was all there was.
  return { library: toLibrary(library ?? raw), finds: toFinds(finds) };
}

/** Whether two of anything hold the same. A database gives the parts of an object back in an order of its own. */
export function alike(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b)) return false;
  const [x, y] = [a as Record<string, unknown>, b as Record<string, unknown>];
  return [...new Set([...Object.keys(x), ...Object.keys(y)])].every((key) => alike(x[key], y[key]));
}

/** What was changed here wins; what wasn't follows the other place. */
const newer = <T>(base: T, mine: T, theirs: T): T => (alike(base, mine) ? theirs : mine);

/** What either place put in is in it, and what either took out is not. */
function mergeList<T>(base: T[], mine: T[], theirs: T[]): T[] {
  return [...new Set([...theirs, ...mine])].filter((one) => !base.includes(one) || (mine.includes(one) && theirs.includes(one)));
}

function mergePlaylist(base: Playlist, mine: Playlist, theirs: Playlist): Playlist {
  const rule = newer(base.rule, mine.rule, theirs.rule);
  return {
    id: base.id,
    name: newer(base.name, mine.name, theirs.name),
    films: mergeList(base.films, mine.films, theirs.films),
    without: mergeList(base.without, mine.without, theirs.without),
    auto: newer(base.auto, mine.auto, theirs.auto),
    ...(rule && { rule }),
  };
}

/** Things with a name, changed in two places since they were last the same. `join` makes one out of three. */
function mergeNamed<T>(base: Map<string, T>, mine: Map<string, T>, theirs: Map<string, T>, join: (base: T, mine: T, theirs: T) => T = newer): Map<string, T> {
  const next = new Map<string, T>();
  for (const [name, value] of mine) if (!base.has(name) && !theirs.has(name)) next.set(name, value);
  for (const [name, value] of theirs) {
    const [was, is] = [base.get(name), mine.get(name)];
    if (is !== undefined) next.set(name, was === undefined ? is : join(was, is, value));
    else if (was === undefined) next.set(name, value);
    // Otherwise it was taken out here.
  }
  // Changed here and taken out there: losing what someone just did would be worse.
  for (const [name, value] of mine) if (base.has(name) && !theirs.has(name) && !alike(base.get(name), value)) next.set(name, value);
  return next;
}

const savedIn = (library: Library) => new Map(Object.entries(library.saved) as [TitleId, number][]);
const playlistsIn = (library: Library) => new Map(library.playlists.map((p): [string, Playlist] => [p.id, p]));
const findsIn = (finds: Find[]) => new Map(finds.map((f): [string, Find] => [f.id, f]));

/** `base` is what this device and the account last had in common. */
export function merge(base: Kept, mine: Kept, theirs: Kept): Kept {
  const saved = mergeNamed(savedIn(base.library), savedIn(mine.library), savedIn(theirs.library));
  const playlists = mergeNamed(playlistsIn(base.library), playlistsIn(mine.library), playlistsIn(theirs.library), mergePlaylist);
  const finds = mergeNamed(findsIn(base.finds), findsIn(mine.finds), findsIn(theirs.finds));
  return {
    library: { saved: Object.fromEntries(saved), playlists: [...playlists.values()] },
    finds: joinFinds([...finds.values()], []),
  };
}
