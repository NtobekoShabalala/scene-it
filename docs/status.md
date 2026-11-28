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

## Catalogue decision (fixed; do not change after seeing results)
- Indexed (7): big_buck_bunny, cosmos_laundromat, tears_of_steel,
  felix_busts_a_bubble, one_week, the_immigrant, the_skeleton_dance.
- Negatives (4, in_catalogue=false): dev = caminandes_llamigos,
  gertie_the_dinosaur; test = elephants_dream, le_squelette_joyeux.
- Positive queries are split by source segment into dev and test.

## In progress
- Milestone 1: the pipeline on the real films.

## Next
- Set `CONFIDENCE_THRESHOLD` from the 2026-11-28 dev run (negatives max 0.00124, weakest correct 0.00578; see docs/experiments.md). Log it as its own experiment.
- Speed-up offset voting: the current query uses exact offset matching. For 1.25× speed-ups, t_query offsets are scaled by 1.25; the offset histogram must be computed over scaled offsets. Now measured: speed125 0/30, speed125p 9/30 on dev. Tape-speed (speed125) also shifts pitch, so hash frequencies need scaling too, not only offsets.
- Video baseline, then fused `sceneit evaluate`.
- Index/query parameter-identity test (assert both paths share the same `media.*` constants): both paths now exist; write this test next session.
- Open question: how 4:3 films (one_week, felix_busts_a_bubble, the_immigrant)
  and potential 9:16 crops map to the 64×36 descriptor grid — `scale=64:36`
  stretches them. Decide in the video-fingerprint step whether to letterbox/pad
  or treat stretch as acceptable distortion.
- Open question: replacement audio in data/audio/ is Artlist preview
  downloads, unlicensed. Local testing only; replace before publishing or
  sharing any re-soundtracked clip or result that includes them.
- Fill in docs/sources.md (source URL and licence per film).
