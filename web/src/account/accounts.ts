// What the app needs from a service that keeps accounts. The screens know nothing else about it, so a preview that
// stays on this device and a real service can take each other's place.

export interface Person {
  id: string;
  /** Their first name, which is also the word on the third tab. */
  name: string;
  email: string;
}

/** What an email is for: to finish an account, or to choose a new password. */
export type Mail = "confirm" | "reset";

/** Why someone wasn't let in, where they can do something about it. */
export type Why =
  | "wrong" | "unconfirmed" | "taken" | "stale" | "weak" | "same" | "address" | "unreached" | "often" | "offline" | "closed"
  | "unsaved" | "no_google" | "other";

export class Refused extends Error {
  readonly why: Why;
  constructor(why: Why) {
    super(why);
    this.why = why;
  }
}

/** The account's library was changed on another device since it was last read here. */
export class Overtaken extends Error {}

/** Where the library of whoever is signed in is kept. */
export interface Drawer {
  /** Null when nothing was kept for them yet. */
  load: (owner: string) => Promise<{ data: unknown; version: number } | null>;
  /** Saves over `version`, the one it was read at (0 when there was none), and hands back the new one. Throws Overtaken. */
  store: (owner: string, data: object, version: number) => Promise<number>;
}

export interface Session {
  person: Person | null;
  /** They are in, and have to choose a password first. "forgot": they asked for that. "unsure": the account was started
      more than once, and maybe the first time by somebody who doesn't own the address. */
  choosing: false | "forgot" | "unsure";
}

/** What someone typed when they made their account. */
export interface Made {
  name: string;
  password: string;
}

export interface Accounts {
  /** True when nothing leaves this device and no email is sent. The sign-in screen says so. */
  preview: boolean;
  /** Keeps libraries with the account. Null when they stay on this device. */
  drawer: Drawer | null;
  /** Resolves once the service can be asked anything. Rejects when it can't be reached. */
  ready: () => Promise<void>;
  /** Tells who is signed in, now and whenever that changes. */
  watch: (listener: (session: Session) => void) => () => void;
  /** Whether people can continue with Google. */
  hasGoogle: () => Promise<boolean>;
  /** Whether an address has an account already. Rejects when that can't be found out right now. */
  known: (email: string) => Promise<boolean>;
  // Each of these says no with a Refused.
  /** Goes to Google, which sends people back signed in. */
  google: () => Promise<void>;
  /** Signs in with the pass Google sent them back with. */
  fromGoogle: (pass: string, state: string) => Promise<void>;
  enter: (email: string, password: string) => Promise<void>;
  /** Makes an account. True when the address has to be confirmed first, with the code that was emailed there. */
  join: (name: string, email: string, password: string) => Promise<boolean>;
  send: (what: Mail, email: string) => Promise<void>;
  /** Signs in with the code from that email. For a new account, `made` is what it gets, whoever started it before. */
  check: (what: Mail, email: string, code: string, made?: Made) => Promise<void>;
  /** Signs in with what the link in that email carried, on any device. */
  follow: (what: Mail, token: string) => Promise<void>;
  choose: (password: string) => Promise<void>;
  /** They'd rather keep the password they have. */
  keepPassword: () => void;
  rename: (name: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Deletes the account and everything in it. */
  erase: () => Promise<void>;
}

export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 72;
/** The service can be set to longer codes, and doesn't say so beforehand. */
export const CODE_LENGTHS = [6, 8, 10];
export const CODE_MIN = CODE_LENGTHS[0];
export const NAME_MAX = 30;
/** Seconds before another email can be asked for. */
export const SEND_AGAIN_S = 60;

const WHOLE_ADDRESS = /^\S+@\S+\.\S+$/;

export function isAddress(email: string): boolean {
  return WHOLE_ADDRESS.test(email.trim());
}

/** What is wrong with something typed into a form, in words, or null when it can be sent. */
export const trouble = {
  name: (name: string) => (name.trim() ? null : "Type your first name."),
  email: (email: string) =>
    isAddress(email) ? null : email.trim() ? "That isn’t a whole address yet. It looks like name@example.com." : "Type your email address.",
  password: (password: string) => (password ? null : "Type your password."),
  newPassword: (password: string) =>
    password.length < PASSWORD_MIN ? `Use ${PASSWORD_MIN} characters or more.` : password.length > PASSWORD_MAX ? `Use ${PASSWORD_MAX} characters or fewer.` : null,
  code: (code: string) => (code.length < CODE_MIN ? "Type the whole code from the email." : null),
};

const WORDS: Record<Why, string> = {
  // The two cases aren't told apart, so a stranger can't try addresses here.
  wrong: "That address and password don’t go together.",
  unconfirmed: "Your address isn’t confirmed yet. We can send you a new code for that.",
  taken: "There is an account with this address already.",
  stale: "That code isn’t right, or it is too old. Check it, or ask for a new one.",
  weak: "That password is too easy to guess. Try a longer one.",
  same: "That is the password you have already. Choose another one.",
  address: "We can’t send anything to that address. Check it for typing mistakes.",
  unreached: "We can’t send emails to this address yet, so it can’t be used for an account.",
  often: "That was a lot of tries. Wait a minute, then try again.",
  offline: "We can’t reach your account right now. Check your connection, then try again.",
  closed: "New accounts can’t be made right now.",
  unsaved: "Your last changes aren’t in your account yet, so you’re still signed in. Try again in a moment.",
  no_google: "Google isn’t connected in this preview. Use an email address for now.",
  other: "That didn’t work. Try again in a moment.",
};

export function whyOf(thrown: unknown): Why {
  return thrown instanceof Refused ? thrown.why : "other";
}

export function inWords(why: Why): string {
  return WORDS[why];
}
