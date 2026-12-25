// The signed-in person's library: what they saved, and their playlists. Where it is kept is up to keeping.ts.
import type { TitleId } from "../catalogue/films.ts";
import * as lib from "../lib/library.ts";
import { createStore } from "../lib/store.ts";

export const library = createStore<lib.Library>(lib.EMPTY_LIBRARY);

export const saveFilm = (film: TitleId) => library.set((l) => lib.save(l, film, Date.now()));
export const unsaveFilm = (film: TitleId) => library.set((l) => lib.unsave(l, film));
export const toggleInPlaylist = (id: string, film: TitleId) => library.set((l) => lib.toggleIn(l, id, film, Date.now()));
export const deletePlaylist = (id: string) => library.set((l) => lib.removePlaylist(l, id));
export const setPlaylistAuto = (id: string, auto: boolean) => library.set((l) => lib.setAuto(l, id, auto));

export function makePlaylist(name: string, more: { films?: TitleId[]; rule?: lib.Rule } = {}): string {
  const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  library.set((l) => lib.addPlaylist(l, { id, name: name.trim(), ...more }));
  return id;
}
