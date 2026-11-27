@AGENTS.md

## Claude Code

AGENTS.md above holds every project rule. This section only adds how to work
in Claude Code; if the two ever disagree, AGENTS.md wins.

- At the start of each session, read `docs/status.md` before anything else.
- Start each milestone step in plan mode and wait for the user to approve the
  plan before editing files.
- One milestone step per session. When a step is finished, update
  `docs/status.md` so the next session can pick it up, then stop.
- Never run `git commit` or `git push` yourself unless the user says so in
  this session.
