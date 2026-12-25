// Accounts and libraries kept in Supabase. This is the only file that knows about it. The key in here is the public one:
// what someone may see or change is decided by the rules in supabase/migrations, which give each person only their own.
import { createClient, type AuthError, type Session as Held, type VerifyOtpParams } from "@supabase/supabase-js";
import { readDevice, writeDevice } from "../lib/device.ts";
import { Overtaken, Refused, type Accounts, type Made, type Mail, type Person, type Session, type Why } from "./accounts.ts";
import { wayToGoogle, wordFor } from "./google.ts";
import { isStartedBefore, personOf, type Account } from "./person.ts";
import { AUTH_KEY, GOOGLE_CLIENT } from "./settings.ts";

const WHY: Record<string, Why> = {
  invalid_credentials: "wrong", email_not_confirmed: "unconfirmed", user_already_exists: "taken", email_exists: "taken",
  weak_password: "weak", same_password: "same", validation_failed: "address", email_address_invalid: "address",
  // Supabase's own sender only writes to the people who run the project.
  email_address_not_authorized: "unreached",
  // It says the same about a wrong code as about an old one.
  otp_expired: "stale",
  over_email_send_rate_limit: "often", over_request_rate_limit: "often", signup_disabled: "closed", email_provider_disabled: "closed",
};

export function refused(error: Pick<AuthError, "code" | "name">): Refused {
  return new Refused(error.name === "AuthRetryableFetchError" ? "offline" : WHY[error.code ?? ""] ?? "other");
}

function orThrow({ error }: { error: AuthError | null }): void {
  if (error) throw refused(error);
}

const TYPE = { confirm: "email", reset: "recovery" } as const;
/** Someone else saved a first version in the meantime. */
const ALREADY_THERE = "23505";

/** Who still has to choose a password here, also after closing the page. */
const UNSURE_KEY = "sceneit.unsure.v1";

/** Where Supabase's own link in an email leads. The ones in supabase/templates have the app's address in them. */
const linkBack = (what: Mail) => `${window.location.origin}/?account=${what}`;

