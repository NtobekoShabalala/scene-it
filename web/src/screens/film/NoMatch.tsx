// No film came close enough. SceneIt says so instead of guessing.
import { FILMS } from "../../catalogue/films.ts";
import { back, clearStack, openSearch } from "../../stage/stage.ts";
import { Button, RoundButton } from "../../ui/Button.tsx";
import { Row, RowCard } from "../../ui/Rows.tsx";
import styles from "./NoMatch.module.css";

export function NoMatch({ thumb }: { thumb: string | null }) {
  return (
    <article className="room scroll" aria-label="No match">
      <div className={styles.page}>
        <RoundButton data-control icon="close" label="Close" onClick={back} />
        {thumb && (
          <div data-top className={styles.clip}>
            <img src={thumb} alt="The first picture of your clip" />
            <span data-over className="t13">Your clip</span>
          </div>
        )}
        <div data-words>
          <h1 className={`t34 ${styles.title}`}>No match</h1>
          <p className="body muted">SceneIt checked all {FILMS.length} films and isn’t sure enough to name one.</p>
          <div className={styles.list}><RowCard><Row icon="film" label={`Is it one of the ${FILMS.length} films?`} note="Search the list" onPress={() => openSearch()} /></RowCard></div>
          <div className={styles.again}><Button icon="clip" onClick={clearStack}>Try another clip</Button></div>
        </div>
      </div>
    </article>
  );
}
