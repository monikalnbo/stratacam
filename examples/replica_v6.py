"""Rebuild the v6 sample scene with the general Scene/Layer/Camera API.

    python examples/replica_v6.py     # writes examples/replica_v6.mp4

Same scene as the legacy hardcoded sample (examples/render_v6.py):
aurora background, perspective ground grid, coarse midground boxes,
subject picture card, foreground particles, title, karaoke subtitles,
waveform. Timeline: blueprint modelling -> regions reveal -> side
oblique orbit with layers separated -> Hitchcock dolly zoom.

Every layer is placed with x/y/z/width/height in 3D scene space.
world_bounds_for_screen() converts the screen rectangle we want at
depth z into world coordinates under the scene focal length.

Camera behaviour matches v6 exactly, expressed with general API
parameters (no hardcoded sample code):
- pan: slow oscillation 40*sin(0.6*t), easing in from 5.3s, damped
  to zero by the Hitchcock move; per-layer pan_factor 0.3/0.5/0.7/1.6.
- hitchcock scale_by_z: exact per-depth scales, background
  1.25 -> 2.85, midground 1.15 -> 1.90, subject pinned at 1.0,
  foreground 1.15 -> 0.72. Content scales around the scene point
  (540, 1020) via Layer.content_center.
- ground grid and foreground particles use
  apply_camera_to_content=False: their transform is not a uniform
  scale (fixed horizon / unscaled particle fall), so the draw
  callback reads context.camera and context.depth_scale itself.

Audio: real edge-tts voice (zh-CN-XiaoxiaoNeural) in
examples/assets/voice.wav, subtitle timing in voice-timeline.json,
waveform RMS follows the real voice, output carries an AAC track.
Regenerate with: pip install edge-tts && python examples/make_voice.py
If the voice file is missing, subtitles fall back to a synthetic
envelope and the video has no audio track.
"""
import json
import math
import os
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

try:
    from stratacam import (Camera, Layer, Scene, SubtitleSegment,
                           SyntheticVoiceTrack, WavAudioTrack,
                           perspective_scale, render, subtitle_layer,
                           text_layer, waveform_layer,
                           world_bounds_for_screen)
except ModuleNotFoundError:  # running from a fresh clone, not installed
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from stratacam import (Camera, Layer, Scene, SubtitleSegment,
                           SyntheticVoiceTrack, WavAudioTrack,
                           perspective_scale, render, subtitle_layer,
                           text_layer, waveform_layer,
                           world_bounds_for_screen)

HERE = Path(__file__).parent
OUTPUT = HERE / "replica_v6.mp4"
VOICE_PATH = HERE / "assets" / "voice.wav"
TIMELINE_PATH = HERE / "assets" / "voice-timeline.json"
FRAME_WIDTH, FRAME_HEIGHT = 1080, 1920
FOCAL_LENGTH = 900
# Scene point content scaling grows around (v6 vanishing point).
CONTENT_CENTER_SCREEN = (540, 1020)

DEFAULT_SEGMENTS = [
    SubtitleSegment(0.4, 2.704, "每一层都是独立组件"),
    SubtitleSegment(2.954, 5.282, "改波浪，不用动字幕"),
    SubtitleSegment(5.532, 7.86, "改排版，不用动声音"),
    SubtitleSegment(8.11, 10.75, "像 PSD 一样，叠起来"),
]


def load_segments():
    if TIMELINE_PATH.exists():
        data = json.loads(TIMELINE_PATH.read_text(encoding="utf-8"))
        return [SubtitleSegment(item["start"], item["end"], item["text"])
                for item in data["timeline"]]
    return DEFAULT_SEGMENTS


def layer_at(name, screen_bounds, z, **kwargs):
    """Layer whose screen rectangle is screen_bounds at depth z."""
    x, y, width, height = world_bounds_for_screen(
        screen_bounds, z, FOCAL_LENGTH, FRAME_WIDTH, FRAME_HEIGHT)
    # content_center in content (world) pixels: the screen point
    # CONTENT_CENTER_SCREEN mapped into this layer's content canvas.
    scale = perspective_scale(z, FOCAL_LENGTH)
    kwargs.setdefault("content_center", (
        (CONTENT_CENTER_SCREEN[0] - screen_bounds[0]) / scale,
        (CONTENT_CENTER_SCREEN[1] - screen_bounds[1]) / scale))
    return Layer(name=name, x=x, y=y, z=z, width=width, height=height,
                 camera_mode="content", **kwargs)


