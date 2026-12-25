// What each of the matcher's stages is called while it runs.
import type { StageName } from "../../api/types.ts";

const PHRASES: Record<StageName, string> = {
  reading: "Reading your clip",
  sound: "Listening for the sound",
  speed_check: "Checking the speed",
  picture: "Looking at every frame",
  decision: "Making sure",
};

export const STAGE_COUNT = Object.keys(PHRASES).length;

/** A newer matcher may have a stage this app doesn't know yet. */
export const phraseFor = (stage: StageName | null): string => PHRASES[stage ?? "reading"] ?? PHRASES.picture;
