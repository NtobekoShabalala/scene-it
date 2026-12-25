// Six boxes for the six digits of a code. One real input lies over them, so pasting and a phone's own suggestion work.
import { useState, type Ref } from "react";
import { CODE_LENGTH } from "../../account/accounts.ts";
import { Wrong } from "../../ui/Field.tsx";
import styles from "./CodeBoxes.module.css";

interface Props {
  value: string;
  wrong: string | null;
  onChange: (digits: string) => void;
  ref?: Ref<HTMLInputElement>;
}

export function CodeBoxes({ value, wrong, onChange, ref }: Props) {
  const [focused, setFocused] = useState(false);
  const at = Math.min(CODE_LENGTH - 1, value.length);
  return (
    <div>
      <div className={styles.code} data-wrong={wrong ? true : undefined}>
        <div className={styles.boxes} aria-hidden="true">
          {Array.from({ length: CODE_LENGTH }, (_, i) => (
            <span key={i} className={`t28 ${styles.box}`} data-now={(focused && i === at) || undefined}>
              {value[i] ?? ""}
              {focused && i === at && !value[i] && <i />}
            </span>
          ))}
        </div>
        <input ref={ref} type="text" inputMode="numeric" autoComplete="one-time-code" aria-label={`The ${CODE_LENGTH} digits from the email`} aria-invalid={wrong ? true : undefined}
          value={value} onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, CODE_LENGTH))} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} />
      </div>
      <Wrong text={wrong} />
    </div>
  );
}
