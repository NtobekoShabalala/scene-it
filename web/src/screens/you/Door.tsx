// The way in: sign in, create an account, the code from the email, a forgotten password and a new one. All of it stays
// in the third tab, one form turning into the next. What the forms do is in useDoor.ts.
import { useEffect, useRef, type ReactNode, type Ref } from "react";
import { NAME_MAX, inWords, trouble, type Mail } from "../../account/accounts.ts";
import { titleOf } from "../../catalogue/films.ts";
import { calm, GLIDE } from "../../lib/motion.ts";
import { useStore } from "../../lib/store.ts";
import { back } from "../../stage/stage.ts";
import { accounts, gate as openGate, google as withGoogle, note as openNote, session } from "../../state/session.ts";
import { Button, TextButton } from "../../ui/Button.tsx";
import { Field, Wrong } from "../../ui/Field.tsx";
import { Fold } from "../../ui/Fold.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { NoteLine } from "../../ui/NoteLine.tsx";
import { CodeBoxes } from "./CodeBoxes.tsx";
import styles from "./Door.module.css";
import { GoogleButton } from "./GoogleButton.tsx";
import { HandOfStills, lean, upright } from "./HandOfStills.tsx";
import { PasswordField } from "./PasswordField.tsx";
import { AboutLink, PrivacyLink } from "./PrivacyLink.tsx";
import { useDoor } from "./useDoor.ts";
import { GO, lineFor, type Mode } from "./words.ts";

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
  const { person, choosing } = useStore(session);
  const unsure = choosing === "unsure";
  const hasGoogle = useStore(withGoogle);
  const note = useStore(openNote);
  const { mode, typed, faults, refused, words, busy, wait, mail, form, code, type, typeCode, go, send, again, confirmNow, toGoogle } = useDoor();

  const first = mode === "in" || mode === "up" || mode === "forgot";
  const up = mode === "up";
  const main = (of: keyof typeof GO) => <Button type="submit" busy={busy !== null}>{GO[of][busy === "form" && mode === of ? 1 : 0]}</Button>;
  const taken = faults.email === inWords("taken");
  const submit = (e: { preventDefault: () => void }) => { e.preventDefault(); void send(); };

  return (
    <div className="scroll">
      <div className={styles.door}>
        <Head mode={mode} said={mode === "in" ? said : mode === "choose" && unsure ? "Make this account yours." : null} busy={busy !== null || mode === "arriving"} front={front} />
        <div ref={form} className={styles.panes}>
          <Pane on={first} side="left">
            <form noValidate onSubmit={submit}>
              <NoteLine note={first ? note : null} />
              <Fold open={mode !== "forgot"}>
                <Halves up={up} onChange={go} />
                <Fold open={hasGoogle}>
                  <GoogleButton busy={busy === "google"} onClick={toGoogle} />
                  <p className={`t15 muted ${styles.or}`}>or</p>
                </Fold>
              </Fold>
              <Fold open={mode === "forgot"}><p className={`body muted ${styles.tell}`}>Type your address and we’ll send you a code. With it you choose a new password.</p></Fold>
              <Fold open={up}>
                <div className={styles.before}><Field label="First name" autoComplete="given-name" autoCapitalize="words" maxLength={NAME_MAX} value={typed.name} wrong={faults.name} onChange={(e) => type("name")(e.target.value)} /></div>
              </Fold>
              <Field label="Email" type="email" inputMode="email" autoComplete="username" autoCapitalize="none" value={typed.email} wrong={faults.email} onChange={(e) => type("email")(e.target.value)}
                end={<span className={styles.good} data-on={(!faults.email && trouble.email(typed.email) === null) || undefined}><Icon name="check" size={22} weight={2.4} color="var(--mint)" /></span>}
                help={taken && <span className={styles.ways}><TextButton onClick={() => go("in")}>Sign in instead</TextButton><TextButton onClick={() => go("forgot")}>Choose a new password</TextButton></span>} />
              <Fold open={mode !== "forgot"}>
                <div className={styles.after}><PasswordField label="Password" value={typed.password} wrong={faults.password ?? null} fresh={up} onChange={type("password")} /></div>
              </Fold>
              <Wrong text={first ? words : null} help={refused === "unconfirmed" && <span className={styles.ways}><TextButton onClick={() => void confirmNow()}>Send a new code</TextButton></span>} />
              <div className={styles.go}>{main(first ? mode : "in")}</div>
              <Fold open={mode === "in"}><TextButton className={styles.middle} onClick={() => go("forgot")}>Forgot password?</TextButton></Fold>
              <Fold open={mode === "forgot"}><TextButton className={styles.middle} onClick={() => go("in")}>Back to sign in</TextButton></Fold>
              <Fold open={up}><p className={`t13 muted ${styles.small}`}>Your account keeps your films and your first name until you delete it.</p></Fold>
              <p className={`t13 muted ${styles.small}`}>
                {accounts.preview ? "Accounts are a preview for now: yours stays on this device, and no email is sent. " : ""}Scanning and searching work without an account.
              </p>
              <AboutLink />
              <PrivacyLink />
            </form>
          </Pane>
          <Pane on={mode === "code"} side={mode === "choose" ? "left" : "right"}>
            <form noValidate onSubmit={submit}>
              <h2 className={`t20 ${styles.title}`}><Icon name="mail" size={26} color="var(--mint)" />Check your email</h2>
              <p className={`body muted ${styles.about}`}>
                <AboutCode mail={mail} email={typed.email.trim()} />
              </p>
              <CodeBoxes ref={code} value={typed.code} wrong={faults.code ?? null} onChange={typeCode} />
              <Wrong text={mode === "code" ? words : null} />
              <div className={styles.go}>{main("code")}</div>
              <div className={styles.pair}>
                <TextButton aria-disabled={wait > 0 || undefined} className={wait > 0 ? styles.waiting : ""} onClick={() => void again()}>{wait > 0 ? `Send it again in ${wait} s` : "Send it again"}</TextButton>
                {mail === "confirm" && faults.code
                  ? <TextButton onClick={() => go("in")}>Sign in instead</TextButton>
                  : <TextButton onClick={() => go(mail === "reset" ? "forgot" : "up")}>Use another address</TextButton>}
              </div>
              {!accounts.preview && <p className={`t13 muted ${styles.small}`}>Nothing there after a few minutes? Look among your spam, and mark it as not spam.</p>}
            </form>
          </Pane>
          <Pane on={mode === "arriving"} side="right">
            <h2 role="status" className={`t20 ${styles.title}`}><Icon name="mail" size={26} color="var(--mint)" />{mode === "arriving" && "Signing you in…"}</h2>
          </Pane>
          <Pane on={mode === "choose"} side="right">
            <form noValidate onSubmit={submit}>
              <h2 className={`t20 ${styles.title}`}><Icon name="lock" size={26} color="var(--mint)" />{unsure ? "Choose your password" : "Choose a new password"}</h2>
              <p className={`body muted ${styles.about}`}>For <b>{person?.email ?? typed.email.trim()}</b>. {unsure ? "This account was started more than once, so choose it once more. Then only you know it." : "You’re signed in already."}</p>
              {/* So that a password manager knows whose it is. */}
              <input className="unseen" type="email" name="username" autoComplete="username" value={person?.email ?? ""} readOnly tabIndex={-1} aria-hidden="true" />
              <PasswordField label={unsure ? "Your password" : "New password"} value={typed.fresh} wrong={faults.fresh ?? null} fresh onChange={type("fresh")} />
              <Wrong text={mode === "choose" ? words : null} />
              <div className={styles.go}>{main("choose")}</div>
              {!unsure && <TextButton className={styles.middle} onClick={accounts.keepPassword}>Keep the password I have</TextButton>}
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
    <div role="group" aria-label="Sign in or create an account" className={`glass-card ${styles.halves}`} data-up={up || undefined}>
      <span className={`glass ${styles.thumb}`} aria-hidden="true" />
      <button type="button" data-still aria-pressed={!up} onClick={() => onChange("in")}>Sign in</button>
      <button type="button" data-still aria-pressed={up} onClick={() => onChange("up")}>Create account</button>
    </div>
  );
}
