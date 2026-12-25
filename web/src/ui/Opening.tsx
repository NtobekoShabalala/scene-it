// Stands in for someone's library while it is on its way from their account. It is only seen when that takes a while.
import styles from "./Opening.module.css";

export const Opening = () => <p role="status" className={`body muted ${styles.opening}`}>Opening your library…</p>;
