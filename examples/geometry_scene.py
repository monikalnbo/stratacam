"""Geometry scene: real 3D solids + an image card.

Copy this file, change the parameters, run it:

    python examples/geometry_scene.py
    # writes examples/geometry_scene.mp4 (540x960, 8s)

What to look at: during the orbit (1.5s-4.5s) the box/prism/
cylinder truly rotate -- left and top faces appear with their
own shading, not a sideways squash. Then the Hitchcock zoom
(5.5s-7.5s) pins the box (subject_z=50) while the background
plane and foreground card stretch/shrink around it.
"""
from pathlib import Path

from PIL import Image, ImageDraw

from stratacam import (Box, Camera, Cylinder, Layer, Light, Plane,
                       Prism, Scene, Sphere, render, text_layer)

HERE = Path(__file__).parent


def make_card_image():
    """A little generated picture for the flat image card layer."""
    card = Image.new("RGBA", (360, 252), (245, 205, 95, 255))
    pen = ImageDraw.Draw(card)
    pen.ellipse([120, 45, 240, 165], fill=(215, 85, 60, 255))
    pen.polygon([(0, 252), (110, 130), (220, 252)],
                fill=(40, 90, 120, 255))
    pen.polygon([(140, 252), (260, 110), (360, 252)],
                fill=(25, 60, 90, 255))
    return card


def build_scene():
    scene = Scene(width=540, height=960, fps=30, duration=8,
                  background_gradient=((18, 22, 42), (8, 10, 20)),
                  focal_length=900)
    # One directional light, upper-left and toward the viewer.
    scene.light = Light(direction_to_light=(-0.45, -0.75, -0.55),
                        intensity=1.0, ambient_intensity=0.32)

    # Backdrop plane, turned like a side wall (real perspective).
    scene.add_geometry(Plane(
        name="backdrop", x=300, y=470, z=130, width=620,
        height=760, rotation_y=24, color=(38, 48, 86),
        cast_shadow=False))

    # Ground band the shadows land on (flat layer behind solids).
    scene.add_layer(Layer(
        name="ground", x=0, y=748, z=95, width=540, height=212,
        draw=lambda t, w, h: Image.new("RGBA", (w, h),
                                       (30, 36, 58, 255)),
        reveal_duration=0))

    # Solids. x/y is the CENTRE, z depth (larger = farther),
    # width/height/depth are pixel sizes, rotation_* in degrees.
    # shadow_ground_y is the world y of the ground plane; the
    # projected shadow lands a bit above it on screen because it
    # is cast away from the viewer.
    scene.add_geometry(Box(
        name="box", x=185, y=520, z=50, width=195, height=195,
        depth=175, color=(45, 180, 190), shadow_ground_y=880))
    scene.add_geometry(Sphere(
        name="ball", x=395, y=405, z=68, radius=86,
        color=(240, 150, 60), shadow_ground_y=880))
    scene.add_geometry(Prism(
        name="prism", x=395, y=650, z=45, width=185, height=175,
        depth=155, color=(150, 110, 230), shadow_ground_y=880))
    scene.add_geometry(Cylinder(
        name="pillar", x=140, y=725, z=35, radius=68, height=185,
        color=(90, 200, 130), shadow_ground_y=880))

    # Flat image card in the foreground (thick slab layer).
    scene.add_layer(Layer(
        name="card", x=320, y=790, z=15, width=190, height=133,
        image=make_card_image(), thickness=12,
        color=(245, 205, 95), panel_opacity=0.2,
        reveal_duration=0))

    scene.add_layer(text_layer(
        name="title", text="GEOMETRY", x=40, y=56, width=460,
        height=80, font_size=54, color=(235, 240, 255)))

    scene.camera = (Camera()
                    .push(start=0, duration=1.5, from_scale=1.0,
                          to_scale=1.08)
                    .orbit(start=1.5, duration=2, angle_degrees=38,
                           pitch_degrees=22, pivot_z=55,
                           return_to_front=True, hold_duration=1,
                           out_duration=1)
                    .hitchcock(start=5.5, duration=2, subject_z=50,
                               background_scale=1.9,
                               foreground_scale=0.72))
    return scene


if __name__ == "__main__":
    out = render(build_scene(), HERE / "geometry_scene.mp4",
                 workers=4)
    print("done", out)
