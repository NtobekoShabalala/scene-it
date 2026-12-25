// A sheet that comes up from the bottom. It closes with its X, the scrim, Escape, going back, or a pull downward. Any screen can hold
// one: it is drawn in a room of its own, above the screens and the tab bar.
import { useEffect, useRef, type PointerEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { createStore, useStore } from "../lib/store.ts";
import { cover } from "../stage/stage.ts";
import styles from "./Sheet.module.css";

const room = createStore<HTMLElement | null>(null);

/** The place where sheets are drawn. */
export const SheetRoom = () => <div ref={room.set} />;

interface Props {
  open: boolean;
  label: string;
  onClose: () => void;
  children: ReactNode;
  /** What gets the cursor when it opens. Without one, the sheet itself does. */
  focus?: RefObject<HTMLElement | null>;
  role?: "dialog" | "alertdialog";
}

const CLOSE_PULL_PX = 110;
const FLICK_PX_PER_MS = 0.7;
const FLICK_MIN_PX = 24;

/** The sheet follows the finger, then closes or springs back. */
function pull(event: PointerEvent, sheet: HTMLElement, close: () => void): void {
  const startY = event.clientY;
  const startedAt = performance.now();
  let y = 0;
  const move = (e: globalThis.PointerEvent) => {
    const far = e.clientY - startY;
    y = far > 0 ? far : Math.max(-10, far * 0.12);
    sheet.style.transition = "none";
    sheet.style.transform = `translateY(${y.toFixed(1)}px)`;
  };
  const end = () => {
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", end);
    window.removeEventListener("pointercancel", end);
    sheet.style.transition = "";
    sheet.style.transform = "";
    const flicked = y > FLICK_MIN_PX && y / Math.max(16, performance.now() - startedAt) > FLICK_PX_PER_MS;
    if (y > CLOSE_PULL_PX || flicked) close();
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", end);
  window.addEventListener("pointercancel", end);
}

export function Sheet({ open, label, onClose, children, focus, role = "dialog" }: Props) {
  const sheet = useRef<HTMLElement>(null);
  const closing = useRef(onClose);
  closing.current = onClose;

  useEffect(() => {
    if (!open) return;
    const before = document.activeElement;
    const timer = window.setTimeout(() => (focus?.current ?? sheet.current)?.focus({ preventScroll: true }), 60);
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopImmediatePropagation();
      closing.current();
    };
    window.addEventListener("keydown", onKey, true);
    const uncover = cover(() => closing.current());
    return () => {
      window.clearTimeout(timer);
      uncover();
      window.removeEventListener("keydown", onKey, true);
      if (before instanceof HTMLElement && before.isConnected) before.focus({ preventScroll: true });
    };
  }, [open, focus]);

  const place = useStore(room);
  if (!place) return null;
  return createPortal(
    <div className={styles.over} data-open={open || undefined} inert={!open}>
      <button type="button" className={styles.scrim} aria-label="Close" tabIndex={-1} data-still onClick={onClose} />
      <section ref={sheet} className={`glass-sheet ${styles.sheet}`} role={role} aria-modal="true" aria-label={label} tabIndex={-1}>
        <div className={styles.grip} aria-hidden="true" onPointerDown={(e) => sheet.current && pull(e, sheet.current, onClose)} />
        {children}
      </section>
    </div>,
    place,
  );
}
