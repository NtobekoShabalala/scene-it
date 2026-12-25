// Someone's own page: what they keep coming back to, and what to watch next.
import type { Person } from "../../account/accounts.ts";
import { WATCH_NEXT, titleOf, type TitleId } from "../../catalogue/films.ts";
import { countText } from "../../lib/format.ts";
import { savedFilms } from "../../lib/library.ts";
import { useStore } from "../../lib/store.ts";
import { ENOUGH, tasteOf, watchNext, type Taste } from "../../lib/taste.ts";
import { keeping } from "../../state/keeping.ts";
import { library } from "../../state/library.ts";
import { note as openNote } from "../../state/session.ts";
import { Icon, type IconName } from "../../ui/Icon.tsx";
import { NoteLine } from "../../ui/NoteLine.tsx";
import { Opening } from "../../ui/Opening.tsx";
import { SaveMark } from "../../ui/SaveButton.tsx";
import { Cover, Still } from "../../ui/Still.tsx";
import styles from "./MyPage.module.css";

function Trait({ icon, text, count }: { icon: IconName; text: string; count: string }) {
  return <li className={styles.trait}><Icon name={icon} size={22} color="var(--mint)" /><span className="t17 w5">{text}</span><span className="t15">{count}</span></li>;
}

function TasteCard({ taste }: { taste: Taste }) {
  return (
    <section className={`glass-card ${styles.taste}`}>
      <h2 className="t28">You keep coming back to {taste.kind}</h2>
      <div className={styles.three}>{taste.films.slice(0, 3).map((film) => <Still key={film} film={film} height={80} />)}</div>
      <p className="t15">{taste.films.length} of your {taste.total} saved films</p>
      <ul className={styles.traits}>
        {taste.decade && <Trait icon="calendar" text={`Mostly the ${taste.decade.start}s`} count={`${taste.decade.count} of ${taste.total}`} />}
        {taste.minutes !== null && <Trait icon="clock" text="Short films" count={`${taste.minutes} min on average`} />}
      </ul>
    </section>
  );
}

function EarlyCard({ saved }: { saved: TitleId[] }) {
  const more = ENOUGH - saved.length;
  return (
    <section className={`glass-card ${styles.taste}`}>
      <h2 className="t28">Save {saved.length ? `${more} more film${more === 1 ? "" : "s"}` : `${ENOUGH} films`}</h2>
      <p className={`body ${styles.then}`}>Then SceneIt can tell you what you keep coming back to.</p>
      <div className={styles.slots} role="img" aria-label={`${saved.length} of ${ENOUGH} films saved`}>
        {Array.from({ length: ENOUGH }, (_, i) => (
          <span key={i}><Cover film={saved[i] ?? null} width="100%" height={54} radius={14} />{!saved[i] && <Icon name="save" size={20} color="var(--muted)" />}</span>
        ))}
      </div>
    </section>
  );
}

function Suggestion({ film, why, large }: (typeof WATCH_NEXT)[number] & { film: TitleId; large: boolean }) {
  const { title, year } = titleOf(film);
  const words = (
    <div className={styles.words}>
      <p className="t13 muted">{year}</p>
      <h3 className={large ? "t20" : "t17"}>{title}</h3>
      <p className="t15 muted">{why}</p>
    </div>
  );
  return large ? (
    <article className={`glass-card ${styles.large}`}>
      <Still film={film} height={190} radius={0} />
      <div>{words}<SaveMark film={film} className="glass" /></div>
    </article>
  ) : (
    <li className={styles.small}><Still film={film} width={104} height={78} />{words}<SaveMark film={film} /></li>
  );
}

export function MyPage({ person, onAccount }: { person: Person; onAccount: () => void }) {
  const saved = savedFilms(useStore(library));
  const opening = useStore(keeping) === "opening" && saved.length === 0;
  const note = useStore(openNote);
  const taste = tasteOf(saved);
  const [first, ...others] = watchNext(saved);
  return (
    <div className="scroll">
      <div className={styles.page} data-rise>
        <header className={styles.head}>
          <h1 className="t34 clip-text">{person.name}</h1>
          <button type="button" className={`glass ${styles.account}`} onClick={onAccount}><Icon name="tune" size={20} />Account</button>
        </header>
        <div className={styles.note}><NoteLine note={note} /></div>
        {opening ? <Opening /> : taste ? <TasteCard taste={taste} /> : <EarlyCard saved={saved} />}
        <div className={styles.next}>
          <h2 className="t20">Watch next</h2>
          <p className="t15 muted">{saved.length ? "Based on your Watchlist" : "Based on the films SceneIt knows"}</p>
        </div>
        <Suggestion {...first} film={first.id} large />
        <ul className={`glass-card ${styles.list}`}>{others.map((other) => <Suggestion key={other.id} {...other} film={other.id} large={false} />)}</ul>
      </div>
    </div>
  );
}

/** "5 films and 2 playlists saved" */
export function keptText(films: number, playlists: number): string {
  if (films === 0) return "Films you save are kept here";
  return `${[countText(films, "film"), playlists && countText(playlists, "playlist")].filter(Boolean).join(" and ")} saved`;
}
