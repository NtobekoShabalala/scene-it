// The last films found on this device. Before the first one, something to look at.
import { FILMS, titleOf } from "../../catalogue/films.ts";
import { whenText } from "../../lib/format.ts";
import { useStore } from "../../lib/store.ts";
import { openFilm, openSearch, openTab } from "../../stage/stage.ts";
import { finds } from "../../state/finds.ts";
import { CAN_UPLOAD } from "../../state/scan.ts";
import { shelf } from "../../state/shelf.ts";
import { TextButton } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { StartsAt } from "../../ui/StartsAt.tsx";
import { Still } from "../../ui/Still.tsx";
import styles from "./RecentlyFound.module.css";

const MOST = 6;

export function RecentlyFound() {
  const all = useStore(finds);
  if (all.length === 0) return <LookAround />;
  const now = Date.now();
  return (
    <section>
      <div className={styles.head}>
        <h2 className="t20">Recently found</h2>
        <TextButton onClick={() => { shelf.set("history"); openTab("library"); }}>See all<Icon name="right" size={16} /></TextButton>
      </div>
      <ul className={`sideways ${styles.row}`}>
        {all.slice(0, MOST).map(({ id, film, startS, at }) => (
          <li key={id}>
            <button type="button" data-row className={`glass-card ${styles.find}`} onClick={(e) => openFilm(film, { moment: { startS, find: id }, from: e.currentTarget })}>
              <Still film={film} width={96} height={72} />
              <span className={styles.words}>
                <span className="t13 muted">{whenText(at, now)}</span>
                <span className="t17 clip-text">{titleOf(film).title}</span>
                <StartsAt startS={startS} />
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Both lead to the search: it has the sample clips and the globe. */
function LookAround() {
  return (
    <button type="button" className={`glass-card ${styles.first}`} onClick={() => openSearch()}>
      <Icon name="film" color="var(--mint)" />
      <span className={styles.words}>
        <span className="t17">{CAN_UPLOAD ? "No clip handy?" : "See the films it knows"}</span>
        <span className="t15 muted">{CAN_UPLOAD ? "Try one of ours" : `${FILMS.length} films on a globe you can spin`}</span>
      </span>
      <Icon name="right" size={18} color="var(--muted)" />
    </button>
  );
}
