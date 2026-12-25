// Who is signed in, and what they were about to do when an account was needed.
import type { Session } from "../account/accounts.ts";
import { previewAccounts } from "../account/preview.ts";
import type { TitleId } from "../catalogue/films.ts";
import type { Nav } from "../lib/nav.ts";
import { createStore } from "../lib/store.ts";
import { openLibraryOf } from "./library.ts";

export const accounts = previewAccounts();

export const session = createStore<Session>({ person: null, choosing: false });
accounts.watch((next) => {
  openLibraryOf(next.person?.id ?? null);
  session.set(next);
});

/** Why the sign-in page is open: to get into the Library, or to save a film and go back to where that was asked. */
export type Gate = { to: "library" } | { to: "film"; film: TitleId; from: Nav };

export const gate = createStore<Gate | null>(null);
