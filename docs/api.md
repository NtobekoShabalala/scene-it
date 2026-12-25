# Scene-It local HTTP API (`sceneit serve`)

This file is the contract between the matcher and the GUI (the PWA). The code
is `sceneit/serve.py`; when the two disagree, fix one of them so they match
again. FastAPI's generated docs (`/docs`, `/redoc`, `/openapi.json`) are off
on purpose, so that this file is the only contract.

The service only wraps `query.query_clip`: matching, thresholds and fusion are
exactly those of `sceneit query`.

## Running it

```
.venv/bin/sceneit serve [--host 127.0.0.1] [--port 8765] [--cors-origin URL ...]
                        [--db PATH] [--video-db PATH] [--threshold FLOAT]
                        [--video-threshold FLOAT] [--portrait-threshold FLOAT]
```

**Run it from the project root:** raw films are found in `data/raw/`.

**Binding:** it binds `127.0.0.1` by default, so only this machine can reach it. Any other
`--host` prints a `warning:` on stderr.

**Startup:**
- Both indexes are read once; they must list the same films with the same
  durations.
- Every film needs a display title (`ingest.FILM_TITLES`) and its raw file, which
  ffprobe reads for the frame rate.
- Otherwise `sceneit serve` prints `error:` + `help[1]` and exits 1. It also exits 1
  for:
  - a missing index;
  - a CORS origin that is not on this machine;
  - a port already in use.

**Output:**
- The startup lines go to stdout, in house format:

  ```
  serve: http://127.0.0.1:8765
  version: <git describe --always --dirty>
  index_mb: audio=<MB> video=<MB>
  max_upload_mb: 200
  films[<n>]{film_id,title,duration_s,fps}:
    <film_id>,<title>,<seconds>,<fps>
  cors_origins[<n>]:
    <origin>
  help[3]:
    Run `curl http://127.0.0.1:8765/health`
    Run `curl -N -F clip=@<clip> http://127.0.0.1:8765/query`
    Stop with Ctrl-C
  ```

- uvicorn's log, access lines included, goes to stderr without colour.
- Stop with Ctrl-C (exit 0).

**Dependencies:** FastAPI 0.165.0 requires `opentelemetry-api`; only that
package is installed. It has no SDK or exporter, so the API is a no-op and
**nothing is exported or sent anywhere**. The service makes no outbound
connections.

## CORS

The defaults are the PWA's two local servers:

| origin | server |
|---|---|
| `http://localhost:5173`, `http://127.0.0.1:5173` | Vite dev server |
| `http://localhost:4173`, `http://127.0.0.1:4173` | `vite preview`, the built PWA with its service worker |

- `--cors-origin URL` (repeatable) replaces the list.
- Every origin must be `http(s)://` on `localhost`, `127.0.0.1` or `[::1]`, with an
  optional port and nothing else.
- Methods allowed: GET and POST. No credentials.
- A `FormData` POST needs no custom header, so the upload is a simple request.

## Errors

**Shape:** every error body, and the data of every `error` event, is the same JSON
that `sceneit query --json` prints for an error (`query.error_to_dict`):

```json
{"error": {"code": "<code>", "message": "<what went wrong, for a person>"}}
```

**HTTP errors**, returned before any stream starts:

| status | code | when |
|---|---|---|
| 400 | `bad_upload` | POST /query body is not exactly one file in the form field `clip` (or a bad Content-Length) |
| 400 | `bad_request` | a parameter is missing or not a number (e.g. `t`) |
| 400 | `t_out_of_range` | frame: `t` is not finite, below 0, above the film's duration, or past its last frame |
| 404 | `unknown_film` | frame: `film_id` is not an indexed film |
| 411 | `length_required` | POST /query without a Content-Length (send a `FormData`, not a stream) |
| 413 | `too_large` | upload above 200 MB |
| 500 | `internal` | frame: ffmpeg failed |
| 503 | `busy` | another query (or another frame) is in progress: one at a time, nothing is queued; retry when it ends |

**Stream errors** end a POST /query stream as its last event (`event: error`):

| code | when |
|---|---|
| `not_found` | the clip file is missing (cannot happen through an upload; kept for parity with the CLI) |
| `unreadable` | ffprobe or ffmpeg cannot read or decode the clip, or it is below 72 px tall |
| `no_video` | the file has no video stream |
| `too_short` | shorter than 3 s (± 0.1 s) |
| `too_long` | longer than 30 s (± 0.1 s) |
| `internal` | anything else; the message is `query failed: <error>`, as in the CLI, and the traceback goes to the server's stderr |

## GET /health

```json
{"status": "ok", "films": 7, "version": "611114f-dirty",
 "index_mb": {"audio": 236.0, "video": 91.7}}
```

- `version`: `git describe --always --dirty` of the running code. `-dirty` means
  uncommitted changes; `unknown` if git is unavailable.
- `index_mb`: each index file plus its WAL, in MiB, rounded to 0.1.
- No answer at all means the matcher is offline.

