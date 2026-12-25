// Who is signed in, how they got here, and what they were about to do when an account was needed.
import { Refused, whyOf, type Accounts, type Mail, type Session } from "../account/accounts.ts";
import { arrivalFrom, linkTrouble, type Arrival } from "../account/arrival.ts";
import { accountsLater } from "../account/later.ts";
import { personOf, type Account } from "../account/person.ts";
import { endPreview, previewAccounts } from "../account/preview.ts";
import { AUTH_KEY, SERVICE_KEY, SERVICE_URL } from "../account/settings.ts";
import type { TitleId } from "../catalogue/films.ts";
import { readDevice, readTab, writeDevice, writeTab } from "../lib/device.ts";
import type { Nav } from "../lib/nav.ts";
import { createStore } from "../lib/store.ts";
import { forget, keepWatching, openFor, settle } from "./keeping.ts";

function chooseAccounts(): Accounts {
  const [url, key] = [SERVICE_URL, SERVICE_KEY];
  if (!url || !key) return previewAccounts();
  return accountsLater(() => import("../account/supabase.ts").then(({ supabaseAccounts }) => supabaseAccounts(url, key)));
}

export const accounts = chooseAccounts();

/** Whoever was signed in when the app was last open. The service confirms it a moment later. */
function remembered(): Session {
  const account = accounts.preview ? null : (readDevice(AUTH_KEY) as { user?: Account } | null)?.user;
  return { person: account?.id ? personOf(account) : null, choosing: false };
}

export const session = createStore<Session>(remembered());

// ---- why someone is at the sign-in page

/** To get into the Library, or to save a film and go back to where that was asked. */
export type Gate = { to: "library" } | { to: "film"; film: TitleId; from: Nav };

const GATE_KEY = "sceneit.gate.v1";
/** Kept in this tab, so it is still known after a visit to Google or to the mail. */
export const gate = createStore<Gate | null>(readTab(GATE_KEY) as Gate | null);
gate.subscribe(() => writeTab(GATE_KEY, gate.get()));

// ---- coming back from an email or from Google

export interface Note {
  good: boolean;
  text: string;
}

/** One thing to tell someone about their account, on the page of the third tab. */
export const note = createStore<Note | null>(null);
const well = (text: string) => note.set({ good: true, text });
const badly = (text: string) => note.set({ good: false, text });

/** `after`: what a link was for that couldn't sign them in, so the right form is there. */
export const arrival = createStore<{ arriving: boolean; after: Mail | null }>({ arriving: false, after: null });

function whatIsInTheAddress(): Arrival | null {
  if (accounts.preview) return null;
  const { search, hash, pathname } = window.location;
  const came = arrivalFrom(search, hash);
  // Whoever has the address could get in with it, so it isn't left where it can be copied or found again. A code that the
  // service asked Google for stays until the service has read it, which takes it out.
  if (came && !came.returning) window.history.replaceState(window.history.state, "", pathname);
  return came;
}

export const came = whatIsInTheAddress();
if (came?.token || came?.google || came?.returning) arrival.set({ arriving: true, after: null });
if (came?.failed) {
  badly(came.failed);
  arrival.set({ arriving: false, after: came.link });
}

async function follow(link: Mail, token: string, inside: boolean): Promise<void> {
  // Nobody is moved from one account to another by a link they were sent.
  if (inside) {
    arrival.set({ arriving: false, after: null });
    well(link === "confirm" ? "You’re signed in already. If the link was for another account, sign out and open it again."
      : "You’re signed in already. To choose a new password with that link, sign out and open it again.");
    return;
  }
  try {
    await accounts.follow(link, token);
    if (link === "confirm") well("Your account is ready.");
    arrival.set({ arriving: false, after: null });
  } catch (thrown) {
    badly(linkTrouble(link, whyOf(thrown)));
    arrival.set({ arriving: false, after: link });
  }
}

async function enterFromGoogle(pass: string, state: string): Promise<void> {
  try {
    await accounts.fromGoogle(pass, state);
  } catch (thrown) {
    badly(linkTrouble(null, whyOf(thrown)));
  }
  arrival.set({ arriving: false, after: null });
}

/** Goes on with what was in the address, once it is known who is signed in. */
function goOn({ person }: Session): void {
  if (!came) return;
  if (came.link && came.token) {
    void follow(came.link, came.token, person !== null);
    return;
  }
  if (came.google) {
    void enterFromGoogle(came.google.pass, came.google.state);
    return;
  }
  if (came.failed) {
    // They are in, so an old link to confirm an address is nothing to be told about.
    if (person && came.link === "confirm") note.set(null);
    return;
  }
  window.history.replaceState(window.history.state, "", window.location.pathname + window.location.hash);
  arrival.set({ arriving: false, after: person ? null : came.link });
  if (person && came.link === "confirm") well("Your account is ready.");
  if (person) return;
  if (came.link === "confirm") well("Your address is confirmed. Sign in to go on.");
  else badly(came.link ? "Open that link in the browser where you asked for it, or ask for a new one here." : "Signing in didn’t work. Try it once more.");
}

// ---- the session

// Somebody may have tried the preview here before there were real accounts. Nothing of that is needed any more.
if (!accounts.preview) endPreview().forEach(forget);

const BEEN_KEY = "sceneit.been.v1";
/** Whether anyone ever signed in on this device. */
export const beenHere = () => readDevice(BEEN_KEY) === true;

let heard = false;
openFor(session.get().person?.id ?? null, accounts.drawer);
keepWatching();
accounts.watch((next) => {
  openFor(next.person?.id ?? null, accounts.drawer);
  session.set(next);
  if (next.person) writeDevice(BEEN_KEY, true);
  if (heard) return;
  heard = true;
  goOn(next);
});
if (arrival.get().arriving) {
  accounts.ready().catch(() => {
    badly(linkTrouble(came?.link ?? null, "offline"));
    arrival.set({ arriving: false, after: came?.link ?? null });
  });
}

/** Signs out once everything is in the account, and leaves nothing of it on this device. `anyway`: they were told that
    their last changes can't be saved, and go without them. */
export async function signOut(anyway = false): Promise<void> {
  const { person } = session.get();
  if (!anyway && !(await settle())) throw new Refused("unsaved");
  await accounts.signOut();
  // In the preview this device is the only place where their library is.
  if (person && !accounts.preview) forget(person.id);
}

/** Deletes the account and everything in it. */
export async function eraseAccount(): Promise<void> {
  const { person } = session.get();
  await accounts.erase();
  if (person) forget(person.id);
}

// ---- which ways in there are

const GOOGLE_KEY = "sceneit.google.v1";
/** Whether "Continue with Google" is there. The last answer is kept, so the form doesn't change under someone's finger. */
export const google = createStore<boolean>(accounts.preview || readDevice(GOOGLE_KEY) === true);

export function askForGoogle(): void {
  if (accounts.preview) return;
  accounts.hasGoogle().then((there) => {
    writeDevice(GOOGLE_KEY, there || null);
    google.set(there);
  }, () => {});
}
