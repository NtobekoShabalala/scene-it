// Who a signed-in account belongs to, in the words this app uses. Pure; tested in arrival.test.ts.
import { NAME_MAX, type Person } from "./accounts.ts";

/** The part of the service's own record that is read here. */
export interface Account {
  id: string;
  email?: string;
  user_metadata?: Record<string, unknown>;
  created_at?: string;
  /** When the last email to confirm the address went out. */
  confirmation_sent_at?: string;
}

/** An account and its first email are made together, and a second email takes a minute at least. */
const TOGETHER_MS = 20_000;

/** Whether the email that let someone in was not the first one: the account may have been started by somebody else. */
export function isStartedBefore({ created_at: made = "", confirmation_sent_at: sent = "" }: Account): boolean {
  return Date.parse(sent) - Date.parse(made) > TOGETHER_MS;
}

/** The first name they typed here, or else the one Google knows. */
export function personOf({ id, email = "", user_metadata: known = {} }: Account): Person {
  const words = (value: unknown) => (typeof value === "string" ? value.trim() : "");
  const whole = words(known.full_name) || words(known.name);
  const name = words(known.first_name) || words(known.given_name) || whole.split(/\s+/)[0] || email.split("@")[0] || "You";
  return { id, name: name.slice(0, NAME_MAX), email };
}
