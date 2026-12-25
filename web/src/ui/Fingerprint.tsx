// The fingerprint: the one big button on Home, and the thing that works while a clip is being read.
import { useEffect, useImperativeHandle, useRef, type PointerEvent, type Ref } from "react";
import styles from "./Fingerprint.module.css";
import { Print, type PrintMode } from "./fingerprint.ts";

export interface FingerprintHandle {
  element: HTMLElement | null;
}

interface Props {
  mode: PrintMode;
  progress?: number;
  label: string;
  onPress?: () => void;
  /** Shows once, on its own, what the button is for. */
  intro?: boolean;
  /** The soft light behind it. */
  halo?: boolean;
  className?: string;
  ref?: Ref<FingerprintHandle>;
}

const picture = (name: string) => `/print/${name}.webp`;

export function Fingerprint({ mode, progress = 0, label, onPress, intro = false, halo = true, className = "", ref }: Props) {
  const button = useRef<HTMLButtonElement>(null);
  const lens = useRef<HTMLSpanElement>(null);
  const deep = useRef<HTMLSpanElement>(null);
  const gloss = useRef<HTMLImageElement>(null);
  const base = useRef<HTMLImageElement>(null);
  const lit = useRef<HTMLImageElement>(null);
  const beam = useRef<HTMLSpanElement>(null);
  const bloom = useRef<HTMLSpanElement>(null);
  const print = useRef<Print | null>(null);
  useImperativeHandle(ref, () => ({ element: button.current }), []);

  useEffect(() => {
    const parts = {
      button: button.current, lens: lens.current, deep: deep.current, gloss: gloss.current,
      base: base.current, lit: lit.current, beam: beam.current, bloom: bloom.current,
    };
    if (Object.values(parts).some((part) => !part)) return;
    const made = new Print(parts as ConstructorParameters<typeof Print>[0], { intro });
    print.current = made;
    return () => made.end();
  }, [intro]);

  useEffect(() => {
    const p = print.current;
    if (!p) return;
    if (mode === "scan" && p.mode !== "scan") p.begin();
    if (mode === "done" && p.mode !== "done") p.cheer();
    p.mode = mode;
  }, [mode]);

  useEffect(() => {
    if (print.current) print.current.progress = progress;
  }, [progress]);

  const touch = (event: PointerEvent) => print.current?.touch(event, event.type === "pointerdown");
  // A mouse stays over the button after a click; a finger is gone.
  const release = (event: PointerEvent) => print.current?.release(event.type !== "pointerup" || event.pointerType !== "mouse");

  return (
    <button ref={button} type="button" data-still aria-label={label} className={`${styles.print} ${className}`} data-busy={mode === "scan" || undefined}
      onClick={onPress} onPointerMove={touch} onPointerDown={touch} onPointerUp={release} onPointerLeave={release} onPointerCancel={release}>
      {halo && <span className={styles.halo} />}
      <span className={styles.rings}><i /><i /><i /></span>
      <span ref={lens} className={styles.lens}>
        <span className={styles.glass}>
          <img src={picture("body")} alt="" draggable={false} />
          <span ref={deep} className={styles.deep}>
            <img src={picture("under")} alt="" draggable={false} />
            <img ref={base} src={picture("print")} alt="" draggable={false} />
            <img ref={lit} src={picture("print")} alt="" draggable={false} className={styles.lit} />
            <span ref={beam} className={styles.beam} />
            <span ref={bloom} className={styles.bloom} />
          </span>
        </span>
        <img ref={gloss} src={picture("gloss")} alt="" draggable={false} />
      </span>
    </button>
  );
}
