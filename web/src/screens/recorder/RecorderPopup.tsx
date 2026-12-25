// "Tap to scan": the fingerprint leaves the app and floats over the video that is playing, watches for up to 30 seconds,
// and stops by itself when it finds the film. The X always stops it.
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import type { StageName } from "../../api/types.ts";
import { SAMPLES, type Sample } from "../../catalogue/samples.ts";
import { titleOf, type FilmId } from "../../catalogue/films.ts";
import { outcomeOf, type Outcome } from "../../lib/answer.ts";
import { follow, replay, wait } from "../../lib/follow.ts";
import { clockText } from "../../lib/format.ts";
import { calm } from "../../lib/motion.ts";
import { useStore } from "../../lib/store.ts";
import { cover, focusPage, openFilm } from "../../stage/stage.ts";
import { addFind } from "../../state/finds.ts";
import { endRecorder, pose, pressedForRecorder, recorder, type Recorder } from "../../state/recorder.ts";
import { Button, RoundButton } from "../../ui/Button.tsx";
import { Fingerprint } from "../../ui/Fingerprint.tsx";
import { Phrase } from "../../ui/Phrase.tsx";
import { StartsAt } from "../../ui/StartsAt.tsx";
import { Still } from "../../ui/Still.tsx";
import { phraseFor } from "../home/phrases.ts";
import styles from "./RecorderPopup.module.css";
import { VideoApp } from "./VideoApp.tsx";
import { useFloating } from "./useFloating.ts";

type Step = "home" | "switch" | "watch" | "found" | "none" | "stopped" | "away";

const LIMIT_S = 30;
const RADIUS = 79;
const RING = 2 * Math.PI * RADIUS;
/** The tip stays this long before the recording starts by itself. */
const TIP_MS = 2900;
/** It watches this long before the matcher starts on what it saw. */
const LOOK_MS = 2600;
const LEAVE_MS = 680;

/** Each time, the video app has the next sample clip on. */
let turn = 0;

function Card({ label, on, children }: { label: string; on: boolean; children: ReactNode }) {
  return <section data-row aria-label={label} className={`glass-sheet ${styles.card}`} data-on={on || undefined} inert={!on}>{children}</section>;
}

/** How big the fingerprint is in the pop-up. */
const DISC_PX = 144;

/** Where the fingerprint starts, as variables for the style sheet: it moves from there to its place in the pop-up. */
function startOf(from: Recorder["from"]) {
  return from ? { "--from-x": `${from.x}px`, "--from-y": `${from.y}px`, "--size": `${from.size}px`, "--fit": DISC_PX / from.size } as CSSProperties : undefined;
}

