// A round search button that opens out into a bar to type in.
import { useEffect, useRef } from "react";
import { Icon } from "./Icon.tsx";
import styles from "./SearchBar.module.css";

interface Props {
  open: boolean;
  /** What can be searched, such as "Search our catalogue". */
  label: string;
  value: string;
  onChange: (value: string) => void;
  onOpen: () => void;
  onClose: () => void;
  hidden?: boolean;
}

export function SearchBar({ open, label, value, onChange, onOpen, onClose, hidden = false }: Props) {
  const field = useRef<HTMLInputElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const was = useRef(open);

  // With a mouse there is a keyboard too, so typing can start at once. On a phone the keyboard would cover the page.
  useEffect(() => {
    if (open === was.current) return;
    was.current = open;
    if (!open) {
      if (document.activeElement === field.current) button.current?.focus({ preventScroll: true });
      return;
    }
    if (!window.matchMedia("(hover: hover)").matches) return;
    const timer = window.setTimeout(() => field.current?.focus({ preventScroll: true }), 260);
    return () => window.clearTimeout(timer);
  }, [open]);

  return (
    <>
      <div role="search" className={`glass ${styles.bar}`} data-open={open || undefined} data-hidden={hidden || undefined} inert={hidden}>
        <label className={styles.typing} inert={!open}>
          <span className={styles.glyph}><Icon name="search" size={20} color="var(--muted)" /></span>
          <input ref={field} type="search" enterKeyHint="search" autoComplete="off" aria-label={label} placeholder={label} value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              if (e.key === "Enter") e.currentTarget.blur();
            }} />
        </label>
        <button ref={button} type="button" data-still aria-label={label} className={styles.opener} inert={open} onClick={onOpen}><Icon name="search" size={22} /></button>
      </div>
      <button type="button" aria-label="Close search" className={styles.close} data-open={open || undefined} inert={!open} onClick={onClose}><Icon name="close" size={22} /></button>
    </>
  );
}
