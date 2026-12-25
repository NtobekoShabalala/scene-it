// One playlist: its films, a pick for tonight, and for a director the films of theirs that aren't saved yet.
import { useEffect, useRef, useState } from "react";
import { TITLES, titleOf, type TitleId } from "../../catalogue/films.ts";
import { calm } from "../../lib/motion.ts";
import { directorOf, filmsIn, isSaved, minutesIn, type Library, type Playlist } from "../../lib/library.ts";
import { useStore } from "../../lib/store.ts";
import { back } from "../../stage/stage.ts";
import { deletePlaylist, library as myLibrary, saveFilm, setPlaylistAuto } from "../../state/library.ts";
import { Button, RoundButton } from "../../ui/Button.tsx";
import { Fold } from "../../ui/Fold.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Row, RowCard } from "../../ui/Rows.tsx";
import { Sheet } from "../../ui/Sheet.tsx";
import { Still } from "../../ui/Still.tsx";
import { FilmRows } from "./FilmRows.tsx";
import { Pile, sizeOf } from "./PlaylistCards.tsx";
import styles from "./PlaylistPage.module.css";

const FLICK_MS = 90;

/** Runs a light down the list, a few times round, until it stops at a film. */
function usePick(films: TitleId[]) {
  const [lit, setLit] = useState<TitleId | null>(null);
  const [picked, setPicked] = useState<TitleId | null>(null);
  const timer = useRef(0);
  useEffect(() => () => window.clearInterval(timer.current), []);
  const pick = () => {
    window.clearInterval(timer.current);
    const end = films[Math.floor(Math.random() * films.length)];
    if (calm()) {
      setLit(end);
      setPicked(end);
      return;
    }
    const last = films.length * 3 + films.indexOf(end);
    let step = 0;
    setPicked(null);
    setLit(films[0]);
    timer.current = window.setInterval(() => {
      setLit(films[++step % films.length]);
      if (step < last) return;
      window.clearInterval(timer.current);
      setPicked(end);
    }, FLICK_MS);
  };
  const isHere = picked !== null && films.includes(picked);
  return { lit, picked: isHere ? picked : null, pick };
}

function Pictures({ films }: { films: TitleId[] }) {
  const [first, ...others] = films.slice(0, 3);
  if (!first) return <div className={`glass-card ${styles.pictures} ${styles.none}`}><Icon name="film" size={44} weight={1.6} color="var(--muted)" /></div>;
  return (
    <div className={styles.pictures}>
      <Still film={first} height={168} radius={0} />
      {others.length > 0 && <div className={styles.others}>{others.map((film) => <Still key={film} film={film} height={others.length > 1 ? 82.5 : 168} radius={0} />)}</div>}
    </div>
  );
}

function FillSwitch({ playlist }: { playlist: Playlist }) {
  return (
    <button type="button" role="switch" aria-checked={playlist.auto} className={`glass-card ${styles.fill}`} onClick={() => setPlaylistAuto(playlist.id, !playlist.auto)}>
      <span className={styles.words}>
        <span className="t17 w5">Fill it for me</span>
        <span className="t15 muted">{directorOf(playlist) ? "Adds their films when you save them" : "Adds matching films when you save them"}</span>
      </span>
      <span className={styles.switch} data-on={playlist.auto || undefined} aria-hidden="true"><i /></span>
    </button>
  );
}

function Contents({ library, playlist }: { library: Library; playlist: Playlist }) {
  const films = filmsIn(library, playlist);
  const director = directorOf(playlist);
  const unsaved = director ? TITLES.filter((t) => t.directors.includes(director) && !isSaved(library, t.id)).map((t) => t.id) : [];
  const minutes = minutesIn(films);
  const { lit, picked, pick } = usePick(films);
  const [removing, setRemoving] = useState(false);
  return (
    <>
      <Pile large />
      <Pictures films={films} />
      <h1 className={`t28 ${styles.title}`}>{playlist.name}</h1>
      <p className="t15 muted">{sizeOf(library, playlist).replace("Director,", "Director playlist,")}{minutes ? `, ${minutes} min` : ""}</p>
      {playlist.rule && <FillSwitch playlist={playlist} />}
      {films.length > 1 && (
        <div className={styles.pick}>
          <Button icon="shuffle" onClick={pick}>{picked ? "Pick another" : "Pick one for me"}</Button>
          <Fold open={picked !== null}><p className={`t17 mint ${styles.tonight}`} aria-live="polite">{picked && `Tonight: ${titleOf(picked).title}`}</p></Fold>
        </div>
      )}
      <div className={styles.films}><FilmRows films={films} lit={lit} /></div>
      {films.length === 0 && !director && <p className="body muted">To add a film, open the three dots beside it in your Watchlist.</p>}
      {unsaved.length > 0 && (
        <section className={styles.section}>
          <h2 className="t20">More by {director}</h2>
          <FilmRows films={unsaved} end={(film) => (
            <button type="button" className={styles.save} aria-label={`Save ${titleOf(film).title}`} onClick={() => saveFilm(film)}><Icon name="save" size={22} /></button>
          )} />
        </section>
      )}
      <div className={styles.section}><RowCard><Row icon="bin" label="Delete playlist" tone="red" onPress={() => setRemoving(true)} /></RowCard></div>
      <Sheet open={removing} label="Delete this playlist?" role="alertdialog" onClose={() => setRemoving(false)}>
        <h2 className="t28">Delete {playlist.name}?</h2>
        <p className={`body muted ${styles.sure}`}>The films in it stay in your Watchlist.</p>
        <div className={styles.buttons}>
          <Button look="danger" onClick={() => { setRemoving(false); back(); deletePlaylist(playlist.id); }}>Delete playlist</Button>
          <Button look="glass" onClick={() => setRemoving(false)}>Keep it</Button>
        </div>
      </Sheet>
    </>
  );
}

export function PlaylistPage({ id }: { id: string }) {
  const library = useStore(myLibrary);
  const now = library.playlists.find((p) => p.id === id);
  /** A playlist that was just deleted stays on its page while that slides away. */
  const last = useRef<Playlist | undefined>(now);
  if (now) last.current = now;
  return (
    <article className={`room ${styles.page}`} aria-label={last.current?.name ?? "Playlist"}>
      <div className={`scroll ${styles.scroll}`}>
        {last.current ? <Contents library={library} playlist={last.current} /> : (
          <>
            <h1 className="t28">This playlist isn’t here</h1>
            <p className={`body muted ${styles.sure}`}>It may have been deleted, or it belongs to another account.</p>
          </>
        )}
      </div>
      <RoundButton data-control icon="back" label="Back to Library" className={styles.back} onClick={back} />
    </article>
  );
}
