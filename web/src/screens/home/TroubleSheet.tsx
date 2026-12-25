// When a clip can't be read: what went wrong, and the next thing to do.
import { useRef } from "react";
import type { ErrorCopy } from "../../lib/errors.ts";
import { useStore } from "../../lib/store.ts";
import { restScan, scan } from "../../state/scan.ts";
import { Button } from "../../ui/Button.tsx";
import { Icon } from "../../ui/Icon.tsx";
import { Sheet } from "../../ui/Sheet.tsx";
import styles from "./TroubleSheet.module.css";

export function TroubleSheet({ onChoose, onSample }: { onChoose: () => void; onSample: () => void }) {
  const state = useStore(scan);
  const last = useRef<ErrorCopy | null>(null);
  if (state.k === "trouble") last.current = state.copy;
  const copy = last.current;
  const again = state.k === "trouble" ? state.again : null;
  return (
    <Sheet open={state.k === "trouble"} label={copy?.title ?? "Something went wrong"} role="alertdialog" onClose={restScan}>
      {copy && (
        <>
          <Icon name="alert" size={32} color="var(--amber)" />
          <h2 className={`t28 ${styles.title}`}>{copy.title}</h2>
          <p className="body muted">{copy.text}</p>
          {copy.command && <code className={`t15 w6 ${styles.command}`}>{copy.command}</code>}
          <div className={styles.buttons}>
            {again ? <Button onClick={again}>Try again</Button>
              : copy.action === "sample" ? <Button icon="play" onClick={() => { restScan(); onSample(); }}>Try a sample clip</Button>
              : <Button icon="clip" onClick={() => { restScan(); onChoose(); }}>Choose another clip</Button>}
            <Button look="glass" onClick={restScan}>Cancel</Button>
          </div>
        </>
      )}
    </Sheet>
  );
}
