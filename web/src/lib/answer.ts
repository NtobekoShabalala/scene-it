// Turns the matcher's answer (docs/api.md, ClipAnswer) into what the result screens say.
// Pure; tested in answer.test.ts. Never names a film that was only a runner-up.
import type { ClipAnswer, Film, PathResult } from "../api/types.ts";

/** Two starts closer than this are "the same place" (the matcher's START_TOLERANCE_S). */
export const START_TOLERANCE_S = 2.0;

/** docs/api.md: a portrait picture match needs at least this many distinct film images. */
export const PORTRAIT_MIN_FILM_IMAGES = 2;

export type PathName = "Sound" | "Picture";

export interface EvidenceRow {
  path: PathName;
  /** Short mono label under the path name. */
  state: string;
  /** True when this path supports the reported film and start. */
  agrees: boolean;
  sentence: string;
  /** Null when there is nothing to measure (a clip with no sound). */
  meter: { score: number; threshold: number; clears: boolean } | null;
}

export interface MatchView {
  kind: "match";
  filmId: string;
  title: string;
  startS: number;
  speed: number;
  fps: number | null;
  durationS: number | null;
  /** Where the clip ends in the film: start + clip length x speed. */
  endS: number;
  status: string;
  foundBy: string;
  clip: ClipAnswer["clip"];
  evidence: EvidenceRow[];
}

export interface NoMatchView {
  kind: "nomatch";
  clip: ClipAnswer["clip"];
  evidence: EvidenceRow[];
}

export type ResultView = MatchView | NoMatchView;

function samePlace(path: PathResult, filmId: string, startS: number): boolean {
  return path.film_id === filmId && path.start_s !== null && Math.abs(path.start_s - startS) <= START_TOLERANCE_S;
}

function foundBy(answer: ClipAnswer): { status: string; sentence: string } {
  const { fused, audio, video, clip } = answer;
  const soundWon = fused.film_id !== null && fused.start_s !== null && samePlace(audio, fused.film_id, fused.start_s);
  switch (fused.branch) {
    case "agree":
      return { status: "Match, found by sound and picture", sentence: "Sound and picture, agreeing on film and start" };
    case "audio_only":
      return { status: "Match, found by sound", sentence: "Sound. The picture didn't confirm it." };
    case "video_only":
      return clip.has_audio
        ? { status: "Match, found by picture", sentence: "Picture. The sound didn't confirm it." }
        : { status: "Match, found by picture", sentence: "Picture. Your clip has no sound." };
    case "disagree":
      return soundWon || (!video.clears && audio.clears)
        ? { status: "Match, found by sound", sentence: "Sound. The picture pointed elsewhere, and sound was more certain." }
        : { status: "Match, found by picture", sentence: "Picture. The sound pointed elsewhere, and picture was more certain." };
    default:
      return { status: "Match", sentence: "The matcher's combined decision" };
  }
}

function meterOf(path: PathResult) {
  return { score: path.score, threshold: path.threshold, clears: path.clears };
}

function evidenceRow(name: PathName, path: PathResult, answer: ClipAnswer): EvidenceRow {
  const { fused, clip } = answer;
  if (name === "Sound" && !clip.has_audio) {
    return { path: name, state: "No sound", agrees: false, sentence: "Your clip has no sound, so only the picture was used.", meter: null };
  }
  if (!path.clears) {
    const singleImage =
      name === "Picture" && clip.portrait && path.score >= path.threshold &&
      path.film_images !== null && path.film_images < PORTRAIT_MIN_FILM_IMAGES;
    return {
      path: name,
      state: singleImage ? "Single image" : "Below threshold",
      agrees: false,
      sentence: singleImage
        ? "The picture match rests on a single still image, which isn't enough for a portrait clip."
        : "Its best score was under the threshold.",
      meter: meterOf(path),
    };
  }
  if (!fused.accepted || fused.film_id === null || fused.start_s === null) {
    return {
      path: name, state: "Not used", agrees: false,
      sentence: "It found a candidate, but the other path disagreed, so Scene-It won't name a film.",
      meter: meterOf(path),
    };
  }
  if (path.film_id !== fused.film_id) {
    return { path: name, state: "Doesn't agree", agrees: false, sentence: "It pointed to a different film.", meter: meterOf(path) };
  }
  const start = path.start_s ?? fused.start_s;
  if (!samePlace(path, fused.film_id, fused.start_s)) {
    const away = Math.round(Math.abs(start - fused.start_s));
    return { path: name, state: "Doesn't agree", agrees: false, sentence: `Same film, but ${away} seconds away.`, meter: meterOf(path) };
  }
  const speed = path.speed ?? fused.speed ?? 1;
  return {
    path: name, state: "Agrees", agrees: true,
    sentence: `Found this film at ${start.toFixed(2)} s, playing ${speed.toFixed(3)}× fast.`,
    meter: meterOf(path),
  };
}

export function toResultView(answer: ClipAnswer, films: Film[]): ResultView {
  const evidence = [evidenceRow("Sound", answer.audio, answer), evidenceRow("Picture", answer.video, answer)];
  const { fused, clip } = answer;
  if (!fused.accepted || fused.film_id === null || fused.start_s === null) {
    return { kind: "nomatch", clip, evidence };
  }
  const film = films.find((f) => f.film_id === fused.film_id) ?? null;
  const speed = fused.speed ?? 1;
  const { status, sentence } = foundBy(answer);
  return {
    kind: "match",
    filmId: fused.film_id,
    title: answer.titles[fused.film_id] ?? film?.title ?? fused.film_id,
    startS: fused.start_s,
    speed,
    fps: film?.fps ?? null,
    durationS: film?.duration_s ?? null,
    endS: fused.start_s + clip.duration_s * speed,
    status,
    foundBy: sentence,
    clip,
    evidence,
  };
}
