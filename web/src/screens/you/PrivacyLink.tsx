// To the page that says what an account keeps. The preview keeps nothing away from this device, so it has no need of it.
import { accounts } from "../../state/session.ts";
import styles from "./PrivacyLink.module.css";

export function PrivacyLink() {
  if (accounts.preview) return null;
  return <a className={`t13 mint w6 ${styles.link}`} href="/privacy" target="_blank" rel="noopener">What is kept, and where</a>;
}

/** To the page that says what SceneIt is. */
export function AboutLink() {
  return <a className={`t13 mint w6 ${styles.link}`} href="/about" target="_blank" rel="noopener">What SceneIt is</a>;
}
