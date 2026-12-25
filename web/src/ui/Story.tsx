// The film's story in two lines that end in "… See more". The rest, the facts and the keywords open in place and push
// what is below.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { factsOf, type Film } from "../catalogue/films.ts";
import { calm } from "../lib/motion.ts";
import { openSearch } from "../stage/stage.ts";
import { Icon } from "./Icon.tsx";
import styles from "./Story.module.css";

const OPEN_MS = 460;

/** As many whole words as fit in two lines together with "… See more". */
function fit(button: HTMLElement, short: HTMLElement, story: string): void {
  const words = story.split(/\s+/);
  const twoLines = 2 * Number.parseFloat(getComputedStyle(button).lineHeight) + 2;
  const fits = (count: number) => {
    short.textContent = `${words.slice(0, count).join(" ").replace(/[\s.,;:]+$/, "")}…`;
    return button.offsetHeight <= twoLines;
  };
  let [low, high] = [1, words.length - 1];
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (fits(middle)) low = middle;
    else high = middle - 1;
  }
  fits(low);
}

const More = ({ open }: { open: boolean }) => (
  <span className={styles.more}>{open ? "See less" : "See more"}<Icon name={open ? "up" : "down"} size={18} weight={2.4} /></span>
);

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="t15 muted">{label}</dt>
      <dd className="t15 w5">
        {label === "IMDb" ? (
          <span className={styles.score}><Star />{value} <span className="muted">out of 10</span></span>
        ) : (
          value.split(", ").map((part, i, all) => <span key={part}><span className={styles.whole}>{part}{i < all.length - 1 && ","}</span> </span>)
        )}
      </dd>
    </>
  );
}

const Star = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
    <path fill="var(--mint)" d="M12 3.2l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 17l-5.4 3 1.1-6.1L3.2 9.6l6.1-.8z" />
  </svg>
);

function Keywords({ words }: { words: string[] }) {
  return (
    <>
      <h2 className={`t20 ${styles.heading}`}>Keywords</h2>
      <ul className={styles.keywords}>
        {words.map((word) => (
          <li key={word}><button type="button" aria-label={`Search for ${word}`} onClick={() => openSearch(word)}><span className="glass t15">{word}</span></button></li>
        ))}
      </ul>
    </>
  );
}

export function Story({ film }: { film: Film }) {
  const [open, setOpen] = useState(false);
  const [height, setHeight] = useState<number>();
  /** The full text stays until it has closed. */
  const [shown, setShown] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const tease = useRef<HTMLButtonElement>(null);
  const short = useRef<HTMLSpanElement>(null);
  const full = useRef<HTMLDivElement>(null);
  const less = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    const measure = () => {
      if (!tease.current || !short.current || !full.current || !tease.current.offsetWidth) return;
      fit(tease.current, short.current, film.story);
      setHeight((open ? full : tease).current?.offsetHeight);
    };
    measure();
    const watcher = new ResizeObserver(measure);
    if (box.current) watcher.observe(box.current);
    void document.fonts.ready.then(measure);
    return () => watcher.disconnect();
  }, [film, open]);

  useEffect(() => {
    if (open || !shown) return;
    const timer = window.setTimeout(() => setShown(false), calm() ? 0 : OPEN_MS);
    return () => window.clearTimeout(timer);
  }, [open, shown]);

  const see = () => {
    setShown(true);
    setOpen(true);
    window.setTimeout(() => less.current?.focus({ preventScroll: true }), 0);
  };
  const close = () => {
    setOpen(false);
    window.setTimeout(() => tease.current?.focus({ preventScroll: true }), OPEN_MS + 20);
    // Closing from the end of a long text would leave people below it.
    const scroller = box.current?.closest(".scroll");
    if (!box.current || !scroller) return;
    const above = box.current.getBoundingClientRect().top - scroller.getBoundingClientRect().top - 150;
    if (above < 0) scroller.scrollBy({ top: above, behavior: calm() ? "auto" : "smooth" });
  };

  return (
    <div ref={box} className={styles.box} style={{ height }}>
      <button ref={tease} type="button" data-still className={`body ${styles.tease}`} aria-expanded={open} data-off={shown || undefined} onClick={see}>
        <span ref={short} /> <More open={false} />
      </button>
      <div ref={full} className={styles.full} data-off={!shown || undefined}>
        <p className="body">{film.story}</p>
        <div className={styles.rest} data-open={open || undefined}>
          <dl className={styles.facts}>{factsOf(film).map(([label, value]) => <Fact key={label} label={label} value={value} />)}</dl>
          <Keywords words={film.keywords} />
          <button ref={less} type="button" data-still className={`body ${styles.less}`} onClick={close}><More open /></button>
        </div>
      </div>
    </div>
  );
}
