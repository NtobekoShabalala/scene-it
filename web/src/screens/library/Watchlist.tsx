// The Watchlist: playlists on top, then every saved film with filters that can become a playlist.
import { useState } from "react";
import { titleOf } from "../../catalogue/films.ts";
import { countText } from "../../lib/format.ts";
import { fits, ruleName, savedFilms, type Library, type Rule } from "../../lib/library.ts";
import { useStore } from "../../lib/store.ts";
import { keeping } from "../../state/keeping.ts";
import { makePlaylist } from "../../state/library.ts";
import { TextButton } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Opening } from "../../ui/Opening.tsx";
import { NameForm } from "../../ui/SaveSheet.tsx";
import { Sheet } from "../../ui/Sheet.tsx";
import { Empty } from "./Empty.tsx";
import { FilmRows } from "./FilmRows.tsx";
import { Filters } from "./Filters.tsx";
import { PlaylistCards } from "./PlaylistCards.tsx";
import styles from "./Watchlist.module.css";

export function Watchlist({ library }: { library: Library }) {
  const [rule, setRule] = useState<Rule>({});
  const [naming, setNaming] = useState(false);
  const opening = useStore(keeping) === "opening";
  const saved = savedFilms(library);
  if (saved.length === 0 && library.playlists.length === 0) {
    if (opening) return <Opening />;
    return <Empty icon="save" title="Nothing saved yet" text="Save a film when you find it, and it waits here until you watch it." />;
  }
  const filtered = Object.keys(rule).length > 0;
  const films = saved.filter((film) => fits(titleOf(film), rule));
  const name = ruleName(rule);
  const made = library.playlists.some((p) => p.name === name);
  return (
    <>
      <div className={styles.head}>
        <h2 className="t20">Playlists</h2>
        <TextButton icon="plus" onClick={() => setNaming(true)}>New</TextButton>
      </div>
      {library.playlists.length > 0 ? <PlaylistCards library={library} /> : <p className="t15 muted">Sort saved films into lists of your own.</p>}
      <div className={`${styles.head} ${styles.saved}`}>
        <h2 className="t20" aria-live="polite">{filtered ? `${films.length} of ${countText(saved.length, "film")}` : "All saved"}</h2>
        {filtered && films.length > 0 && (made
          ? <span className={`t15 w6 muted ${styles.made}`}><Icon name="check" size={18} weight={2.4} />In Playlists</span>
          : <TextButton icon="plus" onClick={() => makePlaylist(name, { rule })}>Make playlist</TextButton>)}
      </div>
      {saved.length > 1 && <Filters films={saved} rule={rule} onChange={setRule} />}
      <div className={styles.list}><FilmRows films={films} /></div>
      <Sheet open={naming} label="New playlist" onClose={() => setNaming(false)}>
        {naming && <NameForm onCancel={() => setNaming(false)} onDone={(typed) => { makePlaylist(typed); setNaming(false); }} />}
      </Sheet>
    </>
  );
}
