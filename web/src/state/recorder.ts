// The recording pop-up: whether it is open, and how the app stands behind it.
import { createStore } from "../lib/store.ts";

/** front: in use. back: it steps back. under: covered whole, so it stands in its place unseen. far: where it comes from when it returns. */
export type Pose = "front" | "back" | "under" | "far";

export interface Recorder {
  open: boolean;
  /** Where the fingerprint was when it was pressed: the pop-up starts there. */
  from: { x: number; y: number; size: number } | null;
}

/** What was pressed. The keyboard goes back to it. */
let pressed: HTMLElement | null = null;

export const recorder = createStore<Recorder>({ open: false, from: null });
export const pose = createStore<Pose>("front");

export function startRecorder(print: HTMLElement | null): void {
  const room = print?.closest(".phone")?.getBoundingClientRect();
  const box = print?.getBoundingClientRect();
  pressed = print;
  recorder.set({ open: true, from: room && box ? { x: box.left - room.left, y: box.top - room.top, size: box.width } : null });
}

export const pressedForRecorder = () => pressed;

export function endRecorder(): void {
  recorder.set({ open: false, from: null });
  pose.set("front");
}
