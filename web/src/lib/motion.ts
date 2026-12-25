// Movement: the curves used by script, springs, and whether someone asked their device for less of it.

export const GLIDE = "cubic-bezier(.22,.8,.2,1)";
export const LAND = "cubic-bezier(.36,.16,.12,1)";

/** True when the device is set to reduce motion. */
export function calm(): boolean {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Moves a value toward a target the way a spring does. `stiffness` pulls, `drag` slows. */
export class Spring {
  value: number;
  speed = 0;
  private readonly stiffness: number;
  private readonly drag: number;

  constructor(value: number, stiffness: number, drag: number) {
    this.value = value;
    this.stiffness = stiffness;
    this.drag = drag;
  }

  /** Small steps keep it stable when a frame comes late. */
  step(target: number, ms: number): number {
    const steps = 8;
    const h = Math.min(50, Math.max(0, ms)) / 1000 / steps;
    for (let i = 0; i < steps; i++) {
      this.speed += (this.stiffness * (target - this.value) - this.drag * this.speed) * h;
      this.value += this.speed * h;
    }
    return this.value;
  }

  rest(value: number): void {
    this.value = value;
    this.speed = 0;
  }

  isAt(target: number, near: number): boolean {
    return Math.abs(target - this.value) < near && Math.abs(this.speed) < near * 12;
  }
}

/** Runs `frame` on every screen refresh until the returned function is called. */
export function eachFrame(frame: (now: number, ms: number) => void): () => void {
  let last = 0;
  let id = requestAnimationFrame(function tick(now) {
    id = requestAnimationFrame(tick);
    frame(now, last ? Math.min(50, now - last) : 16);
    last = now;
  });
  return () => cancelAnimationFrame(id);
}

/** The shape behind the tabs stretches toward the new tab first, then its tail catches up. Positions are tab numbers. */
export function flowBlob(blob: HTMLElement, from: number, to: number): void {
  if (from === to || calm()) return;
  const width = blob.offsetWidth;
  const far = Math.abs(to - from) * width;
  const at = (x: number) => `translateX(${(x - to) * width}px)`;
  blob.animate(
    [
      { transform: at(from), width: `${width}px` },
      { transform: `translateX(${(Math.min(from, to) - to) * width + far * 0.12}px)`, width: `${width + far * 0.62}px`, offset: 0.42 },
      { transform: at(to), width: `${width}px` },
    ],
    { duration: 460, easing: "cubic-bezier(.3,.7,.25,1)" },
  );
}
