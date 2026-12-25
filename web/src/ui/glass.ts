// What makes the glass feel alive, for the whole app at once: light follows the finger, and controls give a little
// when pressed and spring back.
import { calm } from "../lib/motion.ts";

const SURFACES = ".glass, .glass-card, .glass-pine, .glass-over";
/** Things with a press of their own, or too large to move. */
const STILL = "[data-still]";

export function startGlass(): void {
  let lit: HTMLElement | null = null;
  let held: { el: HTMLElement; scale: number; run: Animation } | null = null;

  const near = (event: Event, selector: string) => (event.target instanceof Element ? event.target.closest<HTMLElement>(selector) : null);
  const dark = () => {
    lit?.style.setProperty("--lit", "0");
    lit = null;
  };
  const shine = (event: PointerEvent) => {
    const surface = near(event, SURFACES);
    if (surface !== lit) dark();
    if (!surface) return;
    lit = surface;
    const box = surface.getBoundingClientRect();
    surface.style.setProperty("--x", `${(event.clientX - box.left).toFixed(1)}px`);
    surface.style.setProperty("--y", `${(event.clientY - box.top).toFixed(1)}px`);
    surface.style.setProperty("--lit", "1");
  };
  const release = (spring: boolean) => {
    if (!held) return;
    const { el, scale, run } = held;
    held = null;
    run.cancel();
    if (spring) {
      el.animate([{ scale }, { scale: 1 + (1 - scale) * 0.4, offset: 0.45 }, { scale: 1 }], { duration: 380, easing: "cubic-bezier(.3,.7,.3,1)" });
    }
  };

  document.addEventListener("pointermove", (event) => {
    if (event.pointerType === "mouse" || lit) shine(event);
  }, { passive: true });
  document.addEventListener("pointerdown", (event) => {
    shine(event);
    const el = near(event, "button, a");
    if (!el || calm() || el.matches(STILL)) return;
    release(false);
    // A wide button moves by as many pixels as a small one, not by the same share.
    const scale = Math.max(0.9, 1 - 9 / Math.max(1, el.offsetWidth));
    held = { el, scale, run: el.animate([{ scale: 1 }, { scale }], { duration: 130, easing: "ease-out", fill: "forwards" }) };
  }, { passive: true });
  document.addEventListener("pointerup", (event) => {
    release(true);
    if (event.pointerType !== "mouse") dark();
  }, { passive: true });
  document.addEventListener("pointercancel", () => {
    release(true);
    dark();
  }, { passive: true });
  document.addEventListener("pointerleave", dark, { passive: true });
}
