// What someone keeps coming back to, in one plain sentence. It follows the films they saved. Pure; tested in taste.test.ts.
import { WATCH_NEXT, titleOf, type Title, type TitleId } from "../catalogue/films.ts";

/** Saved films before that sentence means anything. */
export const ENOUGH = 5;
/** Below this, "short films" is a fair thing to say about someone's average. */
const SHORT_MINUTES = 40;

const KINDS: { name: string; is: (genres: string[]) => boolean }[] = [
  { name: "silent comedy", is: (g) => g.includes("Silent") && g.includes("Comedy") },
  { name: "animation", is: (g) => g.includes("Animation") },
  { name: "comedy", is: (g) => g.includes("Comedy") },
  { name: "science fiction", is: (g) => g.some((x) => x.startsWith("Science")) },
];

export interface Taste {
  /** Such as "silent comedy". */
  kind: string;
  /** The saved films that are of that kind. */
  films: TitleId[];
  total: number;
  /** The ten years most of them come from, such as 1920, when at least half do. */
  decade: { start: number; count: number } | null;
  /** Average length, when it is short enough to be worth saying. */
  minutes: number | null;
}

/** Null until enough films are saved. */
export function tasteOf(saved: TitleId[]): Taste | null {
  if (saved.length < ENOUGH) return null;
  const titles = saved.map(titleOf);
  const sets = KINDS.map((kind) => ({ kind: kind.name, films: titles.filter((t) => kind.is(t.genres)).map((t) => t.id) }));
  const most = [...sets].sort((a, b) => b.films.length - a.films.length)[0];
  const { kind, films } = sets.find((s) => s.films.length * 2 >= saved.length) ?? most;
  return { kind, films, total: saved.length, decade: decadeOf(titles), minutes: averageMinutes(titles) };
}

function decadeOf(titles: Title[]): Taste["decade"] {
  const counts = new Map<number, number>();
  for (const { year } of titles) {
    const start = Math.floor(year / 10) * 10;
    counts.set(start, (counts.get(start) ?? 0) + 1);
  }
  const [start, count] = [...counts].sort((a, b) => b[1] - a[1])[0];
  return count * 2 >= titles.length ? { start, count } : null;
}

function averageMinutes(titles: Title[]): number | null {
  const lengths = titles.map((t) => t.minutes).filter((m) => m !== null);
  if (lengths.length === 0) return null;
  const mean = Math.round(lengths.reduce((a, m) => a + m, 0) / lengths.length);
  return mean < SHORT_MINUTES ? mean : null;
}

/** Suggestions, the ones that follow from this person's own films first. */
export function watchNext(own: TitleId[]) {
  return [...WATCH_NEXT].sort((a, b) => Number(own.includes(b.after)) - Number(own.includes(a.after)));
}
