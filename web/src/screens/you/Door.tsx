// The way in: sign in, create an account, the code from the email, a forgotten password and a new one. All of it stays
// in the third tab, one form turning into the next.
import { useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { SEND_AGAIN_S, inWords, trouble, whyOf, type Mail, type Why } from "../../account/accounts.ts";
import { titleOf } from "../../catalogue/films.ts";
import { calm, GLIDE } from "../../lib/motion.ts";
import { useStore } from "../../lib/store.ts";
import { back } from "../../stage/stage.ts";
import { accounts, gate as openGate, session } from "../../state/session.ts";
import { Button, TextButton } from "../../ui/Button.tsx";
import { Field, Wrong } from "../../ui/Field.tsx";
import { Fold } from "../../ui/Fold.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { CodeBoxes } from "./CodeBoxes.tsx";
import styles from "./Door.module.css";
import { GoogleButton } from "./GoogleButton.tsx";
import { HandOfStills, lean, upright } from "./HandOfStills.tsx";
import { PasswordField } from "./PasswordField.tsx";
import { GO, lineFor, type Mode } from "./words.ts";

type Box = "name" | "email" | "password" | "code" | "fresh";
type Faults = Partial<Record<Box, string>>;

const BLANK: Record<Box, string> = { name: "", email: "", password: "", code: "", fresh: "" };

/** Which box a refusal is about. */
const BOX_OF: Partial<Record<Why, Box>> = { taken: "email", stale: "code", weak: "password" };

function faultsIn(mode: Mode, typed: Record<Box, string>): Faults {
  const checks: Record<Mode, [Box, string | null][]> = {
    in: [["email", trouble.email(typed.email)], ["password", trouble.password(typed.password)]],
    up: [["name", trouble.name(typed.name)], ["email", trouble.email(typed.email)], ["password", trouble.newPassword(typed.password)]],
    forgot: [["email", trouble.email(typed.email)]],
    code: [["code", trouble.code(typed.code)]],
    choose: [["fresh", trouble.newPassword(typed.fresh)]],
  };
  return Object.fromEntries(checks[mode].filter((check): check is [Box, string] => check[1] !== null));
}

/** Counts down until another email can be asked for. */
function useWait() {
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (left <= 0) return;
    const timer = window.setTimeout(() => setLeft(left - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [left]);
  return { left, begin: () => setLeft(SEND_AGAIN_S) };
}

function Head({ mode, said, busy, front }: { mode: Mode; said: string | null; busy: boolean; front: Ref<HTMLImageElement> }) {
  const gate = useStore(openGate);
  const film = gate?.to === "film" ? gate.film : null;
  const line = said ?? lineFor(mode, gate);
  const title = useRef<HTMLHeadingElement>(null);
  const was = useRef(line);
  useEffect(() => {
    if (was.current === line) return;
    was.current = line;
    if (!calm()) title.current?.animate([{ opacity: 0, transform: "translateY(12px)" }, { opacity: 1, transform: "none" }], { duration: 420, easing: GLIDE });
  }, [line]);
  return (
    <header className={styles.head} onPointerMove={lean} onPointerLeave={upright}>
      <HandOfStills hold={film} about={mode} busy={busy} front={front} />
      <div className={styles.line}>
        {film && <TextButton icon="back" className={styles.back} onClick={back}><span className="clip-text">{titleOf(film).title}</span></TextButton>}
        <h1 ref={title} className="t28" aria-live="polite">{line}</h1>
      </div>
    </header>
  );
}

const Pane = ({ on, side, children }: { on: boolean; side: "left" | "right"; children: ReactNode }) => (
  <div className={styles.pane} data-on={on || undefined} data-side={side} inert={!on}>{children}</div>
);

export function Door({ said, front }: { said: string | null; front: Ref<HTMLImageElement> }) {
  const { choosing, person } = useStore(session);
  const [chosen, setMode] = useState<Mode>("in");
  const [typed, setTyped] = useState(BLANK);
  const [faults, setFaults] = useState<Faults>({});
  /** Something went wrong that isn't about one box. */
  const [refused, setRefused] = useState<string | null>(null);
  const [busy, setBusy] = useState<"form" | "google" | null>(null);
  const [mail, setMail] = useState<Mail>("confirm");
  const wait = useWait();
  const form = useRef<HTMLDivElement>(null);
  const code = useRef<HTMLInputElement>(null);
  const mode = choosing ? "choose" : chosen;

  const type = (box: Box) => (value: string) => {
    setTyped((was) => ({ ...was, [box]: value }));
    setFaults(({ [box]: _fixed, ...rest }) => rest);
    setRefused(null);
  };
  const go = (next: Mode) => {
    if (busy) return;
    setMode(next);
    setFaults({});
    setRefused(null);
    if (next !== "code") return;
    setTyped((was) => ({ ...was, code: "" }));
    wait.begin();
    window.setTimeout(() => code.current?.focus({ preventScroll: true }), 420);
  };
  const turnToFault = () => window.setTimeout(() => form.current?.querySelector<HTMLElement>("[data-on] [aria-invalid]")?.focus({ preventScroll: true }), 0);

  /** Asks the service, and puts what it refuses beside the box it is about. */
  const ask = async (by: "form" | "google", work: () => Promise<void>) => {
    if (busy) return;
    setBusy(by);
    setFaults({});
    setRefused(null);
    try {
      await work();
      return true;
    } catch (thrown) {
      const why = whyOf(thrown);
      const box = BOX_OF[why];
      if (box) setFaults({ [mode === "choose" && box === "password" ? "fresh" : box]: inWords(why) });
      else setRefused(inWords(why));
      turnToFault();
      return false;
    } finally {
      setBusy(null);
    }
  };
  const send = async (digits = typed.code) => {
    const all = { ...typed, code: digits };
    const found = faultsIn(mode, all);
    if (Object.keys(found).length > 0) {
      setFaults(found);
      turnToFault();
      return;
    }
    if (mode === "in") await ask("form", () => accounts.enter(all.email, all.password));
    if (mode === "code") await ask("form", () => accounts.check(mail, all.email, digits));
    if (mode === "choose") await ask("form", () => accounts.choose(all.fresh));
    if (mode === "up" || mode === "forgot") {
      const what: Mail = mode === "up" ? "confirm" : "reset";
      setMail(what);
      const sent = await ask("form", () => (what === "confirm" ? accounts.join(all.name, all.email, all.password) : accounts.send(what, all.email)));
      if (sent) go("code");
    }
  };
  const again = () => {
    if (wait.left === 0) void ask("form", () => accounts.send(mail, typed.email)).then((sent) => sent && wait.begin());
  };

  const first = mode === "in" || mode === "up" || mode === "forgot";
  const up = mode === "up";
  const main = (of: Mode) => <Button type="submit" busy={busy !== null}>{GO[of][busy === "form" && mode === of ? 1 : 0]}</Button>;
  const taken = faults.email === inWords("taken");

  return (
    <div className="scroll">
      <div className={styles.door}>
        <Head mode={mode} said={mode === "in" ? said : null} busy={busy !== null} front={front} />
        <div ref={form} className={styles.panes}>
          <Pane on={first} side="left">
            <form noValidate onSubmit={(e) => { e.preventDefault(); void send(); }}>
              <Fold open={mode !== "forgot"}>
                <Halves up={up} onChange={go} />
                <GoogleButton busy={busy === "google"} onClick={() => void ask("google", accounts.google)} />
                <p className={`t15 muted ${styles.or}`}>or</p>
              </Fold>
              <Fold open={mode === "forgot"}><p className={`body muted ${styles.tell}`}>Type your address and we’ll send you a code. With it you choose a new password.</p></Fold>
              <Fold open={up}>
                <div className={styles.before}><Field label="First name" autoComplete="given-name" autoCapitalize="words" maxLength={30} value={typed.name} wrong={faults.name} onChange={(e) => type("name")(e.target.value)} /></div>
              </Fold>
              <Field label="Email" type="email" inputMode="email" autoComplete="email" autoCapitalize="none" value={typed.email} wrong={faults.email} onChange={(e) => type("email")(e.target.value)}
                end={<span className={styles.good} data-on={(!faults.email && trouble.email(typed.email) === null) || undefined}><Icon name="check" size={22} weight={2.4} color="var(--mint)" /></span>}
                help={taken && <span className={styles.ways}><TextButton onClick={() => go("in")}>Sign in instead</TextButton><TextButton onClick={() => go("forgot")}>Choose a new password</TextButton></span>} />
              <Fold open={mode !== "forgot"}>
                <div className={styles.after}><PasswordField label="Password" value={typed.password} wrong={faults.password ?? null} fresh={up} onChange={type("password")} /></div>
              </Fold>
              <Wrong text={refused} />
              <div className={styles.go}>{main(first ? mode : "in")}</div>
              <Fold open={mode === "in"}><TextButton className={styles.middle} onClick={() => go("forgot")}>Forgot password?</TextButton></Fold>
              <Fold open={mode === "forgot"}><TextButton className={styles.middle} onClick={() => go("in")}>Back to sign in</TextButton></Fold>
              <Fold open={up}><p className={`t13 muted ${styles.small}`}>Your account keeps your films and your first name until you delete it.</p></Fold>
              <p className={`t13 muted ${styles.small}`}>
                {accounts.preview ? "Accounts are a preview for now: yours stays on this device, and no email is sent. " : ""}Scanning and searching work without one.
              </p>
            </form>
          </Pane>
          <Pane on={mode === "code"} side={mode === "choose" ? "left" : "right"}>
            <form noValidate onSubmit={(e) => { e.preventDefault(); void send(); }}>
              <h2 className={`t20 ${styles.title}`}><Icon name="mail" size={26} color="var(--mint)" />Check your email</h2>
              <p className={`body muted ${styles.about}`}>
                <AboutCode mail={mail} email={typed.email.trim()} />
              </p>
              <CodeBoxes ref={code} value={typed.code} wrong={faults.code ?? null} onChange={(digits) => { type("code")(digits); if (trouble.code(digits) === null) void send(digits); }} />
              <Wrong text={refused} />
              <div className={styles.go}>{main("code")}</div>
              <div className={styles.pair}>
                <TextButton aria-disabled={wait.left > 0 || undefined} className={wait.left > 0 ? styles.waiting : ""} onClick={again}>{wait.left > 0 ? `Send it again in ${wait.left} s` : "Send it again"}</TextButton>
                <TextButton onClick={() => go(mail === "reset" ? "forgot" : "up")}>Use another address</TextButton>
              </div>
              {!accounts.preview && <p className={`t13 muted ${styles.small}`}>Nothing there after a few minutes? Look among your spam, too.</p>}
            </form>
          </Pane>
          <Pane on={mode === "choose"} side="right">
            <form noValidate onSubmit={(e) => { e.preventDefault(); void send(); }}>
              <h2 className={`t20 ${styles.title}`}><Icon name="lock" size={26} color="var(--mint)" />Choose a new password</h2>
              <p className={`body muted ${styles.about}`}>For <b>{person?.email ?? typed.email.trim()}</b>. You’re signed in already.</p>
              <PasswordField label="New password" value={typed.fresh} wrong={faults.fresh ?? null} fresh onChange={type("fresh")} />
              <Wrong text={refused} />
              <div className={styles.go}>{main("choose")}</div>
            </form>
          </Pane>
        </div>
      </div>
    </div>
  );
}

/** What was sent, and where to look for it. */
function AboutCode({ mail, email }: { mail: Mail; email: string }) {
  if (accounts.preview) {
    return mail === "reset"
      ? <>This is a preview, so no email was sent. If this device has an account for <b>{email}</b>, any 6 digits work.</>
      : <>This is a preview, so no email was sent to <b>{email}</b>. Any 6 digits work.</>;
  }
  const next = "Type it here, or open the link in the same email.";
  return mail === "reset"
    ? <>If there is an account for <b>{email}</b>, a code is on its way there. {next}</>
    : <>We sent a code to <b>{email}</b>. {next}</>;
}

function Halves({ up, onChange }: { up: boolean; onChange: (mode: Mode) => void }) {
  return (
    <div role="tablist" aria-label="Sign in or create an account" className={`glass-card ${styles.halves}`} data-up={up || undefined}>
      <span className={`glass ${styles.thumb}`} aria-hidden="true" />
      <button type="button" role="tab" data-still aria-selected={!up} onClick={() => onChange("in")}>Sign in</button>
      <button type="button" role="tab" data-still aria-selected={up} onClick={() => onChange("up")}>Create account</button>
    </div>
  );
}
