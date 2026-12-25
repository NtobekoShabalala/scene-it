// What fits the words typed in the Library, with those words in green.
import { titleOf } from "../../catalogue/films.ts";
import { countText, dayGroup, dateText, daysAgo } from "../../lib/format.ts";
import { coversOf, type Library } from "../../lib/library.ts";
import { openPlaylist, openSearch } from "../../stage/stage.ts";
import type { Find } from "../../state/finds.ts";
import { Button } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Cover } from "../../ui/Still.tsx";
import { FilmRows } from "./FilmRows.tsx";
import styles from "./LibrarySearch.module.css";
import { sizeOf } from "./PlaylistCards.tsx";
import { searchLibrary, split, wordsOf, type FilmHit } from "./search.ts";

function Lit({ text, words }: { text: string; words: string[] }) {
  const [before, match, after] = split(text, words);
  return <>{before}{match && <span className="mint">{match}</span>}{after}</>;
}

function whereIs({ saved, foundAt }: FilmHit, now: number): string {
  const found = foundAt === null ? "" : `found ${daysAgo(foundAt, now) < 2 ? dayGroup(foundAt, now).toLowerCase() : dateText(foundAt)}`;
  return [saved ? "Watchlist" : "History", found].filter(Boolean).join(", ");
}

const Head = ({ name, count }: { name: string; count: number }) => <h2 className={`t20 ${styles.head}`}>{name}<span className="t15 muted w5">{count}</span></h2>;

export function LibrarySearch({ library, finds, query }: { library: Library; finds: Find[]; query: string }) {
  const words = wordsOf(query);
  const { films, playlists } = searchLibrary(library, finds, query);
  const covers = coversOf(library);
  const now = Date.now();
  const hitOf = new Map(films.map((hit) => [hit.film, hit]));
  const nothing = films.length === 0 && playlists.length === 0;
  return (
    <>
      {films.length > 0 && <Head name="Films" count={films.length} />}
      <FilmRows films={films.map((hit) => hit.film)} words={(film) => {
        const hit = hitOf.get(film);
        return (
          <>
            <span className="t17"><Lit text={titleOf(film).title} words={words} /></span>
            <span className="t15 muted"><Lit text={hit?.line ?? titleOf(film).directors[0]} words={words} /></span>
            {hit && <span className="t13 muted">{whereIs(hit, now)}</span>}
          </>
        );
      }} />
      {playlists.length > 0 && (
        <>
          <Head name="Playlists" count={playlists.length} />
          <ul className={`glass-card ${styles.playlists}`}>
            {playlists.map((playlist) => (
              <li key={playlist.id}>
                <button type="button" className={styles.playlist} onClick={(e) => openPlaylist(playlist.id, e.currentTarget)}>
                  <Cover film={covers.get(playlist.id) ?? null} width={48} height={48} radius={14} />
                  <span className={styles.words}>
                    <span className="t17 clip-text"><Lit text={playlist.name} words={words} /></span>
                    <span className="t15 muted">{sizeOf(library, playlist)}</span>
                  </span>
                  <Icon name="right" size={18} color="var(--muted)" />
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {nothing && (
        <div className={styles.nothing}>
          <h2 className="t20">{words.length ? "Not in your library" : "Your library is empty"}</h2>
          <p className="body muted">{words.length ? `Nothing you saved, found or put in a playlist matches “${query.trim()}”.` : "Save a film and you can find it here."}</p>
          <Button look="glass" icon="search" onClick={() => openSearch(query.trim())}>Search our catalogue</Button>
        </div>
      )}
      <p className="unseen" role="status">{words.length > 0 && (nothing ? "Nothing found" : `${countText(films.length, "film")}, ${countText(playlists.length, "playlist")}`)}</p>
    </>
  );
}
