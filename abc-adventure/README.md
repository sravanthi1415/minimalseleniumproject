# ABC Adventure — "A is for Apple, B is for Ball"

A 11.6-second 1920×1080 / 30 fps children's animation with a synthesized
soundtrack.

**Watch:** [`AB_Adventure.mp4`](AB_Adventure.mp4)
**Still frame:** `assets/ab-scene.jpg`

## Storyboard

| Time | What happens |
|------|--------------|
| 0.0 – 1.0 s | Title "ABC Adventure" pops in over the empty playroom; Tommy and Lily are already on the rug. |
| 0.55 s | The giant shiny **red A** pops in with a spray of sparkles. |
| 0.82 s | The giant **blue B** pops in, sparkling. |
| 1.05 s | The smiling red **apple** pops into Tommy's cupped hands — caption **"A is for Apple!"** |
| 1.22 s | The bright blue **ball** pops into Lily's raised hands. |
| 2.3 – 3.0 s | The apple bounces up to Tommy's mouth; he leans in and — *chomp* — a big bite appears (sparkle burst on the switch). |
| 3.0 s → | Tommy chews happily (new pose), the bitten apple stays in his hands. |
| 4.62 s | Lily tosses the ball — caption **"B is for Ball!"** and she switches to a clapping pose. |
| 4.96 / 5.50 / 6.00 s | The ball bounces **three times**, each with a squash-and-stretch landing and a thump. |
| 4.7 – 7.2 s | Lily claps along with the bounces. |
| 8.5 s → | Final caption: **"A is for Apple · B is for Ball"**, chime, gentle fade to white. |

## Build

Everything is generated from layered art with a Python renderer:

```
python -m venv .venv && .venv/bin/pip install pillow numpy opencv-python-headless fonttools brotli imageio-ffmpeg
python abc-adventure/tools/prep_assets.py      # green-screen keying -> assets/sprites
python abc-adventure/tools/render_video.py --sheet   # quick contact sheet
python abc-adventure/tools/render_video.py           # writes AB_Adventure.mp4 (~3 min)
```

* `tools/prep_assets.py` – chroma-keys only the backdrop connected to the border
  (so dark outlines and mouths survive), de-spills green, trims and feathers.
* `tools/render_video.py` – timeline, easing, squash/stretch, contact shadows,
  additive sparkles, captions, and the procedural music/SFX (Pillow → raw frames →
  ffmpeg, audio synthesized with NumPy and muxed as AAC).

The narration in the soundtrack is instrumental only — captions carry the words,
so the clip works muted too.
