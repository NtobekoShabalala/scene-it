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
export type Why = "wrong" | "taken" | "stale" | "weak" | "often" | "offline" | "no_google" | "other";

export class Refused extends Error {
  readonly why: Why;
  constructor(why: Why) {
    super(why);
    this.why = why;
  }
}

export interface Session {
  person: Person | null;
  /** They came in through "Forgot password?" and still have to choose a new one. */
  choosing: boolean;
}

export interface Accounts {
  /** True when nothing leaves this device and no email is sent. The sign-in screen says so. */
  preview: boolean;
  /** Tells who is signed in, now and whenever that changes. */
  watch: (listener: (session: Session) => void) => () => void;
  // Each of these says no with a Refused.
  google: () => Promise<void>;
  enter: (email: string, password: string) => Promise<void>;
  /** Makes an account and emails a code to confirm the address. */
  join: (name: string, email: string, password: string) => Promise<void>;
  send: (what: Mail, email: string) => Promise<void>;
  /** Signs in with the code from that email. */
  check: (what: Mail, email: string, code: string) => Promise<void>;
  choose: (password: string) => Promise<void>;
  rename: (name: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Deletes the account and everything in it. */
  erase: () => Promise<void>;
}

export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 72;
export const CODE_LENGTH = 6;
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
  code: (code: string) => (code.length < CODE_LENGTH ? `Type the ${CODE_LENGTH} digits from the email.` : null),
};

const WORDS: Record<Why, string> = {
  // The two cases aren't told apart, so a stranger can't try addresses here.
  wrong: "That address and password don’t go together.",
  taken: "There is an account with this address already.",
  stale: "That code isn’t right, or it is too old. Check it, or ask for a new one.",
  weak: "That password is too easy to guess. Try a longer one.",
  often: "That was a lot of tries. Wait a minute, then try again.",
  offline: "We can’t reach your account right now. Check your connection, then try again.",
  no_google: "Google isn’t connected in this preview. Use an email address for now.",
  other: "That didn’t work. Try again in a moment.",
};

export function whyOf(thrown: unknown): Why {
  return thrown instanceof Refused ? thrown.why : "other";
}

export function inWords(why: Why): string {
  return WORDS[why];
}
