# SceneIt web app

The phone app for SceneIt: scan a short clip and it names the film and the moment the clip
starts, or says honestly that there is no match. It is made for a phone first. On a computer it
shows a phone-sized app in the middle of the window.

## Run it

Needs Node 22.18 or newer (`node -v`).

```
# terminal 1, in the repo root: the matcher (only needed for scanning your own clips)
.venv/bin/sceneit serve

# terminal 2, in web/
npm ci          # first time only: installs the exact versions in package-lock.json
npm run dev     # http://127.0.0.1:5173
```

The installable app (with its service worker) is the built version:

```
npm run build
npm run preview # http://127.0.0.1:4173, then use "Install SceneIt" in Chrome's address bar
```

## Check it

```
npm test        # unit tests, with Node's own runner
npm run typecheck
```

Expected: `# pass 51`, `# fail 0`, and no type errors.

## What works where

| | on your Mac (127.0.0.1) | on a website |
|---|---|---|
| "Tap to scan" | a demo: the recording pop-up over a sample clip | the same |
| sample clips | saved answers, played back | the same |
| your own clips | uploaded to the matcher on your Mac | not offered |

- A web page can't record other apps, so "Tap to scan" shows how that will look in a phone app.
- The matcher runs on your Mac and a public website can't reach it. To let a website use a matcher,
  build it with the matcher's address: `VITE_MATCHER_URL=https://… npm run build`. The matcher must
  then allow that website (`--cors-origin`). Both local ports above are already allowed.
- The sample clips' answers are in `src/catalogue/samples.ts`. While `measured` is `false` they were
  filled in by hand, and the app says "Example answer for now".

## Accounts are a preview

`src/account/accounts.ts` lists what the app needs from an account service. For now
`src/account/preview.ts` plays that part inside this browser: it sends no email, throws the password
away, and takes any six digits as the code except `000000`. The sign-in page says so. A real service
gets its own file with the same functions, and only `src/state/session.ts` has to change.

The library and the finds are kept in this browser too (localStorage).

## Online

The website is https://sceneit.ntobekoshabalala.com, a Cloudflare Worker called `sceneit` that only
serves the built files (`wrangler.jsonc`, with its security and caching rules in `public/_headers`).
**Every push to `main` goes live** in a minute or two, so run the type check, the tests and the build
first. Work on another branch until it is ready.

## What's where

| path | what |
|---|---|
| `src/App.tsx` | the tabs, the pages, and what lies on top of them |
| `src/stage/` | which screen is open, the browser's back button, and the moves between screens |
| `src/screens/home/` | the fingerprint, scanning, search and the globe of stills |
| `src/screens/recorder/` | the recording pop-up and the made-up video app under it |
| `src/screens/film/` | a film's page, "No match" and "Wrong film?" |
| `src/screens/library/` | the Watchlist with its playlists and filters, and the History |
| `src/screens/you/` | signing in, your own page and your account |
| `src/ui/` | shared pieces: buttons, sheets, rows, the tab bar, the glass |
| `src/state/` | what the app remembers: the scan, finds, library, who is signed in |
| `src/lib/` | plain functions without screens, most of them with tests |
| `src/catalogue/` | the films, their stills and the sample clips |
| `src/api/` | calls to the matcher (`../docs/api.md`) |
| `src/styles/` | colours, type and glass for the whole app; each part has its own `.module.css` |

## Behaviour worth knowing

- Clips shorter than 2.9 s or longer than 30.1 s are stopped in the browser when it can read their
  length (the matcher's own limits). If it can't, the clip is uploaded and the matcher decides.
- The working phrases follow the matcher's real stages. Each stays for about a second, so a fast
  answer can still be read.
- A film that was only a runner-up is never named.
- With "reduce motion" switched on, screens change with a short fade.

## Pictures and names that belong to others

- Big Buck Bunny, Tears of Steel, Cosmos Laundromat and Elephants Dream: © Blender Foundation
  (bigbuckbunny.org, mango.blender.org, gooseberry.blender.org, orange.blender.org), Creative Commons
  Attribution. Elephants Dream is also © Netherlands Media Art Institute.
- The other stills are from films first shown between 1898 and 1929, in the public domain in the
  United States.
- Archivo: SIL Open Font License (`public/fonts/OFL-Archivo.txt`).
- The signs of streaming services: Simple Icons (CC0) and, for Disney+, Tabler Icons (MIT). The names
  and signs belong to their owners.
