"""XYZ layers, perspective projection, orbit/hitchcock/depth blur."""
import pytest
from PIL import Image

from stratacam import (Camera, Layer, Scene, perspective_scale,
                       project_layer, subtitle_layer,
                       SyntheticVoiceTrack, waveform_layer,
                       world_bounds_for_screen)


def solid(color=(200, 100, 50, 255)):
    return Image.new("RGBA", (100, 100), color)


def test_perspective_scale():
    assert perspective_scale(0, 900) == 1.0
    assert perspective_scale(100, 900) == pytest.approx(0.9)
    # Larger focal length = flatter.
    assert perspective_scale(100, 1800) > perspective_scale(100, 450)


def test_world_bounds_round_trip():
    bounds = world_bounds_for_screen((70, 180, 940, 980), z=100,
                                     focal_length=900,
                                     frame_width=1080, frame_height=1920)
    state = Camera().state_at(0)
    rect = project_layer(bounds[0], bounds[1], 100, bounds[2], bounds[3],
                         1080, 1920, 900, state)
    assert rect.x == pytest.approx(70)
    assert rect.y == pytest.approx(180)
    assert rect.width == pytest.approx(940)
    assert rect.height == pytest.approx(980)


def test_xyz_layer_and_bounds_shorthand():
    layer = Layer(name="a", x=10, y=20, z=40, width=100, height=80,
                  image=solid())
    assert (layer.x, layer.y, layer.z, layer.width, layer.height) == \
        (10, 20, 40, 100, 80)
    shorthand = Layer(name="b", z=40, bounds=(10, 20, 100, 80),
                      image=solid())
    assert (shorthand.x, shorthand.y, shorthand.width) == (10, 20, 100)


def test_orbit_separates_by_depth():
    camera = Camera().orbit(start=0, duration=1, pivot_z=60,
                            separation_px_per_z=2.6, compress=0.22)
    state = camera.state_at(1)
    assert state.orbit == pytest.approx(1.0)
    far = project_layer(70, 180, 100, 940, 980, 1080, 1920, 900, state)
    near = project_layer(90, 220, 10, 900, 1280, 1080, 1920, 900, state)
    # Far layer moves left of its front position, near layer right.
    front = Camera().state_at(0)
    far_front = project_layer(70, 180, 100, 940, 980, 1080, 1920, 900,
                              front)
    near_front = project_layer(90, 220, 10, 900, 1280, 1080, 1920, 900,
                               front)
    assert far.x < far_front.x
    assert near.x > near_front.x
    # Width foreshortened in side view.
    assert far.width < far_front.width * 0.85


def test_orbit_hold_and_return():
    camera = Camera().orbit(start=5.3, duration=1.4, return_to_front=True,
                            hold_duration=1.2, out_duration=0.9)
    assert camera.state_at(7.2).orbit == pytest.approx(1.0)
    assert camera.state_at(8.8).orbit == pytest.approx(0.0)
    assert camera.state_at(5.3).orbit == pytest.approx(0.0)


def test_hitchcock_subject_pinned():
    camera = Camera().hitchcock(start=0, duration=2, subject_z=40,
                                background_scale=2.28,
                                foreground_scale=0.626, depth_curve=0.7)
    state = camera.state_at(2)
    subject = project_layer(180, 760, 40, 720, 520, 1080, 1920, 900,
                            state)
    front = project_layer(180, 760, 40, 720, 520, 1080, 1920, 900,
                          Camera().state_at(0))
    assert subject.width == pytest.approx(front.width)
    assert subject.depth_scale == pytest.approx(1.0)
    background = project_layer(70, 180, 100, 940, 980, 1080, 1920, 900,
                               state)
    assert background.depth_scale == pytest.approx(2.28)
    foreground = project_layer(90, 220, 10, 900, 1280, 1080, 1920, 900,
                               state)
    assert foreground.depth_scale < 1.0


def test_depth_blur_and_rack_focus():
    camera = Camera().depth_blur(start=0, duration=1, focus_z=40,
                                 max_blur_px=8)
    state = camera.state_at(1)
    sharp = project_layer(0, 0, 40, 100, 100, 1080, 1920, 900, state)
    blurred = project_layer(0, 0, 100, 100, 100, 1080, 1920, 900, state)
    assert sharp.blur_px == 0.0
    assert blurred.blur_px == pytest.approx(8.0)


def test_slab_scene_renders_all_moves():
    scene = Scene(width=270, height=480, fps=10, duration=1,
                  focal_length=450, show_blueprint=True,
                  background_gradient=((8, 12, 36), (24, 10, 48)))
    scene.add_layer(Layer(name="bg", x=10, y=20, z=100, width=250,
                          height=300, image=solid((0, 100, 160, 255)),
                          thickness=5, color=(0, 229, 255),
                          panel_opacity=0.6, reveal_at=0.2,
                          show_depth_label=True))
    scene.add_layer(Layer(name="card", x=60, y=180, z=40, width=150,
                          height=110, image=solid(),
                          thickness=8, color=(255, 209, 102),
                          camera_mode="content"))
    segments = [(0.0, 0.8, "hello")]
    scene.add_layer(subtitle_layer(name="sub", segments=segments,
                                   x=0, y=380, width=270, height=50,
                                   font_size=24))
    scene.add_layer(waveform_layer(
        name="wave", audio_track=SyntheticVoiceTrack(segments),
        x=20, y=435, width=230, height=40))
    scene.camera = (Camera()
                    .orbit(start=0, duration=0.5, return_to_front=True,
                           hold_duration=0.2, out_duration=0.3)
                    .hitchcock(start=0.5, duration=0.5, subject_z=40)
                    .rack_focus(start=0, duration=1, from_z=100,
                                to_z=40, max_blur_px=6)
                    .focal(start=0, duration=1, from_focal_length=450,
                           to_focal_length=900))
    assert scene.frame(0.1).size == (270, 480)
    assert scene.frame(0.75).size == (270, 480)
