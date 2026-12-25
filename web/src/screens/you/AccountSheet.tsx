// The account: who is signed in, their name, signing out, and deleting it all behind a second question.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { NAME_MAX, inWords, whyOf, type Person, type Why } from "../../account/accounts.ts";
import { countText } from "../../lib/format.ts";
import { useStore } from "../../lib/store.ts";
import { keeping } from "../../state/keeping.ts";
import { library } from "../../state/library.ts";
import { accounts, eraseAccount, signOut } from "../../state/session.ts";
import { Button, RoundButton, TextButton } from "../../ui/Button.tsx";
import { Field, Wrong } from "../../ui/Field.tsx";
import { Icon, type IconName } from "../../ui/Icon.tsx";
import { Sheet } from "../../ui/Sheet.tsx";
import styles from "./AccountSheet.module.css";
import { keptText } from "./MyPage.tsx";
import { PrivacyLink } from "./PrivacyLink.tsx";

type View = "account" | "name" | "delete";

function Item({ icon, label, note, red = false, leads = false, onPress }: { icon: IconName; label: string; note?: string; red?: boolean; leads?: boolean; onPress: () => void }) {
  return (
    <button type="button" className={styles.item} data-red={red || undefined} onClick={onPress}>
      <span className={`glass ${styles.icon}`}><Icon name={icon} size={21} /></span>
      <span className={styles.words}>
        <span className="t17 w5">{label}</span>
        {note && <span className="t15 muted">{note}</span>}
      </span>
      {leads && <Icon name="right" size={18} color={red ? "var(--red)" : "var(--muted)"} />}
    </button>
  );
}

function NameView({ person, onDone }: { person: Person; onDone: () => void }) {
  const [name, setName] = useState(person.name);
  const [wrong, setWrong] = useState<string | null>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => field.current?.focus({ preventScroll: true }), []);
  const ready = name.trim() !== "";
  const save = async () => {
    if (!ready) return;
    try {
      await accounts.rename(name);
      onDone();
    } catch (thrown) {
      setWrong(inWords(whyOf(thrown)));
    }
  };
  return (
    <form className={styles.stack} onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <h2 className="t20">Your first name</h2>
      <Field ref={field} label="First name" autoComplete="given-name" maxLength={NAME_MAX} value={name} wrong={wrong} onChange={(e) => setName(e.target.value)} />
      <div className={styles.buttons}>
        <Button type="submit" off={!ready}>Save name</Button>
        <Button look="glass" onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

/** Leaves once everything is in the account, or without what can't be saved. */
function SignOutItem() {
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState<Why | null>(null);
  const leave = async (anyway = false) => {
    if (busy) return;
    setBusy(true);
    setWrong(null);
    try {
      await signOut(anyway);
    } catch (thrown) {
      setWrong(whyOf(thrown));
    }
    setBusy(false);
  };
  return (
    <>
      <Item icon="leave" label={busy ? "Signing out…" : "Sign out"} note="Your films stay in your account" onPress={() => void leave()} />
      <Wrong text={wrong && inWords(wrong)} help={wrong === "unsaved" && <TextButton className={styles.anyway} onClick={() => void leave(true)}>Sign out without those changes</TextButton>} />
    </>
  );
}

function DeleteView({ loss, onKeep, onGone }: { loss: string; onKeep: () => void; onGone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState<string | null>(null);
  const erase = async () => {
    if (busy) return;
    setBusy(true);
    setWrong(null);
    try {
      await eraseAccount();
      onGone();
    } catch (thrown) {
      setWrong(inWords(whyOf(thrown)));
      setBusy(false);
    }
  };
  return (
    <div>
      <h2 className="t28">Delete your account?</h2>
      <p className={`body muted ${styles.loss}`}>{loss}</p>
      <Wrong text={wrong} />
      <div className={styles.buttons}>
        <Button look="danger" icon="bin" busy={busy} onClick={() => void erase()}>{busy ? "Deleting…" : "Delete it all"}</Button>
        <Button look="glass" onClick={onKeep}>Keep it</Button>
      </div>
    </div>
  );
}

interface Props {
  person: Person;
  open: boolean;
  onClose: () => void;
  /** Called once the account is gone. */
  onDeleted: () => void;
}

export function AccountSheet({ person, open, onClose, onDeleted }: Props) {
  const [view, setView] = useState<View>("account");
  const mine = useStore(library);
  const waiting = useStore(keeping) === "waiting";
  const [films, playlists] = [Object.keys(mine.saved).length, mine.playlists.length];
  useEffect(() => {
    if (open) setView("account");
  }, [open]);
  const toAccount = () => setView("account");
  const lost = [films && countText(films, "saved film"), playlists && countText(playlists, "playlist"), "history"].filter(Boolean);
  const loss = `Your ${lost.length > 1 ? `${lost.slice(0, -1).join(", ")} and your ` : ""}history ${lost.length > 1 ? "go" : "goes"} with it. None of it can be brought back.`;

  const views: Record<View, ReactNode> = {
    account: (
      <>
        <header className={styles.head}>
          <span className={styles.letter} aria-hidden="true">{person.name.charAt(0).toUpperCase()}</span>
          <div className={styles.words}>
            <h2 className="t20 clip-text">{person.name}</h2>
            <p className="t15 muted clip-text">{person.email}</p>
          </div>
          <RoundButton icon="close" label="Close" onClick={onClose} />
        </header>
        <p className={`t15 ${styles.kept}`}>
          <Icon name={waiting ? "clock" : "check"} size={20} weight={2.4} color="var(--mint)" />
          {waiting ? "Your last changes are safe on this device. They go to your account once it can be reached." : keptText(films, playlists)}
        </p>
        <Item icon="pen" label="Change your first name" note="It is the name on your tab" leads onPress={() => setView("name")} />
        <SignOutItem />
        <Item icon="bin" label="Delete my account" red leads onPress={() => setView("delete")} />
        <PrivacyLink />
      </>
    ),
    name: <NameView person={person} onDone={toAccount} />,
    delete: <DeleteView loss={loss} onKeep={toAccount} onGone={() => { onClose(); onDeleted(); }} />,
  };
  return <Sheet open={open} label="Account" onClose={onClose}>{views[view]}</Sheet>;
}
