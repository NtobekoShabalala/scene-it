// Saving a film, from anywhere: it goes to the Watchlist at once and the playlists open with a checkbox beside each.
// Without an account, the sign-in page comes first and leads back here with the film saved.
import type { TitleId } from "../catalogue/films.ts";
import { createStore } from "../lib/store.ts";
import { askToSignIn } from "../stage/stage.ts";
import { saveFilm } from "./library.ts";
import { session } from "./session.ts";

/** The film whose playlists are being chosen. */
export const saving = createStore<TitleId | null>(null);

export function keep(film: TitleId): void {
  if (!session.get().person) {
    askToSignIn(film);
    return;
  }
  saveFilm(film);
  saving.set(film);
}