def crop_to_bounds(full_frame, bounds, width, height):
    """Crop a full-frame drawing to a layer's screen bounds, then
    resize to the content size the compositor asked for."""
    x, y, bounds_width, bounds_height = bounds
    cropped = full_frame.crop((x, y, x + bounds_width, y + bounds_height))
    return cropped.resize((width, height), Image.BILINEAR)


# --- Region draw callbacks: each draws only inside its own layer. ---
# Positions are the v6 scene coordinates (full-frame), cropped to the
# layer bounds, so particle/aurora/box placement matches v6 exactly.

BACKGROUND_BOUNDS = (70, 180, 940, 980)
GROUND_BOUNDS = (70, 1160, 940, 420)
MIDGROUND_BOUNDS = (90, 360, 900, 1220)
SUBJECT_BOUNDS = (180, 760, 720, 520)
FOREGROUND_BOUNDS = (90, 220, 900, 1280)


def draw_aurora(time_seconds, width, height):
    """Background region: aurora sky blobs, drifting slowly."""
    small = Image.new("RGBA", (FRAME_WIDTH // 3, FRAME_HEIGHT // 3),
                      (0, 0, 0, 0))
    pen = ImageDraw.Draw(small)
    for index, color in enumerate([(0, 229, 255), (255, 64, 180),
                                   (124, 77, 255)]):
        center_x = small.width * (0.3 + 0.4 * (index % 2)) \
            + 60 * math.sin(time_seconds * 0.5 + index * 1.7)
        center_y = small.height * (0.2 + 0.25 * index) \
            + 50 * math.cos(time_seconds * 0.4 + index * 2.1)
        radius = 150 + 30 * math.sin(time_seconds * 0.7 + index)
        pen.ellipse([center_x - radius, center_y - radius,
                      center_x + radius, center_y + radius],
                    fill=color + (80,))
    aurora = small.filter(ImageFilter.GaussianBlur(18)).resize(
        (FRAME_WIDTH, FRAME_HEIGHT), Image.BILINEAR)
    return crop_to_bounds(aurora, BACKGROUND_BOUNDS, width, height)


def draw_ground(time_seconds, width, height, context):
    """Ground region: perspective grid, horizon fixed at y=1280.

    Spacing stretches with the background depth scale and shifts by
    pan * 0.5; the horizon itself never moves, which is why this
    layer handles the camera in its draw callback.
    """
    picture = Image.new("RGBA", (FRAME_WIDTH, FRAME_HEIGHT), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    horizon = 1280
    spacing = 90 * context.depth_scale
    pan = context.camera.pan_x * 0.5
    for index in range(-8, 9):
        pen.line([(FRAME_WIDTH // 2 + index * spacing * 0.25 + pan,
                   horizon),
                  (FRAME_WIDTH // 2 + index * spacing + pan,
                   FRAME_HEIGHT)],
                 fill=(0, 229, 255, 130), width=2)
    for index in range(6):
        y = horizon + index * index * 14 * context.depth_scale
        if y < FRAME_HEIGHT:
            pen.line([(0, y), (FRAME_WIDTH, y)],
                     fill=(124, 77, 255, 100), width=2)
    return crop_to_bounds(picture, GROUND_BOUNDS, width, height)


MID_BOXES = [(120, 420, 150, 260), (810, 380, 170, 320),
             (180, 1350, 200, 180), (760, 1380, 190, 200)]


def draw_midground(time_seconds, width, height):
    """Midground region: coarse-model boxes at modelled positions.

    Drawn unscaled; the compositor scales the content around
    (540, 1020) by the midground depth scale and shifts pan * 0.7.
    """
    picture = Image.new("RGBA", (FRAME_WIDTH, FRAME_HEIGHT), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    for box_x, box_y, box_width, box_height in MID_BOXES:
        pen.rounded_rectangle(
            [box_x, box_y, box_x + box_width, box_y + box_height],
            radius=18, fill=(20, 30, 70, 90),
            outline=(255, 255, 255, 140), width=3)
    return crop_to_bounds(picture, MIDGROUND_BOUNDS, width, height)


def _subject_card():
    card_width, card_height = SUBJECT_BOUNDS[2], SUBJECT_BOUNDS[3]
    gradient = np.zeros((card_height, card_width, 3), dtype="uint8")
    for row in range(card_height):
        progress = row / card_height
        gradient[row, :] = [int(30 + 225 * progress * progress),
                            int(60 + 80 * progress),
                            int(160 - 70 * progress)]
    picture = Image.fromarray(gradient).convert("RGBA")
    pen = ImageDraw.Draw(picture)
    pen.ellipse([500, 60, 640, 200], fill=(255, 220, 120, 255))
    pen.polygon([(0, 520), (240, 220), (430, 520)],
                fill=(24, 60, 90, 255))
    pen.polygon([(260, 520), (520, 180), (720, 520)],
                fill=(16, 40, 70, 255))
    pen.polygon([(470, 245), (520, 180), (575, 245), (545, 225),
                 (520, 250), (495, 225)], fill=(255, 255, 255, 255))
    for index in range(5):
        pen.line([(0, 430 + index * 18), (720, 400 + index * 18)],
                 fill=(255, 255, 255, 70), width=2)
    mask = Image.new("L", (card_width, card_height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, card_width, card_height], radius=28, fill=255)
    picture.putalpha(mask)
    return picture


_CARD = _subject_card()


def draw_subject_card(time_seconds, width, height):
    """Subject region: picture card with extruded depth layers behind.

    Bbox constant: the camera never scales the subject (depth scale
    pinned to 1.0), exactly as in v6.
    """
    picture = Image.new("RGBA", (FRAME_WIDTH, FRAME_HEIGHT), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    card_x, card_y, card_width, card_height = SUBJECT_BOUNDS
    for index in range(6, 0, -1):  # extruded layers behind subject
        offset = index * 14
        pen.rounded_rectangle(
            [card_x + offset, card_y + offset,
             card_x + card_width + offset, card_y + card_height + offset],
            radius=28, fill=(10, 16, 44, 160),
            outline=(0, 229, 255, 120), width=2)
    picture.alpha_composite(_CARD, (card_x, card_y))
    pen = ImageDraw.Draw(picture)
    pen.rounded_rectangle(
        [card_x, card_y, card_x + card_width, card_y + card_height],
        radius=28, outline=(255, 255, 255, 230), width=4)
    return crop_to_bounds(picture, SUBJECT_BOUNDS, width, height)


_rng = random.Random(7)
PARTICLES = [(_rng.random() * FRAME_WIDTH, _rng.random() * FRAME_HEIGHT,
              _rng.uniform(2, 6), _rng.uniform(15, 50),
              _rng.random() * 6.28) for _ in range(90)]
BOKEH = [(_rng.random() * FRAME_WIDTH, _rng.random() * FRAME_HEIGHT,
          _rng.uniform(25, 70)) for _ in range(14)]


def draw_foreground(time_seconds, width, height, context):
    """Foreground region: particles + bokeh, nearest to camera.

    Bokeh scales around (540, 1020); particles fall at constant speed
    (y is not depth-scaled in v6) while x and radius scale. Pan
    shift is pan * 1.6, the largest parallax factor.
    """
    scale = context.depth_scale
    pan = context.camera.pan_x * 1.6
    picture = Image.new("RGBA", (FRAME_WIDTH, FRAME_HEIGHT), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    for x, y, radius in BOKEH:
        center_x = FRAME_WIDTH // 2 + (x - FRAME_WIDTH // 2) * scale + pan
        center_y = 1020 + (y - 1020) * scale
        pen.ellipse([center_x - radius * scale, center_y - radius * scale,
                     center_x + radius * scale, center_y + radius * scale],
                    fill=(255, 255, 255, 26))
    picture = picture.filter(ImageFilter.GaussianBlur(10))
    pen = ImageDraw.Draw(picture)
    for x, y, radius, speed, phase in PARTICLES:
        center_y = (y - speed * time_seconds) % FRAME_HEIGHT
        center_x = FRAME_WIDTH // 2 + (x - FRAME_WIDTH // 2) * scale \
            + 28 * math.sin(time_seconds * 1.3 + phase) + pan
        alpha = int(80 + 120 * (0.5 + 0.5 * math.sin(
            time_seconds * 2 + phase)))
        pen.ellipse([center_x - radius * scale, center_y - radius * scale,
                     center_x + radius * scale, center_y + radius * scale],
                    fill=(255, 255, 255, alpha))
    return crop_to_bounds(picture, FOREGROUND_BOUNDS, width, height)


def phase_label(time_seconds):
    if time_seconds < 2.8:
        return "先建模 · 划分区域"
    if time_seconds < 5.3:
        return "每个区域单独绘制"
    if time_seconds < 8.1:
        return "侧面斜视角 · 层层分离"
    return "主体不变 · 背景拉伸"


def build_scene():
    """The v6 scene, built only with the general API.

    Returns (scene, audio_track). audio_track is a WavAudioTrack with
    the real voice when examples/assets/voice.wav exists, else a
    SyntheticVoiceTrack (waveform only, no audible voice).
    """
    segments = load_segments()
    scene = Scene(
        width=FRAME_WIDTH, height=FRAME_HEIGHT, fps=30,
        duration=340 / 30, focal_length=FOCAL_LENGTH,
        background_gradient=((8, 12, 36), (24, 10, 48)),
        show_blueprint=True)
    # Model first: ownership + xyz bounds + depth, then draw each.
    scene.add_layer(layer_at(
        "背景 · 天空极光", BACKGROUND_BOUNDS, z=100, draw=draw_aurora,
        color=(0, 229, 255), thickness=10, panel_opacity=165 / 255,
        reveal_at=2.8, show_depth_label=True, pan_factor=0.3))
    scene.add_layer(layer_at(
        "地面 · 透视网格", GROUND_BOUNDS, z=80, draw=draw_ground,
        color=(124, 77, 255), thickness=12.4, panel_opacity=140 / 255,
        reveal_at=3.3, pan_factor=0.5, apply_camera_to_content=False))
    scene.add_layer(layer_at(
        "中景 · 粗模建筑", MIDGROUND_BOUNDS, z=60,
        draw=draw_midground, color=(255, 64, 180), thickness=14.8,
        panel_opacity=35 / 255, reveal_at=3.8, pan_factor=0.7))
    scene.add_layer(layer_at(
        "主体 · 图片卡片", SUBJECT_BOUNDS, z=40,
        draw=draw_subject_card, color=(255, 209, 102), thickness=17.2,
        panel_opacity=0.0, reveal_at=4.3, show_depth_label=True,
        pan_factor=0.0))
    scene.add_layer(layer_at(
        "前景 · 粒子光斑", FOREGROUND_BOUNDS, z=10,
        draw=draw_foreground, color=(120, 255, 170), thickness=20.8,
        panel_opacity=22 / 255, reveal_at=4.8, show_depth_label=True,
        pan_factor=1.6, apply_camera_to_content=False,
        blueprint_label_x=600, blueprint_label_y=FRAME_HEIGHT - 130))
    # Typography: screen-space, always on top. Positions are the v6
    # text tops: title 280, phase 415, subtitle text 1420,
    # waveform center 1560, footer 1640.
    scene.add_layer(text_layer(
        name="title", text="镜头 × 建模 × 分层", x=40, y=280, width=1000,
        height=140, font_size=92, vertical_align="top"))
    scene.add_layer(text_layer(
        name="phase", text=phase_label, x=40, y=415, width=1000,
        height=80, font_size=54, color=(255, 209, 102),
        vertical_align="top"))
    if VOICE_PATH.exists():
        voice = WavAudioTrack(VOICE_PATH, segments)
    else:
        print("warning: examples/assets/voice.wav missing, using "
              "synthetic waveform only. Run examples/make_voice.py "
              "(pip install edge-tts) for the real voice.")
        voice = SyntheticVoiceTrack(segments)
    scene.add_layer(subtitle_layer(
        name="subtitle", segments=segments, x=0, y=1392, width=1080,
        height=140, font_size=64))
    scene.add_layer(waveform_layer(
        name="waveform", audio_track=voice, x=140, y=1500, width=800,
        height=120, bar_count=32, max_bar_height=260 / 2.9))
    scene.add_layer(text_layer(
        name="footer", text="样片 · 脱敏演示", x=40, y=1640, width=1000,
        height=70, font_size=40, color=(180, 200, 230), bold=False,
        vertical_align="top"))
    # Camera: pan drift, side-oblique orbit, then Hitchcock zoom with
    # exact per-depth scales (v6 values, no curve approximation).
    scene.camera = (
        Camera()
        .pan(start=5.3, duration=1.0, oscillation_amplitude=40,
             oscillation_angular_frequency=0.6)
        .orbit(start=5.3, duration=1.4, angle_degrees=38, pivot_z=60,
               separation_px_per_z=2.6, compress=0.22,
               return_to_front=True, hold_duration=1.2,
               out_duration=0.9)
        .hitchcock(start=8.1, duration=2.4, subject_z=40,
                   scale_by_z={100: (1.25, 2.85), 80: (1.25, 2.85),
                               60: (1.15, 1.90), 40: (1.0, 1.0),
                               10: (1.15, 0.72)},
                   damp_pan=True))
    return scene, voice


def main():
    scene, voice = build_scene()
    audio = voice if getattr(voice, "path", None) else None
    out = render(scene, OUTPUT, audio=audio,
                 workers=min(4, os.cpu_count() or 1))
    print("done", out)


if __name__ == "__main__":
    main()
