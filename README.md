# Scene-It

Scene-It finds which film a short, edited clip comes from and where in the film it
starts. Give it a 3–30 s clip that has been cropped to portrait, sped up,
colour-graded or laid over new music: it names the film, the start time and the
playback speed, or says "no match". It uses audio and video fingerprints built from
first principles, with no external AI identification service or cloud matching API.

**Status:** a working prototype on one laptop, with a catalogue of 7 films. Not deployed.

## Results

Two held-out runs. Each was pre-registered (expectations and failure rules committed
before the run), run once, and not tuned on. "Found" means the right film with the
start within 2 s. Brackets are Wilson 95% intervals. Full tables:
[`docs/experiments.md`](docs/experiments.md).

| held-out run | found (in catalogue) | wrong film | false accepts (not in catalogue) |
|---|---|---|---|
| Milestone 1 test split, 2026-11-29 | 313/315 = 0.994 [0.977–0.998] | 0/315 | 0/378 clips from 42 scenes |
| Real-world-style edits, 2026-12-03 | 48/56 = 0.857 [0.743–0.926] | 0/56 | 0/16 clips |

- **Milestone 1:** scenes from the 7 catalogue films and from 3 films outside it, each
  in 9 versions: original, two portrait crops, colour grade, new soundtrack, two kinds
  of 1.25× speed-up, and two stacks of these.
- **Real-world-style:** 72 clips with eight kinds of edit, most of them new to the
  matcher: pans, blurred backgrounds, strong grades, captions and watermarks, speeds
  from 0.8× to 1.5×, music from other films, and 3–5 s muted clips.

What these numbers do not show:
- **Small samples.** The catalogue is 7 films. 0 false accepts in 42 scenes only
  bounds the rate below about 8%; 0 in 16 clips, below about 19%.
- **Script-made edits.** Every test edit was made by this project's own scripts, not
  by people, so it is weaker evidence than hand-made edits. Hand-made clips are the
  next test.
- **Weak spots.** Very short (3–5 s) muted portrait clips of hard scenes (still
  pictures, title cards, plain or dark frames): 3/7 found. Portrait clips with a
  blurred background: only the sound finds them.
- **A near miss.** Music from a cartoon outside the catalogue once made the sound path
  name a catalogue film. The picture overruled it, but a clip with weak picture
  evidence could have given a wrong film.
- **Speed.** Median time per clip on a MacBook Air M1 (8 GB): about 1.1 s for sound
  and 0.4 s for picture (Milestone 1).

## How it works

- **Sound:** pairs of spectrogram peaks are hashed into an SQLite index and matched by
  offset voting (Wang 2003, the method behind Shazam).
- **Picture:** DCT perceptual hashes of frames (Zauner 2010), plus 9:16 windows so
  portrait crops still match, in a multi-index hash table (Norouzi et al. 2012).
- **Speed:** matching time points are fitted to a line across a grid of speeds, which
  gives the start and the playback speed; tape-style speed-ups are confirmed by
  resampling the sound.
- **Decision:** a fusion rule combines both paths, with thresholds set on development
  clips only. Naming the wrong film counts as worse than "no match".

[`docs/notes.md`](docs/notes.md) gives the source of every method. The code is
reimplemented from the papers, not copied from other repositories.

## How it was built

I built Scene-It alone with Claude: chats in a claude.ai Project, and Claude Code in my
terminal. I'm a beginner in Python, so Claude Code wrote most of the code and tests and
ran the experiments. The Claude chats researched methods with me, checked Claude Code's
plans against the code and re-checked the numbers against the reports.

My part: I chose to drop an earlier Gemini-based version and build the fingerprints
from first principles, and I set the evaluation rules (dev/test split, intervals,
pre-registration, "no match" over a wrong film). I approved or changed every plan,
approved every commit, ran evaluations myself, and checked the clips and the numbers.
[`AGENTS.md`](AGENTS.md) holds the rules Claude Code works under.

## Films and data are not in this repo

Films, test clips, the music used in tests, fingerprint indexes (`data/`) and run
reports (`reports/`) are git-ignored and have never been committed. Film licences are
deferred: [`docs/sources.md`](docs/sources.md) records sources as they are checked and
is not complete yet. Nothing made from the films is published here.

## Run it

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
.venv/bin/python -m pytest    # 1,091 tests passed at commit bed923a
```

Verified on macOS (Apple silicon, 8 GB) with Python 3.15.2 and ffmpeg 9.1. Matching
also needs the 7 catalogue films in `data/raw/` (named in `sceneit/ingest.py`; not
included) and the indexes built from them with `scripts/build_index.py` and
`scripts/build_video_index.py`. Then:

```bash
.venv/bin/sceneit query <clip>    # film, start and speed, or "matches: 0"
.venv/bin/sceneit serve           # local HTTP service on 127.0.0.1:8765, see docs/api.md
```

## Status and next

- **Done:** the matcher (sound, picture, fusion), `sceneit evaluate`, the two held-out
  runs above, and `sceneit serve`.
- **In progress:** a web app (PWA) that uses `sceneit serve`. It is not in this repo yet.
- **Not built yet:** reading phone videos stored sideways, a field test with hand-made
  clips, a bigger catalogue (storage and licences are open questions), deployment, a
  watchlist, sharing from a phone's share menu, a listen/screen-capture mode, and link
  scanning on platforms that allow it.

## Layout

```
sceneit/             the package
tests/               pytest, one test per unit of behaviour
scripts/             helper scripts, not imported by the package
docs/notes.md        algorithm notes and the source of every idea
docs/experiments.md  one entry per experiment, with its results
docs/status.md       what is done, in progress and next
docs/api.md          the local HTTP API (sceneit serve)
data/, reports/      films, clips, indexes and reports (git-ignored)
```
