# Status

## Done
- Package scaffolding, seeded RNG, pytest setup.
- A seeded synthetic film generator (6 films, 120 s each; plumbing
  validation only, not used for evaluation).
- Raw films downloaded and renamed to film_id slugs in data/raw/.
- ffprobe reads every file, including the .mpg (see docs/catalogue.md).
- Shared front-end function (`sceneit/media.py`): canonical audio (16 kHz mono, `a:0`) and video (5 fps, 64×36 RGB, `v:0`) decoding used by both index and query paths.
- Real-film ingest (`sceneit/ingest.py`, `scripts/build_clips.py`): evenly-spaced segment selection (30 s margins, 10 s clips, 10 per indexed film / 4 per negative), split assignment, and clean clip cutting via ffmpeg. Run `scripts/build_clips.py` to populate `data/distorted/` and `data/manifest.csv`.
- Distortion generator (`sceneit/distort.py`, `scripts/apply_distortions.py`): 8 distortion types (crop916c, crop916o, speed125p, speed125, grade, resound, crop916c+speed125p, crop916o+grade+resound). Deterministic per-clip RNG (sha256 path × seed). Idempotent: existing files are skipped; `--rebuild` deletes non-clean rows and files before regenerating. Run `scripts/apply_distortions.py` to populate `data/distorted/` with distorted clips and extend `data/manifest.csv`.
- Audio fingerprint — thin end-to-end slice (`sceneit/fingerprint.py`, `sceneit/index.py`, `sceneit/cli.py`, `scripts/build_index.py`): Wang (2003) constellation-map algorithm. STFT → peaks → hashed pairs → SQLite → offset-vote query. Run `scripts/build_index.py` to index the 7 films into `data/audio_index.db`. Query with `sceneit query <clip>`. Verified on clean dev clips only; constants are placeholders.
- Chunk-boundary fix (`sceneit/fingerprint.py`): sample carry (896 samples between chunks) makes STFT continuous; peak carry defers anchors near chunk edges until their full target zone is covered. `hashes_for_audio` → `_hashes_from_chunks`. Start-time error on `one_week_311.5s_clean.mp4`: was −0.558 s, now 0.002 s.

- `sceneit evaluate --split dev` (`sceneit/evaluate.py`, `sceneit/cli.py`): runs every manifest row of a split, writes `reports/<date>_<split>_queries.csv`, prints per-distortion audio/video/fused recall, wrong-film, false-accept (all with n and Wilson 95% CI), start error, index MB, median latency. `--split test` refused without `--milestone`. First dev run logged in docs/experiments.md (2026-11-28): audio recall 1.0 on clean/crop/grade, 0 on resound and speed125, 0.3 on speed125p; no wrong-film or false accept; 236 MB, 293 ms median.
- `raw_film_path` moved into `sceneit/ingest.py`; both scripts use it.
- Video baseline (experiment 2, 2026-11-28):
  - **Front end:** 72-px-high frames with aspect kept (`media.VIDEO_HEIGHT`), and the never-upscale assert.
  - **Hash:** Zauner DCT perceptual hash (`sceneit/video_fingerprint.py`), with 5 portrait 9:16 window hashes per index frame.
  - **Index and matching:** multi-index-hashing SQLite index with paired-bin offset voting (`sceneit/video_index.py`, `data/video_index.db`, 25.1 MB). Build it with `scripts/build_video_index.py` (72 s).
  - **CLI:** `sceneit query` and `sceneit evaluate` report audio and video separately.
  - **Result:** video recall 0.835 overall on dev, 1.0 on resound/speed/grade/centred crops, 0.26 on off-centre crops.
  - **Audio:** identical to experiment 1.
- Index/query parameter-identity test (`tests/test_pipeline_identity.py`): records the ffmpeg decode command lines on both sides and asserts they are identical.
- Catalogue lives once in `sceneit/ingest.py` (`CATALOGUE`, `INDEXED_FILMS`); `build_clips.py`, `build_index.py` and `build_video_index.py` import it.
- Located recall (definition change, 2026-11-28): a hit within `START_TOLERANCE_S = 2.0` s, reported next to film recall. `scripts/rescore_queries.py` re-scores a saved CSV without re-querying; experiment 2 was re-scored with it. Reports also split false accepts by landscape/portrait.
- Experiment 3 (2026-11-28): portrait windows every `WINDOW_STRIDE_PX = 4` px, index `data/video_index_stride4.db` (87.0 MB, 95 s build). Experiment 2's `data/video_index.db` is kept (old schema). Video located recall 0.987 on dev (off-centre crops 35/35); median video query 728 ms (was 285).
- `QueryResult.audio_hit` removed (unused).
- Band index carries an `is_window` flag (performance change, 2026-11-28):
  - **Results:** per clip identical to experiment 3 (387/387).
  - **Latency:** landscape video queries 644 → 178 ms.
  - **Default index:** `VIDEO_DB_PATH` is now `data/video_index_stride4.db`.
  - **Old-schema files kept but refused by current code:** `data/video_index.db` (exp 2) and `data/video_index_stride4_exp3.db` (exp 3, moved aside).
- `sceneit evaluate` CSVs are named `reports/<date>_<HHMM>_<split>_queries.csv` and never overwrite.
- Pruned vote counting (performance change, 2026-11-29, fix 1 of the audio profile):
  - **Change:** `_winner` gets exact distinct counts only for bin pairs whose raw `np.bincount` count can still reach the best exact count.
  - **Results:** per clip identical to experiment 4c (387/387, `scripts/compare_query_csvs.py`).
  - **Latency:** audio query median 1009 → 435 ms; vote stage 678 → 37 ms. Video is unchanged within noise (vote ≈ 5 ms either way).
  - **Tests:** `tests/voting_oracle.py` keeps the unpruned counting as the test oracle.

- Batched lookup and shared decode in step A (performance change, B1b-prep, 2026-11-29):
  - **Change:** `fingerprint.decode_clip_audio` / `ClipAudio` (one decode, whole-clip peaks) and `clip_hashes`; `index._lookup_matches` = `lookup_hash_rows` + `join_rows`; `index.query_index` = decode + `query_decoded` → `query_hashes_result`.
  - **Results:** per clip identical (387/387 against `reports/2026-11-29_0901_dev_queries.csv`).
  - **Latency:** audio median 410 → 312 ms, p90 551 → 427 ms (`reports/2026-11-29_0922_dev_queries.csv`). Entry in docs/experiments.md.

