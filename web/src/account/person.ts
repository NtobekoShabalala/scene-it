// Who a signed-in account belongs to, in the words this app uses. Pure; tested in arrival.test.ts.
import { NAME_MAX, type Person } from "./accounts.ts";

/** The part of the service's own record that is read here. */
export interface Account {
  id: string;
  email?: string;
  user_metadata?: Record<string, unknown>;
}

/** The first name they typed here, or else the one Google knows. */
export function personOf({ id, email = "", user_metadata: known = {} }: Account): Person {
  const words = (value: unknown) => (typeof value === "string" ? value.trim() : "");
  const whole = words(known.full_name) || words(known.name);
  const name = words(known.first_name) || words(known.given_name) || whole.split(/\s+/)[0] || email.split("@")[0] || "You";
  return { id, name: name.slice(0, NAME_MAX), email };
}
