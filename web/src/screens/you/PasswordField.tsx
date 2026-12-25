// A password to type, with an eye that shows it, and for a new one a row of eight marks that fill as it grows.
import { useState, type Ref } from "react";
import { PASSWORD_MIN } from "../../account/accounts.ts";
import { Field } from "../../ui/Field.tsx";
import { Fold } from "../../ui/Fold.tsx";
import { Icon } from "../../ui/Icon.tsx";
import styles from "./PasswordField.module.css";

interface Props {
  label: string;
  value: string;
  wrong: string | null;
  fresh: boolean;
  onChange: (value: string) => void;
  ref?: Ref<HTMLInputElement>;
}

export function PasswordField({ label, value, wrong, fresh, onChange, ref }: Props) {
  const [shown, setShown] = useState(false);
  return (
    <>
      <Field ref={ref} label={label} type={shown ? "text" : "password"} autoComplete={fresh ? "new-password" : "current-password"} autoCapitalize="none" value={value} wrong={wrong}
        onChange={(e) => onChange(e.target.value)}
        end={<button type="button" className={styles.eye} aria-label={shown ? "Hide password" : "Show password"} onClick={() => setShown(!shown)}><Icon name={shown ? "eyeOff" : "eye"} size={22} /></button>} />
      <Fold open={fresh}>
        <div className={styles.meter}>
          <div aria-hidden="true">{Array.from({ length: PASSWORD_MIN }, (_, i) => <i key={i} data-on={value.length > i || undefined} />)}</div>
          <p className="t13 muted">{PASSWORD_MIN} characters or more</p>
        </div>
      </Fold>
    </>
  );
}
