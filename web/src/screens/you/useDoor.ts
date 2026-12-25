// What the sign-in forms know and do: what was typed, what is wrong with it, and what is asked of the account service.
// Door.tsx draws it.
import { useEffect, useRef, useState } from "react";
import { SEND_AGAIN_S, inWords, trouble, whyOf, type Mail, type Why } from "../../account/accounts.ts";
import { readTab, writeTab } from "../../lib/device.ts";
import { useStore } from "../../lib/store.ts";
import { accounts, arrival, beenHere, gate, google, note, session } from "../../state/session.ts";
import { useKnown } from "./useKnown.ts";
import type { Mode } from "./words.ts";

export type Box = "name" | "email" | "password" | "code" | "fresh";
type Typed = Record<Box, string>;
type Faults = Partial<Record<Box, string>>;

const BLANK: Typed = { name: "", email: "", password: "", code: "", fresh: "" };

/** Which box a refusal is about. */
const BOX_OF: Partial<Record<Why, Box>> = { taken: "email", address: "email", unreached: "email", stale: "code", weak: "password", same: "password" };

/** The last email that was asked for, and who it was for. */
interface Sent {
  mail: Mail;
  name: string;
  email: string;
  at: number;
}

const DESK_KEY = "sceneit.desk.v1";
const CODE_LASTS_MS = 3_600_000;
/** Someone who types a code stops for this long after the last digit. */
const TYPED_MS = 700;
const LOOK_AGAIN_MS = 5_000;

/** Phones often load a page anew when someone comes back from their mail. The code still has a place to go then. The
    password is never kept. */
function leftOff(): Sent | null {
  const sent = readTab(DESK_KEY) as Sent | null;
  return sent && !session.get().person && Date.now() - sent.at < CODE_LASTS_MS ? sent : null;
}

function faultsIn(mode: Mode, typed: Typed, known: boolean): Faults {
  const checks: Record<Mode, [Box, string | null][]> = {
    in: [["email", trouble.email(typed.email)], ["password", trouble.password(typed.password)]],
    up: [["name", trouble.name(typed.name)], ["email", known ? inWords("taken") : trouble.email(typed.email)], ["password", trouble.newPassword(typed.password)]],
    forgot: [["email", trouble.email(typed.email)]],
    code: [["code", trouble.code(typed.code)]],
    arriving: [],
    choose: [["fresh", trouble.newPassword(typed.fresh)]],
  };
  return Object.fromEntries(checks[mode].filter((check): check is [Box, string] => check[1] !== null));
}

