"""10-second showcase of stratacam 0.7.0, vertical 540x960.

Shadow maps + spotlight, keyframe animation, a video layer with
transitions, post-processing, synth pad music ducked under an
edge-tts voiceover with karaoke subtitles.

Needs the optional TTS dependency and network for the voice:
    pip install "stratacam[tts]"

Run: python examples/showcase_10s.py -> examples/showcase_10s.mp4
"""
import subprocess
from pathlib import Path

from stratacam import (AmbientLight, AnimationClip, BloomPass, Box,
                       Camera, ColorGradePass, Cylinder, Keyframe,
                       Layer, Light, Material, Scene, Sphere,
                       SpotLight, Transition, VignettePass,
                       duck_under_voice, mix_audio,
                       normalize_loudness, pad_music, render,
                       subtitle_layer, synthesize_voice, text_layer,
                       whoosh)
from stratacam import AudioBuffer

HERE = Path(__file__).parent
ASSETS = HERE / "assets"

LINES = [
    "分层视频引擎，stratacam。",
    "阴影贴图加聚光灯，影子是真的。",
    "关键帧动画，视频图层加转场。",
    "后处理收尾，Python 渲染。",
]


def make_clip():
    """Animated gradient clip for the video layer, drawn with PIL."""
    clip = ASSETS / "showcase_clip.mp4"
    if clip.exists():
        return clip
    ASSETS.mkdir(exist_ok=True)
    import math

    import numpy as np
    from PIL import Image, ImageDraw

    width, height, fps, seconds = 400, 224, 30, 12
    yy, xx = np.mgrid[0:height, 0:width]
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
         "-pix_fmt", "yuv420p", str(clip)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    for frame in range(fps * seconds):
        t = frame / fps
        wave = 0.5 + 0.5 * np.sin((xx + yy) / 90.0 - t * 2.2)
        img = np.zeros((height, width, 3), dtype=np.uint8)
        img[..., 0] = 27 + wave * 200
        img[..., 1] = 42 + (1 - wave) * 110
        img[..., 2] = 107 + wave * 60
        image = Image.fromarray(img)
        draw = ImageDraw.Draw(image)
        cx = width / 2 + 130 * math.cos(t * 1.4)
        cy = height / 2 + 55 * math.sin(t * 1.4)
        draw.ellipse([cx - 34, cy - 34, cx + 34, cy + 34],
                     fill=(255, 240, 200))
        proc.stdin.write(image.tobytes())
    proc.stdin.close()
    proc.wait()
    return clip


def make_soundtrack(duration, segments):
    """Ducked pad music + whoosh under the synthesized voiceover."""
    voice = AudioBuffer.load_wav(str(ASSETS / "showcase_voice.wav"))
    music = duck_under_voice(
        pad_music(duration=duration, tempo=76, key="C",
                  mood="hopeful"), voice)
    final = mix_audio([(voice, 1.0, 0.0), (music, 0.4, 0.0),
                       (whoosh(), 0.3, 5.2)], duration=duration)
    mix_path = ASSETS / "showcase_mix.wav"
    normalize_loudness(final).save_wav(str(mix_path))
    return mix_path


def build(duration, segments):
    clip = make_clip()
    scene = Scene(width=540, height=960, fps=30, duration=duration,
                  background_gradient=((18, 22, 44), (7, 9, 18)),
                  antialias=2)
    # Lights: ambient fill, shadow-casting key light, warm spotlight.
    scene.add_light(AmbientLight(intensity=0.16,
                                 sky_color=(165, 190, 255),
                                 ground_color=(64, 54, 44)))
    scene.add_light(Light(direction_to_light=(-0.55, -1, -0.3),
                          cast_shadow=True, shadow_softness=1,
                          ambient_intensity=0.2))
    scene.add_light(SpotLight(position=(270, 40, -140),
                              target=(270, 560, 50), angle=36,
                              penumbra=0.55, intensity=1.15,
                              color=(255, 228, 196)))
    # Ground the shadow map lands on.
    scene.add_geometry(Box(
        name="ground", x=270, y=768, z=70, width=560, height=26,
        depth=440, color=(104, 110, 134), cast_shadow=False))
    # Keyframed crate: hops across the stage, spinning.
    scene.add_geometry(Box(
        name="crate", x=150, y=620, z=45, width=140, height=140,
        depth=140, material=Material(color=(214, 156, 92),
                                     roughness=0.55, edge_width=0),
        animation=AnimationClip([
            Keyframe(0.0, x=140, y=640, rotation_y=-16),
            Keyframe(2.6, x=270, y=520, rotation_y=30,
                     easing="ease_out"),
            Keyframe(3.4, x=300, y=640, rotation_y=48,
                     easing="bounce_out"),
            Keyframe(6.5, x=395, y=640, rotation_y=120),
            Keyframe(9.5, x=395, y=640, rotation_y=196),
        ])))
    # Reflective orb + a pillar for mutual shadows.
    scene.add_geometry(Sphere(
        name="orb", x=150, y=655, z=55, width=130, height=130,
        depth=130, material=Material(color=(212, 220, 238),
                                     reflectivity=0.85,
                                     roughness=0.14, metalness=0.7,
                                     edge_width=0)))
    scene.add_geometry(Cylinder(
        name="pillar", x=452, y=600, z=80, radius=42, height=260,
        material=Material(color=(110, 168, 196), roughness=0.4,
                          edge_width=0)))
    # Video layer: slides in, wipes out near the end.
    scene.add_layer(Layer(
        name="clip", x=70, y=96, z=30, width=400, height=225,
        video=str(clip), corner_radius=18, thickness=8,
        transition_in=Transition(kind="slide", start=0.4,
                                 duration=0.9, direction="left"),
        transition_out=Transition(kind="wipe",
                                  start=duration - 1.4,
                                  duration=0.9, direction="right")))
    scene.add_layer(text_layer(
        name="title", text="stratacam 0.7", x=40, y=356,
        width=460, height=64, font_size=42, bold=True,
        color=(238, 242, 255)))
    scene.add_layer(subtitle_layer(
        name="subs", segments=segments, x=30, y=826, width=480,
        height=96, font_size=30))
    scene.camera = (Camera()
                    .push(start=0, duration=3, from_scale=1.0,
                          to_scale=1.07)
                    .orbit(start=3.2, duration=2.6, angle_degrees=22,
                           return_to_front=True)
                    .pull(start=duration - 2.2, duration=2.2,
                          from_scale=1.07, to_scale=1.0))
    scene.post_process = [
        BloomPass(threshold=0.68, strength=0.45, radius=10),
        ColorGradePass(contrast=1.06, saturation=1.12,
                       temperature=0.04),
        VignettePass(strength=0.3),
    ]
    return scene


if __name__ == "__main__":
    # Voice first so the picture length follows the narration.
    probe = ASSETS / "showcase_voice.wav"
    _, segments = synthesize_voice(
        LINES, str(probe), voice="zh-CN-XiaoxiaoNeural",
        rate="+30%", first_start=0.3, gap=0.15)
    duration = round(segments[-1].end + 0.9, 2)
    mix_path = make_soundtrack(duration, segments)
    out = render(build(duration, segments),
                 HERE / "showcase_10s.mp4",
                 audio=str(mix_path), workers=4)
    print(out, f"duration={duration}s")
