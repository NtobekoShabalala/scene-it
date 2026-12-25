// Clips anyone can try. A website can't reach the matcher on the Mac, so the matcher's answers are saved here and
// played back with the time each of its stages took.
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
  /** The clip itself. Null until it has been cut: its picture stands in for it. */
  video: string | null;
  seconds: number;
  /** Width over height. */
  ratio: number;
  /** Each stage of the matcher, and when it began, in milliseconds. */
  stages: [stage: StageName, at: number][];
  answeredAt: number;
  answer: Pick<ClipAnswer, "fused">;
  /** False while the answer was filled in by hand and not yet given by the matcher. */
  measured: boolean;
}

const STAGES: Sample["stages"] = [["reading", 0], ["sound", 120], ["speed_check", 700], ["picture", 900], ["decision", 2600]];

export const SAMPLES: Sample[] = [
  {
    id: "one-week", from: "one_week", shows: "A man and a woman beside a wooden house", thumb: stillUrl("one_week"), video: null, seconds: 8, ratio: 1.333,
    stages: STAGES, answeredAt: 2700, measured: false,
    answer: { fused: { film_id: "one_week", start_s: 347, speed: 1, branch: "agree", accepted: true, several_scenes: false } },
  },
  {
    id: "tears-of-steel", from: "tears_of_steel", shows: "A woman looking away", thumb: stillUrl("tears_of_steel"), video: null, seconds: 12, ratio: 2.388,
    stages: STAGES, answeredAt: 2700, measured: false,
    answer: { fused: { film_id: "tears_of_steel", start_s: null, speed: null, branch: "video_only", accepted: true, several_scenes: true } },
  },
  {
    id: "gertie", from: "gertie_the_dinosaur", shows: "A drawing of a dinosaur", thumb: stillUrl("gertie_the_dinosaur"), video: null, seconds: 6, ratio: 1.333,
    stages: STAGES, answeredAt: 2700, measured: false,
    answer: { fused: { film_id: null, start_s: null, speed: null, branch: "none", accepted: false, several_scenes: false } },
  },
];
