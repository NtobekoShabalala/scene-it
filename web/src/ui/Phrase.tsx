// What SceneIt is doing right now, written out letter by letter, with light passing over it.
import { useEffect, useRef } from "react";
import { calm } from "../lib/motion.ts";
import styles from "./Phrase.module.css";

const LETTER_MS = 26;

export function Phrase({ text, done = false, className = "" }: { text: string; done?: boolean; className?: string }) {
  const el = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const word = el.current;
    if (!word) return;
    if (calm() || done) {
      word.textContent = text;
      return;
    }
    let count = 1;
    word.textContent = text.slice(0, count) || "\u00a0";
    const timer = window.setInterval(() => {
      word.textContent = text.slice(0, ++count) || "\u00a0";
      if (count >= text.length) window.clearInterval(timer);
    }, LETTER_MS);
    return () => window.clearInterval(timer);
  }, [text, done]);
  return <span ref={el} aria-hidden="true" className={`${styles.phrase} ${className}`} data-done={done || undefined} />;
}
