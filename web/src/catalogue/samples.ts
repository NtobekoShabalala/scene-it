// Clips anyone can try. A website can't reach the matcher on the Mac, so the matcher's answers are saved here and
// played back with the time each of its stages took.
import { SERVICE_URL } from "../account/settings.ts";
import type { ClipAnswer, StageName } from "../api/types.ts";
import type { TitleId } from "./films.ts";
import { stillUrl } from "./films.ts";

export interface Sample {
  id: string;
  /** The film it was cut from. Never shown: that is what the matcher is asked. */
  from: TitleId;
  /** What its picture shows, for people who can't see it. */
  shows: string;
  thumb: string;
  /** The clip itself, without its sound. Null in a build that doesn't know where the clips are kept. */
  video: string | null;
  seconds: number;
  /** Width over height. */
  ratio: number;
  /** Each stage of the matcher, and when it began, in milliseconds. */
  stages: [stage: StageName, at: number][];
  answeredAt: number;
  answer: Pick<ClipAnswer, "fused">;
}

/** Videos stay out of git, so these are kept where the accounts are: in a public folder called "clips". */
const clipUrl = (name: string) => (SERVICE_URL ? `${SERVICE_URL}/storage/v1/object/public/clips/${name}.mp4` : null);

// Cut from our copies of the films and given to the matcher on 2026-12-25, always with the same answer. The times are
// those of the middle run of five, on a MacBook Air M1; a busy Mac takes longer (docs/status.md, Task W-3).
// How to do it again: web/README.md, "What works where".
export const SAMPLES: Sample[] = [
  {
    id: "one-week", from: "one_week", shows: "A man and a woman beside a wooden house", thumb: stillUrl("one_week"), video: clipUrl("one-week-1"), seconds: 8, ratio: 1.333,
    stages: [["reading", 0], ["sound", 163], ["picture", 406], ["decision", 558]], answeredAt: 610,
    answer: { fused: { film_id: "one_week", start_s: 346.8, speed: 1, branch: "agree", accepted: true, several_scenes: false } },
  },
  {
    id: "tears-of-steel", from: "tears_of_steel", shows: "A woman looking away", thumb: stillUrl("tears_of_steel"), video: clipUrl("tears-of-steel-1"), seconds: 12, ratio: 2.388,
    stages: [["reading", 0], ["sound", 144], ["picture", 560], ["decision", 958]], answeredAt: 958,
    answer: { fused: { film_id: "tears_of_steel", start_s: null, speed: null, branch: "disagree_audio", accepted: true, several_scenes: true } },
  },
  {
    id: "gertie", from: "gertie_the_dinosaur", shows: "A drawing of a dinosaur", thumb: stillUrl("gertie_the_dinosaur"), video: clipUrl("gertie-1"), seconds: 6, ratio: 1.333,
    stages: [["reading", 0], ["sound", 146], ["picture", 197], ["decision", 341]], answeredAt: 341,
    answer: { fused: { film_id: null, start_s: null, speed: null, branch: "none", accepted: false, several_scenes: false } },
  },
];
