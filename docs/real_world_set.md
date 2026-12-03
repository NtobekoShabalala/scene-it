# Real-world clip set — specification (draft, 2026-11-30)

The next honest held-out set. The test split was used once (Milestone 1), so any
change made after it, starting with the 1b portrait safeguard, can only be judged
on data nobody has queried or tuned on. These clips are hand-edited by the user in
Shotcut or DaVinci Resolve, the way real people re-post film clips: reframed for
phones, re-soundtracked, filtered, sped up, captioned.

Status: agreed 2026-11-30 (72 clips: full recipes, 2 negative films). Nothing has been cut yet.

## Change 2026-12-03: clips made by a script (version 1)
The user has no disk space for a video editor, and wants a working version 1
first. So the 72 clips are made by a script, from the same plan, manifest and
hand-picked R2/R8 scenes. Hand-edited clips are deferred to a later field test.
- Generator: `scripts/make_realworld_clips.py`, its own code (ffmpeg filter
  graphs). It must not import `sceneit.distort` or any matching code, so the
  edits are not the ones the matcher was tuned on.
- Every edit parameter (pan path, blur strength, grade preset, caption text and
  placement, R6 pitch kept or not, encoder quality, music excerpt) is chosen by
  seed 1234 per clip and written into the manifest's `notes` before any query.
- Replacement music (R3, R5): excerpts of the musical scores of the two
  non-indexed films (the Felix the Cat episodes, nosferatu), taken from parts
  not used by any negative clip. Not the dev/test resound tracks.
- Results are reported as "script-made real-world edits": weaker evidence than
  hand edits, because the same project wrote both the matcher and the edits.
- Everything below (recipes, sealing, checks, freeze) still applies. Where it
  says "the user", read "the generator".

## Sealing rules (non-negotiable)
- Nobody runs the matcher (`sceneit query`, `sceneit evaluate`, any measure
  script) on these clips until their evaluation is pre-registered in
  docs/experiments.md and committed.
- Before that, only technical checks are allowed: ffprobe (duration, size, frame
  rate, audio streams), checksums, and the manifest checks below.
- The set is frozen (manifest and sha256 checksums committed) before the 1b rule is
  finalised. Clips are never re-cut or replaced after freezing; a broken clip is
  dropped and the drop is reported.
- The evaluation runs once and compares the matcher before and after 1b on the same
  clips. Nothing is tuned on it. After it, this set is spent too.

## Where clips come from
- **Positives:** the 7 catalogue films (big_buck_bunny, cosmos_laundromat,
  felix_busts_a_bubble, one_week, tears_of_steel, the_immigrant,
  the_skeleton_dance).
  - **Fresh footage only.** A clip's source span must stay at least 10 s away from
    every dev and test segment (each segment covers [start, start + 10 s];
    starts are in data/manifest.csv). A helper script lists the free spans per film.
  - **Exception, the_skeleton_dance (decided 2026-11-30, before any cutting):** its
    segments sit every 29 s, so a 10 s margin leaves only the last 20 s of the film.
    For this film only the margin is 4 s (about 125 s free in nine 11 s spans and a
    26 s tail). Its clips still never overlap queried footage; they are only closer
    to it. Results for this film are reported with the exception noted.
  - No end credits; the first 30 s are allowed only for the "title card" category.
