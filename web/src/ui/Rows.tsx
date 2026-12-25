// A row that leads somewhere, alone or in a list on a card.
import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon.tsx";
import styles from "./Rows.module.css";

interface Props {
  icon: IconName;
  label: string;
  note?: string;
  /** Red for something that says "this went wrong". */
  tone?: "plain" | "red";
  iconColor?: string;
  onPress: () => void;
}

export function Row({ icon, label, note, tone = "plain", iconColor = "var(--muted)", onPress }: Props) {
  return (
    <button type="button" className={styles.row} data-tone={tone} data-tall={note ? true : undefined} onClick={onPress}>
      <Icon name={icon} size={22} color={tone === "red" ? "var(--red)" : iconColor} />
      <span className={styles.words}>
        <span className="t17 w5">{label}</span>
        {note && <span className={`t15 muted ${styles.note}`}>{note}</span>}
      </span>
      <Icon name="right" size={18} color="var(--muted)" />
    </button>
  );
}

export function RowCard({ children }: { children: ReactNode }) {
  return <div className={`glass-card ${styles.card}`}>{children}</div>;
}
