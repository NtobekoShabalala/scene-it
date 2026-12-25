# Scene-It

Scene-It finds which film a short, edited clip comes from and where in the film it
starts. Give it a 3–30 s clip that has been cropped to portrait, sped up,
colour-graded or laid over new music: it names the film, the start time and the
playback speed, or says "no match". It uses audio and video fingerprints built from
first principles, with no external AI identification service or cloud matching API.

**Status:** a working prototype: the matcher, a local service and a web app, with a
catalogue of 7 films. It is online at https://sceneit.ntobekoshabalala.com, where you can
upload a clip of your own. A free server reads them, about 100 a day.

## Screenshots

The first version of the web app, running against the real matcher on my laptop (the
app looks different now). The match shown is a clip
I cut from my own copy of Cosmos Laundromat. The last history row is a 177.6 s clip,
refused before searching because clips must be 3–30 s.

| | |
|---|---|
| ![Ready screen: drop a clip](docs/screenshots/1-ready.png) | ![A match, found by sound](docs/screenshots/2-result.png) |
| ![History of past clips](docs/screenshots/3-history.png) | ![The 7 films in the catalogue](docs/screenshots/4-catalogue.png) |

Film frames: Cosmos Laundromat © Blender Foundation | gooseberry.blender.org,
Creative Commons Attribution.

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
- **The web app** has 100 unit tests and has been used with the real matcher, but it
  has had no measured evaluation of its own.

## Try it yourself

Tested only on macOS (Apple silicon, 8 GB of memory). You need Python 3.15 or newer,
ffmpeg with ffprobe, and Node 22.18 or newer for the web app.

### 1. Without the films: run the tests

```bash
git clone https://github.com/NtobekoShabalala/scene-it.git
cd scene-it
python3 -m venv .venv                     # must be Python 3.15 or newer
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -e .
.venv/bin/python -m pytest                # 1,091 tests passed at commit bed923a
cd web && npm ci && npm test && cd ..     # 100 web-app tests
```

The Python tests make their own small synthetic clips, so they need no films.

### 2. With the films: identify clips

The films are not in this repo. Download the 7 catalogue films yourself and save each
in `data/raw/` under exactly this name:

| file | film |
|---|---|
| `big_buck_bunny.mp4` | Big Buck Bunny |
| `cosmos_laundromat.mp4` | Cosmos Laundromat |
| `tears_of_steel.mp4` | Tears of Steel |
| `felix_busts_a_bubble.mp4` | Felix Busts a Bubble |
| `one_week.mp4` | One Week |
| `the_immigrant.mp4` | The Immigrant |
| `the_skeleton_dance.mp4` | The Skeleton Dance |

- Where: the first three are Blender Foundation open movies (studio.blender.org); I
  downloaded all seven from the Internet Archive (archive.org).
- Check each film's licence where you download it. This project has not verified them
  yet ([`docs/sources.md`](docs/sources.md)).
- `.mpg` also works. Convert any other format, for example
  `ffmpeg -i <your file> data/raw/one_week.mp4`.
- The index is built from your copies, so any copy should work. The results above came
  from mine.

Build the two indexes (about 330 MB together; the picture index took about 1.5 minutes
on my M1 MacBook Air):

```bash
.venv/bin/python scripts/build_index.py          # sound: data/audio_index.db
.venv/bin/python scripts/build_video_index.py    # picture: data/video_index_stride4.db
```

Make two test clips from 120 s into Big Buck Bunny: a plain 10 s clip, and a
phone-style one (portrait crop, sped up 1.25×). Then identify them:

```bash
ffmpeg -ss 120 -t 10 -i data/raw/big_buck_bunny.mp4 -map 0:v:0 -map 0:a:0 plain.mp4
ffmpeg -ss 120 -t 12.5 -i data/raw/big_buck_bunny.mp4 -map 0:v:0 -map 0:a:0 \
  -vf "crop=trunc(ih*9/32)*2:ih,setpts=PTS/1.25" -af atempo=1.25 portrait_fast.mp4
.venv/bin/sceneit query plain.mp4
.venv/bin/sceneit query portrait_fast.mp4
```

Each should print `matches: 1`, `film_id: big_buck_bunny` and a `start_s` near 120; the
second also prints a `speed` near 1.25. To see "no match", try a 3–30 s clip of any film
that isn't in the catalogue, such as another Blender open movie like Sintel. Phone
recordings may be read sideways; that is a known gap.

Run the web app, in two terminals:

```bash
.venv/bin/sceneit serve                   # terminal 1: local service on 127.0.0.1:8765
cd web && npm ci && npm run dev           # terminal 2: then open http://127.0.0.1:5173
```

Tap "upload a short clip". Everything stays on your machine: the service listens only on
127.0.0.1 and sends nothing anywhere ([`docs/api.md`](docs/api.md)).

## Where it's going (not built yet)

The goal is that nobody has to save or upload a clip. You're scrolling a social app,
see a film clip, tap Share and choose Scene-It, and it answers with the film and the
moment, or "no match". Getting there needs:
- a server that can read more than about 100 clips a day;
- Scene-It in the phone's share menu: as an installed web app where the phone allows
  it, otherwise through a small native app;
- for apps that share a link instead of the video, fetching the clip from the link,
  only on platforms whose terms allow it;
- a much bigger catalogue (films, then series and anime), where storage and licences
  are open questions;
- reading phone videos stored sideways, and a field test with hand-made clips.

Later: a watchlist of saved scenes, and listen and screen-capture modes for clips that
aren't saved as files.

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
plans against the code and re-checked the numbers against the reports. In a separate
chat, Claude designed the interface with me and wrote the web app's code.

My part: I chose to drop an earlier Gemini-based version and build the fingerprints
from first principles, and I set the evaluation rules (dev/test split, intervals,
pre-registration, "no match" over a wrong film). I approved or changed every plan,
approved every commit, ran evaluations myself, and checked the clips and the numbers.
[`AGENTS.md`](AGENTS.md) holds the rules Claude Code works under.

## Films and data are not in this repo

Films, test clips, the music used in tests, fingerprint indexes (`data/`) and run
reports (`reports/`) are git-ignored and have never been committed. Film licences are
deferred: [`docs/sources.md`](docs/sources.md) records sources as they are checked and
is not complete yet. Apart from the credited film frames in the screenshots and the web app, nothing
made from the films is published here.

## Credits

- Methods: the papers listed in [`docs/notes.md`](docs/notes.md).
- Font in the web app: Archivo, under the SIL Open Font License (licence file in
  `web/public/fonts/`).
- Film stills and icons in the web app: see [`web/README.md`](web/README.md).
- Film frames in the screenshots: Cosmos Laundromat © Blender Foundation |
  gooseberry.blender.org, Creative Commons Attribution.
- The command-line output rules in `AGENTS.md` are based on the AXI principles
  (https://axi.md).

## Layout

```
sceneit/             the package
tests/               pytest, one test per unit of behaviour
scripts/             helper scripts, not imported by the package
web/                 the web app (PWA), see web/README.md
docs/notes.md        algorithm notes and the source of every idea
docs/experiments.md  one entry per experiment, with its results
docs/status.md       what is done, in progress and next
docs/api.md          the local HTTP API (sceneit serve)
docs/screenshots/    the screenshots above
data/, reports/      films, clips, indexes and reports (git-ignored)
```