- **Negatives:** films never indexed and never queried in any form. The dev and
  test negatives are excluded (they have been seen). 2 new films, chosen to be hard
  (user to download into data/raw/):
  - Felix the Cat cartoons: same series and style, so the hardest test of the
    felix pull (felix attracts most wrong votes on dev); they must come back "no
    match". Three episodes are in data/raw/: felix_cat_two_lip_time (1926),
    felix_cat_lends_a_hand (1922), felix_cat_in_the_swim (1922). Together they count
    as one negative "film" of 8 clips: R1–R8 once each, the episode for each recipe
    chosen by seed, so more Felix footage is covered for the same editing;
  - Nosferatu (1922): silent, black and white, intertitles and dark scenes, the
    kinds of picture that produced wrong votes on dev.
  - Two more (a CGI open movie such as Sintel, a colour live-action film with night
    scenes) were considered and left for later, to keep the editing to a day.
  - Licences are deferred (user's decision, 2026-11-30): record the source URL and
    `licence = unverified` in docs/sources.md, as for the original films. Nothing from
    this set is published until licences are sorted.

## Edit recipes (one per clip)
| recipe | frame | audio | edit |
|---|---|---|---|
| R1 | portrait 9:16 crop with a slow pan (keyframed) | original | — |
| R2 | portrait 9:16 crop, static or panned | muted | — |
| R3 | portrait 9:16 crop | replaced (licensed music) | light filter allowed |
| R4 | portrait 9:16 frame, whole picture scaled to fit with a blurred copy behind | original | — |
| R5 | landscape | replaced (licensed music) | strong grade or filter (high contrast, sepia, teal-orange, night look) |
| R6 | landscape | original | speed other than 1.25: one of 0.8×, 0.9×, 1.1×, 1.5×; pitch kept or not, noted |
| R7 | landscape | original | captions, a sticker or watermark, mild grade |
| R8 | portrait 9:16 crop | muted | short: 3–5 s |

- the_immigrant has no audio track: its R1, R4, R6 and R7 clips keep their
  picture edits and record `audio = none` (no audio stream, or silence if the
  editor adds one). They count as audio n = 0, as in the rest of the project.
  R3 and R5 still get replaced music; R2 and R8 are muted as usual.
- R2, R3 and R8 are portrait clips with no usable audio: exactly where the
  Milestone 1 felix failure would become a wrong film. They are weighted on purpose.
- Lengths: R8 3–5 s; R6 about 10 s of source (at 1.5× the clip is under 7 s, and no
  clip may exceed 30 s, `MAX_CLIP_S`); others 8–20 s, at least 4 clips of 20–30 s.
- Replacement audio: any music track, licence deferred like the films (record the
  track name in `notes`). Do not reuse the dev/test resound tracks: their sound was
  part of dev noise. Muting is always fine.
- Export settings: H.264 MP4, 30 fps; portrait 1080×1920, landscape 1920×1080 (or
  the source's size if smaller; never upscale beyond what an editor's default does).

## Content categories (tagged per clip)
- `title_card` (intertitles, title text), `held_still` (camera and subject nearly
  still for most of the clip), `dark` (night or low-key), `plain` (sky, wall or other
  large plain area), `normal` (anything else).
- Tasks 1a-frames and 1b-measure found that wrong portrait votes come from held-still
  pictures, title cards and plain or dark frames. The set must contain them, or it
  cannot test the 1b rule, nor what that rule costs.

## Size and assignment
- **Positives:** 7 films × 8 recipes = 56 clips. **Negatives:** 2 films × 8
  recipes = 16 clips. Total 72.
- Per film: R2 and R8 go to hard content (title_card, held_still, dark or plain,
  whichever the film has), chosen by hand by scrubbing the film. The other 6 clips
  take seeded-random start positions from the free spans (`--seed 1234`), generated
  by the helper script before any cutting, so easy footage is not hand-picked either.
- Hard-content choices are written into the manifest before any clip is queried.
- Smaller fallback if time is short: R2, R3, R5, R6, R8 only (5 × 9 = 45 clips).
  It keeps the video-only portrait cases and drops R1, R4, R7.

## Manifest
`data/realworld/manifest.csv` (git-ignored like data/), clips in
`data/realworld/clips/`. Columns, in order:
`path, film_id, true_start_seconds, distortion_type, in_catalogue, split, licence,
recipe, speed, orientation, audio, content, notes`
- `split` = `realworld`; `distortion_type` = the recipe id (R1…R8).
- `true_start_seconds`: source-film time of the clip's first frame, read from the
  editor timeline (accurate to about 0.5 s; START_TOLERANCE_S = 2.0 s still applies).
- `speed`: playback speed applied (1.0 if none); `orientation`: portrait|landscape;
  `audio`: original|muted|replaced|none (none only for a source film with no audio); `content`: one of the categories above.
- Negatives: `film_id` = the negative film, `in_catalogue` = false,
  `true_start_seconds` still recorded.

## Checks before freezing (technical only, no matching)
A script `scripts/check_realworld_set.py` (to be built by Claude Code) verifies:
- every file exists, decodes, and its duration, size and frame rate match the recipe;
- `audio=muted` clips have no audio stream or digital silence; `original`/`replaced`
  have audio;
- every source span is ≥ 10 s from every dev/test segment;
- counts per film × recipe and per content category;
- writes `docs/realworld_checksums.txt` (sha256 per clip), committed with the
  manifest's column summary (the manifest itself stays in data/).

## Evaluation (to be pre-registered later)
- `sceneit evaluate --split realworld` must refuse to run without a flag (as test
  does with `--milestone`).
- Run the matcher at the milestone commit and with the 1b rule, on the same clips.
- Report per recipe and per content category: audio, video and fused recall, located
  recall, wrong-film and false-accept with n and Wilson intervals, per clip and per
  source film; latency.
- Failure criteria and expectations are written before the run, as for Milestone 1.

## Decisions (user, 2026-11-30)
1. All 8 recipes, 2 negative films: 72 clips (56 positives, 16 negatives).
2. Negative films: Felix the Cat (3 episodes, 8 clips together) and Nosferatu; licences deferred,
   `unverified`, nothing published.
3. Replacement music: any track, licence deferred; not the dev/test resound tracks.
