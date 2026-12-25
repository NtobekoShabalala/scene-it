// A film's page. Opened from a find, it also shows where the clip starts, and lets people say the answer is wrong.
import { useRef, useState, type RefObject } from "react";
import { CATALOGUE, heroUrl, lengthText, titleOf, type Film, type FilmId } from "../../catalogue/films.ts";
import { clockText } from "../../lib/format.ts";
import { calm } from "../../lib/motion.ts";
import type { Moment } from "../../lib/nav.ts";
import { back, openFilm, openSearch } from "../../stage/stage.ts";
import { RoundButton } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Row, RowCard } from "../../ui/Rows.tsx";
import { SaveButton } from "../../ui/SaveButton.tsx";
import { Still } from "../../ui/Still.tsx";
import { Story } from "../../ui/Story.tsx";
import { StreamOn } from "../../ui/StreamOn.tsx";
import styles from "./FilmPage.module.css";
import { WrongSheet } from "./WrongSheet.tsx";

/** Three moments for a clip that cuts between scenes, and which part of each picture to show. */
const SCENES: Partial<Record<FilmId, [url: string, position: string][]>> = {
  tears_of_steel: [["/stills/tears_of_steel-3.webp", "34% 50%"], ["/stills/tears_of_steel-2.webp", "30% 50%"], ["/stills/tears_of_steel.webp", "62% 50%"]],
};
const SCENES_HEIGHT = 288;

function Picture({ film, moment }: { film: Film; moment?: Moment }) {
  const scenes = moment?.startS === null ? SCENES[film.id] : undefined;
  const at = moment?.startS ?? null;
  return (
    <div data-top className={styles.top} style={{ height: scenes ? SCENES_HEIGHT : film.hero.height }}>
      <div data-hero className={styles.hero}>
        {scenes ? (
          scenes.map(([url, position]) => <img key={url} src={url} alt="" style={{ objectPosition: position }} />)
        ) : (
          <img src={heroUrl(film.id)} alt={film.hero.alt} style={{ objectPosition: film.hero.position }} />
        )}
      </div>
      <div data-over className={styles.shade} />
      {at !== null && <div data-over className={styles.scrub}><span style={{ width: `${((at / film.seconds) * 100).toFixed(1)}%` }} /></div>}
    </div>
  );
}

function When({ film, moment }: { film: Film; moment: Moment }) {
  if (moment.startS === null) {
    return <p className={`t15 ${styles.scenes}`}><Icon name="cut" size={20} color="var(--mint)" />Your clip cuts between scenes, so there’s no single start time.</p>;
  }
  return (
    <p className={`t15 ${styles.when}`}>
      <span className="mint w6">Your clip starts at {clockText(moment.startS)}</span>
      <span className="muted"><span className="unseen">The film lasts </span>{clockText(film.seconds)}</span>
    </p>
  );
}

/** Once the picture has scrolled away, a bar with the film's name keeps the text clear of the back button. */
function useScrolling(bar: RefObject<HTMLDivElement | null>, title: RefObject<HTMLHeadingElement | null>) {
  return (scroller: HTMLElement) => {
    const top = scroller.querySelector<HTMLElement>("[data-top]");
    const hero = scroller.querySelector<HTMLElement>("[data-hero]");
    if (!top || !hero || !bar.current || !title.current) return;
    const y = Math.max(0, scroller.scrollTop);
    // The picture sinks back as the page moves over it.
    if (y < top.offsetHeight + 120 && !calm()) hero.style.transform = `translateY(${(y * 0.34).toFixed(1)}px) scale(${(1 + y * 0.0004).toFixed(4)})`;
    const part = (from: number, over: number) => Math.max(0, Math.min(1, (y - from) / over)).toFixed(2);
    const barHeight = bar.current.offsetHeight;
    const titleEnd = title.current.getBoundingClientRect().bottom - scroller.getBoundingClientRect().top + y;
    bar.current.style.setProperty("--bar-shown", part(top.offsetHeight - barHeight - 12, 40));
    bar.current.style.setProperty("--name-shown", part(titleEnd - barHeight, 20));
  };
}

export function FilmPage({ film: id, moment }: { film: FilmId; moment?: Moment }) {
  const film = CATALOGUE[id];
  const bar = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const [wrong, setWrong] = useState(false);
  const scrolled = useScrolling(bar, title);
  return (
    <article className={`room ${styles.page}`} aria-label={film.title}>
      <RoundButton data-control icon="back" look="over" label="Back" className={styles.back} onClick={back} />
      <div ref={bar} className={styles.bar} aria-hidden="true"><span className="t17 clip-text">{film.title}</span></div>
      <div className="scroll" onScroll={(e) => scrolled(e.currentTarget)}>
        <Picture film={film} moment={moment} />
        <div data-words className={styles.words}>
          <div>
            {moment && <When film={film} moment={moment} />}
            <h1 ref={title} className={`t34 ${styles.title}`}>{film.title}</h1>
            <p className={`t15 muted ${styles.short}`}>{lengthText(film)}</p>
          </div>
          <Story film={film} />
          <div className={styles.save}><SaveButton film={id} /></div>
          <StreamOn film={film} />
          <Keywords words={film.keywords} />
          <YouMayLike film={film} />
          {moment && <div className={styles.wrong}><RowCard><Row icon="flag" label="Wrong film?" note="Report a wrong answer" tone="red" onPress={() => setWrong(true)} /></RowCard></div>}
        </div>
      </div>
      {moment && <WrongSheet film={film} moment={moment} open={wrong} onClose={() => setWrong(false)} />}
    </article>
  );
}

function Keywords({ words }: { words: string[] }) {
  return (
    <section className={styles.section}>
      <h2 className="t20">Keywords</h2>
      <ul className={styles.keywords}>
        {words.map((word) => (
          <li key={word}><button type="button" aria-label={`Search for ${word}`} onClick={() => openSearch(word)}><span className="glass t15">{word}</span></button></li>
        ))}
      </ul>
    </section>
  );
}

function YouMayLike({ film }: { film: Film }) {
  return (
    <section className={styles.section}>
      <h2 className="t20">You may also like</h2>
      <ul className={`sideways ${styles.alike}`}>
        {film.alike.map(({ id, why }) => (
          <li key={id}>
            <button type="button" className={styles.other} onClick={(e) => openFilm(id, { from: e.currentTarget })}>
              <Still film={id} width={148} height={111} radius={20} />
              <span className={`t15 w6 ${styles.name}`}>{titleOf(id).title}</span>
              <span className="t13 muted">{why}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
