# Status

## Done
- Package scaffolding, seeded RNG, pytest setup.
- A seeded synthetic film generator (6 films, 120 s each; plumbing
  validation only, not used for evaluation).
- Raw films downloaded and renamed to film_id slugs in data/raw/.
- ffprobe reads every file, including the .mpg (see docs/catalogue.md).

## Catalogue decision (fixed; do not change after seeing results)
- Indexed (7): big_buck_bunny, cosmos_laundromat, tears_of_steel,
  felix_busts_a_bubble, one_week, the_immigrant, the_skeleton_dance.
- Negatives (4, in_catalogue=false): dev = caminandes_llamigos,
  gertie_the_dinosaur; test = elephants_dream, le_squelette_joyeux.
- Positive queries are split by source segment into dev and test.

## In progress
- Milestone 1: the pipeline on the real films.

## Next
- Fill in docs/sources.md (source URL and licence per film).
- Shared front-end function (canonical audio and video form) used by both
  indexing and querying.
- Real-film ingest with known-start segment cutting.
- Distortion generator (single and stacked; pitch-preserving and
  pitch-and-tempo speed-ups).
- Manifest, then audio slice, video baseline, `sceneit evaluate`.
