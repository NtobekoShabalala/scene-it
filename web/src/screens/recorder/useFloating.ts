// Lets the pop-up be dragged to wherever it suits the video. Let go near an edge, it settles back inside the screen.
import { useEffect, useRef, type PointerEvent, type RefObject } from "react";
import { Spring, calm, eachFrame } from "../../lib/motion.ts";

const SIDE = 58;
/** How far down it may go, and how much room it keeps above. */
const DOWN = 14;
const KEEP_ABOVE = 408;

const between = (low: number, value: number, high: number) => Math.min(high, Math.max(low, value));

export function useFloating(popup: RefObject<HTMLElement | null>, free: boolean): (event: PointerEvent) => void {
  const grab = useRef<{ x: number; y: number; atX: number; atY: number } | null>(null);
  const at = useRef({ x: new Spring(0, 190, 21), y: new Spring(0, 190, 21) });
  const isFree = useRef(free);
  isFree.current = free;

  useEffect(() => {
    const { x, y } = at.current;
    const move = (event: globalThis.PointerEvent) => {
      const held = grab.current;
      if (!held) return;
      x.rest(held.atX + event.clientX - held.x);
      y.rest(held.atY + event.clientY - held.y);
    };
    const drop = () => { grab.current = null; };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", drop);
    window.addEventListener("pointercancel", drop);
    const stop = eachFrame((_, ms) => {
      const el = popup.current;
      if (!el) return;
      if (!grab.current) {
        const up = Math.min(0, KEEP_ABOVE - el.clientHeight);
        const goal = isFree.current ? { x: between(-SIDE, x.value, SIDE), y: between(up, y.value, DOWN) } : { x: 0, y: 0 };
        if (calm()) {
          x.rest(goal.x);
          y.rest(goal.y);
        } else {
          x.step(goal.x, ms);
          y.step(goal.y, ms);
        }
      }
      el.style.transform = `translate(${x.value.toFixed(1)}px, ${y.value.toFixed(1)}px)`;
    });
    return () => {
      stop();
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", drop);
      window.removeEventListener("pointercancel", drop);
    };
  }, [popup]);

  return (event) => {
    if (!isFree.current || (event.target as Element).closest("button")) return;
    grab.current = { x: event.clientX, y: event.clientY, atX: at.current.x.value, atY: at.current.y.value };
  };
}
