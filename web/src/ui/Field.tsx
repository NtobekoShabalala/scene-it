// One thing to type. Its name sits inside the box and moves up to make room; what is wrong with it opens below.
import { useId, useRef, type InputHTMLAttributes, type ReactNode, type Ref } from "react";
import styles from "./Field.module.css";
import { Fold } from "./Fold.tsx";
import { Icon } from "./Icon.tsx";

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, "placeholder"> {
  label: string;
  /** What is wrong, in words. */
  wrong?: string | null;
  /** Shown under what is wrong, such as a way out of it. */
  help?: ReactNode;
  /** Something inside the box, at its end. */
  end?: ReactNode;
  ref?: Ref<HTMLInputElement>;
}

/** The words of a fault, which stay while they fold away. */
export function Wrong({ id, text, help }: { id?: string; text: string | null; help?: ReactNode }) {
  const last = useRef(text);
  if (text) last.current = text;
  return (
    <div id={id} role="status">
      <Fold open={text !== null}>
        <p className={`t15 ${styles.wrong}`}><Icon name="alert" size={18} /><span>{last.current}</span></p>
        {help}
      </Fold>
    </div>
  );
}

export function Field({ label, wrong = null, help, end, ref, ...rest }: Props) {
  const id = useId();
  return (
    <div>
      <div className={styles.box} data-wrong={wrong ? true : undefined}>
        <input {...rest} ref={ref} id={id} placeholder=" " autoCorrect="off" spellCheck={false} aria-invalid={wrong ? true : undefined} aria-describedby={`${id}-wrong`} />
        <label htmlFor={id}>{label}</label>
        {end}
      </div>
      <Wrong id={`${id}-wrong`} text={wrong} help={help} />
    </div>
  );
}
