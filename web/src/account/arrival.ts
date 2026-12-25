// How someone arrives from a link in an email, or back from Google: what is in the address, and what to say about it.
// Pure; tested in arrival.test.ts.
import type { Mail, Why } from "./accounts.ts";

export interface Arrival {
  /** What the email was for. */
  link: Mail | null;
  /** What the link carried, to sign in with. */
  token: string | null;
  /** Google sent them back, and the service is letting them in. */
  returning: boolean;
  /** It went wrong before it got here. */
  failed: string | null;
}

const USED = "That link was used already, or it is too old. ";
const stale = (link: Mail | null) => USED + (link === "confirm" ? "If your address is confirmed you can sign in here." : "You can ask for a new one here.");

/** Null when the address says nothing about an account. */
export function arrivalFrom(search: string, hash: string): Arrival | null {
  const all = new URLSearchParams(search);
  // An error can be behind the # as well, where this app keeps its own pages: those begin with a slash.
  if (/^#(?!\/)/.test(hash)) new URLSearchParams(hash.slice(1)).forEach((value, name) => all.append(name, value));
  const about = all.get("account");
  const link = about === "confirm" || about === "reset" ? about : null;
  const token = link ? all.get("token_hash") : null;
  const wrong = all.get("error");
  if (token) return { link, token, returning: false, failed: null };
  if (wrong) {
    const failed = link || all.get("error_code") === "otp_expired" ? stale(link)
      : wrong === "access_denied" ? "You weren’t signed in, because Google was told not to." : "Signing in didn’t work. Try it once more.";
    return { link, token: null, returning: false, failed };
  }
  if (all.has("code")) return { link, token: null, returning: true, failed: null };
  return link ? { link, token: null, returning: false, failed: null } : null;
}

/** Why a link couldn't sign someone in. `inside`: they are signed in already. */
export function linkTrouble(link: Mail, why: Why, inside: boolean): string {
  if (why === "offline") return "We can’t reach your account right now. Check your connection, then open the link again.";
  if (why !== "stale") return "That link didn’t work. Open it once more, or ask for a new one here.";
  return inside ? `${USED}To choose a new password, sign out and use “Forgot password?”.` : stale(link);
}
