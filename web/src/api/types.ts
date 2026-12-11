// Shapes from docs/api.md (the matcher's contract). Keep in step with that file.

export interface Health {
  status: "ok";
  films: number;
  version: string;
  index_mb: { audio: number; video: number };
}

export interface Film {
  film_id: string;
  title: string;
  duration_s: number;
  fps: number;
}

export interface FilmList {
  count: number;
  films: Film[];
}

export type StageName = "reading" | "sound" | "speed_check" | "picture" | "decision";

export type Branch = "agree" | "audio_only" | "video_only" | "disagree" | "none";

export interface PathResult {
  film_id: string | null;
  start_s: number | null;
  speed: number | null;
  score: number;
  signal: string;
  threshold: number;
  clears: boolean;
  line_valid: boolean;
  film_images: number | null;
}

export interface ClipAnswer {
  clip: { duration_s: number; portrait: boolean; has_audio: boolean };
  fused: {
    film_id: string | null;
    start_s: number | null;
    speed: number | null;
    branch: Branch;
    accepted: boolean;
  };
  audio: PathResult;
  video: PathResult;
  titles: Record<string, string>;
}

/** Error codes from the HTTP and stream error tables, plus two the client adds. */
export type ErrorCode =
  | "bad_upload"
  | "bad_request"
  | "t_out_of_range"
  | "unknown_film"
  | "length_required"
  | "too_large"
  | "busy"
  | "not_found"
  | "unreadable"
  | "no_video"
  | "too_short"
  | "too_long"
  | "internal"
  | "offline"
  | "not_a_video";

export interface MatcherError {
  code: ErrorCode;
  message: string;
}
