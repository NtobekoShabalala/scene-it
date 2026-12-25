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

Expected: `# pass 100`, `# fail 0`, and no type errors.

```
npm run flows   # goes through the app like a visitor, in a real browser
```

The flows are in `flows/`: finding a film, keeping films, accounts, and getting around. Each one runs on a phone, a
small phone and a computer, and also fails when a page can be pushed sideways or something goes wrong in the console.
They use the preview accounts and a stand-in for the matcher, so nothing leaves the computer. They need Playwright,
which isn't one of the app's packages. Without it they are skipped, and say how to install it.

## What works where

| | on your Mac (127.0.0.1) | on a website |
|---|---|---|
| "Tap to scan" | a demo: the recording pop-up over a sample clip | the same |
| sample clips | the matcher's own answers, saved and played back | the same |
| your own clips | uploaded to the matcher on your Mac | uploaded to the matcher online |

- A web page can't record other apps, so "Tap to scan" shows how that will look in a phone app.
- The website sends clips to the matcher online (`sceneit/online.py`, [`docs/api.md`](../docs/api.md), "Online"). Its
  address is a build variable: `VITE_MATCHER_URL=https://… npm run build`. A build without it offers no uploads.
- The matcher online takes at most 4.5 MB. `src/lib/shrink.ts` makes larger clips smaller in the browser first: five
  small pictures a second and mono sound, which is all the matcher looks at. It reads MP4 and MOV files itself
  (`src/lib/mp4.ts`) and writes a small AVI (`src/lib/avi.ts`). Other files go the slow way, picture by picture.
- The sample clips' answers are in `src/catalogue/samples.ts`. The matcher gave them on 2026-12-25: a single scene
  of One Week, an edit of three scenes of Tears of Steel, and Gertie the Dinosaur, which isn't in the catalogue.
  The app keeps each working phrase on the screen for about a second, so a scan looks slower than the matcher is.
- The clips play while they are scanned. They are kept in Supabase, in the public folder `clips` (Storage), because
  videos don't go into git: `one-week-1.mp4`, `tears-of-steel-1.mp4` and `gertie-1.mp4`, small and without sound.
  When a clip can't be played, its picture stays. To change one, add it under a new number and use that name in
  `samples.ts`: browsers keep the old one for a while.
- To ask the matcher again, run `.venv/bin/python data/samples/measure.py` on the Mac, from the project's folder.
  The clips and that script are in `data/`, so they are not in git. Copy what `answers.json` says into `samples.ts`.

## Accounts

Scanning and searching need no account. The Watchlist, the playlists and the History do.

`src/account/accounts.ts` lists what the app needs from an account service. Two files can play that
part, and the build decides which:

| | built with the two settings below | built without them |
|---|---|---|
| who keeps the accounts | Supabase (`src/account/supabase.ts`) | this browser (`src/account/preview.ts`) |
| emails | sent through Resend | none: any six digits work except `000000` |
| where the library is | in the account, with a copy on the device while signed in | on the device |

```
VITE_SUPABASE_URL=https://….supabase.co
VITE_SUPABASE_KEY=sb_publishable_…
VITE_GOOGLE_CLIENT=….apps.googleusercontent.com   # only for Google, see step 6
```

They are public: they end up in the app that everyone downloads. What keeps people apart is in the
database (`supabase/migrations/`), where each person can only read and change their own row. The
**secret** key is never used here, and must never be put in this repository or in a build.

To try real accounts on your Mac, put the lines in `web/.env.local` (git ignores it) and run
`npm run dev`.

How a library stays right on two devices: every save says which version it started from. If another
device saved first, the app takes that newer version, puts this device's changes on top and saves
again (`src/lib/kept.ts`, `src/state/keeping.ts`). Without a connection the changes wait on the device,
and signing out waits until they are safe, or until you say to go without them.

An account belongs to whoever can read its email. Supabase keeps the password an account was first
started with, even if somebody else started it with your address. So confirming a new account also sets
the password you typed, and when the app doesn't have it any more, it asks for it once more.

### Setting up Supabase and Resend

Only needed once, or for a second project.

1. Run the files in `supabase/migrations/` in order, in Supabase's SQL editor.
2. **Authentication, URL Configuration.** Site URL `https://sceneit.ntobekoshabalala.com`. Redirect URLs
   `https://sceneit.ntobekoshabalala.com/**` and `http://127.0.0.1:5173/**`.
3. **Authentication, Sign In / Providers, Email.** "Confirm email" on, codes valid for 3600 seconds, and 6
   digits long (the app takes 6 to 10).
4. **Resend.** `sceneit.ntobekoshabalala.com` as its own domain, with open and click tracking off,
   because tracking replaces the links. Connect it to the project from Resend's Integrations page, with
   `hello@sceneit.ntobekoshabalala.com` as the sender.
5. **Authentication, Emails.** Paste in the two templates:

   | Supabase's name | file | subject |
   |---|---|---|
   | Confirm sign up | `supabase/templates/confirm.html` | `{{ .Token }} is your SceneIt code` |
   | Reset password | `supabase/templates/reset.html` | `{{ .Token }} is your code for a new SceneIt password` |

6. **Google**, if wanted: a client of the type "Web application" in Google Cloud, pasted in under
   Authentication, Sign In / Providers, Google. The button stays hidden until Google is switched on.

   Google's screen names the address it sends people back to. For it to be this site and not Supabase, the
   app asks Google itself (`src/account/google.ts`). That needs `https://sceneit.ntobekoshabalala.com/`,
   with the slash at the end, under "Authorized redirect URIs" of that client, and then the client's ID as
   `VITE_GOOGLE_CLIENT`. In that order: without the address, Google turns everyone away.

   To have it say "SceneIt" and show the logo, Google wants to see that the site is yours: Branding, "Verify
   branding". Home page `https://sceneit.ntobekoshabalala.com/about`, privacy policy
   `https://sceneit.ntobekoshabalala.com/privacy`.
7. The settings above, and `VITE_MATCHER_URL`, as **build** variables of the Worker in Cloudflare. Then build again.

What is kept about people, and where, is on the site's own page (`privacy.html`). Change that page
whenever that changes. `about.html` says what SceneIt is, for people and for Google.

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
| `flows/` | the app gone through like a visitor, in a real browser |
| `src/ui/` | shared pieces: buttons, sheets, rows, the tab bar, the glass |
| `src/state/` | what the app remembers: the scan, finds, library, who is signed in, and saving it to the account |
| `src/account/` | the account service: Supabase, or the preview on this device |
| `src/lib/` | plain functions without screens, most of them with tests |
| `src/catalogue/` | the films, their stills and the sample clips |
| `src/api/` | calls to the matcher (`../docs/api.md`) |
| `supabase/` | the database's tables and rules, and the two emails |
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
