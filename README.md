# Scene-It

Find the source film of a short distorted clip (cropped, sped up, colour-graded,
re-soundtracked) using audio and video fingerprints built from first principles.
No external AI identification services or cloud matching APIs.

## Layout

```
sceneit/            the package
tests/              pytest, one test per unit of behaviour
scripts/            one-off helper scripts, not imported by the package
data/               films, clips, manifest.csv   (git-ignored)
docs/notes.md       algorithm notes and the source of every idea
docs/experiments.md one entry per experiment
docs/status.md      what is done, in progress and next
reports/            generated metrics            (git-ignored)
requirements.txt    every dependency, pinned
```

`AGENTS.md` holds the rules this project follows: style, evaluation, memory
limits, command-line output and safety. Read it before changing anything.

## Setup

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
```

Verified on macOS (Apple silicon, 8 GB) with Python 3.15.2 and ffmpeg 9.1.

## Check the setup

```bash
.venv/bin/python -m pytest
```

Expected: the tests in `tests/` pass and `import sceneit` resolves to this
folder.

## Status

Milestone 1 in progress: the pipeline is being built. No real films are indexed
yet; earlier synthetic runs were plumbing validation only.
