// Everything that moves in the fingerprint button. The print sits in a piece of glass: it leans toward the finger, gives
// when it is pressed, and the light on its edge slides the other way. A scan line follows the finger, and sweeps by
// itself while a clip is being read; the ridges it passes light up.
import { Spring, calm, eachFrame } from "../lib/motion.ts";

export type PrintMode = "rest" | "scan" | "done";

export interface PrintParts {
  button: HTMLElement;
  /** The whole piece of glass. */
  lens: HTMLElement;
  /** What lies under the glass, which moves a little less than it. */
  deep: HTMLElement;
  /** The light on the edge. */
  gloss: HTMLElement;
  base: HTMLElement;
  /** The same print again, shown only where the line is. */
  lit: HTMLElement;
  beam: HTMLElement;
  bloom: HTMLElement;
}

const SWEEP_MS = 1700;
const TURN_DEG_PER_MS = 0.075;
/** Once after the page opens, the line shows what the button is for. */
const INTRO = { from: 900, to: 3300 };

const toward = (value: number, target: number, ms: number, slow: number) => value + (target - value) * Math.min(1, ms / slow);
const between = (low: number, value: number, high: number) => Math.min(high, Math.max(low, value));

export class Print {
  mode: PrintMode = "rest";
  /** How much of the clip has been worked through, from 0 to 1. The print fills with light by as much. */
  progress = 0;
  private readonly parts: PrintParts;
  private readonly intro: boolean;
  private readonly stop: () => void;
  private born = 0;
  /** The line's height, from 0 at the top to 1, and which way it moves. */
  private y = 0.42;
  private way = 1;
  private bright = 0;
  private fill = 0;
  private sweep = 0;
  private turn = 0;
  private finger: { x: number; y: number } | null = null;
  private pressed = false;
  private readonly lean = { x: new Spring(0, 130, 17), y: new Spring(0, 130, 17) };
  private readonly give = new Spring(0, 420, 20);
  private readonly glow = new Spring(0, 130, 17);
  private readonly light = new Spring(0, 130, 17);

  constructor(parts: PrintParts, options: { intro: boolean }) {
    this.parts = parts;
    this.intro = options.intro;
    this.stop = eachFrame((now, ms) => this.frame(now, ms));
  }

  end(): void {
    this.stop();
  }

  /** A new scan starts at the top with a dark print. */
  begin(): void {
    this.sweep = 0;
    this.y = 0.1;
    this.fill = 0;
    this.finger = null;
  }

  /** The glass jumps toward you when something was found. */
  cheer(): void {
    if (!calm()) this.give.speed = -16;
  }

  touch(event: { clientX: number; clientY: number }, down: boolean): void {
    const box = this.parts.button.getBoundingClientRect();
    this.finger = {
      x: between(-1, ((event.clientX - box.left) / box.width) * 2 - 1, 1),
      y: between(-1, ((event.clientY - box.top) / box.height) * 2 - 1, 1),
    };
    if (down) this.pressed = true;
  }

  release(leave: boolean): void {
    this.pressed = false;
    if (leave) this.finger = null;
  }

  private frame(now: number, ms: number): void {
    this.born ||= now;
    if (!this.parts.button.offsetParent) return;
    this.moveLine(now, ms);
    this.moveGlass(now, ms);
  }

  private moveLine(now: number, ms: number): void {
    const still = calm();
    const scanning = this.mode === "scan";
    const age = now - this.born;
    const showing = this.intro && this.mode === "rest" && !still && age > INTRO.from && age < INTRO.to;
    const shown = (age - INTRO.from) / (INTRO.to - INTRO.from);
    const before = this.y;

    if (this.finger && !scanning) this.y = toward(this.y, (this.finger.y + 1) / 2, ms, 90);
    else if (scanning && !still) {
      this.sweep += ms / SWEEP_MS;
      this.y = toward(this.y, 0.5 - 0.4 * Math.cos(Math.PI * this.sweep), ms, 60);
    } else if (showing) this.y = 0.08 + 0.84 * shown;

    const moved = this.y - before;
    if (Math.abs(moved) > 0.0004) this.way = toward(this.way, Math.sign(moved), ms, 160);
    const wanted = still ? (scanning ? 0.6 : 0) : scanning || this.finger ? 1 : showing ? Math.sin(Math.PI * shown) : 0;
    this.bright = toward(this.bright, wanted, ms, 140);
    this.fill = toward(this.fill, this.mode === "done" ? 1 : scanning ? 0.12 + this.progress * 0.4 : 0, ms, 220);
    this.paintLine(still, scanning);
  }

  /** The lit band trails behind the line. */
  private paintLine(still: boolean, scanning: boolean): void {
    const { base, lit, beam } = this.parts;
    const at = (n: number) => `${(n * 100).toFixed(1)}%`;
    const ink = (n: number) => `rgba(0,0,0,${n.toFixed(3)})`;
    const above = 0.05 + 0.3 * Math.max(0, this.way);
    const below = 0.05 + 0.3 * Math.max(0, -this.way);
    const high = Math.max(this.fill, this.bright);
    const mask = `linear-gradient(to bottom, ${ink(this.fill)} ${at(this.y - above)}, ${ink(high)} ${at(this.y - 0.01)}, ${ink(high)} ${at(this.y + 0.01)}, ${ink(this.fill)} ${at(this.y + below)})`;
    lit.style.maskImage = mask;
    lit.style.webkitMaskImage = mask;
    beam.style.transform = `translateY(${at(this.y)})`;
    beam.style.opacity = still ? "0" : this.bright.toFixed(3);
    // The other ridges dim, so the lit ones stand out.
    const dim = this.mode === "done" ? 0 : scanning ? 0.68 : 0.46 * this.bright;
    base.style.opacity = (1 - dim).toFixed(3);
  }

  private moveGlass(now: number, ms: number): void {
    const { lens, deep, gloss, bloom } = this.parts;
    const still = calm();
    const scanning = this.mode === "scan";
    const finger = scanning || still ? null : this.finger;
    if (scanning && !still) this.turn += ms * TURN_DEG_PER_MS;
    else if (this.turn) {
      const whole = Math.ceil(this.turn / 360) * 360;
      this.turn = toward(this.turn, whole, ms, 260);
      if (whole - this.turn < 0.2) this.turn = 0;
    }
    const x = this.lean.x.step(finger?.x ?? 0, ms);
    const y = this.lean.y.step(finger?.y ?? 0, ms);
    const give = this.give.step(this.pressed && !still ? 1 : 0, ms);
    const glow = this.glow.step(finger ? 1 : 0, ms);
    const idle = still || scanning ? 0 : 5 * Math.sin(now / 2600);
    const light = this.light.step(finger ? finger.x * 26 - finger.y * 14 : idle, ms);

    lens.style.transform = `perspective(820px) rotateX(${(-y * 8).toFixed(2)}deg) rotateY(${(x * 8).toFixed(2)}deg) scale(${(1 - 0.05 * give).toFixed(4)})`;
    deep.style.transform = `translate(${(x * 4).toFixed(2)}px, ${(y * 4).toFixed(2)}px)`;
    gloss.style.transform = `rotate(${(light + this.turn).toFixed(2)}deg)`;
    bloom.style.transform = `translate(${(x * 45).toFixed(1)}%, ${(y * 45).toFixed(1)}%)`;
    bloom.style.opacity = between(0, glow * (0.75 + 0.5 * give), 1).toFixed(3);
  }
}
