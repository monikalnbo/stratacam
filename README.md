# stratacam

PSD-like layered video / camera engine in Python. You write a Python
script describing layers at 3D positions (x, y, z) and camera moves;
stratacam renders an mp4.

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
python examples/geometry_scene.py # 3D solids + image card, orbit/hitchcock
python examples/blender_threejs_scene.py # texture/PBR/keyframes/hierarchy/instancing/OBJ/post
python examples/replica_v6.py     # rebuilds the v6 sample scene
```

Or write your own script:

```python
from stratacam import Scene, Layer, Camera, text_layer, render

scene = Scene(width=540, height=960, fps=30, duration=6,
              focal_length=900)
# x/y = top-left, z = depth (larger = farther), width/height = size.
scene.add_layer(Layer(name="background", x=0, y=0, z=100,
                      width=540, height=960, image="bg.png"))
scene.add_layer(Layer(name="card", x=70, y=330, z=40, width=400,
                      height=300, image="card.png", thickness=14,
                      color=(255, 209, 102), panel_opacity=0.25,
                      show_depth_label=True))
scene.add_layer(text_layer(name="title", text="Hello", x=40, y=80,
                           width=460, height=90, font_size=56))
scene.camera = (Camera()
                .push(start=0, duration=2, from_scale=1.0, to_scale=1.12)
                .orbit(start=2, duration=2, return_to_front=True)
                .hitchcock(start=4, duration=2, subject_z=40))
