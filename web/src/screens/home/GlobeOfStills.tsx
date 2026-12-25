// "Our Catalogue": a globe of stills from the films SceneIt knows. Films that don't fit what was typed grow dim.
import { memo, useEffect, useRef, useState, type FocusEvent, type MouseEvent, type PointerEvent } from "react";
import { CATALOGUE, FILMS, lengthText, type Film } from "../../catalogue/films.ts";
import { STILLS, STILLS_PER_FILM, middleStill } from "../../catalogue/stills.ts";
import { Globe } from "./globe.ts";
import styles from "./GlobeOfStills.module.css";

const ROW = new Map(FILMS.map((film, i) => [film.id, i]));
const NONE = -1;

const Tiles = memo(function Tiles({ fits }: { fits: string }) {
  const fitting = fits.split(" ");
  return STILLS.map((still, i) => (
    <button key={i} type="button" data-still data-i={i} className={styles.tile} tabIndex={i < FILMS.length ? 0 : -1}
      aria-label={`${CATALOGUE[still.film].title}, ${still.at} into the film`} data-dim={!fitting.includes(still.film) || undefined}
      style={{
        backgroundPosition: `${(still.index * 100) / (STILLS_PER_FILM - 1)}% ${((ROW.get(still.film) ?? 0) * 100) / (FILMS.length - 1)}%`,
        transform: `rotateY(${still.longitude.toFixed(2)}deg) rotateX(${still.latitude.toFixed(2)}deg) translateZ(var(--radius))`,
      }} />
  ));
});

/** True once something is needed, or else when the rest of the app has loaded and the browser has nothing to do. */
function useInTime(needed: boolean): boolean {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    // Safari can't tell when it is idle.
    const whenIdle = window.requestIdleCallback as typeof window.requestIdleCallback | undefined;
    const rest = () => { if (whenIdle) whenIdle(() => setIdle(true)); else window.setTimeout(() => setIdle(true), 1500); };
    if (document.readyState === "complete") rest();
    else window.addEventListener("load", rest, { once: true });
    return () => window.removeEventListener("load", rest);
  }, []);
  return idle || needed;
}

interface Props {
  /** The films that fit what was typed; all of them when nothing was. */
  films: Film[];
  typed: boolean;
  /** The search is open, so the globe can be seen. */
  awake: boolean;
  /** A still is open on top of it. */
  open: boolean;
  onOpen: (still: number, from: HTMLElement) => void;
}

export function GlobeOfStills({ films, typed, awake, open, onOpen }: Props) {
  const hasPictures = useInTime(awake);
  const ball = useRef<HTMLDivElement>(null);
  const globe = useRef<Globe | null>(null);
  const [under, setUnder] = useState(NONE);

  useEffect(() => {
    if (!ball.current) return;
    const made = new Globe(ball.current);
    globe.current = made;
    return () => made.end();
  }, []);

  const first = typed ? films[0]?.id : undefined;
  useEffect(() => {
    if (first) globe.current?.face(middleStill(first));
    else globe.current?.letGo();
  }, [first]);

  useEffect(() => {
    if (globe.current) globe.current.held = open || under !== NONE;
  }, [open, under]);

  const tileAt = (event: MouseEvent | FocusEvent) => (event.target as Element).closest<HTMLElement>("[data-i]");
  const move = (event: PointerEvent<HTMLElement>) => {
    if (!globe.current?.move(event)) return;
    setUnder(NONE);
    event.currentTarget.setPointerCapture(event.pointerId);
  };
  const up = () => globe.current?.up();
  const look = (event: PointerEvent) => {
    if (event.pointerType === "mouse" && event.buttons === 0) setUnder(Number(tileAt(event)?.dataset.i ?? NONE));
  };
  /** Whoever comes by with the Tab key gets the still they are on turned to the front, with its film's name under it. */
  const reach = (event: FocusEvent) => {
    const tile = tileAt(event);
    if (!tile?.matches(":focus-visible")) return;
    const still = Number(tile.dataset.i);
    globe.current?.face(still);
    setUnder(still);
  };
  const leave = () => {
    setUnder(NONE);
    if (!first) globe.current?.letGo();
  };
  const tap = (event: MouseEvent) => {
    const tile = tileAt(event);
    if (tile && !globe.current?.turned) onOpen(Number(tile.dataset.i), tile);
  };

  const pointed = under === NONE ? null : films.find((film) => film.id === STILLS[under].film);
  const named = pointed ?? (typed && films.length === 1 ? films[0] : null);
  return (
    <>
      <div className={styles.room} role="group" aria-label={`Globe of stills from the ${FILMS.length} films`} onPointerDown={(e) => globe.current?.down(e)} onPointerMove={move}
        onPointerUp={up} onPointerCancel={up} onPointerOver={look} onPointerLeave={() => setUnder(NONE)} onFocus={reach} onBlur={leave} onClick={tap}>
        <div className={styles.back} aria-hidden="true" />
        <div ref={ball} className={styles.ball} data-pictures={hasPictures || undefined}><Tiles fits={films.map((film) => film.id).join(" ")} /></div>
        <div className={styles.shade} aria-hidden="true" />
      </div>
      <p className={styles.caption} data-under={open || undefined} aria-live="polite">
        <span className={named ? "t17" : "t17 muted"}>{named ? named.title : "Tap a picture to open it"}</span>
        <span className="t15 muted">{named ? lengthText(named) : "Drag to spin the globe"}</span>
      </p>
    </>
  );
}
