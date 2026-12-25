// The Home screen while a clip is being read: one phrase at a time under the working fingerprint, then the answer.
import { useEffect, useRef } from "react";
import { secondsText } from "../../lib/format.ts";
import { useStore } from "../../lib/store.ts";
import { openFilm, openNoMatch } from "../../stage/stage.ts";
import { addFind } from "../../state/finds.ts";
import { restScan, scan, type Scan } from "../../state/scan.ts";
import { RoundButton } from "../../ui/Button.tsx";
import { ClipPicture } from "../../ui/ClipPicture.tsx";
import { Phrase } from "../../ui/Phrase.tsx";
import { phraseFor } from "./phrases.ts";
import styles from "./Scanning.module.css";

/** Long enough to read "Found it" before its page opens. */
const FOUND_MS = 1100;

type Busy = Extract<Scan, { clip: unknown }>;

/** The words under the fingerprint. */
export function ScanWords({ now }: { now: Busy }) {
  const done = now.k === "done";
  const text = done ? (now.outcome.kind === "match" ? "Found it" : "No match") : phraseFor(now.stage);
  return (
    <>
      <Phrase text={text} done={done} className="t20 w6" />
      <span className="unseen" role="status">{done ? text : "Searching for your clip"}</span>
    </>
  );
}

export function Scanning({ now }: { now: Busy }) {
  const thumb = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (now.k !== "done") return;
    const { outcome, clip } = now;
    const timer = window.setTimeout(() => {
      if (outcome.kind === "none") openNoMatch(clip.thumb, thumb.current);
      else openFilm(outcome.film, { moment: { startS: outcome.startS, find: addFind(outcome).id }, from: thumb.current });
    }, FOUND_MS);
    return () => window.clearTimeout(timer);
  }, [now]);

  return (
    <section aria-label="Searching" className={styles.scanning}>
      <RoundButton icon="close" label="Cancel" className={styles.cancel} onClick={restScan} />
      <div className={styles.clip}>
        {now.clip.thumb && (
          <ClipPicture ref={thumb} thumb={now.clip.thumb} video={now.clip.video} playing={now.k !== "done"} className={styles.picture} alt="The first picture of your clip" />
        )}
        <div>
          <p className="t15 w6">Your clip</p>
          {now.clip.seconds !== null && <p className="t15 muted">{secondsText(now.clip.seconds)}</p>}
        </div>
      </div>
    </section>
  );
}

/** Keeps the last clip on the screen while it fades away. */
export function useBusyScan(): { now: Busy | null; last: Busy | null } {
  const state = useStore(scan);
  const last = useRef<Busy | null>(null);
  const now = "clip" in state ? state : null;
  if (now) last.current = now;
  return { now, last: last.current };
}
