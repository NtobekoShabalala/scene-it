// The playlists, side by side, each looking like a small pile of films.
import { countText } from "../../lib/format.ts";
import { coversOf, directorOf, filmsIn, type Library, type Playlist } from "../../lib/library.ts";
import { openPlaylist } from "../../stage/stage.ts";
import { Cover } from "../../ui/Still.tsx";
import styles from "./PlaylistCards.module.css";

/** Two thin edges above a picture, as if more pictures were under it. */
export const Pile = ({ large = false }: { large?: boolean }) => <span className={styles.pile} data-large={large || undefined} aria-hidden="true"><i /><i /></span>;

/** "Director, 3 films" */
export function sizeOf(library: Library, playlist: Playlist): string {
  const count = filmsIn(library, playlist).length;
  const director = directorOf(playlist) !== null;
  return `${director ? "Director, " : ""}${count ? countText(count, "film") : director ? "none saved" : "No films yet"}`;
}

export function PlaylistCards({ library }: { library: Library }) {
  const covers = coversOf(library);
  return (
    <ul className={`sideways ${styles.cards}`}>
      {library.playlists.map((playlist) => (
        <li key={playlist.id} className={styles.card}>
          <button type="button" onClick={(e) => openPlaylist(playlist.id, e.currentTarget)}>
            <Pile />
            <Cover film={covers.get(playlist.id) ?? null} width={148} height={84} radius={16} />
            <span className={`t15 w6 clip-text ${styles.name}`}>{playlist.name}</span>
            <span className="t13 muted">{sizeOf(library, playlist)}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}
