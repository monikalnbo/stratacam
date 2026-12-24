"""Make your own video with stratacam. Copy this file, change the
parameters, run it, get an mp4:

    python examples/custom_scene.py

It creates its own demo images first (so it runs from a fresh clone).
To use your photos instead, point image= at your files and delete the
make_demo_images() part.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

try:
    from stratacam import Camera, Layer, Scene, render, text_layer
except ModuleNotFoundError:  # running from a fresh clone, not installed yet
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from stratacam import Camera, Layer, Scene, render, text_layer

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
OUTPUT = HERE / "custom_scene.mp4"


def make_demo_images():
    """Create two demo PNGs: a gradient background and a subject card."""
    ASSETS.mkdir(exist_ok=True)
    background = Image.new("RGB", (540, 960))
    pen = ImageDraw.Draw(background)
    for y in range(960):
        pen.line([(0, y), (540, y)],
                 fill=(int(16 + 40 * y / 960), int(24 + 30 * y / 960),
                       int(60 + 80 * (1 - y / 960))))
    background.save(ASSETS / "background.png")

    card = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
    pen = ImageDraw.Draw(card)
    pen.rounded_rectangle([0, 0, 400, 300], radius=28, fill=(240, 180, 90, 255))
    pen.ellipse([290, 40, 360, 110], fill=(255, 240, 200, 255))       # sun
    pen.polygon([(0, 300), (150, 130), (300, 300)], fill=(40, 70, 110, 255))
    pen.polygon([(160, 300), (300, 110), (400, 300)], fill=(28, 52, 86, 255))
    card.save(ASSETS / "card.png")


def draw_dots(time_seconds, width, height):
    """Animated foreground layer: dots drifting upward. This is a draw
    callback: it receives (time_seconds, width, height) and returns a
    PIL Image. Called every frame, so it can move."""
    picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(picture)
    for index in range(24):
        x = (index * 97) % width
        y = height - ((index * 61 + time_seconds * 60) % height)
        pen.ellipse([x, y, x + 8, y + 8], fill=(255, 255, 255, 140))
    return picture


def main():
    make_demo_images()

    # 1. Scene: frame size, frame rate, length in seconds.
    scene = Scene(width=540, height=960, fps=30, duration=6,
                  background=(10, 14, 28))

    # 2. Layers, far to near. Larger z = farther away.
    # x/y = top-left, z = depth (larger = farther), width/height = size.
    scene.add_layer(Layer(name="background", x=0, y=0, z=100,
                          width=540, height=960,
                          image=ASSETS / "background.png"))
    scene.add_layer(Layer(name="card", x=70, y=330, z=40, width=400,
                          height=300, image=ASSETS / "card.png",
                          thickness=14, color=(255, 209, 102),
                          panel_opacity=0.25, show_depth_label=True))
    scene.add_layer(Layer(name="dots", x=0, y=0, z=10, width=540,
                          height=960, draw=draw_dots))
    scene.add_layer(text_layer(name="title", text="我的第一条视频",
                               x=40, y=90, width=460, height=90,
                               font_size=54))
    scene.add_layer(text_layer(name="subtitle", text="改参数，就能出片",
                               x=40, y=760, width=460, height=70,
                               font_size=36, color=(220, 230, 255)))

    # 3. Camera moves on a timeline (start/duration in seconds).
    scene.camera = (
        Camera()
        .push(start=0, duration=2, from_scale=1.0, to_scale=1.12)
        .orbit(start=2, duration=2, separation_px_per_z=1.6,
               return_to_front=True)
        .hitchcock(start=4, duration=2, subject_z=40,
                   background_scale=1.8, foreground_scale=0.75)
    )

    # 4. Render. audio="voice.wav" would add a soundtrack.
    out = render(scene, OUTPUT)
    print("done", out)


if __name__ == "__main__":
    main()
