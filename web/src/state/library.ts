// The signed-in person's library. Kept on this device under their id until a service keeps it with their account.
import type { TitleId } from "../catalogue/films.ts";
import { readDevice, writeDevice } from "../lib/device.ts";
import * as lib from "../lib/library.ts";
import { createStore } from "../lib/store.ts";

const keyOf = (person: string) => `sceneit.library.v1.${person}`;

export const library = createStore<lib.Library>(lib.EMPTY_LIBRARY);
let owner: string | null = null;

/** Opens someone's library, or puts it away when nobody is signed in. */
export function openLibraryOf(person: string | null): void {
  if (person === owner) return;
  owner = null;
  library.set(person ? lib.toLibrary(readDevice(keyOf(person))) : lib.EMPTY_LIBRARY);
  owner = person;
}

/** Deletes someone's library from this device for good. */
export function forgetLibraryOf(person: string): void {
  if (owner === person) openLibraryOf(null);
  writeDevice(keyOf(person), null);
}

library.subscribe(() => {
  if (owner) writeDevice(keyOf(owner), library.get());
});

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