function Popup({ from }: { from: Recorder["from"] }) {
  const [step, setStep] = useState<Step>("home");
  const [sample, setSample] = useState<Sample>(() => SAMPLES[turn % SAMPLES.length]);
  const [stage, setStage] = useState<StageName | null>(null);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [seconds, setSeconds] = useState(0);
  const popup = useRef<HTMLDivElement>(null);
  const found = useRef<HTMLDivElement>(null);
  const hold = useFloating(popup, step === "switch" || step === "watch");

  // The app steps back, and the tip says what to do next.
  useEffect(() => {
    const next = window.setTimeout(() => {
      setStep("switch");
      pose.set("back");
    }, 60);
    const begin = window.setTimeout(() => setStep((was) => (was === "switch" ? "watch" : was)), TIP_MS);
    return () => [next, begin].forEach(window.clearTimeout);
  }, []);

  useEffect(() => {
    if (step !== "watch") return;
    const stop = new AbortController();
    setStage(null);
    setSeconds(0);
    const began = performance.now();
    const clock = window.setInterval(() => setSeconds((performance.now() - began) / 1000), 100);
    const covered = window.setTimeout(() => pose.set("under"), LEAVE_MS);
    wait(LOOK_MS, stop.signal)
      .then(() => follow(replay(sample), setStage, stop.signal))
      .then((answer) => {
        const result = outcomeOf(answer);
        setOutcome(result);
        setStep(result.kind === "match" ? "found" : "none");
      })
      .catch(() => undefined);
    return () => {
      stop.abort();
      window.clearInterval(clock);
      window.clearTimeout(covered);
    };
  }, [step, sample]);

  const again = () => {
    turn++;
    setSample(SAMPLES[turn % SAMPLES.length]);
    setStep("watch");
  };
  /** Back to SceneIt: the video slides away and Home comes forward again. */
  const leave = () => {
    turn++;
    setStep("away");
    pose.set("far");
    window.setTimeout(() => pose.set("front"), 40);
    window.setTimeout(endRecorder, calm() ? 0 : LEAVE_MS);
  };
  const seeAnswer = () => {
    if (outcome?.kind !== "match") return;
    turn++;
    answered.current = true;
    openFilm(outcome.film, { moment: { startS: outcome.startS, find: addFind(outcome).id }, from: found.current });
    setStep("away");
    window.setTimeout(endRecorder, 320);
  };
  const stop = () => (step === "watch" || step === "found" || step === "none" ? setStep("stopped") : leave());

  // The keyboard moves into the pop-up, Escape and going back are its X, and afterwards it is back where it was, or on the answer.
  const escape = useRef(leave);
  escape.current = step === "home" || step === "away" ? () => undefined : step === "stopped" ? leave : stop;
  const answered = useRef(false);
  useEffect(() => {
    popup.current?.focus({ preventScroll: true });
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && escape.current();
    window.addEventListener("keydown", onKey);
    const uncover = cover(() => escape.current());
    return () => {
      window.removeEventListener("keydown", onKey);
      uncover();
      if (answered.current) focusPage();
      else pressedForRecorder()?.focus({ preventScroll: true });
    };
  }, []);

  const watching = step === "watch";
  const film = outcome?.kind === "match" ? outcome.film : null;
  const said: Partial<Record<Step, string>> = {
    switch: "Now open your video", watch: "Recording the screen", found: film ? `Found it: ${titleOf(film).title}` : "", none: "No match", stopped: "Recording stopped",
  };
  return (
    <div className={styles.recorder} data-step={step} data-answered={step === "away" && film ? true : undefined}>
      <button type="button" data-still aria-label="Go to the video app" className={styles.open} inert={step !== "switch"} onClick={() => setStep("watch")} />
      <div className={styles.video}><VideoApp sample={sample} playing={step !== "switch" && step !== "home"} quiet={step === "found" || step === "none" || step === "stopped"} /></div>
      <div ref={popup} role="dialog" aria-modal="true" aria-label="SceneIt is recording" tabIndex={-1} className={styles.popup} onPointerDown={hold}>
        <div className={styles.dark} aria-hidden="true" />
        <div className={styles.disc} style={startOf(from)}>
          <Fingerprint mode={watching ? "scan" : "rest"} progress={seconds / LIMIT_S} label="SceneIt is watching" halo={false} />
        </div>
        <svg className={styles.ring} viewBox="0 0 166 166" fill="none" strokeWidth="4" aria-hidden="true">
          <circle cx="83" cy="83" r={RADIUS} stroke="rgba(255,255,255,.26)" />
          <circle cx="83" cy="83" r={RADIUS} stroke="var(--mint)" strokeLinecap="round" transform="rotate(-90 83 83)" strokeDasharray={RING} strokeDashoffset={RING * (1 - Math.min(1, seconds / LIMIT_S))} />
        </svg>
        <div className={`glass-sheet ${styles.pill}`}>
          <span className={styles.dot} />
          <Phrase text={stage ? phraseFor(stage).replace("your clip", "what it saw") : "Watching your screen"} className={`t15 w6 ${styles.phrase}`} />
          <span className={`t15 ${styles.time}`}>{clockText(seconds)}</span>
        </div>
        <div className={`glass-sheet ${styles.tip}`}>
          <span className="t17">Now open your video</span>
          <span className="t13">This one is a sample clip</span>
        </div>
        <Card label="Found it" on={step === "found"}>
          <div ref={found} className={styles.found}>
            {film && <Still film={film} width={104} height={78} radius={22} />}
            {film && <FoundWords film={film} startS={outcome?.kind === "match" ? outcome.startS : null} />}
          </div>
          <Button icon="film" onClick={seeAnswer}>See the answer</Button>
        </Card>
        <Card label="No match" on={step === "none"}>
          <div className={styles.words}>
            <h2 className="t20">No match</h2>
            <p className="t15">SceneIt isn’t sure enough to name a film.</p>
          </div>
          <Button icon="print" onClick={again}>Try again</Button>
        </Card>
        <Card label="Recording stopped" on={step === "stopped"}>
          <p className={`t20 ${styles.words}`}>Recording stopped</p>
          <div className={styles.pair}>
            <Button look="glass" onClick={leave}>Open SceneIt</Button>
            <Button onClick={again}>Scan again</Button>
          </div>
        </Card>
        <RoundButton icon="close" look="over" label={watching ? "Stop recording" : "Close"} className={styles.stop} inert={step === "stopped" || step === "home" || step === "away"} onClick={stop} />
        <p className="unseen" role="status">{said[step] ?? ""}</p>
      </div>
    </div>
  );
}

function FoundWords({ film, startS }: { film: FilmId; startS: number | null }) {
  const { title, year, directors } = titleOf(film);
  return (
    <div className={styles.words}>
      <h2 className="t20 clip-text">{title}</h2>
      <p className="t15">{year}, {directors[0]}</p>
      <StartsAt startS={startS} />
    </div>
  );
}

export function RecorderPopup() {
  const { open, from } = useStore(recorder);
  return open ? <Popup from={from} /> : null;
}
