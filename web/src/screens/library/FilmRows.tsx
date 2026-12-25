// A list of films on one card. The picture plays the film where it can be watched free, the words open its page.
import type { ReactNode } from "react";
import { CATALOGUE, isFilmId, titleOf, type TitleId } from "../../catalogue/films.ts";
import { openFilm } from "../../stage/stage.ts";
import { saving } from "../../state/saving.ts";
import { Fold } from "../../ui/Fold.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { SERVICES } from "../../ui/ServiceIcon.tsx";
import { Still } from "../../ui/Still.tsx";
import styles from "./FilmRows.module.css";
import { useFolding } from "./useFolding.ts";

function PlayPicture({ film }: { film: TitleId }) {
  const picture = <Still film={film} width={104} height={78} />;
  const free = isFilmId(film) ? CATALOGUE[film].watch.find(({ on }) => SERVICES[on].free) : undefined;
  if (!free) return picture;
  return (
    <a href={free.url} target="_blank" rel="noreferrer" className={styles.play} aria-label={`Watch ${titleOf(film).title} on ${SERVICES[free.on].name}, free`}>
      {picture}
      <span className="glass-over"><Icon name="play" size={18} /></span>
    </a>
  );
}

function Words({ film }: { film: TitleId }) {
  const { title, year, minutes, genres, directors } = titleOf(film);
  const when = [year, minutes && `${minutes} min`].filter(Boolean).join(", ");
  return (
    <>
      <span className="t17">{title}</span>
      <span className="t15 muted">{directors[0]}</span>
      <span className="t13 muted clip-text">{genres[0] && <span className={styles.genre}>{genres[0]}, </span>}{when}</span>
    </>
  );
}

/** The three dots: which playlists the film is in. */
export function MoreButton({ film }: { film: TitleId }) {
  return (
    <button type="button" className={styles.end} aria-label={`Add ${titleOf(film).title} to a playlist`} onClick={() => saving.set(film)}>
      <Icon name="dots" size={22} />
    </button>
  );
}

interface Props {
  films: TitleId[];
  /** Which film a light rests on. */
  lit?: TitleId | null;
  /** The control at the end of each row. */
  end?: (film: TitleId) => ReactNode;
  words?: (film: TitleId) => ReactNode;
}

export function FilmRows({ films, lit = null, end = (film) => <MoreButton film={film} />, words = (film) => <Words film={film} /> }: Props) {
  const rows = useFolding(films);
  if (rows.length === 0) return null;
  return (
    <ul className={`glass-card ${styles.list}`}>
      {rows.map(({ item: film, open }) => (
        <li key={film} data-row>
          <Fold open={open}>
            <div className={styles.row} data-lit={film === lit || undefined}>
              <PlayPicture film={film} />
              {isFilmId(film) ? (
                <button type="button" data-still className={styles.words} onClick={(e) => openFilm(film, { from: e.currentTarget })}>{words(film)}</button>
              ) : (
                // A film outside the catalogue has no page yet.
                <div className={styles.words}>{words(film)}</div>
              )}
              {end(film)}
            </div>
          </Fold>
        </li>
      ))}
    </ul>
  );
}
