// The Library's two tabs. The chosen one is the long one, and its shape flows across: the front edge leaves first and
// the back edge catches up. Positions are parts of the bar's width; the two halves of the Library slide by the same clock.
import { useLayoutEffect, useRef, type RefObject } from "react";
import { Spring, calm, eachFrame } from "../../lib/motion.ts";
import type { Shelf } from "../../state/shelf.ts";

/** The long tab's share of the bar. */
const LONG = 0.626;
const HEIGHT_PX = 44;
type Pull = readonly [stiffness: number, damping: number];
const FRONT: Pull = [430, 33];
const BACK: Pull = [170, 24];
const HALVES: Pull = [230, 30];
const NEAR = 0.001;

const SPOT = {
  watchlist: { left: 0, right: LONG, slide: 0 },
  history: { left: 1 - LONG, right: 1, slide: 1 },
} satisfies Record<Shelf, object>;

function pose(root: HTMLElement, left: number, right: number, slide: number): void {
  // Stretched, it gets a little thinner, as a drop would.
  const thin = Math.max(0, Math.min(5, (right - left - LONG) * 24));
  root.style.setProperty("--left", left.toFixed(4));
  root.style.setProperty("--wide", (right - left).toFixed(4));
  root.style.setProperty("--tall", `${(HEIGHT_PX - thin).toFixed(2)}px`);
  root.style.setProperty("--slide", slide.toFixed(4));
}

export function useLiquid(root: RefObject<HTMLElement | null>, shelf: Shelf, seen: () => boolean): void {
  const now = useRef(SPOT[shelf]);
  const first = useRef(true);
  useLayoutEffect(() => {
    const el = root.current;
    if (!el) return;
    const to = SPOT[shelf];
    const rest = () => {
      now.current = to;
      pose(el, to.left, to.right, to.slide);
      el.removeAttribute("data-moving");
    };
    if (first.current || calm() || !seen()) {
      first.current = false;
      rest();
      return;
    }
    const [atRight, atLeft]: [Pull, Pull] = shelf === "history" ? [FRONT, BACK] : [BACK, FRONT];
    const left = new Spring(now.current.left, ...atLeft);
    const end = new Spring(now.current.right, ...atRight);
    const slide = new Spring(now.current.slide, ...HALVES);
    el.setAttribute("data-moving", "");
    const stop = eachFrame((_, ms) => {
      now.current = { left: left.step(to.left, ms), right: end.step(to.right, ms), slide: slide.step(to.slide, ms) };
      pose(el, now.current.left, now.current.right, now.current.slide);
      if (!left.isAt(to.left, NEAR) || !end.isAt(to.right, NEAR) || !slide.isAt(to.slide, NEAR)) return;
      stop();
      rest();
    });
    return stop;
  }, [root, shelf, seen]);
}