render(scene, "out.mp4")            # add audio="voice.wav" for sound
```

Depth convention everywhere: **larger `z` = farther away**. Layers are
drawn far to near. Typical values: text/foreground `z=0`, subject
`z=40`, background `z=100`.

## Architecture (DDD)

Six domains, each with a frozen interface contract in its
`contracts.py`. Domains communicate **only** through each other's
public `__init__` exports; importing another domain's internal module
is forbidden and checked by `tests/test_ddd_boundaries.py`.

| Domain | Owns | Public contract |
|---|---|---|
| `stratacam.asset` | `Layer` (x/y/z slabs), `Scene` aggregate | `Layer`, `Scene`, `DrawContext` |
| `stratacam.camera` | Camera moves, perspective projection | `Camera`, `CameraState`, `ProjectedRect`, `project_layer`, `world_bounds_for_screen` |
| `stratacam.typography` | Text, karaoke subtitles, waveform | `text_layer`, `subtitle_layer`, `waveform_layer`, `get_font` |
| `stratacam.audio` | Tracks, subtitles, synth pad music/sfx/mixing (numpy), optional edge-tts voice | `SubtitleSegment`, `WavAudioTrack`, `BufferAudioTrack`, `AudioBuffer`, `pad_music`, `whoosh`/`click`/`pop`/`riser`/`ding`, `mix_audio`, `duck_under_voice`, `normalize_loudness`, `synthesize_voice` |
| `stratacam.geometry` | Solid shapes, textured/PBR-style materials, directional+point lights, flat/smooth shading, keyframes, hierarchy, instancing, OBJ/glTF import | `Box`, `Cube`, `Sphere`, `Plane`, `Prism`, `Cylinder`, `MeshGeometry`, `InstancedGeometry`, `Material`, `Light`, `PointLight`, `Keyframe`, `AnimationClip`, `load_obj`, `load_gltf`, `transform_vertices`, `shade_color` |
| `stratacam.render` | Compositor (thick slabs, per-pixel geometry rasterisation + depth buffer, blueprint), post-process passes, encoder | `compose_frame`, `render`, `render_scene`, `BloomPass`, `ColorGradePass`, `VignettePass` |
| `stratacam.shared` | Shared kernel: easing/color helpers only | `clamp`, `ease_in_out`, `lerp`, `parse_color` |
| `stratacam.legacy_v6` | Original hardcoded v6 sample, kept working | `render_video`, `frame`, `camera`, `Region`, `REGIONS` |

## API reference

### `Scene(width, height, fps, duration, background, background_gradient, focal_length, layers, camera, show_blueprint, light, lights, post_process)`

| Parameter | Meaning |
|---|---|
| `width`, `height` | Frame size in pixels. Must be even (H.264). Default 1080x1920. |
| `fps` | Frames per second. Default 30. |
| `duration` | Video length in seconds. Default 5. |
| `background` | Color behind all layers: `(r, g, b)` or `"#RRGGBB"`. |
| `background_gradient` | Optional `(top_color, bottom_color)` vertical gradient. Overrides `background`. |
| `focal_length` | Perspective focal length in pixels. A layer at depth `z` scales by `focal_length / (focal_length + z)` around frame center. Larger = flatter. Default 900. |
| `layers` | Optional list of `Layer`. Or call `scene.add_layer(layer)`. |
| `camera` | A `Camera`. Default: static camera. |
| `show_blueprint` | Draw region outlines + `name z=..` labels that fade out as each layer reveals. Default `False`. |
| `light` | A geometry `Light` for geometry layers. `None` = default upper-left light. Flat picture layers ignore it. |
| `lights` | List of `Light`/`PointLight` for multi-light shading; non-empty overrides `light`. Or `scene.add_light(...)`. |
| `post_process` | List of passes (`BloomPass`, `ColorGradePass`, `VignettePass`) applied in order to the finished frame. |

`scene.frame(time_seconds)` renders one frame, returns a PIL Image.

### `Layer(name, x, y, z, width, height, bounds, image, draw, thickness, color, panel_opacity, corner_radius, opacity, fit, reveal_at, reveal_duration, camera_mode, pan_factor, content_center, apply_camera_to_content, screen_space, show_depth_label, blueprint, blueprint_label_x, blueprint_label_y, shadow, static, geometry)`

| Parameter | Meaning |
|---|---|
| `name` | Label (debug depth tags, blueprint labels, errors). |
| `x`, `y` | Top-left corner in scene pixels on the z=0 reference plane. |
| `z` | Depth. Larger = farther. |
| `width`, `height` | Layer size in scene pixels. `None` = frame size. |
| `bounds` | Shorthand `(x, y, width, height)`. Overrides x/y/width/height. |
| `image` | Image file path or PIL Image. Use this **or** `draw`. |
| `draw` | Callback `draw(time_seconds, width, height) -> PIL Image`, or `draw(time_seconds, width, height, context)` where `context` is a `DrawContext` (camera state, depth scale). Called every frame, so it can animate. |
| `thickness` | Slab thickness in pixels. `>0` draws extruded striped side faces, edge highlight and drop shadow; grows in side view. Default 0. |
| `color` | Slab edge/panel color: `(r, g, b)` or `"#RRGGBB"`. |
| `panel_opacity` | 0..1 opacity of the tinted panel behind the picture. 0 = picture floats, >0 = solid slab face. |
| `corner_radius` | Rounded corner radius of the slab face, pixels. Default 24. |
| `opacity` | 0.0 (invisible) to 1.0. Default 1.0. |
| `fit` | How `image` fills width/height: `"cover"` (crop, default), `"contain"` (letterbox), `"stretch"`. |
| `reveal_at` | Seconds when the layer starts fading in. Before that it is invisible. Default 0. |
| `reveal_duration` | Fade-in length in seconds. Default 0.6. |
| `camera_mode` | `"layer"` (default): camera moves/scales the whole slab. `"content"`: slab stays fixed like a window, picture inside pans/scales (PSD region behaviour). |
| `pan_factor` | Pan shift multiplier for this layer (screen px shifted = pan x factor). Near layers usually larger (foreground 1.6, background 0.3). `None` = default depth parallax. |
| `content_center` | `(x, y)` in content pixels that content scaling grows around (`camera_mode="content"`). `None` = content center. Set to the vanishing point inside the layer so depths stretch around one point. |
| `apply_camera_to_content` | `camera_mode="content"` only. `True` (default): compositor scales/shifts picture by depth scale and pan. `False`: picture used as drawn; draw callback handles camera via `context.camera`/`context.depth_scale` (for non-uniform transforms, e.g. ground grid with fixed horizon). |
| `screen_space` | `True` for titles/subtitles: glued to screen, ignores perspective/orbit/hitchcock; x/y/width/height are screen pixels. |
| `show_depth_label` | Show `name z=..` tag in side-oblique view. |
| `blueprint` | Include in blueprint outline view. Default `True`. |
| `blueprint_label_x`, `blueprint_label_y` | Blueprint label position. `None` = top-left inside layer. |
| `shadow` | Drop shadow under the slab. Default `True`. |
| `static` | `True` if a `draw` callback always returns the same picture; cached instead of redrawn. Image layers always cache. |
| `geometry` | A geometry shape (`Box`/`Sphere`/`Plane`/`Prism`/`Cylinder`...) instead of a flat picture. The geometry's own centre x/y/z, size, rotation and material are authoritative (layer x/y ignored); layer `opacity`/`reveal_at`/`shadow` still apply and sorting uses `geometry.z`. Pass `geometry` **or** `image`/`draw`, not both (put the picture in `Material(texture=...)` to map it onto faces). Or use `scene.add_geometry(shape)`. |

Want a layer to land on an exact screen rectangle at depth `z`?
`world_bounds_for_screen((x, y, w, h), z, focal_length, frame_w, frame_h)`
returns the world `(x, y, width, height)` to pass to `Layer`.


### Geometry: real 3D solids

```python
from stratacam import (AnimationClip, BloomPass, Box, InstancedGeometry,
                       InstanceTransform, Keyframe, Light, Material,
                       PointLight, Sphere, VignettePass,
                       load_obj)

