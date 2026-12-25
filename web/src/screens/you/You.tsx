// The third tab. Signed out it is the way in; signed in it is that person's own page, with their name on the tab.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Person } from "../../account/accounts.ts";
import { GLIDE, calm } from "../../lib/motion.ts";
import { useStore } from "../../lib/store.ts";
import { layerOf, leaveDoor, onSignedOut, view } from "../../stage/stage.ts";
import { saveFilm } from "../../state/library.ts";
import { askForGoogle, gate, note, session } from "../../state/session.ts";
import { AccountSheet } from "./AccountSheet.tsx";
import { Door } from "./Door.tsx";
import { MyPage } from "./MyPage.tsx";
import styles from "./You.module.css";

const FLOW_MS = 560;
/** By then the tab has slid away with the form still on it. */
const AWAY_MS = 700;

/** The form flows into the tab that now carries your name, and your page rises behind it. */
function welcome(door: HTMLElement, mine: HTMLElement): void {
  if (calm()) return;
  door.animate([
    { opacity: 1, transform: "none" },
    { opacity: 0.9, transform: "translate(18%, 24%) scale(.5)", offset: 0.55 },
    { opacity: 0, transform: "translate(33%, 44%) scale(.06)" },
  ], { duration: FLOW_MS, easing: "cubic-bezier(.45,.05,.55,.95)" });
  [...(mine.querySelector("[data-rise]")?.children ?? [])].forEach((part, i) => {
    part.animate([{ opacity: 0, transform: `translateY(${30 + i * 8}px)` }, { opacity: 1, transform: "none" }], { duration: FLOW_MS, delay: 220 + i * 55, easing: GLIDE, fill: "backwards" });
  });
}

export function You() {
  const { person, choosing } = useStore(session);
  const inside = person !== null && !choosing;
  /** Which half is on show. It follows who is signed in, a moment later when the tab is being left. */
  const [half, setHalf] = useState<"door" | "mine">(inside ? "mine" : "door");
  const [visit, setVisit] = useState(0);
  const [sheet, setSheet] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const door = useRef<HTMLDivElement>(null);
  const mine = useRef<HTMLDivElement>(null);
  const front = useRef<HTMLImageElement>(null);
  const was = useRef(inside);
  /** The last person stays on their page while it goes. */
  const last = useRef<Person | null>(person);
  if (inside) last.current = person;

  useLayoutEffect(() => {
    if (was.current === inside) return;
    was.current = inside;
    const fresh = () => setVisit((n) => n + 1);
    if (!inside) {
      setHalf("door");
      setSheet(false);
      if (layerOf(view.get().nav) === "you") onSignedOut();
      if (!calm()) door.current?.animate([{ opacity: 0, transform: "translateY(36px)" }, { opacity: 1, transform: "none" }], { duration: 460, easing: GLIDE });
      return;
    }
    setSaid(null);
    const reason = gate.get();
    if (reason) {
      if (reason.to === "film") saveFilm(reason.film);
      // The page they came from opens after this one has been drawn.
      const go = window.setTimeout(() => leaveDoor(front.current), 0);
      const after = window.setTimeout(() => { setHalf("mine"); fresh(); }, AWAY_MS);
      return () => [go, after].forEach(window.clearTimeout);
    }
    setHalf("mine");
    if (door.current && mine.current) welcome(door.current, mine.current);
    const after = window.setTimeout(fresh, FLOW_MS + 60);
    return () => window.clearTimeout(after);
  }, [inside]);

  // Someone who comes back to the tab starts at the top of an empty form.
  const { nav } = useStore(view);
  const here = layerOf(nav) === "you";
  useEffect(() => {
    if (here) {
      if (!inside) askForGoogle();
      return;
    }
    const timer = window.setTimeout(() => { setSaid(null); note.set(null); }, AWAY_MS);
    return () => window.clearTimeout(timer);
  }, [here]);

  return (
    <div className={`room ${styles.you}`}>
      <div ref={mine} className={styles.half} data-on={half === "mine" || undefined} inert={half !== "mine"}>
        {last.current && <MyPage person={last.current} onAccount={() => setSheet(true)} />}
      </div>
      <div ref={door} className={styles.half} data-on={half === "door" || undefined} inert={half !== "door"}>
        <Door key={visit} said={said} front={front} />
      </div>
      {last.current && <AccountSheet person={last.current} open={sheet} onClose={() => setSheet(false)} onDeleted={() => setSaid("Your account is deleted.")} />}
    </div>
  );
}