## GET /films

```json
{"count": 7, "films": [
  {"film_id": "big_buck_bunny", "title": "Big Buck Bunny", "duration_s": 634.6, "fps": 30.0},
  ...
]}
```

| field | meaning |
|---|---|
| order | by `film_id` |
| `duration_s` | from the index's films table, the length the matcher checks starts against |
| `fps` | average frame rate of the raw film's first video stream (ffprobe `avg_frame_rate`), rounded to 3 decimals, e.g. 29.97, 23.976. felix_busts_a_bubble shows 29.97, its playback rate, although the DVD stores 23.976 fps film with pulldown (11 732 coded frames) |

## POST /query

**Request:**
- `multipart/form-data` with one file in the field `clip`, at most 200 MB, and a
  Content-Length (a browser `FormData` body has one).
- A clip is 3–30 s long, with a video stream; the audio stream is optional.

**Response:** `200`, `Content-Type: text/event-stream`, one response body that
streams [server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html).
Each event is two lines and a blank line:

```
event: <name>
data: <one line of JSON>

```

**Events, in order:**

1. `stage`, once per matcher stage as it starts: `{"stage": "<name>", "elapsed_ms": <float>}`.
   - `elapsed_ms` counts from the start of the query and never decreases.
   - The stages, always in this order:

     | stage | when it appears |
     |---|---|
     | `reading` | always |
     | `sound` | only if the clip has an audio stream |
     | `speed_check` | only if the audio speed search runs |
     | `picture` | always (unless the clip errors first) |
     | `decision` | always (unless the clip errors first) |

2. Exactly one final event, then the stream ends:
   - **`answer`**: exactly the JSON `sceneit query --json` prints for the clip
     (`query.answer_to_dict`, the same function), plus one key, `titles`:

     ```json
     {"clip":  {"duration_s": 10.0, "portrait": false, "has_audio": true},
      "fused": {"film_id": "big_buck_bunny", "start_s": 29.99996, "speed": 0.99997,
                "branch": "agree", "accepted": true, "several_scenes": false},
      "audio": {"film_id": "big_buck_bunny", "start_s": 29.99996, "speed": 0.99997,
                "score": 0.5351, "signal": "confidence", "threshold": 0.0021525,
                "clears": true, "line_valid": true, "film_images": null},
      "video": {"film_id": "big_buck_bunny", "start_s": 29.89804, "speed": 1.00061,
                "score": 1.0, "signal": "confidence", "threshold": 0.075,
                "clears": true, "line_valid": true, "film_images": 2},
      "titles": {"big_buck_bunny": "Big Buck Bunny"}}
     ```

     - The keys and their meaning are documented in `query.answer_to_dict`.
     - `film_id`, `start_s` and `speed` are null unless `fused.accepted` (per path:
       unless `clears`), so a film that was only a runner-up is never named.
     - `titles` maps each non-null `film_id` in the answer to its display title, and
       nothing else. Without a match it is `{}`.
     - **`fused.several_scenes`** is true when the clip is an edit that cuts between
       several scenes (next section). It is always false without a match.
     - **The matched frame:** `GET /films/{fused.film_id}/frame?t={fused.start_s}`, only
       when `start_s` is not null. An edit has no start, so it has no matched frame.
   - **`error`**: `{"error": {"code", "message"}}`, codes as in the stream-error table
     above. Stage events may come before it.

**An edit of several scenes** (`fused.several_scenes: true`):

The film is known, but one start time would be wrong for most of the clip, so none is
given. The clip still counts as a match: `accepted` is true and `film_id` is set.

```json
{"clip":  {"duration_s": 12.0, "portrait": true, "has_audio": true},
 "fused": {"film_id": "one_week", "start_s": null, "speed": null,
           "branch": "disagree_video", "accepted": true, "several_scenes": true},
 "audio": {"film_id": null, "start_s": null, "speed": null,
           "score": 0.0041, "signal": "confidence", "threshold": 0.0021525,
           "clears": true, "line_valid": true, "film_images": null},
 "video": {"film_id": "one_week", "start_s": null, "speed": null,
           "score": 0.71, "signal": "other_films", "threshold": 0.284246575342,
           "clears": true, "line_valid": true, "film_images": 14},
 "titles": {"one_week": "One Week"}}
```

(The numbers are an illustration, not a measured clip.)

- `start_s` and `speed` are null in `fused`, `audio` and `video`.
- The times of the scenes are not sent, and neither is a second film.
- **`clears: true` with `film_id: null`** happens only here. `clears` says that a path's
  score reached its threshold, and that stays true. If the film that path found is not
  `fused.film_id`, its name is left out. In every other answer, a path has a `film_id`
  exactly when it clears.
- Test for a match with `accepted` (or `film_id`), not with `start_s`.

**One at a time:**
- While a query runs, another POST /query gets `503 busy` at once.
- The lock is released, and the upload deleted, before the final event is sent, so
  a client may post again as soon as it has the answer.
