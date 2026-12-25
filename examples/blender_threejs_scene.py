"""0.6.0 showcase: Blender/Three.js benchmark features in one scene.

    python examples/blender_threejs_scene.py
    # writes examples/blender_threejs_scene.mp4 (540x960, 6s)

What is on screen:
- textured Box (procedural checker/gradient texture, UV mapped)
  keyframe-animated across the frame with rotation;
- smooth-shaded Sphere with PBR-style material (low roughness);
- scene-graph hierarchy: a small moon sphere orbiting as a child
  of the textured box (transform inheritance);
- InstancedGeometry: a row of cylinders, one template;
- OBJ model imported from examples/assets/pyramid.obj,
  keyframed spin;
- directional Light + coloured PointLight (multi-light);
- post-process chain: Bloom + ColorGrade + Vignette.
Camera orbits so side faces and depth interleaving show.
"""
from pathlib import Path

from PIL import Image, ImageDraw

from stratacam import (AnimationClip, BloomPass, Box, Camera,
                       ColorGradePass, Cylinder, InstanceTransform,
                       InstancedGeometry, Keyframe, Light, Material,
                       PointLight, Scene, Sphere, VignettePass,
                       load_obj, render, text_layer)

HERE = Path(__file__).parent


def make_texture():
    """Checker + gradient texture, generated in code."""
    image = Image.new("RGBA", (256, 256), (30, 60, 140, 255))
    pen = ImageDraw.Draw(image)
    for row in range(4):
        for col in range(4):
            if (row + col) % 2 == 0:
                pen.rectangle([col * 64, row * 64, col * 64 + 63,
                               row * 64 + 63],
                              fill=(240, 180, 60, 255))
    pen.ellipse([78, 78, 178, 178], fill=(220, 60, 80, 255))
    return image


def build_scene():
    scene = Scene(width=540, height=960, fps=30, duration=6,
                  background_gradient=((16, 20, 40), (6, 8, 16)),
                  focal_length=900)
    scene.add_light(Light(direction_to_light=(-0.45, -0.75, -0.55),
                          intensity=0.9, ambient_intensity=0.25))
    scene.add_light(PointLight(position=(470, 300, -60),
                               color=(255, 120, 80), intensity=1.1,
                               range=520))

    # Textured, keyframed box with a child moon (hierarchy).
    box = Box(
        name="textured-box", x=150, y=430, z=55, width=190,
        height=190, depth=170, color=(255, 255, 255),
        texture=make_texture(), shadow_ground_y=850,
        material=Material(color=(255, 255, 255),
                          texture=make_texture(), roughness=0.35,
                          edge_width=0),
        animation=AnimationClip([
            Keyframe(0, x=150, rotation_y=-18),
            Keyframe(3, x=360, rotation_y=42, easing="ease_in_out"),
            Keyframe(6, x=150, rotation_y=-18,
                     easing="ease_in_out"),
        ]))
    moon = Sphere(name="moon", x=135, y=-135, z=0, radius=42,
                  segments=20, rings=14,
                  color=(200, 210, 235),
                  material=Material(color=(200, 210, 235),
                                    roughness=0.15, metalness=0.6,
                                    specular=0.7, edge_width=0,
                                    smooth_shading=True),
                  cast_shadow=False)
    box.add_child(moon)
    scene.add_geometry(box)

    # Smooth PBR-ish sphere.
    scene.add_geometry(Sphere(
        name="orb", x=400, y=250, z=80, radius=82,
        segments=24, rings=16,
        material=Material(color=(240, 140, 60), roughness=0.18,
                          metalness=0.35, specular=0.7,
                          edge_width=0, smooth_shading=True),
        shadow_ground_y=850))

    # Imported OBJ pyramid, keyframed spin + bounce.
    pyramid = load_obj(HERE / "assets" / "pyramid.obj", size=210,
                       x=150, y=690, z=45, shadow_ground_y=880)
    pyramid.animation = AnimationClip([
        Keyframe(0, rotation_y=0, y=690),
        Keyframe(1.5, rotation_y=180, y=610, easing="ease_out"),
        Keyframe(3, rotation_y=360, y=690, easing="bounce_out"),
        Keyframe(6, rotation_y=720, y=690, easing="linear"),
    ])
    scene.add_geometry(pyramid)

    # Instanced cylinders: one template, seven placements.
    scene.add_geometry(InstancedGeometry(
        name="pillars",
        template=Cylinder(radius=26, height=150, segments=20,
                          color=(90, 200, 160)),
        instances=[InstanceTransform(
            x=70 + i * 66, y=800, z=95 - (i % 3) * 22,
            scale_y=0.8 + (i % 3) * 0.35,
            color=(255, 110, 90) if i == 3 else None)
            for i in range(7)],
        cast_shadow=False))

    scene.add_layer(text_layer(
        name="title", text="TEXTURE / PBR / KEYFRAMES", x=20, y=52,
        width=500, height=70, font_size=32,
        color=(235, 240, 255)))
    scene.camera = Camera().orbit(
        start=1, duration=2, angle_degrees=30, pitch_degrees=16,
        pivot_z=60, return_to_front=True, hold_duration=1,
        out_duration=1)
    scene.post_process = [BloomPass(threshold=0.7, strength=0.45),
                          ColorGradePass(saturation=1.12,
                                         temperature=0.15),
                          VignettePass(strength=0.32)]
    return scene


if __name__ == "__main__":
    out = render(build_scene(),
                 HERE / "blender_threejs_scene.mp4", workers=4)
    print("done", out)
