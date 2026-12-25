// Draws the layers: the three tabs, and every page that is open on top of them.
import { useCallback, type ReactNode } from "react";
import type { Page, Tab } from "../lib/nav.ts";
import { TABS } from "../lib/nav.ts";
import { useStore } from "../lib/store.ts";
import styles from "./Stage.module.css";
import { layerOf, setLayer, setSky, view } from "./stage.ts";

function Layer({ id, state, children }: { id: string; state: "active" | "leaving" | "resting"; children: ReactNode }) {
  const ref = useCallback((el: HTMLDivElement | null) => setLayer(id, el), [id]);
  return (
    <div ref={ref} className={styles.layer} data-state={state} inert={state !== "active"} tabIndex={-1}>
      {children}
    </div>
  );
}

interface Props {
  tabs: Record<Tab, ReactNode>;
  page: (page: Exclude<Page, { k: "search" }>) => ReactNode;
}

export function Stage({ tabs, page }: Props) {
  const { nav, leaving, closing } = useStore(view);
  const active = layerOf(nav);
  const stateOf = (id: string) => (id === active ? "active" : id === leaving ? "leaving" : "resting");
  const open = [...nav.stack, ...closing].filter((p) => p.k !== "search");
  return (
    <>
      {TABS.map((tab) => (
        <Layer key={tab} id={tab} state={stateOf(tab)}>{tabs[tab]}</Layer>
      ))}
      {open.map((p) => (
        <Layer key={p.key} id={p.key} state={stateOf(p.key)}>{page(p)}</Layer>
      ))}
      <div ref={setSky} className={styles.sky} aria-hidden="true" />
    </>
  );
}