- A client that disconnects does not stop the query: it runs to its end (a few
  seconds at most) and then cleans up.

**The upload:**
- It is saved to a new temporary directory in the system temp folder, never under
  `data/`.
- It is named `upload<ext>`: the client's extension is kept only if it is 1–8
  letters or digits. No other part of the client's file name is used.
- The directory is deleted when the query ends, whatever the outcome.

**Why one streaming POST** and not a POST plus an EventSource GET:
- EventSource cannot POST or send a file.
- A pair would need a job registry, ids and expiry.
- A pair would also hold the upload and the busy lock between two requests, with
  no guarantee that the second one ever comes.
- With one request, the lock, the upload and the answer live exactly as long as
  that request.
- `fetch()` reads a streamed response body in every current browser; the request
  itself is an ordinary `FormData`.

**Reading the stream in the GUI:**

```js
async function queryClip(file, onStage) {
  const body = new FormData();
  body.append("clip", file);
  const response = await fetch("http://127.0.0.1:8765/query", { method: "POST", body });
  if (!response.ok) throw (await response.json()).error;     // busy, too_large, bad_upload ...
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) throw { code: "internal", message: "stream ended without an answer" };
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const fields = Object.fromEntries(block.split("\n").map(
        (line) => [line.slice(0, line.indexOf(": ")), line.slice(line.indexOf(": ") + 2)]));
      const data = JSON.parse(fields.data);
      if (fields.event === "stage") onStage(data.stage, data.elapsed_ms);
      else if (fields.event === "answer") return data;
      else if (fields.event === "error") throw data.error;
    }
  }
}
```

**From a terminal:** `curl -N -F clip=@<clip> http://127.0.0.1:8765/query`.

## GET /films/{film_id}/frame?t=\<seconds\>

**Request:**
- `film_id` must be an indexed film's id. It is only ever looked up in the startup
  list; the file path is the server's own (`data/raw/<film_id>.<ext>`), never the
  client's.
- `t` is seconds from the film's first frame, the time base of `start_s`, with
  0 ≤ t ≤ `duration_s`.

**Response:** `200`, `image/jpeg`.
- **The picture:** the first source frame whose timestamp is at or after `t`
  (`t` taken to the millisecond).
  - It comes from an ffmpeg input seek 2 s early, then an exact trim.
  - When `t` falls between two frames, this is the next one: at most one frame
    (1/24 s) after the frame on screen at `t`.
  - Checked against a sequential decode of every frame. On felix_busts_a_bubble
    and one_week, 10/10 seeded frames each were the expected frame.
- **Size:**
  - at most 640 px wide, at display aspect (non-square pixels applied: the 720×480
    DVD film comes out 640×480);
  - never upscaled.
- **One frame at a time:** a second request meanwhile gets `503 busy`.

**Errors:**
- `unknown_film` (404);
- `t_out_of_range` (400) when `t` is past the film's last frame (a file's duration
  can run past it);
- `bad_request` (400) for a missing `t`;
- `busy` (503);
- `internal` (500).

## Online

The website uses the same matcher at https://sceneit-matcher-ntobekos-projects-83943589.vercel.app
(`sceneit/online.py`). It has only `GET /health` (`status`, `films`, `version`) and `POST /query`, with the same
stages, answers and stream errors as above. The differences:

| status | code | when |
|---|---|---|
| 403 | `not_allowed` | the request doesn't come from the website (its `Origin`) |
| 413 | `too_large` | more than 4.5 MB; the host itself often says so first, without this JSON |
| 429 | `visitor_limit` | more than 15 clips in 10 minutes from one address |
| 429 | `daily_limit` | the day's 100 clips or 240 processor-seconds are used up; a new day starts at 00:00 UTC |
| 503 | `busy` | the clip waited 20 s for the ones before it |
| 503 | `unavailable` | the database with the day's count didn't answer, so no clip is read |

**Why a daily limit.** The host is free up to 4 processor-hours a month. Above that it pauses everything on the
account, other projects too. 240 s a day is half of that. The count and the two limits are in the website's
database (`web/supabase/migrations/20261225220000_matcher_days.sql`). To change a limit, in Supabase's SQL editor:
`update matcher_limits set scans_a_day = 150;`

**Settings** (Vercel, project `sceneit-matcher`, Environment Variables): `SUPABASE_URL`, `SUPABASE_KEY` (the public
one), `SCAN_KEY` (secret; the database keeps only its SHA-256) and `PORT`.

**A new version** doesn't go online by itself. In Vercel: Deployments, Create Deployment, and give it the branch.

**A new catalogue:** build both indexes, run `scripts/pack_online_index.py`, push the two `.xz` files to the branch
`matcher-index`, and put that commit and the two printed SHA-256 sums in the `Dockerfile`.

**Try it here:** `docker build -t matcher .`, then `docker run -p 8080:8080` with the settings above.
