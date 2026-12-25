// One thing to know, said once on top of a page, such as that a link was used already.
import { useRef } from "react";
import type { Note } from "../state/session.ts";
import { Fold } from "./Fold.tsx";
import { Icon } from "./Icon.tsx";
import styles from "./NoteLine.module.css";

export function NoteLine({ note }: { note: Note | null }) {
  // The words stay while they fold away.
  const last = useRef(note);
  if (note) last.current = note;
  const { good, text } = last.current ?? { good: true, text: "" };
  return (
    <div role="status">
      <Fold open={note !== null}>
        <p className={`t15 ${styles.note}`} data-good={good || undefined}><Icon name={good ? "check" : "alert"} size={20} weight={2.2} /><span>{text}</span></p>
      </Fold>
    </div>
  );
}
