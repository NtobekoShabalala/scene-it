// Search, on the Home screen: sample clips to try, the globe of everything SceneIt knows, and what fits the words typed.
import { useRef } from "react";
import { FILMS, lengthText, searchFilms, type FilmId } from "../../catalogue/films.ts";
import { middleStill } from "../../catalogue/stills.ts";
import { countText } from "../../lib/format.ts";
import { back, openStill } from "../../stage/stage.ts";
import { scanSample } from "../../state/scan.ts";
import { Still } from "../../ui/Still.tsx";
import { GlobeOfStills } from "./GlobeOfStills.tsx";
import { Samples } from "./Samples.tsx";
import styles from "./Search.module.css";
import { StillViewer } from "./StillViewer.tsx";

interface Props {
  open: boolean;
  query: string;
  still: number | undefined;
}

export function Search({ open, query, still }: Props) {
  const typed = query.trim() !== "";
  const films = searchFilms(query);
  const pressed = useRef<HTMLElement | null>(null);
  const last = useRef(0);
  if (still !== undefined) last.current = still;

  const look = (number: number, from: HTMLElement) => {
    pressed.current = from;
    openStill(number);
  };
  const lookAt = (film: FilmId, from: HTMLElement) => look(middleStill(film), from);

  return (
    <>
      <section aria-label="Search" className={styles.search} data-open={open || undefined} inert={!open || still !== undefined}>
        <div className={`scroll ${styles.scroll}`}>
          <div className={styles.top}>
            {!typed && (
              <>
                <h2 className="t20">Try one of these</h2>
                <Samples onPick={scanSample} />
              </>
            )}
            {typed && films.length > 0 && (
              <>
                <h2 className="t20">{countText(films.length, "film")}</h2>
                <ul className={`sideways ${styles.hits}`}>
                  {films.map((film) => (
                    <li key={film.id}>
                      <button type="button" className={`glass-card ${styles.hit}`} onClick={(e) => lookAt(film.id, e.currentTarget.querySelector("img") ?? e.currentTarget)}>
                        <Still film={film.id} width={96} height={72} />
                        <span className={styles.words}>
                          <span className="t17">{film.title}</span>
                          <span className="t15 muted">{lengthText(film)}</span>
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {typed && films.length === 0 && (
              <>
                <h2 className="t20">No film by that name</h2>
                <p className="body muted">SceneIt knows the {FILMS.length} films on this globe for now. A clip from any other film gets “No match”.</p>
              </>
            )}
          </div>
          <h2 className="t20">Our Catalogue</h2>
          <GlobeOfStills films={films} typed={typed} open={still !== undefined} onOpen={look} />
        </div>
      </section>
      <StillViewer still={last.current} open={open && still !== undefined} from={pressed} onClose={back} />
    </>
  );
}
