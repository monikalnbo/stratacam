"""Exact camera behaviour: scale_by_z, pan oscillation/damping,
per-layer pan_factor and content transform."""
import math

import pytest
from PIL import Image

from stratacam import Camera, Layer, Scene, text_layer
from stratacam.camera import hitchcock_depth_scale, parallax_factor

SCALE_BY_Z = {100: (1.25, 2.85), 80: (1.25, 2.85), 60: (1.15, 1.90),
              40: (1.0, 1.0), 10: (1.15, 0.72)}


def v6_camera():
    return (Camera()
            .pan(start=5.3, duration=1.0, oscillation_amplitude=40,
                 oscillation_angular_frequency=0.6)
            .hitchcock(start=8.1, duration=2.4, subject_z=40,
                       scale_by_z=SCALE_BY_Z, damp_pan=True))


def test_scale_by_z_exact_before_and_after():
    camera = v6_camera()
    before = camera.state_at(1.5)   # from_scales apply before start
    assert hitchcock_depth_scale(100, before) == pytest.approx(1.25)
    assert hitchcock_depth_scale(60, before) == pytest.approx(1.15)
    assert hitchcock_depth_scale(40, before) == pytest.approx(1.0)
    after = camera.state_at(10.6)   # full effect
    assert hitchcock_depth_scale(100, after) == pytest.approx(2.85)
    assert hitchcock_depth_scale(60, after) == pytest.approx(1.90)
    assert hitchcock_depth_scale(40, after) == pytest.approx(1.0)
    assert hitchcock_depth_scale(10, after) == pytest.approx(0.72)
    # Depth between listed values interpolates.
    assert hitchcock_depth_scale(50, after) == pytest.approx(1.45)


def test_pan_oscillation_and_damping():
    camera = v6_camera()
    assert camera.state_at(1.5).pan_x == pytest.approx(0.0)
    # Eased in by 7.2s: 40 * sin(0.6 * 7.2).
    assert camera.state_at(7.2).pan_x == pytest.approx(
        40 * math.sin(0.6 * 7.2))
    # Hitchcock damp_pan settles pan to zero at full effect.
    assert camera.state_at(10.6).pan_x == pytest.approx(0.0)


def test_pan_factor_override():
    assert parallax_factor(10, 1.6) == 1.6
    assert parallax_factor(100, 0.3) == 0.3
    assert parallax_factor(100) == pytest.approx(0.2)


def test_content_pan_shifts_even_at_scale_one():
    """Regression: pan must shift content even when depth_scale == 1."""
    def draw(time_seconds, width, height):
        picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        for x in range(width // 2, width // 2 + 4):
            for y in range(height):
                picture.putpixel((x, y), (255, 255, 255, 255))
        return picture

    def stripe_center(pan_x):
        scene = Scene(width=200, height=100, fps=10, duration=1)
        scene.add_layer(Layer(
            name="layer", x=0, y=0, z=40, width=200, height=100,
            draw=draw, camera_mode="content", pan_factor=1.0))
        scene.camera = Camera().pan(start=0, duration=0.1,
                                    from_x=pan_x, to_x=pan_x)
        frame = scene.frame(0.5).convert("L")
        columns = [x for x in range(200)
                   if frame.getpixel((x, 50)) > 200]
        return sum(columns) / len(columns)

    assert stripe_center(20) - stripe_center(0) == pytest.approx(
        20, abs=2)


def test_text_vertical_align_top():
    layer = text_layer(name="title", text="Hi", x=0, y=0, width=200,
                       height=100, font_size=40, vertical_align="top")
    picture = layer.content_at(0, 200, 100)
    rows = [y for y in range(100)
            if picture.getchannel("A").getpixel((100, y)) > 0
            or max(picture.getchannel("A").crop(
                (0, y, 200, y + 1)).getdata()) > 0]
    assert rows and rows[0] < 25  # text sits at the top, not centered
    with pytest.raises(ValueError):
        text_layer(name="bad", text="Hi", width=10, height=10,
                   vertical_align="middle")
