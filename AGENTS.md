# AGENTS.md — Scene-It

Scene-It finds the source film of a short distorted clip (cropped, sped up,
colour-graded, re-soundtracked) with audio + video fingerprints built from first
principles. No external AI identification services or cloud matching APIs.

## Working with the user
- The user is a beginner Python student: you write most of the code, they review.
- Explain in plain language: what the code does, why this way, the command to run.
- Never invent a library or function. If unsure it exists, check before using it.

## Layout
- `sceneit/` — flat package at the project root (no `src/`).
- `tests/` — pytest, one test per unit of behaviour.
- `data/` — clips, films, `manifest.csv`. Git-ignored.
- `docs/experiments.md` — one entry per experiment.
- `docs/notes.md` — algorithm notes and the source of every idea implemented.
- `reports/` — generated metrics. Git-ignored.
- `requirements.txt` — every dependency, pinned.

## Style (Clean Code)
- One job per function; split anything past ~40 lines.
- Names say what they are: `find_landmarks`, not `fl`.
- No magic numbers. Examples: `SAMPLE_RATE_HZ = 8000`, `CHUNK_SECONDS = 30`,
  `HASHES_PER_SECOND = 20` — module level, uppercase, with a note on why.
  These are placeholders; real values come from experiments and get logged.
- No commented-out code. Delete it; git remembers.
- Every new unit gets a test in `tests/`.

## Working style (Pragmatic Programmer)
- Thin end-to-end slice first: one clip in, one film name out, ugly but complete.
- Do not duplicate logic. Two copies will drift; keep one function.
- Assert your assumptions (`assert x.shape == y.shape`) so bad input fails loudly.
- Do only what the task asks. Extra work you spot gets proposed, not built.
- If you find something broken outside the current task, report it and propose a
  fix; do not fix it without asking.

## Evaluation first
- Measure every algorithm change before and after. No "should be better".
- Clips are 3–30 s. `distortion_type` may stack edits, e.g. `crop916+speed125`.
  Report single distortions and stacked ones separately.
- Report per distortion type: recall; mean absolute start-time error in seconds;
  index size (MB) and query latency (ms) on this machine.
- Every metric table shows **n per cell** and a **Wilson 95% interval for each
  proportion** (recall, wrong-film, false-accept). With a handful of queries a
  bare percentage is noise; the interval says how little it knows.
- Report **audio-only, video-only and fused recall as three separate columns**.
  A single headline number hides a path that cannot match at all (re-soundtracked
  clips defeat audio; heavy crop defeats video). One row per distortion type, one
  column per path.
- Initial catalogue target: about 10 films. Record index size and query latency
  from the very first run, even while the catalogue is one synthetic file, so the
  trend is visible from the start.
- Two failure rates, kept apart: wrong-film (source in catalogue, wrong film back)
  and false-accept (source not in catalogue, any film back).
- The matcher must be able to return "no match" with a confidence score. Set the
  thresholds on `split == dev`.
- Fixed seeds everywhere, e.g. `--seed 1234` for Python, numpy and any shuffle.
- Tune on `split == dev` only. Report `split == test` numbers only at milestones,
  and never tune on them.
- Log every experiment in `docs/experiments.md`: date, change, command, seed,
  metrics table, verdict. If it is not in the table, it did not happen.

## Manifest
`data/manifest.csv`, columns in this order:
`path, film_id, true_start_seconds, distortion_type, in_catalogue, split, licence`
- `in_catalogue` — `true` if the source film is indexed, `false` for negative
  queries from films left out on purpose. Negatives are how false accepts show.
- `split` — `dev` to tune, `test` to report. Split by source segment: every
  variant of one segment lives in the same split, so no segment is seen twice.
- `licence` — where the footage came from and under what terms.

## Memory limits (8 GB M1)
- Never load a whole film into RAM. Stream audio and video in `CHUNK_SECONDS`
  chunks and free each one before reading the next.
- Decode video **sequentially through an ffmpeg pipe**, reading frames in order
  and pushing them through the descriptor step. Never seek by timestamp in
  compressed video: a seek lands on the nearest keyframe, so chunk boundaries
  silently duplicate or skip frames and corrupt the index.
- `sqlite3` for the hash table beats a dict once films are long.
- If a step needs more RAM than the machine has, change the step.

## Safety
- Ask first: before installing a package, deleting a file, running anything
  outside this folder, or downloading anything.
- Commit only after the user has approved the change. Writing code and proving
  it works is the deliverable; a commit is a decision the user signs off on.
- Use only films and clips that are legally allowed on this machine.
- Never commit video/audio, `data/`, `reports/` or secrets.
- Do not copy code from reference repositories. Reimplement from the papers and
  write down the source of each method in `docs/notes.md`.
- Work on a branch; small commits, one reason each.

## Finishing a task — report
1. Files changed. 2. Command to run it. 3. Command to verify it, with the
expected result. 4. Anything you are unsure about or skipped.
