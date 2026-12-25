// Every film that was found, by day.
import { titleOf } from "../../catalogue/films.ts";
import { dateText, dayGroup, daysAgo, timeText } from "../../lib/format.ts";
import { useStore } from "../../lib/store.ts";
import { openFilm } from "../../stage/stage.ts";
import { keeping } from "../../state/keeping.ts";
import { Opening } from "../../ui/Opening.tsx";
import type { Find } from "../../lib/finds.ts";
import { SaveMark } from "../../ui/SaveButton.tsx";
import { StartsAt } from "../../ui/StartsAt.tsx";
import { Still } from "../../ui/Still.tsx";
import { Empty } from "./Empty.tsx";
import styles from "./History.module.css";

function groups(finds: Find[], now: number): [name: string, finds: Find[]][] {
  const byName = new Map<string, Find[]>();
  for (const find of finds) {
    const name = dayGroup(find.at, now);
    byName.set(name, [...(byName.get(name) ?? []), find]);
  }
  return [...byName];
}

export function History({ finds }: { finds: Find[] }) {
  const opening = useStore(keeping) === "opening";
  if (finds.length === 0 && opening) return <Opening />;
  if (finds.length === 0) return <Empty icon="history" title="Nothing found yet" text="Every film SceneIt finds for you is kept here." />;
  const now = Date.now();
  return groups(finds, now).map(([name, group]) => (
    <section key={name} className={styles.day}>
      <h2 className="t17 muted">{name}</h2>
      <ul className={`glass-card ${styles.list}`}>
        {group.map(({ id, film, startS, at }) => (
          <li key={id} data-row className={styles.row}>
            <button type="button" data-still className={styles.find} onClick={(e) => openFilm(film, { moment: { startS, find: id }, from: e.currentTarget })}>
              <Still film={film} width={104} height={78} />
              <span className={styles.words}>
                <span className="t17">{titleOf(film).title}</span>
                <StartsAt startS={startS} />
                <span className="t13 muted">{daysAgo(at, now) < 2 ? `Found at ${timeText(at)}` : `Found on ${dateText(at)}`}</span>
              </span>
            </button>
            <SaveMark film={film} />
          </li>
        ))}
      </ul>
    </section>
  ));
}
