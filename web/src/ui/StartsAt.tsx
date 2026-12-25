// Where in the film a clip begins.
import { clockText } from "../lib/format.ts";
import { Icon } from "./Icon.tsx";
import styles from "./StartsAt.module.css";

export function StartsAt({ startS }: { startS: number | null }) {
  return (
    <span className={`t15 w6 mint ${styles.at}`}>
      <Icon name={startS === null ? "cut" : "clock"} size={16} />
      {startS === null ? "Several scenes" : `${clockText(startS)} into the film`}
    </span>
  );
}
