// The bar at the bottom. The bright shape behind the chosen tab flows to the next one, and the third tab carries the
// signed-in person's first name.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { flowBlob, calm, GLIDE } from "../lib/motion.ts";
import { TABS, topPage, type Tab } from "../lib/nav.ts";
import { useStore } from "../lib/store.ts";
import { layerOf, openTab, view } from "../stage/stage.ts";
import { scan } from "../state/scan.ts";
import { session } from "../state/session.ts";
import { Icon, type IconName } from "./Icon.tsx";
import styles from "./TabBar.module.css";

const ICONS: Record<Tab, [plain: IconName, full: IconName]> = {
  home: ["home", "homeFull"],
  library: ["library", "libraryFull"],
  you: ["person", "personFull"],
};

/** The name on the third tab changes once the page has turned: the old word lifts away and the new one comes up. */
function useGreeting(name: string) {
  const [shown, setShown] = useState(name);
  const word = useRef<HTMLSpanElement>(null);
  const icon = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (shown === name) return;
    const el = word.current;
    if (!el || calm()) {
      setShown(name);
      return;
    }
    const leaving = el.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-7px)" }], { duration: 170, delay: 300, easing: "ease-in", fill: "both" });
    icon.current?.animate([{ scale: 1 }, { scale: 0.84, offset: 0.3 }, { scale: 1.22, offset: 0.62 }, { scale: 1 }], { duration: 620, delay: 220, easing: "ease-in-out" });
    leaving.onfinish = () => {
      setShown(name);
      leaving.cancel();
      el.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], { duration: 340, easing: GLIDE });
    };
    return () => leaving.cancel();
  }, [name, shown]);
  return { shown, word, icon };
}

export function TabBar() {
  const { nav } = useStore(view);
  const { person, choosing } = useStore(session);
  const { shown, word, icon } = useGreeting(person && !choosing ? person.name : "Sign in");
  const at = TABS.indexOf(layerOf(nav) === "home" ? "home" : nav.tab);
  const page = topPage(nav);
  const { k: scanning } = useStore(scan);
  // A running scan and an opened still have the whole Home screen to themselves.
  const hidden = layerOf(nav) === "home" && (scanning === "reading" || scanning === "done" || (page?.k === "search" && page.still !== undefined));

  const blob = useRef<HTMLSpanElement>(null);
  const was = useRef(at);
  useLayoutEffect(() => {
    if (blob.current) flowBlob(blob.current, was.current, at);
    was.current = at;
  }, [at]);

  const labels: Record<Tab, string> = { home: "Home", library: "Library", you: shown };
  return (
    <>
      <div className={styles.fade} data-on={((page !== null || at > 0) && !hidden) || undefined} aria-hidden="true" />
      <nav aria-label="Main" className={`glass-sheet ${styles.bar}`} data-hidden={hidden || undefined} inert={hidden}>
        <span className={styles.track} aria-hidden="true">
          <span ref={blob} className={`blob ${styles.blob}`} style={{ left: `${(at * 100) / TABS.length}%` }} />
        </span>
        {TABS.map((tab, i) => (
          <button key={tab} type="button" className={styles.tab} aria-current={i === at ? "page" : undefined} onClick={() => openTab(tab)}>
            <span ref={tab === "you" ? icon : undefined} className={styles.icon}>
              <Icon name={ICONS[tab][0]} size={25} />
              <Icon name={ICONS[tab][1]} size={25} className={styles.full} />
            </span>
            <span ref={tab === "you" ? word : undefined} className={styles.word}>{labels[tab]}</span>
          </button>
        ))}
      </nav>
    </>
  );
}
