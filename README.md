# stratacam

PSD-like layered video / camera engine in Python. You write a Python
script describing layers and camera moves; stratacam renders an mp4.

Python first version. Rust kernel is planned, not done.

License: APACHENC-1.0 (Apache-2.0 + NO CLAUDE exclusion),
source-available, not OSI open source. See LICENSE.

## Install

```bash
git clone https://github.com/monikalnbo/stratacam
cd stratacam
pip install -e .
```

Dependencies (installed automatically): Pillow, numpy, imageio-ffmpeg
(bundles ffmpeg, so you do not need to install ffmpeg yourself).
Python >= 3.10. Windows and Linux.

## Quick start: copy, change parameters, get a video

```bash
python examples/custom_scene.py   # writes examples/custom_scene.mp4
```

Or write your own script:

```python
from stratacam import Scene, Layer, Camera, text_layer, render

scene = Scene(width=540, height=960, fps=30, duration=6)
scene.add_layer(Layer(name="background", z=100, image="bg.png"))
scene.add_layer(Layer(name="card", z=40, image="card.png",
                      bounds=(70, 330, 400, 300), thickness=14))
scene.add_layer(text_layer(name="title", text="Hello", z=0,
                           bounds=(40, 90, 460, 90), font_size=54))
scene.camera = (Camera()
                .push(start=0, duration=2, from_scale=1.0, to_scale=1.12)
                .orbit(start=2, duration=2, return_to_front=True)
                .hitchcock(start=4, duration=2, subject_z=40))
render(scene, "out.mp4")            # add audio="voice.wav" for sound
```

Depth convention everywhere: **larger `z` = farther away**. Layers are
drawn far to near. Typical values: text/foreground `z=0`, subject
`z=40`, background `z=100`.

## API reference

### `Scene(width, height, fps, duration, background, layers, camera)`

| Parameter | Meaning |
|---|---|
| `width`, `height` | Frame size in pixels. Must be even (H.264). Default 1080x1920. |
| `fps` | Frames per second. Default 30. |
| `duration` | Video length in seconds. Default 5. |
| `background` | Color behind all layers: `(r, g, b)` or `"#RRGGBB"`. |
| `layers` | Optional list of `Layer`. Or call `scene.add_layer(layer)`. |
| `camera` | A `Camera`. Default: static camera. |

`scene.frame(time_seconds)` renders one frame and returns a PIL Image,
useful for previews.

### `Layer(name, z, image, draw, bounds, thickness, opacity, fit, edge_color, static)`

| Parameter | Meaning |
|---|---|
| `name` | Label for this layer (used in error messages). |
| `z` | Depth. Larger = farther. |
| `image` | Image file path or PIL Image. Use this **or** `draw`. |
| `draw` | Callback `draw(time_seconds, width, height) -> PIL Image` (RGBA, bounds size). Called every frame, so it can animate. |
| `bounds` | `(x, y, width, height)` in scene pixels. `None` = full frame. |
| `thickness` | Slab thickness in pixels. `>0` draws an extruded dark side so the layer looks like a thick card. Default 0. |
| `opacity` | 0.0 (invisible) to 1.0. Default 1.0. |
| `fit` | How `image` fills `bounds`: `"cover"` (crop, default), `"contain"` (letterbox), `"stretch"`. |
| `edge_color` | Color of the extruded side when `thickness > 0`. |
| `static` | `True` if a `draw` callback always returns the same picture; it is cached instead of redrawn. Image layers are always cached. |

### `text_layer(name, text, z, bounds, font_size, color, align, opacity, thickness)`

A `Layer` showing text. `align` is `"left"`, `"center"` (default) or
`"right"`. `color` is `(r, g, b)` / `(r, g, b, a)` / `"#RRGGBB"`.
Text uses a system CJK font if found (Noto Sans CJK / Microsoft YaHei),
otherwise Pillow's default font.

### `Camera()` moves

Every move takes `start` (seconds) and `duration` (seconds) and returns
the camera, so moves chain. Moves apply in the order added.

| Move | Parameters | Effect |
|---|---|---|
| `push` | `from_scale=1.0, to_scale=1.2` | Zoom/dolly in. |
| `pull` | `from_scale=1.2, to_scale=1.0` | Zoom/dolly out. |
| `pan` | `from_x, to_x, from_y, to_y` (pixels) | Shift view; near layers shift more (parallax). |
| `orbit` | `separation_px_per_z=2.0, compress=0.22, return_to_front=False` | Side-oblique view: non-full-frame layers separate sideways by depth and narrow by `compress`. |
| `hitchcock` | `subject_z=40, background_scale=2.0, foreground_scale=0.7` | Dolly zoom: layer at `subject_z` keeps its size, background stretches, foreground contracts. |
| `whip` | `distance_x=300, peak_scale=1.15` | Fast whip pan pulse, then back. |
| `breathing` | `amplitude=0.03, period=2.0` | Slow oscillating zoom. |
| `rack_focus` | `from_z=100, to_z=40, max_blur_px=8` | Sharp focus moves between depths; other layers blur. |

### `render(scene, out, audio=None, crf=19, preset="medium")`

Renders and returns the output `Path`. `audio` is an optional audio
file; if it is shorter than the video, the video is cut to its length.
`crf` is H.264 quality (lower = better/larger), `preset` is encoder
speed (`"ultrafast"` to `"veryslow"`). `render_scene` is an alias.

## v6 sample (fixed scene, kept working)

`examples/render_v6.py` and `from stratacam import render_video` render
the original fixed v6 scene (thick slabs, side-oblique orbit, Hitchcock
zoom, karaoke subtitles). It is a sample, not the general API: its
scene is hardcoded. New work should use `Scene`/`Layer`/`Camera` above.

## Honest limitations (not done yet)

- **CPU only, pure Pillow.** No GPU. Measured on a small VM: the
  540x960, 30fps, 6s example took ~33s to render. Bigger frames are
  proportionally slower. The Rust kernel is the planned fix; it does
  not exist yet.
- **2.5D, not 3D.** Layers are flat pictures at different depths with
  scale/parallax/blur/thickness extrusion. No real 3D models, no
  rotation in depth, no lighting. Image-to-3D is not built in.
- **No video layers.** `image` is a still picture; moving content must
  come from a `draw` callback.
- **No subtitle/TTS system** in the general API (only the v6 sample has
  hardcoded karaoke subtitles). Add audio with `render(..., audio=...)`.
- **No transitions/effects library** beyond the camera moves above.
- **Not on PyPI yet.** Install from the cloned repo (`pip install -e .`).
- Pan/orbit can reveal the scene background color at frame edges if
  layers do not cover the frame; make background layers larger than the
  frame if you pan far.