- Experiment 5 — speed confirm pass in the audio query (step B1b, 2026-11-29). Committed (8e7ec45).
  - **Code:** `sceneit/audio_query.py`. Step A, then the B1a search, then confirm the top 3 by resampling, refine the best once, keep the highest confidence (a tie goes to A). `index.query_index` → `query_step_a`.
  - **CSV:** `QueryResult.confirm` / `index.ConfirmInfo` → 15 new `audio_*` columns.
  - **Constants:** `speed_search.TAPE_STEP_PCT = 0.42130` and `RESAMPLE_STEP_PCT = 0.13723` (logged from B0).
  - **Scripts:** `scripts/speed_confirm_report.py`; `compare_query_csvs.py --common-columns`.
  - **Result** (`reports/2026-11-29_0938_dev_queries.csv`):
    - audio speed125 0/30 → 30/30 located (speed error ≤ 0.03 %, start ≤ 0.023 s); every other distortion's recall unchanged;
    - wrong-film 0/270 and false-accept 0/72 unchanged; negative max 0.0012 unchanged;
    - audio latency median 312 → 1261 ms, p90 427 → 1688 ms (budget 2 s / 3 s).
  - **Caveat:** audio negatives are caminandes + resound only (gertie's own audio is silent).
  - Entry in docs/experiments.md.

- Step N — more negative segments (data change, 2026-11-29). Not committed yet.
  - **Code:** `ingest.fill_segment_starts` (`N_SEGMENTS_NEGATIVE_MAX = 20`,
    `MIN_SEGMENT_GAP_SECONDS = 1.0`, `START_DECIMALS = 3`).
    `scripts/build_clips.py --add-negative-segments` is append-only and has a
    `story_end` helper. `compare_query_csvs.py --common-rows`. New
    `scripts/negative_breakdown.py`: per film, path and orientation, plus the
    replacement tracks used.
  - **Segments:** caminandes 4 → 7, gertie 4 → 20 (dev); elephants_dream 4 → 20,
    le_squelette_joyeux 2 → 2 (test). 171 new dev clips and 144 new test clips;
    the manifest now has 1 071 rows.
  - **Identity:** old manifest bytes and all 756 old clips unchanged; 387/387 old
    rows identical (`reports/2026-11-29_1013_dev_queries.csv`).
  - **Negatives (dev):** 243.
    - audio 0/243, highest 0.0013. Only 103 have hashes: gertie's own audio is
      silent, and the resound clips use 10 of the 11 tracks.
    - video landscape 0/135, highest 0.025.
    - **video portrait 4/108, highest 0.36** (was 0.18).
  - Entry in docs/experiments.md.

## Catalogue decision (fixed; do not change after seeing results)
- Indexed (7): big_buck_bunny, cosmos_laundromat, tears_of_steel,
  felix_busts_a_bubble, one_week, the_immigrant, the_skeleton_dance.
- Negatives (4, in_catalogue=false): dev = caminandes_llamigos,
  gertie_the_dinosaur; test = elephants_dream, le_squelette_joyeux.
- Added 2026-11-29 (your decision, before any result on these films): negatives
  night_of_the_living_dead and mclintock (dev), his_girl_friday (test). All are
  public domain (US); see docs/sources.md.
- Positive queries are split by source segment into dev and test.

- Experiment 4 — line-fit voting with a speed search (`sceneit/voting.py`), shared by both paths:
  - What it is: 71 log-spaced speeds 0.80–1.50; pair-binned votes of 0.2 s; a deterministic tie-break; a least-squares fit, guarded by the tied span.
  - Audio: speed125p 9/30 → 30/30.
  - Video: crop916c+speed125p located 31/35 → 34/35.
  - Costs: audio wrong-film 0 → 4/270, audio false accepts 0 → 1/72, audio latency 364 → 1008 ms. Video speed is biased low (median 1.195 on 1.25×).
  - Negatives' highest score: `scripts/negative_confidence.py`. Entry in docs/experiments.md.

- Experiment 4b — drift and range checks plus refit (`MAX_REFITS = 3`) in `sceneit/voting.py`:
  - Rejected fits: 103/28 → 4/18.
  - Audio clean start error: 0.041 → 0.007 s.
  - Video speed bias barely moved: median 1.195 → 1.204 on 1.25×.
  - Recall and failure rates unchanged.

- Experiment 4c — audio confidence = tight inliers (within 8 ms of the fitted line) ÷ query hashes:
  - Audio wrong-film 4/270 → 0, false-accept 1/72 → 0, recall unchanged.
  - Weakest accepted correct clip 0.0208; highest negative 0.0012 (threshold 0.005, unchanged).

- Step F3a (2026-11-29, not committed): film durations are stored in each index.
  - A `films` table (`sceneit/film_durations.py`) is written by both build
    functions.
  - Line validity reads the queried index, so no query needs data/raw/.
  - The existing indexes were migrated with `scripts/add_film_durations.py`.
    Backups are in `data/backup/` and their row counts were verified.
  - Dev: identical 918/918 against 6b. Entry in docs/experiments.md.
- Step F3b (2026-11-29, not committed): `media.audio_chunks` no longer runs ffprobe
  before decoding. It probes only after ffmpeg fails, to tell "no audio" from an
  error.
  - Dev: identical 918/918; audio median 1233.0 → 1197.8 ms; no-audio clips
    34.6 → 71.7 ms.
  - Entry in docs/experiments.md.
- Experiment 6c / step F3c (2026-11-29, not committed): audio cascade.
  - Step A is returned without step B when it already clears the audio rule
    (`fusion.PathAnswer.clears`, the run's `--threshold`).
  - **Dev decisions:** identical 918/918 (`scripts/compare_decisions.py`); 4 audio
    value changes, all one cosmos_laundromat_383.3s case.
  - **Skips:** 180/743 audio queries skip step B.
  - **Latency:** audio median 1242.6 → 1085.0 ms; on skipped clips 1251 → 284 ms.
  - Run: `reports/2026-11-29_2234_dev_queries.csv`. Entry in docs/experiments.md.
  - **Backups:** `data/backup/` deleted after the milestone run (user's call,
    2026-11-30).

- Task Q-1 (2026-11-30): one fused query entry point for the CLI and
  the GUI. No matching, threshold or fusion rule changed; no experiments.md entry.
  - **Code:** `sceneit/query.py` (`query_clip` → `ClipAnswer`, `ClipError` codes,
    `on_stage`; `PathResult`, the path runners and the one `path_answer` builder moved
    here from evaluate, `cli._answer` deleted). `audio_query` has a progress-only
    `on_speed_check` hook. `config.DURATION_TOLERANCE_S` is shared with
    `check_realworld_set.py`.
  - **CLI:** `sceneit query` prints the fused answer first; `--json` prints the
    ClipAnswer or `{"error": {"code", "message"}}`. A path that does not clear shows
    no film, start or speed. Clips must be 3–30 s, ± 0.1 s.
  - **GUI:** open both sqlite connections in the thread that calls `query_clip`;
    `on_stage` fires as each stage starts. Only `media.DecodeError` becomes
    "unreadable"; an `on_stage` error propagates unchanged.
  - **Identity** (`reports/2026-11-30_0951_dev_queries.csv` against exp 6c,
    `2026-11-29_2234`): decisions 918/918, per-path values 918/918. Decisions dumped
    from the code before the edit are byte-identical to the new code's on both CSVs.
    `scripts/check_query_clip.py reports/2026-11-29_2234_dev_queries.csv --seed 1234`:
    20/20.
  - Its one known difference from evaluate, the source-audio gate, was removed in D-1.
- query_clip decode errors (2026-11-30, committed 0f5705e): `media.DecodeError`, raised
  where ffmpeg decoding fails, is the only error query_clip reports as "unreadable". Any
  other error propagates (the CLI prints it as `internal`). A failing ffprobe inside a
  path is not a DecodeError.
- Experiment 7 / Task 1b-design (2026-11-30):
  portrait video needs two film images.
  - **Rule:** `fusion.enough_film_images` (`MIN_FILM_IMAGES = 2`, from the principle, not
    tuned), used by `fusion.video_answer`. Portrait only; landscape is counted only.
  - **Code:** `video_index.count_film_images`, `neighbour_hashes`, `BestWindow`;
    `cluster_labels` / `cluster_count` moved from `scripts/measure_frame_signals.py`;
    `match_order` shared with `measure_frame_confusion.py`. `film_images` is on
    QueryResult, PathResult and PathReport (JSON; null for audio), in the CSV as
    `video_film_images`, and in the CLI score cell. `scripts/check_film_images.py` is new.
    Suite 730 → 771 passed.
  - **Old CSVs** have no count and are judged without the rule; a live answer must have one
    (`query.video_path` asserts it). `evaluate.judged_score` (thresholds) ignores the rule.
  - **Dev** (`reports/2026-11-30_1040_dev_queries.csv`): every expectation met. 1 clip
    changed (one_week_30.0s crop916o: video miss, fused still right via audio); video
    recall 0.949 → 0.946, fused 0.987 unchanged; 0 wrong film, 0 false accept; values
    918/918, identity 408/408, query_clip 20/20; video median 450 → 451 ms.
  - **Not shown:** dev has no portrait wrong answer, so no evidence that it prevents one.
  - **Fused caveat:** in a `disagree_video` case, rejecting video leaves audio's answer (a
    different film or start). 0 on dev.
  - **Landscape (information):** 10/175 right answers rest on 1 film image (2 segments; 2
    are video-only), 27/27 wrong ones do, all already below the threshold.

## In progress
- Task RW-1 (2026-11-30): helper scripts for the real-world clip set
  (docs/real_world_set.md). No matching; nothing has been cut yet.
  - **Code:** `scripts/realworld_plan.py` (free spans, seeded plan) and
    `scripts/check_realworld_set.py` (ffprobe checks, plan adherence, `--freeze`).
    `sceneit/manifest.py` is a pure move of the manifest reader out of `evaluate.py`
    (which imports it back), because importing `evaluate` loads the matcher. Tests:
    `test_realworld_plan.py`, `test_check_realworld_set.py`, `test_manifest.py`, and
    `import_ban.py` (neither script may load the matcher). Suite 501 → 621 passed.
  - **Plan:** `.venv/bin/python scripts/realworld_plan.py` (seed 1234) →
    `data/realworld/plan.csv`, 72 rows: 54 seeded starts, 18 by hand (R2, R8).
    Planned spans of one film never overlap. 4 the_immigrant rows have audio = none
    (from ffprobe, not the film name).
  - **Closing cards:** `story_end` finds nothing on the 4 negative files nor on
    felix, one_week, the_immigrant and the_skeleton_dance (it returns the file end),
    but frames sampled every 4 s show an end card or a fade to black in all 8. The
    real-world-only limits are `REALWORLD_END_S` (last clean frame): felix 480, one_week 1332,
    the_immigrant 1436, the_skeleton_dance 322, two_lip_time 488, lends_a_hand 498,
    in_the_swim 380, nosferatu 4743 s. `story_end` itself is unchanged.
- Task RW-2 (2026-11-30): manifest template, cutting list, manifest
  checksum. No matching; `sceneit/` and plan.csv unchanged.
  - **Code:** `scripts/realworld_cutting.py` (new). No flag: writes and prints
    `data/realworld/cutting_list.csv`, regenerable. `--template`: writes
    `data/realworld/manifest.csv` once, never over an existing one. Both were run.
  - **Times:** clock (HH:MM:SS.mmm), film-rate timecode and seconds; seconds are the
    reference. 29.97 fps is drop-frame, 23.976 non-drop (rule in the docstring).
  - **Checker:** blank `true_start_seconds` and `content` are named row by row;
    `--freeze` also hashes the manifest (74 lines). Run now: 163 errors, all expected
    (72 clips missing, 18 blank starts, 72 blank contents, 0 long clips).
  - **Tests:** `test_realworld_cutting.py`, more in `test_check_realworld_set.py`.
    Suite 621 → 663 passed.
  - **Untested:** whether the editor opens felix_busts_a_bubble.mpg (DVD MPEG-2 with
    pcm_dvd audio). Try it before cutting.
  - **Next (user):** cut the clips into `data/realworld/clips/`, pick R2 and R8 footage
    (`realworld_plan.py --spans`), fill in the manifest (content on every row; correct any
    start cut elsewhere than planned: the checker cannot see a wrong start), run
    `scripts/check_realworld_set.py`, then `--freeze`. `evaluate --split realworld`
    waits for the pre-registration. (Superseded by RW-3: the clips are made by script.)
- Task RW-3 (2026-12-03): the 72 real-world clips made by script (spec "Change
  2026-12-03"). **No matching was run on them.** Frozen 2026-12-03 (`docs/realworld_checksums.txt`, 74 files) after the chat reviewed the 8 preview sheets and first/last frames of 4 R1 pans.
  - **Code:** `scripts/make_realworld_clips.py` (generator) and
    `scripts/preview_realworld_set.py` (new). `clip_rng` moved unchanged from
    `sceneit/distort.py` to `sceneit/seeding.py` (distort imports it back) so the
    real-world scripts no longer load `sceneit.distort`. Proof of a pure move:
    `realworld_plan.py --plan <scratch> --rebuild` is byte-identical to plan.csv.
    `tests/import_ban.py` now bans `sceneit.distort` for all five real-world scripts.
  - **Generator:** one ffmpeg run per row. It seeks 2 s early, then `trim`/`atrim` cut
    [true_start, true_start + source span] exactly, then the recipe is applied. Seed
    1234; every parameter is in `notes` (`gen v1: ...`, after the hand-pick note on
    R2/R8), and is written before any clip. Only `notes` changed in the manifest
    (diffed). Skips existing clips; `--rebuild`; refuses a frozen set; stops above
    2 GB. R7 text is drawn by OpenCV (this ffmpeg has no drawtext).
  - **Music (R3, R5):** 18 excerpts from felix_cat_* and nosferatu, never the clip's own
    film. None is within 10 s of a negative clip's span, and none overlaps another
    (checked from the notes). Each one passed: no silence ≥ 1 s at −50 dB, RMS ≥ −40
    dBFS. Whole files: mean −18.0 to −25.0 dB, at most one 1 s silence. Not checked:
    that the sound is music rather than speech.
  - **Seek fix:** the first run used a plain input seek. On felix_busts_a_bubble.mpg
    (DVD) it landed 0.17–0.30 s late for R1, R2 and R8, so their first frames were
    missing. A full sequential decode has those frames with no timestamp gap. Fixed
    with the early seek + trim; all 72 were remade with `--rebuild` (same notes). Now
    every clip's video starts within one 30 fps frame, and every video length is
    within 0.034 s of plan.csv's `target_length_s`.
  - **Result:** 72 clips, 222.7 MB. `check_realworld_set.py`: `checks: all passed`
    (4 long clips; content title_card 13, held_still 6, dark 7, plain 11, normal 35).
    Preview: `reports/realworld_preview/R1.jpg` … `R8.jpg`, one middle frame per clip.
  - **Tests:** `test_make_realworld_clips.py` (graph builders, one ffmpeg run per recipe
    on a synthetic 3 s source, seeded choices, music spans, notes, import ban),
    `test_preview_realworld_set.py`, `test_seeding.py`. Suite 846 → 937 passed.
  - **Found, not fixed (outside RW-3):** `ingest.cut_clip` uses the same plain seek. 6 of
    10 felix_busts_a_bubble dev/test clean clips (216.4–449.3 s) have video starting
    0.13–0.33 s late (ffprobe start_time; no other film's 169 clean clips does). Their
    true start is then off by up to 0.33 s, inside `START_TOLERANCE_S = 2.0`, but it
    biases mean start error for that film. Proposal: measure the effect on dev from the
    saved CSVs before deciding whether to re-cut (the test split is spent either way).
  - **Next:** RW-4 (done, below).
- Task RW-4 (2026-12-03): real-world evaluation, pre-registered and run once. **The
  real-world set is spent.** Results committed with this entry.
  - **Pre-registration:** committed as `0730bc9` ("Pre-register the real-world
    evaluation"), with the code under test. The entry is "Real-world set: script-made
    edits, pre-registered" in docs/experiments.md, with results under it.
  - **Code (in 0730bc9):**
    - `sceneit/realworld.py`: the real-world reader and checksum helpers, moved
      unchanged from `scripts/check_realworld_set.py`, which imports them back. Checker
      output was identical before and after. New here: `read_checksums` and
      `seal_errors`.
    - `sceneit evaluate --split realworld --sealed`. It refuses:
      - without `--sealed`, and `--sealed` on another split;
      - on any checksum problem (each one listed);
      - when a `reports/*_realworld_queries.csv` already exists.
    - The CSV gains `manifest_recipe/orientation/audio/content`.
    - `ManifestRow.speed` and `evaluate.row_speed`: R6 speed error is measured against
      the manifest's speed.
    - `evaluate.load_split`, `evaluate.without_film_images` (rule off).
    - `scripts/realworld_report.py` (new).
    - `milestone_report.negative_lines(key=)`, `failure_lines(name=)`,
      `branch_lines(name=)`; `milestone_report.load` uses `load_split`.
    - `dump_decisions.py --without-film-images`.
    - Suite 937 → 974 passed.
  - **Checks before the commit (dev only):** rescoring the 1040 dev CSV is byte-identical
    before and after. With the rule off, the 1040 CSV gives the same 918 decisions as
    the 0951 CSV from the code before experiment 7. The report reproduces experiment 7
    (`reports/2026-12-03_realworld_report_dev_check.txt`).
  - **Run:** 2026-12-03 11:45–11:47, exit 0, 72 queries, no crash.
    - Pre-run check passed: clean tree, 6 expected `sceneit/` files, 74 checksums OK,
      no earlier real-world report.
    - Files: `reports/2026-12-03_1145_realworld_{evaluate.txt,stderr.txt,queries.csv,report.txt}`.
  - **Results:**
    - fused 48/56 = 0.857 [0.743–0.926]; video 42/56; audio 24/36.
    - fused wrong films 0/56; false accepts 0/16 on every path.
    - Every recipe is inside its pre-registered range, and no failure criterion fired.
  - **Not met:**
    - audio wrong film 1/36 (one_week_R5; music from felix_cat_two_lip_time named
      felix_busts_a_bubble at 4.4× the audio threshold; fusion chose video, 13.0×);
    - rule cost 5 (expected 0–4);
    - audio median 433 ms (expected 1.0–2.0 s; 22 of 72 clips have no audio stream).
  - **Rule on vs off:** fused 48/56 vs 53/56; false accepts 0/16 vs 1/16.
    - The 5 lost: big_buck_bunny_R8, tears_of_steel_R8, felix_busts_a_bubble_R8,
      one_week_R8, the_immigrant_R2.
    - The 1 caught: felix_cat_in_the_swim_R2 → the_immigrant, other_films 0.316.
    - All 6 are muted portrait clips with 1 film image.
  - **Next:** the user reviews the results and decides on a commit. Proposals are under
    Next; none is built.
- Task S-1 (2026-12-03): `sceneit serve`, a local HTTP service for the GUI (PWA).
  Committed. No matching, threshold or fusion change, so no experiments.md entry.
  - **Contract:** `docs/api.md` is the source of truth. It covers:
    - GET /health and GET /films;
    - POST /query: one streaming POST answered as server-sent events, stage events,
      then `answer` or `error`;
    - GET /films/{film_id}/frame?t=;
    - the error code and HTTP status table, CORS, limits, and a JS fetch-stream
      reader.
  - **Packages:** 15 added to requirements.txt.
    - Exactly the 15 planned (dry run first, then a `pip freeze` diff): fastapi 0.165.0,
      uvicorn 0.55.0, python-multipart 0.0.34, httpx 0.29.0, plus their dependencies.
    - Among those dependencies, opentelemetry-api 1.45.3 is required by FastAPI. Only
      the API is installed: no SDK or exporter, so nothing is exported.
    - pydantic_core is a cp315 arm64 wheel.
  - **Code:**
    - `sceneit/serve.py` (new): the app.
      - Each answer event is `query.answer_to_dict` plus `titles`.
      - One query and one frame at a time; a second request gets 503 `busy` at once.
      - A worker thread opens both sqlite connections.
      - The upload goes to a new dir in the system temp folder (never `data/`) and is
        deleted before the final event.
      - Content-Length is checked against 200 MiB before the body is read.
      - FastAPI's /docs is off.
    - `sceneit/film_frame.py` (new): frame JPEG.
      - Seek 2 s early, then an exact trim: the RW-3 fix.
      - Scaled to display aspect, at most 640 px, never upscaled.
      - A t past the last frame gives `NoFrameError`.
    - `cli.py`: `sceneit serve [--host] [--port] [--cors-origin]` plus the index and
      threshold flags.
      - FastAPI is imported only for `serve`.
      - Startup lines are in house format; uvicorn's access log goes to stderr.
    - `config.py`: the `SERVE_*` defaults, including 4 CORS origins (Vite 5173 and
      `vite preview` 4173, each on localhost and 127.0.0.1).
    - `ingest.FILM_TITLES`, `film_durations.all_film_seconds` and `media.frame_rate`
      (`avg_frame_rate`).
    - `query.py`: `INTERNAL`, `internal_message` and `STAGES`, now shared with cli.
  - **Tests:** `test_serve.py`, `test_film_frame.py`, `test_check_serve_identity.py`,
    plus additions to test_ingest/film_durations/media. Suite 974 → 1091 passed.
    - The busy test fails with the lock disabled (checked once, then restored).
  - **Live checks:**
    - **Identity:** `.venv/bin/python scripts/check_serve_identity.py --url
      http://127.0.0.1:8765 --seed 1234` → `identical: 5/5`.
      - Clips: felix_123.2s crop916c and crop916o+grade+resound, gertie_791.5s resound
        (negative), tears_of_steel_375.3s clean, skeleton_dance_204.2s crop916o.
      - Branches: agree, video_only, none.
    - **Busy:** two overlapping uploads gave 503 then 200. No upload directory was left
      behind.
    - **Frame:** a one-off check (scratchpad, not kept) against a sequential decode of
      every frame. The JPEG is the first frame at or after t: 10/10 on
      felix_busts_a_bubble and 10/10 on one_week.
      - Felix needed `-fps_mode passthrough` in the reference: its DVD stores 23.976 fps
        film (11 732 frames) behind a 29.97 avg_frame_rate.
  - **Found, not changed:**
    - `media.video_frames` (fps=5) keeps the last source frame of each 0.2 s bin:
      canonical frame k is source frame 5k+2 on the 25 fps synthetic film.
    - Index and query sample alike, so start_s is unaffected. Logged for anyone who
      compares canonical frames with timestamps.
  - **Next (user):** review, then decide on a commit. Point the PWA at
    `http://127.0.0.1:8765`.
- Step F3 (speed-ups that keep every decision): F3a (b53d9ad), F3b (834afc7) and
  F3c (14112fe, experiment 6c) committed.
- Milestone 1 test run (2026-11-29): pre-registered and committed (664d15c, with
  `scripts/milestone_report.py`), run once on `sceneit/` at 14112fe. Results
  logged under "Milestone 1: test split, pre-registered" in docs/experiments.md,
  committed (97f1aa7).
  - Fused recall 0.994 [0.977–0.998] n = 315; audio 0.770 n = 270; video 0.978.
  - 0 false accepts on every path: 0/378 clips, 0/42 segments [0.000–0.084].
  - Video wrong film 2/315; fused wrong film 0.
  - Audio latency median 1113.5 ms (p90 1457.9); video 399.6 ms.
  - The test split has now been used. Do not re-run it or tune on it.
- Task 1a (2026-11-30; diagnosis only, no experiments.md entry):
  portrait video wrong-film risk on dev, from saved CSVs. Nothing in `sceneit/` changed.
  - **Code:** `scripts/portrait_wrong_film_report.py` (new, refuses `*test*` inputs),
    `tests/test_portrait_wrong_film_report.py`.
  - **Run:** `.venv/bin/python scripts/portrait_wrong_film_report.py --queries-csv reports/2026-11-29_2234_dev_queries.csv --f0c-csv reports/2026-11-29_1318_f0c_signals.csv`
    → `reports/2026-11-30_0024_portrait_diagnosis.txt` (about 1 min, mostly ffprobe).
  - **F0c still valid:** P0 video identical 558/558. It lacks the 360 clips of
    mclintock and night_of_the_living_dead (negatives; P0 only, from exp 6c).
  - **Dev has no portrait wrong-film P0** (0/140). One right-film wrong-place
    (felix_402.7s crop916c+speed125p, 0.14). Wrong side = P1/P2 runner-ups (true film
    absent): max other_films 0.14; 0/192 at or above 0.225.
  - **No signal separates** correct from runner-ups (gap < 0 for conf, other_films,
    clustered, distinct_frames, margin). Near-miss P1 ÷ P0 on correct clips: max 0.296
    (median 0.026), so on dev the right film always beat the best wrong film 3.4×.
  - **At stake:** 46/140 portrait positives are fused via video only (31 of them
    crop916o+grade+resound), other_films 0.24–1.00.
  - **felix↔cosmos on dev:** never above rank-1 on video (P1 max 0.054); audio P0 on
    6 resound clips, all below threshold.
  - **Proposed, not built:** a frame-level dump for the 24 dev felix↔cosmos video
    clips listed in the report (done, Task 1a-frames below); a near-miss (P1 ÷ P0)
    rule, which needs a P1 pass in the matcher. No value chosen.
- Task 1a-frames (2026-11-30; dev only, measure only, no
  experiments.md entry): what in the picture makes a wrong film collect portrait votes.
  Nothing in `sceneit/` or the index changed.
  - **Code:** `scripts/measure_frame_confusion.py` (new; imports run_passes,
    voting_frames, other_weights and the 1a clip list, so no logic is copied; refuses
    `*test*` inputs), `tests/test_measure_frame_confusion.py` (15 tests). Suite: 490 passed.
  - **Run:** `caffeinate -i .venv/bin/python scripts/measure_frame_confusion.py --f0c-csv reports/2026-11-29_1318_f0c_signals.csv --queries-csv reports/2026-11-29_2234_dev_queries.csv`
    (about 2 min) → `reports/2026-11-30_0048_frame_confusion.txt`, `.csv` (per frame) and
    `_frame_confusion/` (13 montages, ×4 enlargement, frames 40×72).
  - **Clips:** 32 dev portrait clips: the 24 felix↔cosmos clips, plus the top 6
    wrong-film other_films in F0c (7 with the tie at 0.08), felix_309.6s_crop916o_x416
    and mclintock_4623.1s_crop916o_x17 (run live).
  - **Checks:** identity 86/86 (passes with a film in the CSVs; 4 F0c passes are empty);
    extraction max Hamming 0 over 863 film windows (sequential decode, no seeking).
  - **Finding:**
    - Wrong votes come from held-still pictures. 30/33 wrong passes land on one
      near-identical film image; right P0 lands on 2–31.
    - Title cards are the commonest source (6/13 montages).
    - Low detail does not explain it: no voting frame is flat, and detail overlaps the
      right side.
    - Brightness usually differs a lot: median |query − film| gap 88.6 against 3.8 for
      right votes. Not always: dark card against dark title.
    - Wrong votes sit at the match radius edge: 32/33 wrong passes have no vote below
      Hamming 8 (HAMMING_MAX 10); right 3/27.
    - On dev, 16/24 felix↔cosmos wrong passes rest on a single voting frame.
    - Descriptive only: no value chosen, and the test case was not opened.
  - **Next (proposal, not built):** measure on all dev clips whether the closest-vote
    distance or the brightness gap separates right from wrong, before any rule
    (done for portrait, Task 1b-measure below).
- Task 1b-measure (2026-11-30; dev only, measure only, no experiments.md entry):
  frame-level signals on every dev portrait pass. Nothing in `sceneit/` or
  the index changed.
  - **Code:**
    - `scripts/measure_portrait_signals.py` (new): reuses run_passes, run_clip, pass_frames,
      landing, summarise, film_windows and the Q3 list, and refuses `*test*` inputs.
    - `tests/test_measure_portrait_signals.py` (11 tests). Suite: 501 passed.
  - **Splits so the code could be reused:**
    - `measure_frame_signals.iter_film_frames`, a streaming decode; `decode_film_frames`
      now wraps it.
    - `measure_frame_confusion.film_windows` streams its frames.
    - `PassLook.line_valid`.
    - `identity_checks` is split into `f0c_pass_checks` and `queries_p0_check`.
    - Check: Task 1a-frames re-run gives identical per-frame CSV rows, 2890/2890 against
      `reports/2026-11-30_0048_frame_confusion.csv`, and identity 86/86. The re-run's
      duplicate outputs (`reports/2026-11-30_0109_frame_confusion*`) were deleted.
  - **Run:** `caffeinate -i .venv/bin/python scripts/measure_portrait_signals.py --queries-csv reports/2026-11-29_2234_dev_queries.csv --f0c-csv reports/2026-11-29_1318_f0c_signals.csv`
    (971 s) → `reports/2026-11-30_0128_portrait_signals.txt` and `.csv` (one row per clip × pass).
  - **Checks:** identity 666/666 (every P0 against 6c, including line validity; P1/P2 against
    F0c). Extraction max Hamming 0 over 3983 windows.
  - **Sample:** 408 clips, 868 passes. Judged (film and valid line): right P0 139
    (35 segments), wrong 547 (96 segments).
  - **Finding:**
    - **Closest vote:** overlaps at the edge. A right P0 reaches min Hamming 10, so 0/547
      wrong lie beyond it and 472/547 sit at it. 16/139 right P0 have no vote below 8,
      mostly weak centre crops.
    - **Variety:** overlaps. A right P0 has 1 cluster, so 0/547 wrong lie beyond it.
      - 8/139 right P0 have ≤ 2 clusters, from 4 segments: the 30.0 s openings of one_week
        and big_buck_bunny, and two from skeleton_dance.
      - 7 of the 8 are held-still query shots.
      - Felix is not one of them on dev: its right P0 have ≥ 3 clusters. Its 2-cluster
        case is the wrong-place P0.
      - These right P0 have 33–50 votes. Single-cluster wrong passes have ≤ 16.
    - **Brightness gap:** separates most, not all. 419/547 [0.729–0.800] wrong lie beyond
      the right maximum of 18.67, which comes from grade (crop916o+grade+resound). The
      ungraded maxima are 5.1–6.4. 128 wrong lie inside the right range, in every group.
    - **Stacking:** no wrong sample is beyond the right side on 2 or 3 signals; only the
      brightness gap ever counts.
    - **The 46 video-only (Q3) clips:** they sit well clear of the wrong side. 351/547
      wrong lie beyond them on all 3 signals and 0/547 on none. The closest is
      the_skeleton_dance_30.0s ogr: 12 votes, 2 clusters, min Hamming 8.
    - **Vote count and top_frame_share:** almost apart (527/547 and 539/547 beyond), but
      both are close relatives of confidence and other_films.
    - **Caveat:** these are stand-ins (true film removed, or negatives). Dev has no real
      wrong winner, and the test case beat the true film, so it may look stronger.
  - **Next (proposal, not built):** none chosen.
    - A combination worth measuring is votes with clusters. Held-still right shots have
      many votes, while held-still wrong passes have few.
    - Any rule would have to be checked against the felix↔cosmos ogr P1 passes
      (11–16 votes, 1 cluster).
  - **Rule check (chat review, same CSV):** "votes land on one film image"
    (film_frame_clusters ≤ 1) catches 531/547 wrong samples and loses 1/139 right P0
    (one_week_30.0s crop916o, held-still; audio covers it) and 0/46 video-only. With the
    brightness gap (> right max 18.67) as well: 544/547 caught, same loss. It catches
    felix_30.0s crop916o+grade+resound → cosmos (gap 9.2), which the gap misses. The 3
    uncaught have 2 votes at Hamming 10 and other_films ≤ 0.04. Candidate for 1b-design:
    a portrait answer must rest on at least two distinct film images. No value tuned.
    Built as experiment 7 (see Done).
- Task D-1 (2026-11-30): evaluate's fused decision mirrors query_clip.
  - **Rule:** audio is fused whatever the source film has. The audio column is unchanged:
    the_immigrant clips are still audio n = 0. Logged as a definition change.
  - **Code:** `query.fuse_results` is used by `build_answer` and `evaluate.fused_answer`;
    `path_answer` no longer reads `eligible`; `fusion.NO_ANSWER` deleted.
    `scripts/dump_decisions.py` is new (per-clip decisions of one CSV, for a diff).
    Suite 846 passed.
  - **Re-score** (exp 7 dev, exp 6c dev, Milestone 1 test): 0 fused decisions moved, every
    output identical before and after. Outputs: `reports/2026-11-30_1130_d1_*`.
  - **Not shown:** that it is safe when replaced music matches an indexed film. Highest
    such audio score: dev 0.000407, test 0.000630, against 0.0021525.
  - `docs/notes.md`: the stale "Accepted" counting rule now describes today's thresholds.

- Task MS-1 (2026-12-22): clips that cut between several scenes. Measure
  only: `sceneit/` is unchanged. Entry in docs/experiments.md, method in docs/notes.md.
  - **Code:** `scripts/make_multiscene_clips.py` (seeded practice set),
    `scripts/multiscene_manifest.py`, `scripts/measure_multiscene.py` (every line of a
    clip, to CSV), `scripts/multiscene_pooling.py` (pooled scores, flag, outcomes),
    `scripts/multiscene_report.py` (all tables), each with tests.
  - **Practice set:** `data/multiscene/`, 348 dev clips, 665 MB, one manifest row per scene.
  - **Run:** `reports/2026-12-22_0912_ms1_multiscene_*.csv`,
    `reports/2026-12-22_ms1_dev_part1..6_*.csv`, `reports/2026-12-22_ms1_report.txt`. The
    first line equals today's saved answer on 918/918 dev clips.
  - **Results:**
    - today: right film on 146/168 edits (all misses portrait), 0 wrong films, but a
      misleading start time on 79;
    - pooling the portrait picture at 0.225: 168/168 edits named, 0/699 false accepts;
    - pooling sound: 5/699 false accepts and nothing gained;
    - the image rule on pooled frames stopped all 5 wrong portrait answers. Without it the
      highest wrong score is 0.540, not the expected 0.22.
  - **Speed of a run:** more than 3 processes at once is slower on 8 GB (the audio index
    is pushed out of memory). Use `--part k/n`.

- Task MS-2 (2026-12-22): the multi-scene rule is in the matcher. Entry in
  docs/experiments.md, method in docs/notes.md (Several scenes), full report in
  `data/ms2_report.md`.
  - **Rule:** a portrait clip's film is named by all its lines added up (threshold 0.284,
    generated). `fused.several_scenes` marks an edit, and then every `start_s` and `speed`
    is null. Landscape, sound and fusion are unchanged.
  - **Code:** `sceneit/scenes.py` (new: finding lines, one scene or an edit),
    `video_index.result_with_scenes`, `query.run_paths` / `several_scenes` /
    `with_sound_lines` (the one path for CLI, service and evaluate),
    `voting.line_possible` (the early stop), `scripts/check_multiscene_rule.py` (new).
  - **Old CSVs:** `evaluate.csv_rule` picks the thresholds from the CSV's columns, and every
    report prints `judged_by`. The MS-1, milestone 1 and real-world reports rebuild with
    unchanged numbers.
  - **Results:** 1266/1266 decisions equal MS-1's rule. Dev: fused right film 311 → 313 of
    315, right time 311 → 310, 3 single scenes wrongly flagged, 0 wrong films, 0/603 false
    accepts. Suite: 1306 passed (about 90 s in three parallel parts).
  - **Known gap:** the web app showed an edit as "No match". Fixed in the redesign (Task W-1).
  - **Not measured:** query time before and after; the machine was not quiet (see Next).

- Task P-1 (2026-12-22): phone videos stored sideways. Report in
  `data/p1_report.md`. No experiments.md entry: no dev clip has a rotation flag, so no result
  changes.
  - **Code:** `media.video_size` returns the size as ffmpeg decodes it: a rotation flag of 90
    or 270 degrees swaps width and height. It reads ffprobe's json, still in one call.
  - **Tests:** `tests/turned_clips.py` (new helper) makes small flagged clips; new tests in
    `test_media.py` and `test_query.py`.
  - **Checks:** sizes before and after are the same on 18 raw films and 918 dev clips;
    query_clip 20/20.
  - **Not tried:** a file from a real phone.

- Task SR-1 (2026-12-22): the video inside a phone screen recording. Measure only; nothing in
  `sceneit/` changes. Task text `data/sr1_prompt.md`, approved plan `data/sr1_plan.md`,
  expectations in docs/experiments.md. Committed on branch `milestone-1`, not pushed.
  - **Measured, finished.** Report: `data/sr1_report.md`. Every table as text:
    `reports/2026-12-22_sr1_report.txt`. Entry in docs/experiments.md.
  - **Data:** 583 practice recordings in `data/sr1/` (seed 1234), 97 sound files, and the V4 test
    index `data/sr1/video_index_a.db` (180.5 MB). No other index was touched.
  - **Result, picture, right film of 315:** whole screen 36, true box 297, the finder's box 265.
    Fused: 275, 315, 308; the whole fused gain is the_immigrant, the film without sound.
  - **Real reels often have other music over them.** The picture-only numbers are the closest to
    that case: 36 of 315 today, 266 of 315 when the crop is used after the picture names no film.
    Recordings with other music were not tested.
  - **Finder** (`scripts/find_video_box.py`, frozen, hash in docs/experiments.md): right box
    483/583; held-out segments 167/198; unseen layouts B and H 109/136. 0.53 s per clip.
  - **Ordinary dev clips:** always cropping loses 13 right answers (the_immigrant). Cropping only
    after "no match" changes 0 of 918 decisions.
  - **Code (all in `scripts/`):** `sr1_manifest.py`, `sr1_screens.py`, `make_sr1_recordings.py`,
    `preview_sr1.py`, `find_video_box.py`, `build_sr1_index.py`, `measure_sr1.py`,
    `sr1_report.py`. Each has a test file; `tests/sr1_helpers.py` is shared. Suite: 1435 passed.
  - **Limits:** drawn screens, reused dev footage, no scrolling, no second reel.
  - **Decision (user, 2026-12-22):** the rule "use the finder's crop only after 'no match'" is not
    built yet. First it is tried on real phone screen recordings that the user will make.
  - **To test there as well:** accept a crop's picture answer only at 1.25 times today's limit or
    more. On the SR-1 recordings: outsiders 1 of 268 instead of 2, right film fused 307 of 315
    instead of 308, picture alone 262 of 315 instead of 266. It was found after seeing the results
    and is fitted to one clip (A_gertie_the_dinosaur_749.2s, 1.23 times the limit), so it proves
    nothing until it is tested on new recordings.

- Task HD-1 (2026-12-23): the big data folders are on the external drive. Finished.
  Task text `data/move_to_drive_prompt.md`, report `data/move_report.md`. Committed on branch
  `milestone-1`, not pushed.
  - **Moved:** `data/raw`, `data/distorted`, `data/multiscene` and `data/sr1` (2 660 files,
    13.2 GB) are links to `/Volumes/Dimension4/scene-it-data/` (exFAT). The indexes,
    `manifest.csv`, `data/audio` and `data/realworld` stay on the Mac.
  - **Checked:** every SHA-256 matches after replugging (`data/move_checksums.txt`);
    `check_query_clip.py` 20/20; suite 1435 passed; `serve` runs, and stops with an error when
    the drive is unplugged; `sceneit query` works without the drive.
  - **`._` files:** macOS adds one per file on this drive. Accepted; code that lists these
    folders must skip names starting with a dot.
  - **Deleted on the Mac (user's decision, 2026-12-23):** `data/distorted_old`,
    `data/multiscene_old` and `data/sr1_old`, after every file in them matched the checksum list.
    `check_query_clip.py` 20/20 afterwards. Those three folders now exist only on the drive.
  - **Kept: `data/raw_old`,** the user's second copy of the films. Do not delete it.
  - **Proposed (not built):** when a film folder is a link whose target is missing, `serve`
    should say "plug in the drive" instead of "Put the downloaded film in data/raw/".

- Task W-1 (2026-12-25): the web app redesigned for phones and put online as a demo.
  - **App:** Home with the fingerprint, search with a globe of film stills, film pages, a library
    with playlists, and the sign-in screens. Its guide is `web/README.md`. 51 web tests.
  - **Edits:** `web/src/lib/answer.ts` now tests `accepted`, so an edit of several scenes shows its
    film without a start time. This closes the gap noted in MS-2.
  - **Online:** https://sceneit.ntobekoshabalala.com, built by Cloudflare from the branch `main`.
    Visitors scan sample clips; uploading needs the matcher and is only offered on the Mac.
  - **Not real yet:** the sample answers in `web/src/catalogue/samples.ts` are written by hand and marked
    "Example answer for now". Accounts are a preview that stays in the visitor's browser.
  - **Pictures in git (user's decision, 2026-12-25):** small, credited film stills for the web app.

- Task W-2 (2026-12-25): real accounts for the web app. **Live** at https://sceneit.ntobekoshabalala.com.
  - **App:** sign-up with a first name, a code or a link by email, sign-in, a forgotten password,
    Google (hidden until it is switched on), change name, sign out, delete account. The Watchlist,
    playlists and History follow the account. A privacy page says what is kept. 85 web tests.
  - **Service:** its own Supabase project, `sceneit` (London), free plan. One row per person in
    `libraries`. Checked on the real database with two made-up people, all undone afterwards:
    neither can read or change the other's row, and signed-out visitors can read nothing.
  - **Checked on the live site:** sign-in and sign-up screens, an old email link, a cancelled Google
    sign-in, the "already has an account" check, the Library's door and the privacy page.
  - **Checked against a stand-in service only, so far:** emails arriving, a finished Google sign-in, and
    deleting an account.
  - **Set up by the user (2026-12-25):** Resend, Supabase's emails and addresses, Google. The steps are in
    `web/README.md`, "Setting up Supabase and Resend".

- Task W-3 (2026-12-25): the sample clips on the website play back the matcher's own answers.
  - **Clips:** cut from `data/raw_old` with no distortion, kept in `data/samples/` (not in git): One Week, 8 s from
    346.8 s; Tears of Steel, 12 s, an edit from 320.5, 120 and 478 s; Gertie, 6 s from 595.5 s, a film left out of
    the catalogue.
  - **Answers (930865a with the uncommitted web work, always the same):** One Week at 346.8 s, sound and picture
    agree; Tears of Steel as an edit of several scenes; no match for Gertie.
  - **Middle run of five:** 610, 958 and 341 ms, and those are played back. The Mac was in use: a second round of the
    first two clips gave 2,376 and 1,031 ms, and the slowest single run took 5.2 s. Not a measure of the usual speed.
  - Three clean clips are a demo, not an evaluation: no recall follows from them.
  - **They play:** small copies without sound are kept in Supabase's public folder `clips`, not in git.
  - **The matcher online (user's decision, 2026-12-25): not now.** (Superseded the same evening by O-1.) Measured for it: 220 MB of memory and 1 to 6 s of
    processor time per clip, which a free Vercel account would allow.

- Task W-4 (2026-12-25): what search engines read on the website.
  - **Pages:** clearer titles and descriptions, structured data that names the app and its maker, and text for
    visitors and search engines without JavaScript. Home's title is in `web/src/lib/nav.ts` and `web/index.html`;
    a test keeps the two the same.
  - **New:** `web/public/robots.txt` and `web/public/sitemap.xml`. Add a page there when the site gets one.
  - **Links:** the sign-in screen leads to the About page, and that page to the case study on
    ntobekoshabalala.com/sceneit. 91 web tests.

- Task O-1 (2026-12-26): the matcher online, and uploads on the website (user's decision, 2026-12-25).
  - **Where:** the Vercel project `sceneit-matcher` (free plan, Frankfurt), built from the `Dockerfile`. How it
    answers, its limits and how to put a new version online: `docs/api.md`, "Online".
  - **The matcher is unchanged.** `sceneit/online.py` puts limits around `sceneit serve`: only the website may ask,
    100 clips or 240 processor-seconds a day for everyone, 15 clips in 10 minutes for one visitor, 4.5 MB a clip.
  - **The index** went from 344 to 130 MB (32 MB to download) with `scripts/pack_online_index.py`, which compares
    every row with the original. It is on the branch `matcher-index`, not in `main`.
  - **Same answers:** 45 clips (42 of the real-world set, 3 samples) with the packed index as with the original; 31 of
    them again in the finished image, and 8 through the public address. Between 2 and 7 s a clip online, about 2.2 s
    of processor time.
  - **Large clips** are made smaller in the browser. Shrinking all 45 clips, also the small ones that the website sends
    as they are: 44 kept their film, and 1 was lost (one_week_R8, a portrait clip of 3 s). All 14 clips over 4.4 MB kept
    their film and start. Not tried: Safari and an iPhone's own files.
  - This checks that the matcher online is the matcher here. It is not a new evaluation, and no recall follows from it.
  - **Found, not fixed (outside this task):** `felix_cat_in_the_swim_R2`, from a film that is not in the catalogue, is
    named The Immigrant. The matcher before MS-2 (bed923a) says "no match" for it.

- Task W-5 (2026-12-26): the screens compared with the approved design, and flow tests. **Live** at
  https://sceneit.ntobekoshabalala.com since 2026-12-26 (user's go-ahead the same morning).
  - **Compared:** all 42 designed screens. 39 are in the app. The two episode screens wait for a series in the catalogue
    (it has films only, and an example would be made up), and the recording in the iPhone's Dynamic Island needs an
    iPhone app.
  - **Changed to match:** a film's keywords open with "See more", an empty Library has no search button, and the row
    for a director's playlist ends in a plus.
  - **Fixed:** nothing showed for up to 4 s while a clip opened slowly; the browser's back button changed the page under
    an open sheet and left the sheet there; words under the globe shone through an opened still on a low screen.
  - **Flow tests:** `npm run flows` in `web/` goes through the app in a real browser, on a phone, a small phone and a
    computer: 37 flows, 107 runs. They need Playwright. **Proposed:** make it a package of the web app (ask first);
    until then the flows are skipped where it is missing.

## Next
1. **The test on real phone screen recordings (after SR-1),** with the finder still frozen: the
   rule "crop only after 'no match'", with and without the 1.25 margin. Known weak points of the
   finder: thin status strips, films with their own black borders, dark scenes on black.

Other open points:
- Found in P-1 (proposals, nothing built; none matters while the raw films have no flag):
  - `distort._probe_video_size` is a second copy of `video_size` and ignores the flag;
  - `media.frame_rate` still parses csv, which ffprobe 6.1.1 breaks on a flagged file;
  - `check_realworld_set.source_sizes` would apply non-square pixels to the wrong side of a
    flagged source.
- **Query time of MS-2, before and after:** 30 clips, seed 1234 (10 single scenes, 10 edits,
  10 outside clips), the code of commit 31960f2 against MS-2, taking turns in one process,
  3 rounds. Needs a quiet machine. In the 1,266-clip run, 247 clips went through all 8
  sound lines, so check how much time the early stop really saves.
- **Before any claim about edits:** new held-out clips. The test split and the real-world
  set are spent, and the edit rules were designed on dev clips.
- **Edits still missed or misread on dev:** 5 of 357 single scenes are flagged, 6 of 168
  edits are not, and 7 of 42 two-film clips are not. Nothing is planned.
- From S-1 (proposals, nothing built):
  - **TestClient warning:** Starlette 1.10 warns that its TestClient wants `httpx2`
    instead of `httpx`. The tests pass today. Switching means installing a package
    (ask first).
  - **Slow test runs:** during S-1, Spotlight (`corespotlightd` at about 180% CPU) and
    `mediaanalysisd` loaded the machine, probably indexing the test suite's temporary
    videos (load average 28–35). A full run took about 19 min of wall time against
    208 s in pytest's own timer.
    - This may also explain the slow ffprobe run noted under "Unexplained".
    - Possible fix: exclude the temp folder from Spotlight (System Settings), or run
      tests under `caffeinate -i`.
  - **Phone recordings:** sideways phone videos are handled since task P-1.
- From the real-world run (RW-4; future work, nothing changed because of it; the set is
  spent, so any change needs a new held-out set to be judged):
  - **Music from outside the catalogue named a catalogue film on audio:**
    - one_week_R5's music is felix_cat_two_lip_time 188.1 s; audio named
      felix_busts_a_bubble @107.9 at 0.00956 (4.4× the threshold);
    - a portrait clip with weak video would have been a fused wrong film;
    - to study on dev: whether the Felix episodes share score music, and what audio
      noise from music of a related unindexed film looks like (dev negatives are
      films, not soundtracks laid under catalogue pictures).
  - **The two-film-images rule:** 5 right muted portrait answers lost, 1 false accept
    stopped, all 6 with one still picture. A study (dev only) could ask whether another
    signal separates a held-still picture of the right film from one of another film.
  - **Small output issue, outside RW-4:** `sceneit evaluate`'s closing help lines are
    the same for every split. After a real-world run they suggest
    `sceneit evaluate --split test --milestone`. Proposal: per-split help lines.
- Proposed from experiment 7 (not built): `rescore_queries.py` prints a note when a CSV has
  no `video_film_images` (it is then judged without the rule).
- One combined ffprobe in `query.read_clip` (measure first). Today four probes:
  reading took a median 151 ms (n = 9, one segment's dev clips).
- From the milestone 1 test run (future work, nothing changed because of it):
  - **Portrait video named a wrong in-catalogue film above threshold:**
    felix_busts_a_bubble_449.3s crop916c and crop916c+speed125p → cosmos_laundromat,
    `other_films` 0.27 / 0.30 against 0.225. Fusion was right because audio was
    far stronger (disagree_audio, 2/2). A portrait clip without audio support
    would have been a fused wrong film. To study on dev: what portrait wrong-film
    noise (P0 on positives, not just negatives and P1 runner-ups) looks like.
  - The 2 fused misses are crop916o+grade+resound, portrait `other_films` 0.15 and
    0.17 below 0.225, as on dev.
  - Audio speed125 missed 2/30 (dev 0/30): felix_169.8s right film at 0.0016,
    below the threshold; the_skeleton_dance_117.1s noise. Video covered both.
  - The false-accept estimate rests on 42 segments from 3 unseen films (upper bound
    about 8% per segment). More negative films would tighten it.
  - New test data would be needed for any future held-out claim.
- Known limitations (no fix now):
  - Video speed estimates are biased low on sped-up clips (median 1.204 on 1.25×, experiment 4b). Unchecked guess: the 0.2 s refit window cuts the near-duplicate neighbouring frames off unevenly at the clip ends. This only matters if video's speed is later fed to audio.
  - Near-static footage fits any speed, so video reports about 1.0 there (7 segments in experiment 4b). Fusion should handle it.
- Audio query profile (2026-11-29, `scripts/profile_audio_query.py`, `reports/2026-11-29_0020_audio_profile.csv`, 386 dev clips). Median ms per query and share of time:

  | stage | median ms | share |
  |---|---|---|
  | vote | 678 | 67% |
  | lookup | 187 | 20% |
  | decode (about 70 ms of it is an ffprobe in `has_audio`) | 88 | 9% |
  | hash | 19 | 2% |
  | build | 19 | 2% |
  | fit | 1 | <1% |

  - Voting is ~90% `np.unique` sorts (2 per speed × 71). It costs about 10 ms per 1 000 matched rows.
  - Fix 1 (pruned vote) is done, see Done. Re-profiled (`reports/2026-11-29_0451_audio_profile.csv`): lookup 171 ms (50%), decode 85 ms (27%), vote 37 ms (11%); median 343 ms.
  - (2) skip the extra ffprobe in `has_audio`: done in F3b. (3) batched lookup: done in B1a.
  - Every proposal must match `reports/2026-11-28_2306_dev_queries.csv` per clip: `.venv/bin/python scripts/compare_query_csvs.py <before_csv> <after_csv>` must print `identical: 387/387`.
  - Unchecked: evaluate's audio median (435 ms) is about 100 ms above the profiler's (338 ms). Guess: cold, interleaved queries in evaluate.
- Speed step B0 measured (2026-11-29, `scripts/measure_speed_rescale.py`, 90 dev clips; `reports/2026-11-29_0827_speed_rescale.csv` and `_grid.csv`). No experiments.md entry yet.
  - **s = 1.0 identity** holds on 90/90 clips.
  - **Step rule** (median relative survival ≥ 0.80 at ±r/2):
    - tape, peak method: r = 0.421%, 150 speeds, 1.2496 / 1.2549 around 1.25;
    - tape, resample method: r = 0.137%, 458 speeds;
    - stretch, peak method: never below 0.80 within ±2%, so r ≥ 4% (16 speeds).
  - **Who needs step B:** tape. With no undo, tape survival is at chance (net 0.0002); undone at the true speed it is 0.102. Step A already estimates stretch speed within 0.16% (speed125p), but gets speed125 wrong by a median 18%.
  - **Peak vs resample:** resampling keeps 4× more true hashes at δ = 0 (net 0.407 vs 0.102). It falls off faster, and still keeps 2.3× more at the peak grid's worst point. It costs 19 ms per speed against 3 ms.
  - **Proposed B1, not built** (estimates at 21.28 ms per 1 000 hashes):
    - search: peak method, tape grid 0.421%, anchors from every 64th original peak frame, about 32 k distinct lookups, about 690 ms;
    - confirm: resample at the top 2 speeds, about 690 ms;
    - total median about 1.8 s with step A.
  - **Not yet measured:** whether the true speed is in the search's top 2. B1 must measure it on dev.
  - On-request checks (same script):
    - `--anchor-subsets 32 64` → `reports/2026-11-29_0838_speed_rescale_anchor_subsets.csv`. Distinct per query hash, median / p90: N = 32 gives 4.31 / 6.09, N = 64 gives 2.55 / 4.10, at the rule's exact step of 0.4213%.
    - `--info-checks` → `reports/2026-11-29_0839_speed_rescale_info_checks.csv`. No-undo net survival: tape 0.0002 against 0.1024 undone; stretch 0.0456 against 0.0974. Step A's speed error (film-correct clips): speed125 median 17.9% (n = 12), speed125p median 0.034% (n = 30).
  - The budget figures above use the dev median query hashes (12 755, `reports/2026-11-29_0451_audio_profile.csv`). The per-clip ms in the anchor-subsets CSV use each sped clip's own, smaller hash count.
- Speed step B1a built and measured (2026-11-29). Search pass only; `query_index` is unchanged. No experiments.md entry yet.
  - **Code:**
    - `sceneit/speed_search.py`: peak rescaling, the identity-tracked anchor subset (`ANCHOR_EVERY = 64`), `search_speeds(conn, clip, step_pct)`.
    - `voting.best_pair_at_slope`: `_best_at_speed` now calls it, so there is one copy of the counting.
    - `index.lookup_hash_rows`: de-duplicated lookup, `WHERE hash IN (…)` in batches of 999.
    - `fingerprint.compute_hashes(anchor_mask=…)`.
    - `scripts/measure_speed_rescale.py` imports the moved functions. Its grid cost below s = 1 now uses identity-tracked anchors, so it no longer counts colliding non-anchors.
  - **Run:** `caffeinate -i .venv/bin/python scripts/measure_speed_search.py --split dev`. Step 0.42130 % (150 speeds), recomputed from `reports/2026-11-29_0827_speed_rescale.csv`. Output: `reports/2026-11-29_0901_speed_search.csv` (per clip) and `_speeds.csv` (per clip × speed). 324 dev clips with peaks. Excluded: the_immigrant (no audio stream) and gertie_the_dinosaur's own track (digital silence, 28 clips); its resound clips are included.
  - **speed125 (n = 30), true film within one grid step of 1.25:**
    - top 1: 28/30, 0.933 [0.787–0.982];
    - top 2: 28/30, same;
    - top 5: 29/30, 0.967 [0.833–0.994].
  - Ranking by votes ÷ hashes gives exactly the same ranks. The per-speed hash count barely varies within a clip, so raw votes do not favour speeds with more hashes.
  - **Scores:** speed125 median rank-1 score 21, rank-3 7.5. Correct top-1 scores range from 10 to 40.
  - **The two misses:**
    - `felix_busts_a_bubble_309.6s`: right film at rank 1, but at 1.2444, which is 0.45 % low, just over one step. The true speed is at rank 7.
    - `big_buck_bunny_124.2s`: a weak clip. The true entry (score 6) is at rank 3, behind other films at 7, which is noise level.
  - **Noise (top score):**
    - negatives: median 6, max 9 (n = 44);
    - resound: median 6, max 11 (n = 70);
    - clean clips: rank speed 1.0 first, 30/30 (median score 122).

    The search score alone does not separate the weakest true speed125 match (10) from noise (up to 11). B1b's confirmation has to do that.
  - **Latency (n = 324):**
    - search median 437 ms, p90 600 ms. Stages: decode 91, peaks 16, hash 25, lookup 244, vote 45.
    - median 28 657 lookups per clip; 2.3 (p90 3.6) distinct per query hash, against B0's 2.55 / 4.10.
    - batched lookup median 239 ms against 328 ms per hash.

    B0's estimate was about 692 ms. With step A (about 435 ms), that totals about 870 ms, leaving about 1.1 s of the 2 s median budget for B1b.
  - **Identity:** a fresh evaluate (`reports/2026-11-29_0901_dev_queries.csv`) against `reports/2026-11-29_0439_dev_queries.csv` gives `identical: 387/387`.
  - **B1b** is done (experiment 5, see Done).
- Proposed from experiment 5 (not built, each to be measured on dev):
  - skip the search when step A is already confident: done (experiment 6c, cascade);
  - do not refine a confirm that cannot beat A. On clean clips the refine ran 33/34 times on noise.
- `scripts/profile_audio_query.py` profiles step A only (`index.query_step_a`). Its stages still copy the old per-hash lookup; update it before profiling B1b.
- Definition change (2026-11-29): audio with no hashes counts as audio n = 0 (`evaluate.count_untested_audio`). Dev audio false-accept n goes from 243 to 103 (140 gertie clips with a silent track); 0 positives move. `rescore_queries.py --csv-rows-only` re-scores pre-N CSVs. Entry in docs/experiments.md.
- Step F0 measured (2026-11-29; no experiments.md entry yet):
  - **Code:** `exclude_films` on the audio query (step A, the search and every
    confirm, through `index.without_films`) and on `video_index.query_video_index`.
    `video_index.find_neighbour_windows`, `video_lookup` / `VideoLookup` and
    `result_from_lookup`. `voting.near_line_mask` (now shared with
    `count_tight_inliers`).
  - **Identity:** a fresh evaluate (`reports/2026-11-29_1042_dev_queries.csv`)
    against `reports/2026-11-29_1013_dev_queries.csv` gives `identical: 558/558`.
  - **Run:** `caffeinate -i .venv/bin/python scripts/measure_fusion_signals.py --split dev --disagreements reports/2026-11-29_1013_dev_queries.csv`
    (about 34 min). Outputs: `reports/2026-11-29_1113_fusion_signals.csv` (931
    group rows) and `_fusion_disagreements.csv`. The summary can be rebuilt with
    `--from-csv <csv> --full`.
  - **Correct (located):** audio 210, landscape 175, portrait 139.
  - **Noise:** negatives (audio 103, landscape 135, portrait 108) and in-catalogue
    runner-ups (audio 270, landscape 175, portrait 140).
  - **Gap, raw confidence:**
    - audio: lowest correct 0.0208 against noise 0.0013 / 0.0011; recall 210/270
      at the no-noise threshold;
    - landscape video: 0.275 against 0.025 / 0.040; recall 175/175.
  - **No gap, portrait video, any signal:** confidence has lowest correct 0.12
    against noise 0.36 (gertie_706.9s_crop916o → tears_of_steel) and 0.34
    (felix_216.4s runner-up → cosmos_laundromat); recall 0.793 [0.718–0.852]
    n = 140.
    - Window consistency (wc0–wc4) is no better (0.757–0.793). The worst
      negatives are fully window-consistent (18/18 voting frames in window 22).
  - **Ratios (best ÷ runner-up):** no gap on any path. A noise match whose
    runner-up scores 0 gets ∞: audio 5/373, landscape 32/310, portrait 55/248.
    The ratio is only meaningful above a confidence floor; not measured.
  - **Disagreements** (both paths name a film, different films or starts > 2 s
    apart): 123. 70 positives where video was right (resound / stacked resound;
    audio below threshold), 1 where audio was right (felix_402.7s
    crop916c+speed125p, video 84 s off at 0.30, the only one with both above
    threshold), and 52 negatives.
- Step F0b measured (2026-11-29, not committed; no experiments.md entry yet): frame-level video signals.
  - **Code:**
    - `scripts/measure_frame_signals.py` (new), with tests.
    - `scripts/measure_fusion_signals.py`: `summarise_signal` takes
      `correct_fn` / `noise_fn`, and the new `voting_matches` is shared. F0's
      `--from-csv` output is unchanged (diff).
    - Nothing in `sceneit/` changed.
  - **Run:** `caffeinate -i .venv/bin/python scripts/measure_frame_signals.py --split dev --f0-csv reports/2026-11-29_1113_fusion_signals.csv`
    (about 25 min). Outputs: `reports/2026-11-29_1251_f0b_signals.csv` and
    `reports/2026-11-29_1251_f0b_frames/` (10 cases, each with `montage.png`).
    P0 equals F0 on 558/558.
  - **Portrait, single signals, recall with no noise through (n = 140), all without
    a gap:**
    - `distinct_frames` 0.943 [0.891–0.971];
    - `distinct_films` 0.914;
    - `clusters_frac` 0.829;
    - `clusters` 0.807;
    - `conf` 0.793;
    - `detail` 0.000.
  - **Best portrait pair:** `distinct_films` > 0.15 and `distinct_frames` > 0.024,
    0.957 [0.910–0.980]. Still no gap: 5 of 139 correct matches are lost
    (tears_of_steel_490.4s ×3, weak; felix_309.6s and felix_402.7s, whose frames
    match many frames within felix itself).
  - **Cross-film:**
    - fitted on gertie, caminandes lets 0/28 negatives through;
    - fitted on caminandes, gertie lets 2/80 through.

    So the pair does not hold on both films.
  - **Landscape:** `conf` alone already has a gap (recall 175/175).
  - **Ratio with a floor:** audio and landscape have a gap at every floor.
    Portrait has none at any floor (best 0.871 at a floor of 0.20).
  - **Worst portrait noise (5/5):** a single repeated image (`clusters = 1`) that
    matches 10–55 index frames in 2–5 films. Examples: a gertie intertitle card
    against tears_of_steel's dark opening; felix's white sky against cosmos's dark sky.
  - **`detail` (grid std)** measures contrast, not structure, and runs the wrong way
    (noise up to 97.6).
- Step F0c measured (2026-11-29, not committed; no experiments.md entry yet): other-film distinctiveness and line validity.
  - **Code:**
    - `scripts/measure_line_signals.py` (new), with tests.
    - Small additions, with F0 and F0b `--from-csv` output unchanged (diff):
      `PassResult.speed`, `VotingFrame.other_frames`, `cluster_labels`, and a
      `value` parameter on `pair_inputs` / `cross_film`.
    - Nothing in `sceneit/` changed.
  - **Run:** `caffeinate -i .venv/bin/python scripts/measure_line_signals.py --split dev --f0-csv reports/2026-11-29_1113_fusion_signals.csv`
    (about 45 min). Output: `reports/2026-11-29_1318_f0c_signals.csv`. P0
    equals F0 on 931/931.
  - **line_valid:**
    - 0 correct fail it in any group (audio 210, landscape 175, portrait 139).
    - Noise rejected: portrait only, 2 samples. One is gertie_706.9s →
      tears_of_steel at 0.36 (start −2.38 s); the other a 0.02 runner-up.
    - Audio and landscape noise: 0 invalid.
  - **Portrait, single signals, recall with no noise through (n = 140), all
    without a gap:**
    - `other_films` 0.964 [0.919–0.985] in both modes;
    - `distinct_frames` 0.943;
    - `other_films_clustered` 0.850;
    - `conf` 0.793 raw, 0.821 with invalid lines rejected.

    The best pair (conf + other_films) is the same as other_films alone.
  - **`other_films` misses:** tears_of_steel_490.4s ×3 (weak matches, 0.10–0.13)
    and felix_402.7s crop916c (0.135).
    - Highest noise: gertie_749.2s crop916c+speed125p → one_week at 0.15, and the
      felix_402.7s crop916o runner-up → one_week at 0.14.
  - **Cross-film:**
    - fitted on gertie (0.15), caminandes lets 0/28 negatives through;
    - fitted on caminandes (0.14), gertie lets 1/80 through (749.2s).

    `portrait_gap_holds_across_films: false`.
  - **Fallback** (portrait recall at 1.5 × the highest noise):

    | | raw conf (threshold 0.54) | other_films, valid lines (threshold 0.225) |
    |---|---|---|
    | all | 0.693 | 0.886 [0.822–0.928] |
    | crop916o+grade+resound | 0.686 | 0.886 [0.740–0.955] |
  - **Landscape:** conf alone has a gap and holds across films (175/175, 0
    through either way).
- Step F1 (2026-11-29, committed 7c22e80): the matcher computes the fusion inputs; no result changes.
  - **Shared rule:** `voting.line_inside_film`, the one copy of the line rule; F0c's
    script uses it too.
  - **Durations:** `ingest.indexed_film_seconds` (ffprobe of data/raw/, cached per
    process).
  - **Video:** `video_index.other_film_matches`, plus `VideoLookup.frames`.
  - **Audio:** `audio_query.with_line_validity`.
  - **QueryResult:** `line_valid`, `other_films`, `other_frames`.
  - **CSV:** new columns `audio_line_valid`, `video_line_valid`, `video_other_films`.
    The old layout is readable as `EXP5_QUERY_CSV_COLUMNS`.
  - **Check:** `scripts/check_fusion_inputs.py` compares against F0c's values.
  - **Tests:** `conftest.film_seconds` seeds durations for synthetic films.
- Decided for fusion (2026-11-29, before any F2 results):
  - **Evidence:**
    - portrait video = `other_films` with invalid lines rejected;
    - landscape video and audio = raw confidence;
    - line validity applies to both paths.
  - **Thresholds:** 1.5 × the highest dev noise, per path and signal, computed by a
    script.
  - **Rule:**
    - one path clears → its answer;
    - both clear and agree → accept, with audio's start;
    - both clear and disagree → the larger score ÷ threshold;
    - neither clears → no match.
- Experiment 6 (2026-11-29, not committed): thresholds from dev noise, and audio/video fusion.
  - **Code:**
    - `sceneit/fusion.py` (rule, `Thresholds`, `PathAnswer`, `fuse`);
    - `sceneit/fusion_thresholds.py`, generated by `scripts/set_fusion_thresholds.py`
      from `reports/2026-11-29_1318_f0c_signals.csv`;
    - evaluate: `decide` / `classify(row, decision)`, a fused column, and the
      `fusion_branches`, `false_accepts`, `wrong_films` and `fused_disagreements`
      tables;
    - CLI: `--portrait-threshold`; `sceneit query` uses the same acceptance;
    - `rescore_queries.py` refuses CSVs from before F1.
  - **Thresholds:** audio 0.0019695, landscape 0.06, portrait other_films 0.225.
  - **Dev:**
    - fused recall 311/315 = 0.987 [0.968–0.995], all located;
    - 0 wrong-film and 0 false-accept on every path;
    - video alone 0.949, audio alone 0.778;
    - branches: agree 198, video only 101, audio only 12, none 247, disagree 0.
  - **The 4 misses:** crop916o+grade+resound (portrait, no audio), other_films
    0.16–0.22, below 0.225.
  - **Run:** `reports/2026-11-29_1447_dev_queries.csv`. Entry in docs/experiments.md.
- Proposed from experiment 6 (not built):
  - a fused answer in `sceneit query`: done (Task Q-1);
  - more negative films, beyond gertie and caminandes: done (data change and
    experiment 6b below).
- Data change: three more negative films (2026-11-29, not committed).
  - **Code:**
    - `ingest.negative_segment_starts`, the one rule for negatives: 4 evenly spaced
      starts, then `fill_segment_starts` up to 20. The fresh build and
      `build_clips.py --add-negative-segments` both use it, and a test checks that
      they give identical starts;
    - `build_clips.LICENCES`;
    - `CREDITS_START_SECONDS` for the three films (5649.0 / 7586.0 / 5480.0);
    - `CATALOGUE` gains the three films.
  - **Clips:** 60 segments, 540 clips; the manifest has 1 611 rows. The old manifest
    is a byte-exact prefix, all 1 071 old clips are unchanged, and the old 558 dev
    rows are identical (`reports/2026-11-29_1805_dev_queries.csv`).
  - **Notes:** night_of_the_living_dead has pillarbox bars (kept). One segment per
    film (30.0 s) is in the opening titles (kept; hard noise).
  - docs/sources.md filled for the three films. Entry in docs/experiments.md.
- Experiment 6b (2026-11-29, not committed): thresholds reset by the same rule on
  the wider noise.
  - **Code:**
    - `set_fusion_thresholds.py --queries-csv` (negatives from an evaluate CSV) plus
      `--f0c-csv` (runner-ups); on experiment 6's rows it reproduces experiment 6
      exactly;
    - `evaluate.judged_score`;
    - `negative_breakdown.py` `max_score`.
  - **Thresholds:** audio 0.0019695 → 0.0021525 and landscape 0.06 → 0.075, both set
    by mclintock speed125 clips; portrait 0.225, unchanged.
  - **Dev:** every recall cell is unchanged (fused 0.987 [0.968–0.995]); 0 wrong-film;
    0/603 false accepts on every path and fused.
  - Entry in docs/experiments.md.
- Unexplained: one run of `set_fusion_thresholds.py` (and one ad-hoc script reading
  the same CSV) took about 30 min at 4% CPU, waiting on ffprobe subprocesses. A
  re-run took 75 s and gave an identical module. Not investigated.
- Proposed from experiment 4 (not built), each to be measured on dev:
  - audio voting latency.
- Portrait video queries are still ~800 ms (they fetch all window rows); profile before changing anything.
- Decide whether to delete `data/video_index_stride4_exp3.db` (exp 3's index, old schema, 87 MB) now that the identity check has passed.
- felix_busts_a_bubble_402.7s_crop916c+speed125p is still 84 s off on video (right film, wrong place, fit rejected).
- Open question: replacement audio in data/audio/ is Artlist preview
  downloads, unlicensed. Local testing only; replace before publishing or
  sharing any re-soundtracked clip or result that includes them.
- Fill in docs/sources.md (source URL and licence per film).
