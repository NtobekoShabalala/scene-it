// What the sign-in page says, for each of its forms and each reason someone is there.
import type { Gate } from "../../state/session.ts";

/** "arriving": a link from an email, or Google, is letting them in. */
export type Mode = "in" | "up" | "forgot" | "code" | "arriving" | "choose";

const LINES: Record<Mode, string> = {
  in: "Pick up where you left off.",
  up: "Keep every film you find.",
  forgot: "We’ll get you back in.",
  code: "Nearly there.",
  arriving: "Nearly there.",
  choose: "One new password, and you’re back.",
};

const FOR_LIBRARY: Partial<Record<Mode, string>> = { in: "Sign in to open your Library.", up: "Create an account to open your Library." };
const FOR_FILM: Partial<Record<Mode, string>> = { in: "Sign in to save this film.", up: "Create an account to save this film." };

export function lineFor(mode: Mode, gate: Gate | null): string {
  const reason = gate?.to === "library" ? FOR_LIBRARY : gate?.to === "film" ? FOR_FILM : {};
  return reason[mode] ?? LINES[mode];
}

/** The main button of each form, and what it says while it works. */
export const GO: Record<Exclude<Mode, "arriving">, [ready: string, busy: string]> = {
  in: ["Sign in", "Signing in…"],
  up: ["Create account", "Creating your account…"],
  forgot: ["Send a code", "Sending…"],
  code: ["Confirm", "Checking…"],
  choose: ["Save password", "Saving…"],
};
