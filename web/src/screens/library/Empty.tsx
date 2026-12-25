// A part of the Library with nothing in it yet, and the way to put something there.
import { openTab } from "../../stage/stage.ts";
import { Button } from "../../ui/Button.tsx";
import { Icon, type IconName } from "../../ui/Icon.tsx";
import styles from "./Empty.module.css";

export function Empty({ icon, title, text }: { icon: IconName; title: string; text: string }) {
  return (
    <div className={styles.empty}>
      <span className={`glass-card ${styles.icon}`}><Icon name={icon} size={44} weight={1.6} color="var(--mint)" /></span>
      <h2 className="t28">{title}</h2>
      <p className="body muted">{text}</p>
      <Button icon="clip" onClick={() => openTab("home")}>Scan a clip</Button>
    </div>
  );
}
