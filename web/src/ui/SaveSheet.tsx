// "Save to": the Watchlist and every playlist, with a checkbox beside each.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { titleOf, type TitleId } from "../catalogue/films.ts";
import { countText } from "../lib/format.ts";
import { PLAYLIST_NAME_MAX, addedByRule, coversOf, directorOf, filmsIn, isSaved } from "../lib/library.ts";
import { useStore } from "../lib/store.ts";
import { library, makePlaylist, saveFilm, toggleInPlaylist, unsaveFilm } from "../state/library.ts";
import { saving } from "../state/saving.ts";
import { Button, RoundButton } from "./Button.tsx";
import { Checkbox } from "./Checkbox.tsx";
import { Field } from "./Field.tsx";
import { Icon, type IconName } from "./Icon.tsx";
import styles from "./SaveSheet.module.css";
import { Sheet } from "./Sheet.tsx";
import { Cover } from "./Still.tsx";

interface ChoiceProps {
  face: ReactNode;
  name: string;
  note: string;
  /** Left out for a row that does something instead of being ticked. */
  on?: boolean;
  /** Its face doesn't show that pressing it makes something, so a plus at the end does. */
  makes?: boolean;
  onPress: () => void;
}

function Choice({ face, name, note, on, makes = false, onPress }: ChoiceProps) {
  const ticks = on !== undefined;
  return (
    <button type="button" className={styles.choice} role={ticks ? "checkbox" : undefined} aria-checked={on} onClick={onPress}>
      {face}
      <span className={styles.words}>
        <span className="t17 w5 clip-text">{name}</span>
        <span className="t15 muted">{note}</span>
      </span>
      {ticks && <Checkbox on={on} />}
      {makes && <span className={styles.plus}><Icon name="plus" size={22} color="var(--mint)" /></span>}
    </button>
  );
}

const Face = ({ icon, color }: { icon: IconName; color?: string }) => <span className={`glass ${styles.face}`}><Icon name={icon} size={22} color={color} /></span>;

export function NameForm({ onDone, onCancel }: { onDone: (name: string) => void; onCancel: () => void }) {
  const [name, setName] = useState("");
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const timer = window.setTimeout(() => field.current?.focus({ preventScroll: true }), 80);
    return () => window.clearTimeout(timer);
  }, []);
  const ready = name.trim() !== "";
  return (
    <form className={styles.form} onSubmit={(e) => { e.preventDefault(); if (ready) onDone(name); }}>
      <h2 className="t20">New playlist</h2>
      <Field ref={field} label="Name" maxLength={PLAYLIST_NAME_MAX} autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />
      <div className={styles.buttons}>
        <Button off={!ready} onClick={() => ready && onDone(name)}>Create</Button>
        <Button look="glass" onClick={onCancel}>Cancel</Button>
      </div>
      <input type="submit" hidden />
    </form>
  );
}

function Choices({ film, onNew }: { film: TitleId; onNew: () => void }) {
  const mine = useStore(library);
  const covers = coversOf(mine);
  const saved = isSaved(mine, film);
  const [director] = titleOf(film).directors;
  const hasOwn = mine.playlists.some((p) => directorOf(p) === director);
  return (
    <div className={styles.choices}>
      <Choice face={<Face icon="saveFull" color="var(--mint)" />} name="Watchlist" note="All saved films" on={saved} onPress={() => (saved ? unsaveFilm : saveFilm)(film)} />
      {mine.playlists.map((playlist) => {
        const films = filmsIn(mine, playlist);
        const note = addedByRule(playlist, film) && saved ? "Added for you" : films.length ? countText(films.length, "film") : "No films yet";
        return (
          <Choice key={playlist.id} face={<Cover film={covers.get(playlist.id) ?? null} width={48} height={48} radius={14} />}
            name={playlist.name} note={note} on={films.includes(film)} onPress={() => toggleInPlaylist(playlist.id, film)} />
        );
      })}
      {!hasOwn && (
        <Choice face={<Face icon="person" />} name={`New playlist for ${director}`} note="Fills itself as you save their films" makes onPress={() => {
          saveFilm(film);
          makePlaylist(director, { rule: { director } });
        }} />
      )}
      <Choice face={<Face icon="plus" />} name="New playlist" note="Give it a name" onPress={onNew} />
    </div>
  );
}

export function SaveSheet() {
  const film = useStore(saving);
  const [naming, setNaming] = useState(false);
  /** The sheet keeps its film while it slides away. */
  const last = useRef<TitleId>("one_week");
  if (film) last.current = film;
  const close = () => {
    saving.set(null);
    setNaming(false);
  };
  return (
    <Sheet open={film !== null} label="Playlists" onClose={close}>
      {naming ? (
        <NameForm onCancel={() => setNaming(false)} onDone={(name) => {
          makePlaylist(name, { films: [last.current] });
          saveFilm(last.current);
          setNaming(false);
        }} />
      ) : (
        <>
          <header className={styles.head}>
            <div className={styles.words}>
              <h2 className="t20">Save to</h2>
              <p className="t15 muted clip-text">{titleOf(last.current).title}</p>
            </div>
            <RoundButton icon="close" label="Close" onClick={close} />
          </header>
          <Choices film={last.current} onNew={() => setNaming(true)} />
          <Button onClick={close}>Done</Button>
        </>
      )}
    </Sheet>
  );
}
