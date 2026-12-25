// Search inside the Library: every film saved or found, and every playlist. Pure; tested in search.test.ts.
import { TITLES, titleOf, type TitleId } from "../../catalogue/films.ts";
import type { Library, Playlist } from "../../lib/library.ts";

export interface FilmHit {
  film: TitleId;
  /** The line under the title: the one that matched, or the director. */
  line: string;
  saved: boolean;
  /** When it was last found, if it was. */
  foundAt: number | null;
}

export function wordsOf(query: string): string[] {
  return query.trim().toLowerCase().split(/\s+/).filter(Boolean);
}

const holdsAll = (text: string, words: string[]) => words.every((word) => text.toLowerCase().includes(word));
const holdsSome = (text: string, words: string[]) => words.some((word) => text.toLowerCase().includes(word));

export function searchLibrary(library: Library, finds: { film: TitleId; at: number }[], query: string): { films: FilmHit[]; playlists: Playlist[] } {
  const words = wordsOf(query);
  const films = TITLES.flatMap(({ id }): FilmHit[] => {
    const { title, directors, genres, year } = titleOf(id);
    const saved = library.saved[id] !== undefined;
    const foundAt = finds.find((find) => find.film === id)?.at ?? null;
    const people = directors.join(", ");
    const facts = `${genres.join(", ")}, ${year}`;
    if ((!saved && foundAt === null) || !holdsAll(`${title} ${people} ${facts}`, words)) return [];
    const byFacts = holdsSome(facts, words) && !holdsSome(people, words) && !holdsSome(title, words);
    return [{ film: id, line: byFacts ? facts : holdsSome(people, words) ? people : directors[0], saved, foundAt }];
  });
  return { films, playlists: library.playlists.filter((p) => holdsAll(p.name, words)) };
}

/** Cuts a text around the first typed word it holds, so that word can be shown in green. */
export function split(text: string, words: string[]): [before: string, match: string, after: string] {
  const low = text.toLowerCase();
  for (const word of words) {
    const at = low.indexOf(word);
    if (at >= 0) return [text.slice(0, at), text.slice(at, at + word.length), text.slice(at + word.length)];
  }
  return [text, "", ""];
}
