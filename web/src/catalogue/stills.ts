// The 63 stills on the globe: nine per film, and the moment each one comes from.
import { FILMS, type FilmId } from "./films.ts";

export const STILLS_PER_FILM = 9;

const MOMENTS: Record<FilmId, string[]> = {
  the_immigrant: ["4:04", "5:45", "7:26", "9:07", "10:48", "12:28", "14:09", "17:31", "19:12"],
  one_week: ["2:13", "3:47", "5:20", "6:54", "8:27", "10:01", "13:08", "14:41", "19:22"],
  felix_busts_a_bubble: ["0:48", "1:23", "1:57", "2:31", "3:05", "3:40", "4:48", "5:22", "7:05"],
  the_skeleton_dance: ["0:33", "0:56", "1:19", "1:42", "2:05", "2:52", "3:15", "3:38", "4:01"],
  big_buck_bunny: ["1:03", "1:47", "3:16", "4:00", "4:45", "5:29", "6:14", "6:58", "7:42"],
  tears_of_steel: ["1:13", "2:04", "2:56", "3:47", "4:38", "5:30", "6:21", "7:13", "8:55"],
  cosmos_laundromat: ["1:13", "2:04", "2:55", "3:46", "4:37", "5:28", "6:19", "8:52", "9:44"],
};

export interface Still {
  film: FilmId;
  /** Which of the film's nine, in order. */
  index: number;
  /** When in the film it is, such as "4:04". */
  at: string;
  /** Where it sits on the globe, in degrees. */
  longitude: number;
  latitude: number;
}

/** Each turn of the spiral moves on by this much, which spreads any number of points evenly over a ball. */
const GOLDEN_ANGLE = 137.50776;

/** Films take turns along the spiral, so two stills of one film never touch. */
export const STILLS: Still[] = Array.from({ length: FILMS.length * STILLS_PER_FILM }, (_, i) => {
  const film = FILMS[i % FILMS.length].id;
  const index = Math.floor(i / FILMS.length);
  const height = 1 - (2 * (i + 0.5)) / (FILMS.length * STILLS_PER_FILM);
  return {
    film,
    index,
    at: MOMENTS[film][index],
    longitude: (i * GOLDEN_ANGLE) % 360,
    latitude: (Math.asin(height) * 180) / Math.PI,
  };
});

/** The film's still nearest the middle of the globe, which is the easiest one to turn to the front. */
export function middleStill(film: FilmId): number {
  let best = -1;
  STILLS.forEach((still, i) => {
    if (still.film === film && (best < 0 || Math.abs(still.latitude) < Math.abs(STILLS[best].latitude))) best = i;
  });
  return best;
}

/** One film's nine stills in one picture, three by three. */
export function sheetUrl(film: FilmId): string {
  return `/globe/${film}.webp`;
}

export function sheetPosition(index: number): string {
  return `${(index % 3) * 50}% ${Math.floor(index / 3) * 50}%`;
}
