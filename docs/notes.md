# Notes — algorithms and where they come from

Every idea implemented in `sceneit/` is recorded here with its source, and any
decision that is not obvious is written down with the reason. Code must be
reimplemented from the paper or text, never copied from a reference repository.

## Source of methods

| Method | Where it is used | Source | Reimplemented by |
|---|---|---|---|
| — | — | — | — |
| Front-end decoder (`audio_chunks`, `video_frames`, `has_audio`) | `sceneit/media.py` | Original; ffmpeg pipe pattern adapted from `sceneit/synthetic.py` | Claude / Ntobeko |

Fill a row before or with the code that implements the idea. An empty row means
the method has no recorded source yet.

## Synthetic data

Source: constructed for this project, not taken from a paper. `sceneit/synthetic.py`
generates six seeded films: a per-scene tone plus a chirp and low noise for audio,
a sliding texture and a moving bright box for video, muxed to H.264/AAC with ffmpeg.

Reason: no real footage exists yet, and the evaluation needs a known true start
time to measure start-time error against. Synthetic films are structurally easier
to match than real film (strong tonal peaks, high frame-to-frame contrast), so
results from them are plumbing validation and never an accuracy claim. The
`distortion_type` column means nothing until the generator in step 3 exists.

## Audio fingerprint

Not built yet.

## Video fingerprint

Not built yet.

## Fusion

Not built yet.

## Open questions

- Real footage is not yet available; everything to date is synthetic.
- No footage has been chosen, so the `licence` column of the manifest is untested
  against real sources.