scene.add_light(Light(direction_to_light=(-0.45, -0.75, -0.55)))
scene.add_light(PointLight(position=(470, 300, -60),
                           color=(255, 120, 80), range=520))
box = Box(name="box", x=185, y=520, z=50, width=195, height=195,
          depth=175, texture="checker.png", shadow_ground_y=880,
          animation=AnimationClip([Keyframe(0, x=150, rotation_y=-18),
                                   Keyframe(3, x=360, rotation_y=42)]))
box.add_child(Sphere(name="moon", x=135, y=-135, radius=42))  # hierarchy
scene.add_geometry(box)
scene.add_geometry(Sphere(name="ball", x=395, y=405, z=68, radius=86,
                          material=Material(color=(240, 150, 60),
                                            roughness=0.18,
                                            metalness=0.35)))
scene.add_geometry(load_obj("model.obj", size=210, x=150, y=690, z=45))
scene.post_process = [BloomPass(), VignettePass(strength=0.32)]
```

Shapes: `Box`, `Cube(size)`, `Sphere(radius, segments, rings)`,
`Plane` (double-sided quad; rotate for floor/wall), `Prism`
(triangular, apex up, extruded along z), `Cylinder(radius,
segments)`, `MeshGeometry(source_mesh=Mesh(...))` for custom or
imported meshes, `InstancedGeometry(template, instances=[...])`
for one geometry drawn many times. Rendering is a small CPU
software pipeline, no faking: vertices are posed (static pose +
keyframe animation + spin + scene-graph parents), camera-orbit
rotated, back-face culled against the true view direction, and
rasterised **per pixel** with a depth buffer shared across
geometry layers (intersecting solids interleave correctly),
perspective-correct interpolation of normals/UVs, bilinear
texture sampling, and per-pixel shading accumulating every light.
During `Camera.orbit` the solids really rotate: side and top
faces appear with their own shading. Benchmarks against Blender
and Three.js, with honest capability boundaries, live in
`docs/blender-benchmark.md` and `docs/threejs-benchmark.md`.

Every shape takes these parameters:

| Parameter | Meaning |
|---|---|
| `name` | Label (errors, debugging). |
| `x`, `y` | **Centre** of the shape in scene pixels (y down). Unlike `Layer`, whose x/y is the top-left corner. For a child, relative to the parent centre. |
| `z` | Centre depth. Larger = farther. |
| `width`, `height`, `depth` | Size in pixels along x, y, z. `Sphere`/`Cylinder` derive them from `radius` unless given (ellipsoid/elliptical). `Plane` ignores `depth`. |
| `rotation_x`, `rotation_y`, `rotation_z` | Rotation in **degrees** around the centre, applied z then x then y. Positive `rotation_y` turns the left side toward the viewer; positive `rotation_x` tilts the top toward the viewer; positive `rotation_z` rolls clockwise. |
| `rotation_x_speed`, `rotation_y_speed`, `rotation_z_speed` | Extra rotation in degrees per second (spin). Default 0. |
| `scale`, `scale_x`, `scale_y`, `scale_z` | Scale multipliers (uniform × per-axis), applied before rotation. Default 1. |
| `color` | Base colour `(r, g, b)` / `"#RRGGBB"`; shortcut overriding `material.color`. |
| `texture` | Shortcut for `material.texture`: image path or PIL Image mapped through the shape's UVs. |
| `material` | A `Material` (below). |
| `animation` | `AnimationClip([Keyframe(time, x=..., rotation_y=..., scale=..., easing=...), ...])`; keyed channels override the static pose, easings: `linear`, `ease_in`, `ease_out`, `ease_in_out`, `bounce_out`. `loop=True` repeats. |
| `cast_shadow` | Cast the ground shadow. Default `True`. |
| `shadow_ground_y` | World y of the ground plane. `None` = just below the shape. |
| `shadow_opacity`, `shadow_blur` | Shadow darkness 0..1 (default 0.35) and blur radius px (default 18). |

`shape.add_child(child)` builds a scene graph (Three.js Object3D
style): the child inherits the parent's position/rotation/scale/
animation. Only the root needs `scene.add_geometry(...)`.

`Material(color, texture, texture_repeat, texture_wrap, diffuse,
specular, shininess, roughness, metalness, opacity, edge_color,
edge_width, double_sided, smooth_shading)`:
`texture` is an image path/PIL Image sampled bilinearly through
face UVs (`texture_repeat=(u, v)` tiles, `texture_wrap` is
`"repeat"` or `"clamp"`; `color` multiplies it).
`roughness`/`metalness` follow Blender/Three.js PBR parameter
semantics as an **approximation** (roughness spreads/dims the
highlight, metalness tints it with the base colour and suppresses
diffuse) — not an energy-conserving BSDF.
`smooth_shading=True` interpolates vertex normals (sphere/cylinder
default); `False` is one flat colour per face.
`diffuse`/`specular` 0..1, `shininess` highlight exponent,
`opacity` 0..1 (translucent faces depth-test but do not write
depth), `edge_width` px outline (0 = none).

Lights: `Light(direction_to_light, intensity, ambient_intensity,
color)` — `direction_to_light` points **from a surface toward the
light** (default `(-0.45, -0.75, -0.55)` = upper-left, toward
viewer). `PointLight(position, color, intensity,
ambient_intensity, range)` — positioned light, brightness falls
off as `1 / (1 + (distance/range)^2)`. Add several with
`scene.add_light(...)`; shading accumulates per pixel.

Model import: `load_obj(path, size=220, scale=None, **pose)` and
`load_gltf(path, ...)` (`.gltf`/`.glb`, alias `load_glb`) return
a `MeshGeometry` centred and scaled so its largest dimension is
`size` pixels. OBJ reads v/vt/vn/f plus `.mtl` diffuse colour/map;
glTF merges static primitives with node transforms and
pbrMetallicRoughness base colour/texture/roughness/metalness.
Skinning, animation tracks and FBX are **not** supported.

Post-processing: `scene.post_process = [BloomPass(threshold,
strength, radius), ColorGradePass(brightness, contrast,
saturation, temperature), VignettePass(strength, radius)]`,
applied in order to the finished frame (titles included).

### Typography (screen-space layers)

`text_layer(name, text, x, y, z=0, width, height, bounds, font_size, color, align, opacity, bold, vertical_align)`

| Parameter | Meaning |
|---|---|
| `text` | String, or `callable(time_seconds) -> str` for changing text. |
| `x`, `y`, `width`, `height` | Screen rectangle. `bounds` is shorthand. |
| `font_size` | Pixels. `color`: `(r,g,b)`/`(r,g,b,a)`/`"#RRGGBB"`. |
| `align` | `"left"`, `"center"` (default) or `"right"`. `bold`: bold font if available. |
| `vertical_align` | `"top"`, `"center"` (default) or `"bottom"` inside the rectangle. `"top"` puts the text top at `y`. |

`subtitle_layer(name, segments, x, y, z=0, width, height, bounds, font_size, color, karaoke_color, background_color, progress_color, hold_seconds)`

Karaoke subtitles: timed lines, sung part sweeps to `karaoke_color`,
progress bar underneath, rounded pill behind text. `segments` is a
list of `SubtitleSegment(start, end, text)` or `(start, end, text)`
tuples. `hold_seconds`: keep line visible after its end.

`waveform_layer(name, audio_track, x, y, z=0, width, height, bounds, bar_count, color, max_bar_height)`

Bars following `audio_track.level_at(t)`. Use `WavAudioTrack` for real
voice, `SyntheticVoiceTrack` for demos (pulses, no audible voice),
`SilentAudioTrack` for flat bars.

Text uses a system CJK font if found (Noto Sans CJK / Microsoft YaHei),
otherwise Pillow's default font.

### Audio

| Class | Meaning |
|---|---|
| `SubtitleSegment(start, end, text)` | One timed subtitle line, seconds. |
| `WavAudioTrack(path, segments=None)` | Real 16-bit PCM wav; `level_at` is true RMS loudness; `path` can be muxed by `render`. |
| `SilentAudioTrack(duration=0, segments=None)` | No sound, level always 0. |
| `SyntheticVoiceTrack(segments)` | Fake voice envelope for demos. **Not TTS**: no audible voice. |
| `BufferAudioTrack(buffer, segments=None)` | In-memory synthesized audio; `.save(path)` writes the wav `render` muxes. |

Music, voice and effects are generated in Python too (pure numpy,
no scipy, no samples):

```python
from stratacam import (AudioBuffer, duck_under_voice, mix_audio,
                       normalize_loudness, pad_music, riser,
                       synthesize_voice, whoosh)

