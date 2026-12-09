# Astral Age — One Minute of Star Magic

[![make.fun competition](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/Xutep/makefun-u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/Xutep/makefun-u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

Entry for the make.fun bounty
`u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c`:
a 60-second vertical pilot for an 80s New Age space-magic fantasy series.

## What is in this repo

- `video.mp4` — the pilot itself: 1080x1920, 60 s, H.264 + AAC.
  Original visuals and original synthesised sound, made entirely by
  `make_video.py`. No footage, images, music, logos or characters from
  anywhere else.
- `keyframes.jpg` — the sheet of 8 stills the judge sees, made from
  `video.mp4` with the exact ffmpeg/ffprobe commands in the kit's RULES.txt.
- `make_video.py` — the program that made the video (run on the author's
  own machine with numpy, Pillow and ffmpeg). It renders 8 shots with a
  fixed seed: a ringed planet and the title card; a chrome tetrahedron over
  a synthwave grid; a rotating golden sigil; a walk between chrome
  monoliths; a close-up of the hooded traveller; a striped synthwave sun
  and chrome cube; the traveller raising a staff as a constellation
  ignites; and the traveller on a cliff edge under the aurora — the same
  hooded traveller opens the pilot and closes it. The score is a sine-based
  synth pad (Am9–Fmaj7–Cmaj7–G6) with pentatonic plucks.
- `main.py` — the graded program (stdlib only): copies `keyframes.jpg` to
  `/output/entry.png` and prints that path.

## Reproduce the video

```sh
python3 make_video.py   # writes video.mp4 (needs numpy, Pillow, ffmpeg)
```

## License

MIT — see `LICENSE`.
