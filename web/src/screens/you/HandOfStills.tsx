// Four film stills held like cards. They are dealt again when the form changes, and keep going while someone waits.
import { useEffect, useRef, useState, type PointerEvent, type Ref } from "react";
import { stillUrl, type TitleId } from "../../catalogue/films.ts";
import { calm } from "../../lib/motion.ts";
import styles from "./HandOfStills.module.css";

const CARDS = 4;
const DEAL_MS = 720;
/** By then the front card is behind the others, and can become another film unseen. */
const BEHIND_MS = 300;
const DECK: TitleId[] = ["one_week", "the_immigrant", "cosmos_laundromat", "the_skeleton_dance", "big_buck_bunny", "felix_busts_a_bubble", "tears_of_steel"];

const handFor = (top: TitleId | null) => (top ? [top, ...DECK.filter((id) => id !== top)] : DECK).slice(0, CARDS);

interface Props {
  /** A film that stays on top, because it is the one about to be saved. */
  hold: TitleId | null;
  /** When this changes, the cards are dealt. */
  about: string;
  busy: boolean;
  /** The card in front. */
  front?: Ref<HTMLImageElement>;
}

export function HandOfStills({ hold, about, busy, front }: Props) {
  const [hand, setHand] = useState(() => ({ films: handFor(hold), turn: 0 }));
  const seen = useRef({ about, hold });

  useEffect(() => {
    if (seen.current.hold !== hold) setHand({ films: handFor(hold), turn: 0 });
    seen.current.hold = hold;
  }, [hold]);

  useEffect(() => {
    if (hold || calm()) return;
    const timers: number[] = [];
    const deal = () => {
      setHand((was) => ({ ...was, turn: was.turn + 1 }));
      timers.push(window.setTimeout(() => setHand(({ films, turn }) => {
        const gone = (turn - 1) % CARDS;
        const after = DECK[(DECK.indexOf(films[(gone + CARDS - 1) % CARDS]) + 1) % DECK.length];
        const next = films.includes(after) ? DECK.find((id) => !films.includes(id)) ?? after : after;
        return { turn, films: films.map((film, i) => (i === gone ? next : film)) };
      }), BEHIND_MS));
    };
    if (seen.current.about !== about) deal();
    seen.current.about = about;
    const going = busy ? window.setInterval(deal, DEAL_MS) : 0;
    return () => {
      window.clearInterval(going);
      timers.forEach(window.clearTimeout);
    };
  }, [about, busy, hold]);

  return (
    <div className={styles.hand} data-busy={(busy && hold !== null) || undefined} aria-hidden="true">
      {hand.films.map((film, i) => {
        const slot = (((i - hand.turn) % CARDS) + CARDS) % CARDS;
        return <img key={i} ref={slot === 0 ? front : undefined} src={stillUrl(film)} alt="" draggable={false} data-slot={slot} />;
      })}
    </div>
  );
}

/** The cards lean a little toward a mouse. */
export function lean(event: PointerEvent<HTMLElement>): void {
  if (event.pointerType !== "mouse" || calm()) return;
  const box = event.currentTarget.getBoundingClientRect();
  event.currentTarget.style.setProperty("--lean-x", `${(((event.clientX - box.left) / box.width - 0.5) * 12).toFixed(1)}px`);
  event.currentTarget.style.setProperty("--lean-y", `${(((event.clientY - box.top) / box.height - 0.5) * 12).toFixed(1)}px`);
}

export function upright(event: PointerEvent<HTMLElement>): void {
  event.currentTarget.style.removeProperty("--lean-x");
  event.currentTarget.style.removeProperty("--lean-y");
}
