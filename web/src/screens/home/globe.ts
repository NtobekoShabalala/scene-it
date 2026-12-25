// The globe's movement: it drifts, turns with a drag, keeps rolling after a flick, and can turn one still to the front.
import { STILLS } from "../../catalogue/stills.ts";
import { calm, eachFrame } from "../../lib/motion.ts";

const TILT_LIMIT = 48;
const DRIFT_DEG_PER_MS = 0.007;
/** Degrees per pixel of dragging, on a globe of FULL pixels. */
const DRAG = 0.34;
const FULL = 336;
/** Less than this many degrees is a tap. */
const TAP_DEG = 2.4;
const FLICK_AGE_MS = 90;

const limit = (tilt: number) => Math.max(-TILT_LIMIT, Math.min(TILT_LIMIT, tilt));

export class Globe {
  /** True while something on it is being looked at. */
  held = false;
  /** Whether the last touch turned it, so letting go isn't a tap. */
  turned = false;
  private readonly ball: HTMLElement;
  private readonly stop: () => void;
  private tilt = -10;
  private spin = 24;
  private speed = { tilt: 0, spin: 0 };
  private drift = DRIFT_DEG_PER_MS;
  private goal: { tilt: number; spin: number } | null = null;
  private drag: { x: number; y: number; at: number; far: number } | null = null;

  constructor(ball: HTMLElement) {
    this.ball = ball;
    this.stop = eachFrame((_, ms) => this.frame(ms));
  }

  end(): void {
    this.stop();
  }

  /** Turns a still to the front, the short way round. */
  face(still: number, now = false): void {
    const { longitude, latitude } = STILLS[still];
    const spin = -longitude + 360 * Math.round((this.spin + longitude) / 360);
    this.goal = { tilt: limit(-latitude), spin };
    if (now) [this.tilt, this.spin] = [this.goal.tilt, this.goal.spin];
  }

  letGo(): void {
    this.goal = null;
  }

  down(event: { clientX: number; clientY: number }): void {
    this.drag = { x: event.clientX, y: event.clientY, at: performance.now(), far: 0 };
    this.turned = false;
    this.speed = { tilt: 0, spin: 0 };
    this.goal = null;
  }

  /** True when this movement is the one that made it a drag. */
  move(event: { clientX: number; clientY: number }): boolean {
    const drag = this.drag;
    if (!drag) return false;
    const degrees = (DRAG * FULL) / this.ball.clientHeight;
    const [spin, tilt] = [(event.clientX - drag.x) * degrees, (event.clientY - drag.y) * degrees];
    const now = performance.now();
    const ms = Math.max(8, now - drag.at);
    this.spin += spin;
    this.tilt -= tilt;
    this.speed = { spin: this.speed.spin * 0.6 + (spin / ms) * 0.4, tilt: this.speed.tilt * 0.6 - (tilt / ms) * 0.4 };
    this.drag = { x: event.clientX, y: event.clientY, at: now, far: drag.far + Math.abs(spin) + Math.abs(tilt) };
    const began = !this.turned && this.drag.far > TAP_DEG;
    if (began) this.turned = true;
    return began;
  }

  up(): void {
    if (this.drag && performance.now() - this.drag.at > FLICK_AGE_MS) this.speed = { tilt: 0, spin: 0 };
    this.drag = null;
  }

  private frame(ms: number): void {
    if (!this.ball.offsetParent || getComputedStyle(this.ball).visibility === "hidden") return;
    if (this.goal && !this.drag) {
      const near = 1 - Math.exp(-ms / 170);
      this.tilt += (this.goal.tilt - this.tilt) * near;
      this.spin += (this.goal.spin - this.spin) * near;
    } else if (!this.drag) {
      const slow = Math.exp(-ms / 480);
      this.speed = { tilt: this.speed.tilt * slow, spin: this.speed.spin * slow };
      const rest = calm() || this.held ? 0 : DRIFT_DEG_PER_MS;
      this.drift += (rest - this.drift) * Math.min(1, ms / 300);
      this.spin += (this.speed.spin + this.drift) * ms;
      this.tilt += this.speed.tilt * ms;
    }
    this.tilt = limit(this.tilt);
    this.ball.style.transform = `rotateX(${this.tilt.toFixed(2)}deg) rotateY(${this.spin.toFixed(2)}deg)`;
  }
}
