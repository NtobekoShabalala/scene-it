// A still from the globe, opened: it springs out of the place it had there, with what film it is from and how to watch it.
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { CATALOGUE, lengthText } from "../../catalogue/films.ts";
import { STILLS, sheetPosition, sheetUrl } from "../../catalogue/stills.ts";
import { Spring, calm, eachFrame } from "../../lib/motion.ts";
import { RoundButton } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { SaveButton } from "../../ui/SaveButton.tsx";
import { Story } from "../../ui/Story.tsx";
import { StreamOn } from "../../ui/StreamOn.tsx";
import styles from "./StillViewer.module.css";

const TURN_DEG = -9;

/** Moves the picture from the still it was opened from to its own place. */
function springOut(picture: HTMLElement, from: HTMLElement | null): () => void {
  if (calm()) return () => undefined;
  const to = picture.getBoundingClientRect();
  const start = from?.isConnected ? from.getBoundingClientRect() : new DOMRect(to.left + to.width / 2 - 20, to.bottom, 40, 50);
  const [x, y] = [start.left + start.width / 2 - to.left - to.width / 2, start.top + start.height / 2 - to.top - to.height / 2];
  const size = start.width / to.width;
  const spring = new Spring(0, 210, 19);
  const pose = (at: number) => {
    const rest = 1 - at;
    picture.style.transform = `translate(${(x * rest).toFixed(1)}px, ${(y * rest).toFixed(1)}px) rotate(${(TURN_DEG * rest).toFixed(2)}deg) scale(${Math.max(0.02, size + (1 - size) * at).toFixed(4)})`;
  };
  pose(0);
  const stop = eachFrame((_, ms) => {
    pose(spring.step(1, ms));
    if (!spring.isAt(1, 0.0008)) return;
    picture.style.transform = "";
    stop();
  });
  return () => {
    stop();
    picture.style.transform = "";
  };
}

interface Props {
  /** Its number in STILLS; it stays while the viewer fades out. */
  still: number;
  open: boolean;
  from: RefObject<HTMLElement | null>;
  onClose: () => void;
}

export function StillViewer({ still, open, from, onClose }: Props) {
  const picture = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const shut = useRef<HTMLButtonElement>(null);
  const { film: id, index, at } = STILLS[still];
  const film = CATALOGUE[id];
  /** Its picture is a big one, so it isn't fetched before a still is opened. */
  const wasOpen = useRef(open);
  wasOpen.current ||= open;

  useLayoutEffect(() => {
    if (!open || !picture.current) return;
    scroller.current?.scrollTo({ top: 0 });
    return springOut(picture.current, from.current);
  }, [open, still, from]);

  useEffect(() => {
    if (!open) return;
    const opener = from.current;
    shut.current?.focus({ preventScroll: true });
    return () => opener?.focus({ preventScroll: true });
  }, [open, still, from]);

  return (
    <div role="dialog" aria-modal="true" aria-label={film.title} className={styles.viewer} data-open={open || undefined} inert={!open}
      onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <button type="button" data-still aria-label="Close" tabIndex={-1} className={styles.behind} onClick={onClose} />
      <div ref={scroller} className={`scroll ${styles.scroll}`} onClick={(e) => e.target === e.currentTarget && onClose()}>
        <div ref={picture} role="img" aria-label={`Still from ${film.title}`} className={styles.picture}
          style={{ aspectRatio: film.ratio, backgroundImage: wasOpen.current ? `url("${sheetUrl(id)}")` : undefined, backgroundPosition: sheetPosition(index) }} />
        <div className={styles.words}>
          <p className={`t15 w6 mint ${styles.time}`}><Icon name="clock" size={16} />{at} into the film</p>
          <h2 className="t28">{film.title}</h2>
          <p className="t15 muted">{lengthText(film)}</p>
          <Story key={id} film={film} />
          <div className={styles.save}><SaveButton film={id} /></div>
          <StreamOn film={film} />
        </div>
      </div>
      <RoundButton ref={shut} icon="close" label="Close" className={styles.close} onClick={onClose} />
    </div>
  );
}
