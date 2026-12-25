// Saving a film: the wide button on its page, and the small mark at the end of a row. Both open the playlists.
import { titleOf, type TitleId } from "../catalogue/films.ts";
import { isSaved, whereSaved } from "../lib/library.ts";
import { useStore } from "../lib/store.ts";
import { library } from "../state/library.ts";
import { keep } from "../state/saving.ts";
import { Icon } from "./Icon.tsx";
import styles from "./SaveButton.module.css";

function Mark({ saved }: { saved: boolean }) {
  return (
    <span className={styles.mark} data-saved={saved || undefined}>
      <Icon name="save" size={22} />
      <Icon name="saveFull" size={22} color="var(--mint)" className={styles.full} />
    </span>
  );
}

export function SaveButton({ film }: { film: TitleId }) {
  const mine = useStore(library);
  const saved = isSaved(mine, film);
  return (
    <button type="button" className={`glass ${styles.wide}`} data-saved={saved || undefined} onClick={() => keep(film)}>
      <Mark saved={saved} />
      <span className="clip-text">{saved ? whereSaved(mine, film) : "Save to Watchlist"}</span>
    </button>
  );
}

export function SaveMark({ film, className = "" }: { film: TitleId; className?: string }) {
  const mine = useStore(library);
  const saved = isSaved(mine, film);
  const { title } = titleOf(film);
  const label = saved ? `${title}, ${whereSaved(mine, film).replace("Saved", "saved")}. Change` : `Save ${title}`;
  return (
    <button type="button" aria-label={label} className={`${styles.small} ${className}`} onClick={() => keep(film)}>
      <Mark saved={saved} />
    </button>
  );
}
