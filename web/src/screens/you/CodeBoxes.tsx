// A box for every digit of a code. One real input lies over them, so pasting and a phone's own suggestion work. There are
// six, and more when someone types on, because the service can be set to longer codes.
import { useState, type Ref } from "react";
import { CODE_LENGTHS, CODE_MIN } from "../../account/accounts.ts";
import { Wrong } from "../../ui/Field.tsx";
import styles from "./CodeBoxes.module.css";

interface Props {
  value: string;
  wrong: string | null;
  /** `atOnce`: all of it was put there in one go, by pasting or by the phone. */
  onChange: (digits: string, atOnce: boolean) => void;
  ref?: Ref<HTMLInputElement>;
}

const MOST = CODE_LENGTHS[CODE_LENGTHS.length - 1];

export function CodeBoxes({ value, wrong, onChange, ref }: Props) {
  const [focused, setFocused] = useState(false);
  const boxes = CODE_LENGTHS.find((n) => n >= value.length) ?? MOST;
  const at = Math.min(boxes - 1, value.length);
  const change = (text: string) => {
    const digits = text.replace(/\D/g, "").slice(0, MOST);
    // One digit more, or another one in its place, was typed. Anything else came in one go.
    const others = [...digits].filter((digit, i) => digit !== value[i]).length;
    onChange(digits, digits.length >= CODE_MIN && others > 1);
  };
  return (
    <div>
      <div className={styles.code} data-wrong={wrong ? true : undefined}>
        <div className={styles.boxes} data-many={boxes > CODE_MIN || undefined} aria-hidden="true">
          {Array.from({ length: boxes }, (_, i) => (
            <span key={i} className={`t28 ${styles.box}`} data-now={(focused && i === at) || undefined}>
              {value[i] ?? ""}
              {focused && i === at && !value[i] && <i />}
            </span>
          ))}
        </div>
        <input ref={ref} type="text" inputMode="numeric" autoComplete="one-time-code" aria-label="Code from the email" aria-invalid={wrong ? true : undefined}
          value={value} onChange={(e) => change(e.target.value)} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} />
      </div>
      <Wrong text={wrong} />
    </div>
  );
}
