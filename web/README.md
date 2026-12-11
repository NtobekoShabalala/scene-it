# Scene-It web app (PWA)

The interface for Scene-It: drop a 3–30 s clip, get the film, where it starts and how fast it
plays, or an honest "No match." It talks only to the local matcher service (`sceneit serve`,
contract in `../docs/api.md`) and sends nothing anywhere else.

The look comes from the Scene-It design system (artifact "Scene-It"): `src/styles/tokens.css` is
generated from its `tokens.json`, and `src/styles/components.css` is a copy of its
`components/bundle.css`. Change them there first, then copy.

## Run it

Needs Node 22.18 or newer (`node -v`).

```
# terminal 1, in the repo root: the matcher
.venv/bin/sceneit serve

# terminal 2, in web/
npm ci          # first time only: installs the exact versions in package-lock.json
npm run dev     # http://127.0.0.1:5173
```

The installable PWA (with its service worker) is the built version:

```
npm run build
npm run preview # http://127.0.0.1:4173 — in Chrome, use "Install Scene-It" in the address bar
```

Both ports are on the matcher's CORS list. To point at a matcher elsewhere on this machine, set
`VITE_MATCHER_URL` (for example `VITE_MATCHER_URL=http://127.0.0.1:9000 npm run dev`) and start
the matcher with a matching `--cors-origin`.

## Check it

```
npm test        # unit tests (Node's built-in runner): SSE parsing, timecodes, answers, stages, errors
npm run typecheck
```

Expected: `# pass 24`, `# fail 0`, and no type errors.

## What's where

| path | what |
|---|---|
| `src/api/client.ts` | calls to the matcher: `/health`, `/films`, the streamed `POST /query`, frame URLs |
| `src/api/sse.ts` | reads the server-sent events of `POST /query` across network chunks |
| `src/api/types.ts` | the answer and error shapes from `docs/api.md` |
| `src/lib/answer.ts` | turns an answer into what the result screen says; never names a runner-up film |
| `src/lib/stages.ts` | turns stage events into the five progress rows with real timings |
| `src/lib/errors.ts` | the wording for every error code |
| `src/lib/format.ts` | timecodes (HH:MM:SS:FF at the film's frame rate), speeds, ratios |
| `src/lib/clip.ts` | reads a clip's length and first frame in the browser before upload |
| `src/lib/history.ts` | past queries, kept in this browser's localStorage only |
| `src/useIdentify.ts` | the identify flow: ready → processing → result or error |
| `src/screens/` | Ready, Processing, Result (match, no match, evidence), ErrorScreen, History, Catalogue |
| `src/components/` | app bar, pill actions, numbered rows, timecode, sync strip, meters, frames |

## Behaviour worth knowing

- Clips shorter than 2.9 s or longer than 30.1 s are stopped in the browser when it can read
  their length (the matcher's own limits). If the browser can't read the file, it is uploaded
  anyway and the matcher decides.
- Progress fills only on the matcher's stage events. A stage that never started before a later one
  shows "No sound" or "Not needed". With no event for 5 s, the running row says "Still working".
- Cancel stops waiting, but the matcher finishes the clip anyway (a few seconds); a new clip sent
  meanwhile gets "The matcher is busy", with Try again.
- Timecodes count frames into the second at the film's average frame rate from `/films`
  (29.97 fps gives 00–29). Click the big timecode to copy it.
