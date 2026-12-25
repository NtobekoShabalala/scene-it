// Shapes from docs/api.md (the matcher's contract). Keep in step with that file.

export type StageName = "reading" | "sound" | "speed_check" | "picture" | "decision";

export type Branch = "agree" | "audio_only" | "video_only" | "disagree_audio" | "disagree_video" | "none";

export interface PathResult {
  film_id: string | null;
  start_s: number | null;
  speed: number | null;
  /** Null when the path had nothing to judge. */
  score: number | null;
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
    /** The test for a match: an edit of several scenes is one, and has no start_s. */
    accepted: boolean;
    several_scenes: boolean;
  };
  audio: PathResult;
  video: PathResult;
  titles: Record<string, string>;
}

/** Error codes from the HTTP and stream error tables, plus four the client adds. */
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
  | "not_allowed"
  | "daily_limit"
  | "visitor_limit"
  | "unavailable"
  | "offline"
  | "unreachable"
  | "cannot_shrink"
  | "not_a_video";

export interface MatcherError {
  code: ErrorCode;
  message: string;
}