/** Seconds until then. */
function useSecondsUntil(then: number): number {
  const [now, setNow] = useState(Date.now);
  const left = Math.max(0, Math.ceil((then - now) / 1000));
  useEffect(() => {
    setNow(Date.now());
    if (then <= Date.now()) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [then, left === 0]);
  return left;
}

export function useDoor() {
  const { choosing, person } = useStore(session);
  const { arriving, after } = useStore(arrival);
  const [left] = useState(leftOff);
  const [chosen, setMode] = useState<Mode>(left ? "code" : "in");
  const [typed, setTyped] = useState<Typed>({ ...BLANK, name: left?.name ?? "", email: left?.email ?? "" });
  const [faults, setFaults] = useState<Faults>({});
  /** Something went wrong that isn't about one box. */
  const [refused, setRefused] = useState<Why | null>(null);
  const [busy, setBusy] = useState<"form" | "google" | null>(null);
  const [sent, setSent] = useState<Sent | null>(left);
  const form = useRef<HTMLDivElement>(null);
  const code = useRef<HTMLInputElement>(null);
  const mode: Mode = choosing ? "choose" : arriving ? "arriving" : chosen;
  const known = useKnown(mode === "up", typed.email);
  const wait = useSecondsUntil(sent ? sent.at + SEND_AGAIN_S * 1000 : 0);

  /** What is in the boxes right now, for answers that come back later. */
  const now = useRef(typed);
  now.current = typed;
  const working = useRef(false);
  const pause = useRef(0);
  /** What the account was made with. They may go back and change it before the address is confirmed. */
  const made = useRef<Pick<Typed, "name" | "email" | "password"> | null>(null);

  // Coming back with the browser's own button finds the page as it was left, on its way to Google.
  useEffect(() => {
    const back = () => { working.current = false; setBusy(null); };
    window.addEventListener("pageshow", back);
    return () => window.removeEventListener("pageshow", back);
  }, []);
  // Whoever wants to save something, on a device where nobody ever signed in, most likely has no account yet.
  const sentHere = useStore(gate) !== null;
  const isChosen = useRef(left !== null);
  useEffect(() => {
    if (isChosen.current || Object.values(now.current).some(Boolean)) return;
    setMode(sentHere && !beenHere() ? "up" : "in");
  }, [sentHere]);
  useEffect(() => {
    if (after) setMode(after === "reset" ? "forgot" : "in");
  }, [after]);
  useEffect(() => {
    if (person) writeTab(DESK_KEY, null);
  }, [person]);
  useEffect(() => () => window.clearTimeout(pause.current), []);

  const clear = () => {
    window.clearTimeout(pause.current);
    setFaults({});
    setRefused(null);
    note.set(null);
  };
  const type = (box: Box) => (value: string) => {
    setTyped((was) => ({ ...was, [box]: value }));
    setFaults(({ [box]: _fixed, ...rest }) => rest);
    setRefused(null);
  };
  const go = (next: Mode) => {
    if (working.current) return;
    clear();
    isChosen.current = true;
    setMode(next);
    writeTab(DESK_KEY, next === "code" ? sent : null);
    if (next !== "code") return;
    setTyped((was) => ({ ...was, code: "" }));
    window.setTimeout(() => code.current?.focus({ preventScroll: true }), 420);
  };
  const wentOut = (mail: Mail) => {
    const next: Sent = { mail, name: typed.name.trim(), email: typed.email.trim(), at: Date.now() };
    setSent(next);
    go("code");
    writeTab(DESK_KEY, next);
  };
  const turnToFault = () => window.setTimeout(() => form.current?.querySelector<HTMLElement>("[data-on] [aria-invalid]")?.focus({ preventScroll: true }), 0);

  /** Asks the service, and puts what it refuses beside the box it is about. True when it said yes. */
  const ask = async (by: "form" | "google", work: () => Promise<unknown>): Promise<boolean> => {
    if (working.current) return false;
    working.current = true;
    clear();
    setBusy(by);
    const asked = now.current;
    try {
      await work();
      return true;
    } catch (thrown) {
      const why = whyOf(thrown);
      const box = BOX_OF[why];
      // More digits came while the first ones were being looked at, so this is about nothing any more.
      if (box === "code" && now.current.code !== asked.code) return false;
      if (box) setFaults({ [mode === "choose" && box === "password" ? "fresh" : box]: inWords(why) });
      else setRefused(why);
      turnToFault();
      return false;
    } finally {
      working.current = false;
      setBusy(null);
    }
  };

  const confirm = async (digits: string) => {
    const mail = sent?.mail ?? "confirm";
    const { name, password } = typed;
    const email = typed.email.trim();
    try {
      await accounts.check(mail, email, digits);
    } catch (thrown) {
      // Their link may have been used already, by them or by a mail program that looks at links. Then the password will do.
      if (mail !== "confirm" || !password || whyOf(thrown) !== "stale") throw thrown;
      await accounts.enter(email, password).catch(() => { throw thrown; });
    }
    if (mail !== "confirm" || made.current?.email !== email) return;
    // The service keeps what the account was first made with.
    if (made.current.password !== password) await accounts.choose(password).catch(() => {});
    if (made.current.name !== name.trim()) await accounts.rename(name).catch(() => {});
  };

  /** Whoever went back and comes here again has that email already. */
  const justSent = (mail: Mail) => sent?.mail === mail && sent.email === typed.email.trim() && wait > 0;

  const send = async (digits = typed.code) => {
    window.clearTimeout(pause.current);
    const all = { ...typed, code: digits };
    const found = faultsIn(mode, all, known);
    if (Object.keys(found).length > 0) {
      setFaults(found);
      turnToFault();
      return;
    }
    switch (mode) {
      case "in":
        await ask("form", () => accounts.enter(all.email, all.password));
        return;
      case "up": {
        if (justSent("confirm")) return go("code");
        let toConfirm = true;
        const done = await ask("form", async () => { toConfirm = await accounts.join(all.name, all.email, all.password); });
        if (!done || !toConfirm) return;
        const email = all.email.trim();
        if (made.current?.email !== email) made.current = { name: all.name.trim(), email, password: all.password };
        return wentOut("confirm");
      }
      case "forgot":
        if (justSent("reset")) return go("code");
        if (await ask("form", () => accounts.send("reset", all.email))) wentOut("reset");
        return;
      case "code":
        // The boxes hold it a moment later than this.
        now.current = all;
        await ask("form", () => confirm(digits));
        return;
      case "choose":
        if (await ask("form", () => accounts.choose(all.fresh))) note.set({ good: true, text: "Your new password is saved." });
    }
  };

  const latest = useRef(send);
  latest.current = send;
  /** `atOnce`: all of it was pasted or filled in, so there is nothing left to press. A typed one goes by itself, too,
      once nobody types any more. */
  const typeCode = (digits: string, atOnce: boolean) => {
    type("code")(digits);
    window.clearTimeout(pause.current);
    if (trouble.code(digits) !== null) return;
    if (atOnce) void send(digits);
    else pause.current = window.setTimeout(() => void latest.current(digits), TYPED_MS);
  };
  /** Sends the same email once more. */
  const again = async () => {
    if (!sent || wait > 0) return;
    if (await ask("form", () => accounts.send(sent.mail, sent.email))) wentOut(sent.mail);
  };
  /** They made an account before, and never confirmed the address. */
  const confirmNow = async () => {
    if (await ask("form", () => accounts.send("confirm", typed.email))) wentOut("confirm");
  };

  // The link may be opened on another device. Whoever comes back here then goes on here as well.
  const lookedAt = useRef(0);
  const waiting = mode === "code" && sent?.mail === "confirm" && typed.password !== "" ? sent.email : null;
  useEffect(() => {
    if (!waiting) return;
    const look = () => {
      if (document.visibilityState !== "visible" || working.current || Date.now() - lookedAt.current < LOOK_AGAIN_MS) return;
      lookedAt.current = Date.now();
      accounts.enter(waiting, now.current.password).catch(() => {});
    };
    window.addEventListener("focus", look);
    document.addEventListener("visibilitychange", look);
    return () => {
      window.removeEventListener("focus", look);
      document.removeEventListener("visibilitychange", look);
    };
  }, [waiting]);

  const words = refused && (refused === "wrong" && google.get() && !accounts.preview ? `${inWords(refused)} If you made your account with Google, continue with Google.` : inWords(refused));
  return {
    mode, typed, faults: known && mode === "up" ? { ...faults, email: inWords("taken") } : faults, refused, words, busy, wait, mail: sent?.mail ?? ("confirm" as Mail),
    form, code, type, typeCode, go, send, again, confirmNow,
    toGoogle: () => void ask("google", accounts.google),
  };
}
