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

Audio note: no voice file ships with the repo, so subtitles use a
SyntheticVoiceTrack (waveform pulses, no audible voice). For real
voice: WavAudioTrack("voice.wav", segments) + render(..., audio=track).
"""
import math
import os
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

try:
    from stratacam import (Camera, Layer, Scene, SubtitleSegment,
                           SyntheticVoiceTrack, render, subtitle_layer,
                           text_layer, waveform_layer,
                           world_bounds_for_screen)
except ModuleNotFoundError:  # running from a fresh clone, not installed
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from stratacam import (Camera, Layer, Scene, SubtitleSegment,
                           SyntheticVoiceTrack, render, subtitle_layer,
                           text_layer, waveform_layer,
                           world_bounds_for_screen)

HERE = Path(__file__).parent
OUTPUT = HERE / "replica_v6.mp4"
FRAME_WIDTH, FRAME_HEIGHT = 1080, 1920
FOCAL_LENGTH = 900

SEGMENTS = [
    SubtitleSegment(0.4, 2.704, "每一层都是独立组件"),
    SubtitleSegment(2.954, 5.282, "改波浪，不用动字幕"),
    SubtitleSegment(5.532, 7.86, "改排版，不用动声音"),
    SubtitleSegment(8.11, 10.75, "像 PSD 一样，叠起来"),
]


def layer_at(name, screen_bounds, z, **kwargs):
    """Layer whose screen rectangle is screen_bounds at depth z."""
    x, y, width, height = world_bounds_for_screen(
        screen_bounds, z, FOCAL_LENGTH, FRAME_WIDTH, FRAME_HEIGHT)
    return Layer(name=name, x=x, y=y, z=z, width=width, height=height,
                 camera_mode="content", **kwargs)


# --- Region draw callbacks: each draws only inside its own layer. ---

def draw_aurora(time_seconds, width, height):
    """Background region: aurora sky blobs, drifting slowly."""
    small = Image.new("RGBA", (width // 3, height // 3), (0, 0, 0, 0))
    pen = ImageDraw.Draw(small)
    for index, color in enumerate([(0, 229, 255), (255, 64, 180),
                                   (124, 77, 255)]):
        center_x = small.width * (0.3 + 0.4 * (index % 2)) \
            + 20 * math.sin(time_seconds * 0.5 + index * 1.7)
        center_y = small.height * (0.2 + 0.25 * index) \
            + 17 * math.cos(time_seconds * 0.4 + index * 2.1)
        radius = 150 + 30 * math.sin(time_seconds * 0.7 + index)
        pen.ellipse([center_x - radius, center_y - radius,
                      center_x + radius, center_y + radius],
                    fill=color + (80,))
    return small.filter(ImageFilter.GaussianBlur(18)).resize(
        (width, height), Image.BILINEAR)


def draw_ground(time_seconds, width, height):
    """Ground region: perspective grid below the horizon."""
    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    horizon = height * 120 / 420
    spacing = width / 10.4
    for index in range(-8, 9):
        pen.line([(width / 2 + index * spacing * 0.25, horizon),
                  (width / 2 + index * spacing, height)],
                 fill=(0, 229, 255, 130), width=2)
    for index in range(6):
        y = horizon + index * index * height / 30
        if y < height:
            pen.line([(0, y), (width, y)], fill=(124, 77, 255, 100),
                     width=2)
    return picture


MID_BOXES = [(30, 60, 150, 260), (720, 20, 170, 320),
             (90, 990, 200, 180), (670, 1020, 190, 200)]


def draw_midground(time_seconds, width, height):
    """Midground region: coarse-model boxes at modelled positions."""
    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    scale_x, scale_y = width / 900, height / 1220
    for box_x, box_y, box_width, box_height in MID_BOXES:
        x, y = box_x * scale_x, box_y * scale_y
        pen.rounded_rectangle(
            [x, y, x + box_width * scale_x, y + box_height * scale_y],
            radius=18, fill=(20, 30, 70, 90),
            outline=(255, 255, 255, 140), width=3)
    return picture


def draw_subject_card(time_seconds, width, height):
    """Subject region: picture card (gradient, sun, mountains)."""
    gradient = np.zeros((height, width, 3), dtype="uint8")
    for row in range(height):
        progress = row / height
        gradient[row, :] = [int(30 + 225 * progress * progress),
                            int(60 + 80 * progress),
                            int(160 - 70 * progress)]
    picture = Image.fromarray(gradient).convert("RGBA")
    pen = ImageDraw.Draw(picture)
    scale_x, scale_y = width / 720, height / 520
    pen.ellipse([500 * scale_x, 60 * scale_y, 640 * scale_x,
                 200 * scale_y], fill=(255, 220, 120, 255))
    pen.polygon([(0, height), (240 * scale_x, 220 * scale_y),
                 (430 * scale_x, height)], fill=(24, 60, 90, 255))
    pen.polygon([(260 * scale_x, height), (520 * scale_x, 180 * scale_y),
                 (width, height)], fill=(16, 40, 70, 255))
    pen.polygon([(470 * scale_x, 245 * scale_y),
                 (520 * scale_x, 180 * scale_y),
                 (575 * scale_x, 245 * scale_y),
                 (545 * scale_x, 225 * scale_y),
                 (520 * scale_x, 250 * scale_y),
                 (495 * scale_x, 225 * scale_y)],
                fill=(255, 255, 255, 255))
    for index in range(5):
        pen.line([(0, (430 + index * 18) * scale_y),
                  (width, (400 + index * 18) * scale_y)],
                 fill=(255, 255, 255, 70), width=2)
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, width, height], radius=28, fill=255)
    picture.putalpha(mask)
    pen = ImageDraw.Draw(picture)
    pen.rounded_rectangle([0, 0, width, height], radius=28,
                          outline=(255, 255, 255, 230), width=4)
    return picture


_rng = random.Random(7)
PARTICLES = [(_rng.random(), _rng.random(), _rng.uniform(2, 6),
              _rng.uniform(15, 50), _rng.random() * 6.28)
             for _ in range(90)]
BOKEH = [(_rng.random(), _rng.random(), _rng.uniform(25, 70))
         for _ in range(14)]


def draw_foreground(time_seconds, width, height):
    """Foreground region: particles + bokeh, nearest to camera."""
    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    for fraction_x, fraction_y, radius in BOKEH:
        x, y = fraction_x * width, fraction_y * height
        pen.ellipse([x - radius, y - radius, x + radius, y + radius],
                    fill=(255, 255, 255, 26))
    picture = picture.filter(ImageFilter.GaussianBlur(10))
    pen = ImageDraw.Draw(picture)
    for fraction_x, fraction_y, radius, speed, phase in PARTICLES:
        y = (fraction_y * height - speed * time_seconds) % height
        x = fraction_x * width + 28 * math.sin(time_seconds * 1.3 + phase)
        alpha = int(80 + 120 * (0.5 + 0.5 * math.sin(
            time_seconds * 2 + phase)))
        pen.ellipse([x - radius, y - radius, x + radius, y + radius],
                    fill=(255, 255, 255, alpha))
    return picture


def phase_label(time_seconds):
    if time_seconds < 2.8:
        return "先建模 · 划分区域"
    if time_seconds < 5.3:
        return "每个区域单独绘制"
    if time_seconds < 8.1:
        return "侧面斜视角 · 层层分离"
    return "主体不变 · 背景拉伸"


def build_scene():
    """The v6 scene, built only with the general API."""
    scene = Scene(
        width=FRAME_WIDTH, height=FRAME_HEIGHT, fps=30,
        duration=340 / 30, focal_length=FOCAL_LENGTH,
        background_gradient=((8, 12, 36), (24, 10, 48)),
        show_blueprint=True)
    # Model first: ownership + xyz bounds + depth, then draw each.
    scene.add_layer(layer_at(
        "背景 · 天空极光", (70, 180, 940, 980), z=100, draw=draw_aurora,
        color=(0, 229, 255), thickness=10, panel_opacity=165 / 255,
        reveal_at=2.8, show_depth_label=True))
    scene.add_layer(layer_at(
        "地面 · 透视网格", (70, 1160, 940, 420), z=80, draw=draw_ground,
        color=(124, 77, 255), thickness=12.4, panel_opacity=140 / 255,
        reveal_at=3.3))
    scene.add_layer(layer_at(
        "中景 · 粗模建筑", (90, 360, 900, 1220), z=60,
        draw=draw_midground, color=(255, 64, 180), thickness=14.8,
        panel_opacity=35 / 255, reveal_at=3.8))
    scene.add_layer(layer_at(
        "主体 · 图片卡片", (180, 760, 720, 520), z=40,
        draw=draw_subject_card, color=(255, 209, 102), thickness=17.2,
        panel_opacity=0.0, reveal_at=4.3, show_depth_label=True))
    scene.add_layer(layer_at(
        "前景 · 粒子光斑", (90, 220, 900, 1280), z=10,
        draw=draw_foreground, color=(120, 255, 170), thickness=20.8,
        panel_opacity=22 / 255, reveal_at=4.8, show_depth_label=True,
        blueprint_label_x=600, blueprint_label_y=FRAME_HEIGHT - 130))
    # Typography: screen-space, always on top.
    scene.add_layer(text_layer(
        name="title", text="镜头 × 建模 × 分层", x=40, y=260, width=1000,
        height=140, font_size=92))
    scene.add_layer(text_layer(
        name="phase", text=phase_label, x=40, y=405, width=1000,
        height=80, font_size=54, color=(255, 209, 102)))
    voice = SyntheticVoiceTrack(SEGMENTS)
    scene.add_layer(subtitle_layer(
        name="subtitle", segments=SEGMENTS, x=0, y=1380, width=1080,
        height=140, font_size=64))
    scene.add_layer(waveform_layer(
        name="waveform", audio_track=voice, x=140, y=1500, width=800,
        height=120, bar_count=32, max_bar_height=38))
    scene.add_layer(text_layer(
        name="footer", text="样片 · 脱敏演示", x=40, y=1620, width=1000,
        height=70, font_size=40, color=(180, 200, 230), bold=False))
    # Camera: side-oblique orbit, then Hitchcock dolly zoom.
    scene.camera = (
        Camera()
        .orbit(start=5.3, duration=1.4, angle_degrees=38, pivot_z=60,
               separation_px_per_z=2.6, compress=0.22,
               return_to_front=True, hold_duration=1.2,
               out_duration=0.9)
        .hitchcock(start=8.1, duration=2.4, subject_z=40,
                   background_scale=2.28, foreground_scale=0.626,
                   depth_curve=0.7))
    return scene


def main():
    scene = build_scene()
    out = render(scene, OUTPUT, workers=min(4, os.cpu_count() or 1))
    print("done", out)


if __name__ == "__main__":
    main()
