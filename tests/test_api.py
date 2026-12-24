"""Tests for the general Scene/Layer/Camera API (not the v6 sample)."""
import pytest
from PIL import Image

from stratacam import Camera, Layer, Scene, render, text_layer


def make_scene():
    scene = Scene(width=160, height=240, fps=10, duration=0.5,
                  background=(10, 14, 28))
    scene.add_layer(Layer(name="bg", z=100,
                          image=Image.new("RGBA", (160, 240), (30, 40, 90, 255))))
    scene.add_layer(Layer(name="card", z=40,
                          image=Image.new("RGBA", (80, 60), (240, 180, 90, 255)),
                          bounds=(40, 90, 80, 60), thickness=6))
    scene.add_layer(text_layer(name="title", text="Hi", z=0,
                               bounds=(10, 10, 140, 40), font_size=24))
    return scene


def test_scene_frame_size():
    assert make_scene().frame(0).size == (160, 240)


def test_draw_callback_layer():
    def draw(time_seconds, width, height):
        return Image.new("RGBA", (width, height), (255, 0, 0, 128))

    scene = Scene(width=64, height=64, fps=10, duration=0.2)
    scene.add_layer(Layer(name="red", z=10, draw=draw))
    assert scene.frame(0).size == (64, 64)


def test_camera_moves():
    camera = (Camera()
              .push(start=0, duration=2, from_scale=1.0, to_scale=1.2)
              .orbit(start=2, duration=2, return_to_front=True)
              .hitchcock(start=4, duration=2, subject_z=40)
              .rack_focus(start=6, duration=2, from_z=100, to_z=40))
    assert camera.state_at(2).scale == pytest.approx(1.2)
    assert camera.state_at(3).orbit == pytest.approx(1.0)
    assert camera.state_at(6).hitchcock == pytest.approx(1.0)
    assert camera.state_at(8).focus_z == pytest.approx(40)


def test_all_moves_render_a_frame():
    scene = make_scene()
    scene.camera = (Camera()
                    .pull(start=0, duration=1)
                    .pan(start=0, duration=1, to_x=20)
                    .whip(start=0, duration=0.5)
                    .breathing(start=0, duration=2)
                    .rack_focus(start=0, duration=1, from_z=100, to_z=40))
    assert scene.frame(0.25).size == (160, 240)


def test_layer_validation():
    with pytest.raises(ValueError):
        Layer(name="empty", z=1)
    with pytest.raises(FileNotFoundError):
        Layer(name="missing", z=1, image="no-such-file.png").content_at(0, 10, 10)


def test_render_mp4(tmp_path):
    out = render(make_scene(), tmp_path / "out.mp4")
    assert out.exists() and out.stat().st_size > 0
