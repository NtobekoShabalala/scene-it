// The tick at the end of a row that can be chosen. The row itself is the control.
import { Icon } from "./Icon.tsx";
import styles from "./Checkbox.module.css";

export function Checkbox({ on }: { on: boolean }) {
  return <span className={styles.box} data-on={on || undefined} aria-hidden="true"><Icon name="check" size={18} color="var(--bg)" weight={3} /></span>;
}