export function supabaseAccounts(url: string, key: string): Accounts {
  // Each link in an email then finds what belongs to it, also when another one was asked for since.
  const db = createClient(url, key, { auth: { storageKey: AUTH_KEY, flowType: "pkce", experimental: { appendPkceFlowIdToRedirects: true } } });
  const listeners = new Set<(session: Session) => void>();
  let choosing: Session["choosing"] = false;
  /** Someone is let in, and not everything about them is settled yet. */
  let settling = false;
  let told: Session | null = null;

  const tell = (person: Person | null) => {
    if (!person) choosing = false;
    else if (readDevice(UNSURE_KEY) === person.id) choosing ||= "unsure";
    const was = told;
    // It says so again with every new key to the door, which is nothing anyone has to hear about.
    if (was && was.choosing === choosing && was.person?.id === person?.id && was.person?.name === person?.name && was.person?.email === person?.email) return;
    told = { person, choosing };
    listeners.forEach((listener) => listener({ person, choosing }));
  };
  /** Without a connection it can't renew an old key, and says that nobody is there. Whoever is in its storage still is. */
  const held = (session: Held | null): Person | null => {
    const account: Account | null = session?.user ?? (readDevice(AUTH_KEY) as Partial<Held> | null)?.user ?? null;
    return account && personOf(account);
  };

  /** Lets someone in with a code or a link. Supabase keeps the name and the password an account was first started with,
      also when somebody started it with an address that isn't theirs. So what its owner typed goes over that. */
  const letIn = async (what: VerifyOtpParams, made?: Made) => {
    settling = true;
    try {
      const { data: { user }, error } = await db.auth.verifyOtp(what);
      if (error) throw refused(error);
      if (what.type !== TYPE.confirm || !user) return;
      const set = made ? (await db.auth.updateUser({ password: made.password })).error : null;
      const isTheirs = made !== undefined && (set === null || set.code === "same_password");
      if (!isTheirs && isStartedBefore(user)) {
        choosing = "unsure";
        writeDevice(UNSURE_KEY, user.id);
      }
      if (made && personOf(user).name !== made.name) await db.auth.updateUser({ data: { first_name: made.name } });
    } finally {
      settling = false;
      const { data } = await db.auth.getSession();
      tell(held(data.session));
    }
  };

  const libraries = () => db.from("libraries");
  return {
    preview: false,
    ready: async () => {},
    drawer: {
      load: async (owner) => {
        const { data, error } = await libraries().select("data, version").eq("owner", owner).maybeSingle();
        if (error) throw error;
        return data;
      },
      store: async (owner, data, version) => {
        if (version === 0) {
          const { error } = await libraries().insert({ owner, data, version: 1 });
          if (error) throw error.code === ALREADY_THERE ? new Overtaken() : error;
          return 1;
        }
        const { data: saved, error } = await libraries().update({ data, version: version + 1 }).eq("owner", owner).eq("version", version).select("version");
        if (error) throw error;
        if (saved.length === 0) throw new Overtaken();
        return version + 1;
      },
    },
    watch: (listener) => {
      listeners.add(listener);
      const { data } = db.auth.onAuthStateChange((event, session) => {
        if (event === "PASSWORD_RECOVERY") choosing = "forgot";
        if (!settling) tell(event === "SIGNED_OUT" ? null : held(session));
      });
      return () => {
        listeners.delete(listener);
        data.subscription.unsubscribe();
      };
    },
    hasGoogle: async () => {
      const got = await fetch(`${url}/auth/v1/settings`, { headers: { apikey: key } });
      if (!got.ok) throw new Refused("offline");
      const { external } = (await got.json()) as { external?: Record<string, boolean> };
      return external?.google === true;
    },
    known: async (address) => {
      const { data, error } = await db.rpc("address_known", { address });
      if (error) throw error;
      return data === true;
    },
    google: async () => {
      const home = `${window.location.origin}/`;
      if (GOOGLE_CLIENT) window.location.assign(await wayToGoogle(GOOGLE_CLIENT, home));
      else orThrow(await db.auth.signInWithOAuth({ provider: "google", options: { redirectTo: home, queryParams: { prompt: "select_account" } } }));
      // The page is on its way out. The button keeps saying so until it is gone.
      await new Promise(() => {});
    },
    fromGoogle: async (pass, state) => {
      const nonce = wordFor(state);
      if (!nonce) throw new Refused("stale");
      orThrow(await db.auth.signInWithIdToken({ provider: "google", token: pass, nonce }));
    },
    enter: async (email, password) => orThrow(await db.auth.signInWithPassword({ email: email.trim(), password })),
    join: async (name, email, password) => {
      const { data, error } = await db.auth.signUp({ email: email.trim(), password, options: { emailRedirectTo: linkBack("confirm"), data: { first_name: name.trim() } } });
      if (error) throw refused(error);
      // For an address that has an account it answers with someone who has no way to sign in, and sends nothing.
      if (!data.session && data.user?.identities?.length === 0) throw new Refused("taken");
      return !data.session;
    },
    send: async (what, email) => orThrow(what === "reset"
      ? await db.auth.resetPasswordForEmail(email.trim(), { redirectTo: linkBack("reset") })
      : await db.auth.resend({ type: "signup", email: email.trim(), options: { emailRedirectTo: linkBack("confirm") } })),
    check: (what, email, code, made) => letIn({ email: email.trim(), token: code, type: TYPE[what] }, made),
    follow: (what, token) => letIn({ token_hash: token, type: TYPE[what] }),
    choose: async (password) => {
      const { data, error } = await db.auth.updateUser({ password });
      // The password it has already is as good as a new one, when all that matters is whose it is.
      if (error && !(choosing === "unsure" && error.code === "same_password")) throw refused(error);
      writeDevice(UNSURE_KEY, null);
      choosing = false;
      tell(data.user ? personOf(data.user) : told?.person ?? null);
    },
    keepPassword: () => {
      choosing = false;
      tell(told?.person ?? null);
    },
    rename: async (name) => {
      const { data, error } = await db.auth.updateUser({ data: { first_name: name.trim() } });
      if (error) throw refused(error);
      tell(personOf(data.user));
    },
    signOut: async () => {
      // This device forgets them first. When the service can't be told as well, that is no reason to keep them in.
      const { error } = await db.auth.signOut({ scope: "local" });
      if (error && readDevice(AUTH_KEY)) throw refused(error);
    },
    erase: async () => {
      const { error } = await db.rpc("delete_my_account");
      if (error) throw new Refused("other");
      await db.auth.signOut({ scope: "local" });
    },
  };
}
