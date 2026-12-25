// What the matcher's answer (docs/api.md, ClipAnswer) means for the screens: a film, with or without the moment the
// clip starts at, or nothing. A film that was only a runner-up is never named. Pure; tested in answer.test.ts.
import type { ClipAnswer } from "../api/types.ts";
import { isFilmId, type FilmId } from "../catalogue/films.ts";

export interface Match {
  kind: "match";
  film: FilmId;
  /** Seconds into the film. Null for a clip that cuts between scenes: one start would be wrong for most of it. */
  startS: number | null;
}

export type Outcome = Match | { kind: "none" };

export function outcomeOf(answer: Pick<ClipAnswer, "fused">): Outcome {
  const { film_id: film, start_s: startS, accepted } = answer.fused;
  if (!accepted || film === null || !isFilmId(film)) return { kind: "none" };
  return { kind: "match", film, startS };
}