# Voice (optional dep: pip install "stratacam[tts]"; edge-tts is an
# ONLINE Microsoft speech service -- synthesis needs network).
voice, segments = synthesize_voice(
    ["每一层都是独立组件", "改波浪，不用动字幕"], "voice.wav",
    voice="zh-CN-XiaoxiaoNeural", rate="+8%")

# Background music: chord-progression synth pad, ducked under voice.
music = pad_music(duration=11.35, tempo=72, key="C", mood="hopeful")
music = duck_under_voice(music, AudioBuffer.load_wav("voice.wav"))

final = mix_audio([(AudioBuffer.load_wav("voice.wav"), 1.0, 0.0),
                   (music, 0.38, 0.0),
                   (whoosh(), 0.35, 5.0),      # transition sfx
                   (riser(), 0.30, 7.1)],
                  duration=11.35)
normalize_loudness(final).save_wav("mix.wav")
render(scene, "out.mp4", audio="mix.wav")
```

- `pad_music(duration, tempo=72, key="C", mood="hopeful", volume,
  reverb, octave, seed)` — moods: `hopeful` I-V-vi-IV, `calm`
  I-vi-IV-V, `dark` i-VI-III-VII, `neutral` I-IV-I-V. Detuned
  harmonic oscillators, crossfading bars, generated-impulse reverb.
  It is a background harmony bed, **not a composed song** (no
  melody/drums/samples).
- Sound effects: `whoosh()`, `click()`, `pop()`, `riser()`,
  `ding()` — clean synth effects, each returns a stereo
  `AudioBuffer`.
- `mix_audio(parts, duration)` places `(buffer, gain, start)`
  parts on one timeline; `duck_under_voice(music, voice, depth)`
  sidechain-ducks the bed while speech is present;
  `normalize_loudness(buffer, target_rms=0.12)` sets final level.
- `synthesize_voice(lines, out_wav, voice, rate, first_start, gap,
  total_seconds)` returns `(WavAudioTrack, segments)` with subtitle
  timing measured from the real speech. **Needs network** and the
  optional `edge-tts` package; without either it raises a clear
  error instead of faking a voice.

### `Camera()` moves

Every move takes `start` (seconds) and `duration` (seconds) and returns
the camera, so moves chain. Moves apply in the order added.

| Move | Parameters | Effect |
|---|---|---|
| `push` | `from_scale=1.0, to_scale=1.2` | Zoom/dolly in. |
| `pull` | `from_scale=1.2, to_scale=1.0` | Zoom/dolly out. |
| `pan` | `from_x, to_x, from_y, to_y` (pixels), `oscillation_amplitude=0, oscillation_angular_frequency=0.6, oscillation_phase=0` | Shift view; near layers shift more (parallax, per-layer `pan_factor`). With `oscillation_amplitude > 0`, adds continuous sway `amplitude * sin(angular_frequency * t + phase)` px, easing in over `duration` then oscillating on (handheld drift). |
| `orbit` | `angle_degrees=38, pivot_z=60, separation_px_per_z=None, compress=None, height_compress=0.06, vertical_px_per_z=0.35, pitch_degrees=20, return_to_front=False, hold_duration=0, out_duration=None` | Side-oblique view: flat layers separate sideways by depth from `pivot_z`, width foreshortens by `compress` (default `1-cos(angle)`), thickness sides show. **Geometry layers truly rotate** by `angle_degrees` yaw + `pitch_degrees` pitch around the pivot, revealing left and top faces. `hold_duration` holds the side view before returning. |
| `hitchcock` | `subject_z=40, background_scale=2.0, foreground_scale=0.7, depth_curve=1.0, from_focal_length=None, to_focal_length=None, scale_by_z=None, damp_pan=False` | Dolly zoom: layer at `subject_z` keeps size/position, background stretches, foreground contracts. `scale_by_z={z: (from, to)}` gives exact per-depth scales (from applies before the move starts; depths between listed z interpolate) and overrides the curve parameters. `damp_pan=True` fades pan added before this move to zero during the zoom. Optional physical focal change, compensated so subject stays pinned. |
| `focal` | `from_focal_length=600, to_focal_length=1200` | Change perspective focal length (pixels). Larger = flatter. |
| `whip` | `distance_x=300, peak_scale=1.15` | Fast whip pan pulse, then back. |
| `breathing` | `amplitude=0.03, period=2.0` | Slow oscillating zoom. |
| `rack_focus` | `from_z=100, to_z=40, max_blur_px=8` | Sharp focus moves between depths; other layers blur. |
| `depth_blur` | `focus_z=40, max_blur_px=8, from_max_blur_px=0` | Depth of field: `focus_z` sharp, other depths blur. |

### `render(scene, out, audio=None, crf=19, preset="medium", workers=1)`

Renders and returns the output `Path`. `audio` is an audio file path or
a `WavAudioTrack`; if shorter than the video, video is cut to its
length. `crf` is H.264 quality (lower = better/larger), `preset` is
encoder speed (`"ultrafast"` to `"veryslow"`). `workers > 1` renders
frames in parallel processes (needs fork: Linux/macOS; Windows falls
back to 1). `render_scene` is an alias.

## Examples

- `examples/custom_scene.py` — small scene from your own images.
- `examples/geometry_scene.py` — Box/Sphere/Prism/Cylinder/Plane
  solids plus a flat image card: push, true-rotation orbit
  (side/top faces), Hitchcock zoom, ground shadows, 540x960.
- `examples/blender_threejs_scene.py` — 0.6.0 showcase: textured
  keyframed box with child moon (hierarchy), smooth PBR sphere,
  imported OBJ pyramid, instanced cylinders, directional + point
  lights, bloom/grade/vignette post chain, 540x960.
- `examples/replica_v6.py` — the full v6 scene rebuilt with the
  general API: aurora, ground grid, midground boxes, subject card,
  particles, title/subtitles/waveform, blueprint reveal, pan drift,
  side-oblique orbit, exact-scale Hitchcock zoom, 1080x1920, with
  real edge-tts voice (`examples/assets/voice.wav`, AAC track,
  waveform RMS follows the voice).
- `examples/replica_v6_audio.py` — v6 replica picture with the
  full Python soundtrack: voice + synth pad ducked under it +
  whoosh/riser transitions, mixed and loudness-normalized in
  numpy (`examples/assets/mix.wav`, `examples/replica_v6_audio.mp4`).
- `examples/make_voice.py` — regenerates that voiceover with
  edge-tts (`pip install edge-tts`, needs network): voice
  `zh-CN-XiaoxiaoNeural` rate +8%, writes `examples/assets/voice.wav`
  and `voice-timeline.json`. The generated files are committed, so
  the replica runs with voice from a fresh clone without edge-tts.
- `examples/v07_scene.py` — 0.7.0 showcase: shadow-map shadows,
  spot + ambient/hemisphere light, normal-mapped crate,
  environment-reflective metal sphere, planar mirror strip,
  anti-aliasing (supersampling), a video layer sliding in and
  wiping out (layer transitions), 540x960.
- `examples/render_v6.py` — original hardcoded v6 sample
  (`stratacam.legacy_v6`), kept working for comparison.

## Honest limitations (not done yet)

- **CPU only (Pillow + numpy).** No GPU. A 1080x1920 frame takes
  roughly 1-2s on a small VM; use `render(..., workers=4)` for
  full videos. The Rust kernel is the planned fix; it does not
  exist yet.
- **Flat picture layers are 2.5D slabs.** They are pictures at xyz
  positions with perspective projection, thickness extrusion and
  orbit separation/foreshortening; a picture layer's own plane does
  not rotate in depth. Geometry layers (Box/Sphere/Plane/Prism/
  Cylinder) are real meshes with vertex rotation, face culling,
  flat shading and ground shadows -- but see the next points.
- **Geometry is CPU software rendering.** Per-pixel depth buffer,
  smooth shading, texture + normal mapping, directional/point/
  spot/ambient lights, shadow maps (self/mutual, PCF soft;
  `Light(cast_shadow=True)`), environment reflection/refraction
  approximations, planar mirror approximation, anti-aliasing by
  supersampling (`Scene(antialias=2|4)`), OBJ/glTF/FBX import and
  glTF skinning/animation playback exist (0.7.0), but: PBR is a
  roughness/metalness approximation (not energy-conserving, no
  environment BRDF), reflection/refraction sample the environment
  (not the scene behind), the mirror is screen-space, translucent
  faces do not write depth, flat picture layers do not write the
  geometry depth buffer, glTF morph targets and FBX
  skinning/animation/textures are unsupported, and image-to-3D is
  not built in (bring your own package, feed stratacam the
  resulting mesh/images). A heavy 540x960 geometry frame takes
  roughly 1-2s on a small VM; use `workers=4`.
  Full capability tables: `docs/blender-benchmark.md`,
  `docs/threejs-benchmark.md`.
- **Hitchcock depth scales are artistic, not physical.** Subject
  pinning is exact and `scale_by_z` gives exact per-depth scales, but
  the z units are arbitrary, so it is not a physical dolly+zoom
  simulation unless you also animate focal length.
- **Video layers** exist (`Layer(video=path_or_VideoClip)` /
  `video_layer(...)`, ffmpeg frame extraction, loop/speed/start);
  extraction is per-frame seek, fine for short clips, not a
  streaming decoder.
- **No built-in TTS in the library.** Subtitles/waveform need a
  voice wav (`WavAudioTrack`) or the synthetic envelope for demos.
  The replica example ships an edge-tts voice and
  `examples/make_voice.py` to regenerate it; edge-tts is an example
  dependency only, not a library dependency.
- **Transitions** exist: `Transition(kind=...)` fade/slide/wipe/
  zoom/circle/dissolve/blur as `Layer(transition_in/out=...)`, plus
  `apply_transition(frame_a, frame_b, progress, kind)` for
  scene-to-scene blends.
- **Not on PyPI yet.** Install from the cloned repo (`pip install -e .`).
- Pan/orbit can reveal the scene background at frame edges if layers
  do not cover the frame; make background layers larger if you pan far.
