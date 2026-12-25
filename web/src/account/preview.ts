// Accounts for trying the app out before a real service is connected. Names and addresses stay in this browser,
// passwords are thrown away, no email is sent, and any six digits work as the code except 000000.
import { readDevice, writeDevice } from "../lib/device.ts";
import { Refused, type Accounts, type Person, type Session } from "./accounts.ts";

const PEOPLE_KEY = "sceneit.preview.people.v1";
const HERE_KEY = "sceneit.preview.signed-in.v1";
const WRONG_CODE = "000000";
/** A real service takes about this long, and the screens should be tried with it. */
const ANSWER_MS = 700;

const pause = () => new Promise<void>((resolve) => setTimeout(resolve, ANSWER_MS));
const tidy = (email: string) => email.trim().toLowerCase();

function people(): Person[] {
  const kept = readDevice(PEOPLE_KEY);
  return Array.isArray(kept) ? (kept as Person[]) : [];
}

export function previewAccounts(): Accounts {
  const listeners = new Set<(session: Session) => void>();
  let session: Session = { person: people().find((p) => p.id === readDevice(HERE_KEY)) ?? null, choosing: false };
  /** An account that waits for its code. */
  let joining: Person | null = null;

  const tell = (next: Session) => {
    session = next;
    writeDevice(HERE_KEY, next.person?.id ?? null);
    listeners.forEach((listener) => listener(next));
  };
  const keep = (person: Person) => writeDevice(PEOPLE_KEY, [...people().filter((p) => p.id !== person.id), person]);
  const find = (email: string) => people().find((p) => p.email === tidy(email)) ?? null;

  return {
    preview: true,
    watch: (listener) => {
      listeners.add(listener);
      listener(session);
      return () => listeners.delete(listener);
    },
    google: async () => {
      await pause();
      throw new Refused("no_google");
    },
    enter: async (email) => {
      await pause();
      const person = find(email);
      if (!person) throw new Refused("wrong");
      tell({ person, choosing: false });
    },
    join: async (name, email) => {
      await pause();
      if (find(email)) throw new Refused("taken");
      joining = { id: tidy(email), name: name.trim(), email: tidy(email) };
    },
    send: pause,
    check: async (what, email, code) => {
      await pause();
      const person = what === "confirm" ? joining : find(email);
      if (code === WRONG_CODE || !person) throw new Refused("stale");
      if (what === "confirm") keep(person);
      tell({ person, choosing: what === "reset" });
    },
    choose: async () => {
      await pause();
      tell({ ...session, choosing: false });
    },
    rename: async (name) => {
      if (!session.person) return;
      const person = { ...session.person, name: name.trim() };
      keep(person);
      tell({ ...session, person });
    },
    signOut: async () => tell({ person: null, choosing: false }),
    erase: async () => {
      await pause();
      writeDevice(PEOPLE_KEY, people().filter((p) => p.id !== session.person?.id));
      tell({ person: null, choosing: false });
    },
  };
}
