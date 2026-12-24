"""stratacam: layered video / camera engine.

Build your own video::

    from stratacam import Scene, Layer, Camera, text_layer, render

    scene = Scene(width=540, height=960, fps=30, duration=6)
    scene.add_layer(Layer(name="background", z=100, image="bg.png"))
    scene.add_layer(text_layer(name="title", text="Hello", z=0,
                               bounds=(40, 80, 460, 90), font_size=56))
    scene.camera = Camera().push(start=0, duration=2, to_scale=1.15)
    render(scene, "out.mp4")

The original v6 fixed-scene sample is still available as
``render_video`` / ``frame`` / ``camera`` / ``Region`` / ``REGIONS``.
"""
from .camera_moves import Camera
from .scene import Layer, Scene, text_layer

# Original v6 fixed-scene sample (kept working, not the general API).
# Imported before renderer.render so the function wins the name "render";
# the submodule is still importable as stratacam.render via sys.modules
# only before this package finishes loading -- prefer render_scene if
# you need an unambiguous name.
from .render import REGIONS, Region, camera, frame, render_video
from .renderer import render, render_scene

__version__ = "0.2.0"
__all__ = [
    # General API
    "Scene", "Layer", "Camera", "text_layer", "render", "render_scene",
    # v6 sample
    "render_video", "frame", "camera", "Region", "REGIONS",
]
