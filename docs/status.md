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

## Catalogue decision (fixed; do not change after seeing results)
- Indexed (7): big_buck_bunny, cosmos_laundromat, tears_of_steel,
  felix_busts_a_bubble, one_week, the_immigrant, the_skeleton_dance.
- Negatives (4, in_catalogue=false): dev = caminandes_llamigos,
  gertie_the_dinosaur; test = elephants_dream, le_squelette_joyeux.
- Positive queries are split by source segment into dev and test.

## In progress
- Milestone 1: the pipeline on the real films.

## Next
- Fusion rule (fills the `fused` column). Then set `CONFIDENCE_THRESHOLD` and `VIDEO_CONFIDENCE_THRESHOLD` from dev:
  - audio: negatives max 0.00124, weakest correct 0.00578;
  - video landscape: negatives max 0.025;
  - video portrait: negatives reach 0.14, which overlaps correct off-centre matches.

  See experiments 1–2.
- Proposed (not built): an explicit deterministic tie-break in both voting paths (highest count, then lowest film_id, then lowest offset). Audio's `max()` currently depends on SQLite row order.
- Portrait video queries are still ~800 ms (they fetch all window rows); profile before changing anything.
- Decide whether to delete `data/video_index_stride4_exp3.db` (exp 3's index, old schema, 87 MB) now that the identity check has passed.
- Two crop916c+speed125p clips lost their start (84.9 s and 9.0 s off) with dense windows; speed handling should address it.
- Speed-up offset voting: the current query uses exact offset matching. For 1.25× speed-ups, t_query offsets are scaled by 1.25; the offset histogram must be computed over scaled offsets. Now measured: speed125 0/30, speed125p 9/30 on dev. Tape-speed (speed125) also shifts pitch, so hash frequencies need scaling too, not only offsets.
- Open question: replacement audio in data/audio/ is Artlist preview
  downloads, unlicensed. Local testing only; replace before publishing or
  sharing any re-soundtracked clip or result that includes them.
- Fill in docs/sources.md (source URL and licence per film).
