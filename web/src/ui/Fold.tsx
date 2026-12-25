// A part that slides open and shut, pushing what is under it.
import type { ReactNode } from "react";
import styles from "./Fold.module.css";

interface Props {
  open: boolean;
  children: ReactNode;
  className?: string;
}

export function Fold({ open, children, className = "" }: Props) {
  return (
    <div className={`${styles.fold} ${className}`} data-open={open || undefined} inert={!open}>
      <div className={styles.inner}>{children}</div>
    </div>
  );
}
