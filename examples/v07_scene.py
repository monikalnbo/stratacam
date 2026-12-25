"""0.7.0 showcase: shadow maps, spot/ambient light, normal map,
environment reflection, planar mirror, anti-aliasing, layer
transitions and a video layer.

Run: python examples/v07_scene.py  -> examples/v07_scene.mp4
"""
import subprocess
from pathlib import Path

from PIL import Image

from stratacam import (AmbientLight, Box, Layer, Light, Material,
                       Plane, Scene, Sphere, SpotLight, Transition,
                       render, text_layer)

HERE = Path(__file__).parent


def make_assets():
    normal = Image.new("RGB", (128, 128))
    pixels = normal.load()
    for y in range(128):
        for x in range(128):
            pixels[x, y] = (128 + int(90 * ((x // 16) % 2 * 2 - 1)),
                            128 + int(90 * ((y // 16) % 2 * 2 - 1)),
                            255)
    normal_path = HERE / "assets" / "normal_checker.png"
    normal.save(normal_path)
    clip = HERE / "assets" / "v07_clip.mp4"
    if not clip.exists():
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi",
             "-i", "testsrc2=s=320x180:d=6:r=30",
             "-pix_fmt", "yuv420p", str(clip)],
            check=True, capture_output=True)
    return normal_path, clip


def build():
    normal_path, clip = make_assets()
    scene = Scene(width=540, height=960, fps=30, duration=6,
                  background_gradient=((16, 20, 38), (8, 10, 18)),
                  antialias=2)
    scene.add_light(AmbientLight(
        intensity=0.18, sky_color=(170, 195, 255),
        ground_color=(70, 58, 46)))
    scene.add_light(Light(direction_to_light=(-0.5, -1, -0.25),
                          cast_shadow=True, shadow_softness=1,
                          ambient_intensity=0.22))
    scene.add_light(SpotLight(position=(270, 60, -120),
                              target=(270, 520, 50), angle=34,
                              penumbra=0.5, intensity=1.1,
                              color=(255, 230, 200)))
    # Ground + mirror floor strip.
    scene.add_geometry(Box(
        name="ground", x=270, y=760, z=70, width=540, height=24,
        depth=420, color=(150, 155, 175), cast_shadow=False))
    scene.add_geometry(Plane(
        name="mirror", x=270, y=700, z=45, width=430, height=90,
        depth=5, material=Material(color=(150, 175, 205),
                                   mirror=True, reflectivity=0.75,
                                   edge_width=0),
        cast_shadow=False))
    # Normal-mapped crate casting a real shadow-map shadow.
    scene.add_geometry(Box(
        name="crate", x=180, y=560, z=45, width=150, height=150,
        depth=150, rotation_y=24, rotation_y_speed=14,
        material=Material(color=(205, 150, 95),
                          normal_map=str(normal_path),
                          normal_strength=1.4, edge_width=0)))
    # Reflective metal sphere (environment reflection approx).
    scene.add_geometry(Sphere(
        name="orb", x=385, y=575, z=45, width=150, height=150,
        depth=150, material=Material(
            color=(215, 220, 235), reflectivity=0.85,
            roughness=0.12, metalness=0.7, edge_width=0)))
    # Video layer sliding in, then wiping out.
    scene.add_layer(Layer(
        name="clip", x=70, y=90, z=30, width=400, height=225,
        video=str(clip), corner_radius=18, thickness=8,
        transition_in=Transition(kind="slide", start=0.3,
                                 duration=0.9, direction="left"),
        transition_out=Transition(kind="wipe", start=4.8,
                                  duration=0.9, direction="right")))
    scene.add_layer(text_layer(
        name="title", text="stratacam 0.7", x=40, y=850,
        width=460, height=70, font_size=44, color=(235, 240, 255)))
    return scene


if __name__ == "__main__":
    out = render(build(), HERE / "v07_scene.mp4", workers=4)
    print(out)
