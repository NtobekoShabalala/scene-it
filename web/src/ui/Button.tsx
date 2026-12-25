// The buttons. One pine Button per screen is the main action; the rest are glass.
import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import styles from "./Button.module.css";
import { Icon, type IconName } from "./Icon.tsx";

type Native = ButtonHTMLAttributes<HTMLButtonElement>;

interface ButtonProps extends Native {
  look?: "main" | "glass" | "danger";
  icon?: IconName;
  children: ReactNode;
  /** Something is on its way: the button stays, dimmed, and says so. */
  busy?: boolean;
  /** Not ready to be pressed. It can still be reached, so it can be read out. */
  off?: boolean;
}

const GLASS = { main: "glass-pine", glass: "glass", danger: "" };

export function Button({ look = "main", icon, children, busy = false, off = false, className = "", ...rest }: ButtonProps) {
  return (
    <button type="button" className={`${styles.button} ${GLASS[look]} ${className}`} data-look={look} data-dim={busy || off || undefined}
      aria-busy={busy || undefined} aria-disabled={off || undefined} {...rest}>
      {icon && <Icon name={icon} size={22} />}
      <span className={styles.label}>{children}</span>
    </button>
  );
}

interface RoundProps extends Native {
  icon: IconName;
  label: string;
  /** "over" is for on top of a picture, "bare" has no glass of its own. */
  look?: "glass" | "over" | "bare";
  color?: string;
  ref?: Ref<HTMLButtonElement>;
}

const ROUND = { glass: "glass", over: "glass-over", bare: "" };

export function RoundButton({ icon, label, look = "glass", color, className = "", ...rest }: RoundProps) {
  return (
    <button type="button" aria-label={label} className={`${styles.round} ${ROUND[look]} ${className}`} {...rest}>
      <Icon name={icon} size={22} color={color} />
    </button>
  );
}

interface TextButtonProps extends Native {
  icon?: IconName;
  children: ReactNode;
}

/** Mint words that do something, such as "Forgot password?". */
export function TextButton({ icon, children, className = "", ...rest }: TextButtonProps) {
  return (
    <button type="button" className={`${styles.text} ${className}`} {...rest}>
      {icon && <Icon name={icon} size={18} weight={2.4} />}
      {children}
    </button>
  );
}
