"""VideoClip frame extraction + transition blending/state tests.

The test video is generated with ffmpeg itself (1s red, then 1s
blue, 64x48 @ 10fps), so no binary fixture lives in the repo.
"""
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from stratacam.asset import video as video_module
from stratacam.asset.video import VideoClip, video_layer
from stratacam.render.transitions import (KINDS, Transition,
                                          apply_transition,
                                          layer_transition_state,
                                          transition_progress)


def _ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


@pytest.fixture(scope="module")
def red_blue_video(tmp_path_factory):
    exe = _ffmpeg()
    if not exe:
        pytest.skip("ffmpeg not available")
    out = tmp_path_factory.mktemp("video") / "red_blue.mp4"
    subprocess.run(
        [exe, "-y", "-v", "error",
         "-f", "lavfi", "-i", "color=c=red:s=64x48:r=10:d=1",
         "-f", "lavfi", "-i", "color=c=blue:s=64x48:r=10:d=1",
         "-filter_complex", "[0][1]concat=n=2:v=1:a=0",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)],
        check=True, capture_output=True)
    return out


def _center(frame):
    return frame.getpixel((frame.width // 2, frame.height // 2))


def _is_red(pixel):
    return pixel[0] > 180 and pixel[1] < 80 and pixel[2] < 80


def _is_blue(pixel):
    return pixel[2] > 180 and pixel[0] < 80 and pixel[1] < 80


# -- VideoClip ------------------------------------------------------

def test_video_metadata(red_blue_video):
    clip = VideoClip(red_blue_video)
    assert clip.size == (64, 48)
    assert clip.fps == pytest.approx(10, abs=0.5)
    assert clip.duration == pytest.approx(2.0, abs=0.2)
    assert clip.effective_duration == pytest.approx(2.0, abs=0.2)


def test_frame_at_colors_change_over_time(red_blue_video):
    clip = VideoClip(red_blue_video)
    early = clip.frame_at(0.2)
    late = clip.frame_at(1.5)
    assert early.mode == "RGBA" and early.size == (64, 48)
    assert _is_red(_center(early))
    assert _is_blue(_center(late))
    # Mid-frame times return the frame on screen then, not the next.
    assert _is_red(_center(clip.frame_at(0.95)))
    assert _is_blue(_center(clip.frame_at(1.05)))


def test_start_and_speed(red_blue_video):
    # In-point at 1.0s: scene t=0.2 already shows the blue half.
    assert _is_blue(_center(VideoClip(red_blue_video, start=1.0)
                            .frame_at(0.2)))
    # Double speed: scene t=0.75 is source t=1.5 (blue).
    assert _is_blue(_center(VideoClip(red_blue_video, speed=2.0)
                            .frame_at(0.75)))
    # Half speed: scene t=1.5 is source t=0.75 (still red).
    assert _is_red(_center(VideoClip(red_blue_video, speed=0.5)
                           .frame_at(1.5)))


def test_loop_wraps_and_no_loop_holds_last_frame(red_blue_video):
    looping = VideoClip(red_blue_video, loop=True)
    assert _is_red(_center(looping.frame_at(2.2)))   # wraps to 0.2
    assert _is_blue(_center(looping.frame_at(3.5)))  # wraps to 1.5
    holding = VideoClip(red_blue_video, loop=False)
    assert _is_blue(_center(holding.frame_at(5.0)))  # last frame held
    assert _is_red(_center(holding.frame_at(-1.0)))  # before start


def test_frame_cache_returns_copies(red_blue_video):
    clip = VideoClip(red_blue_video, cache_size=4)
    first = clip.frame_at(0.2)
    first.putpixel((32, 24), (0, 255, 0, 255))  # mutate the copy
    again = clip.frame_at(0.2)
    assert _is_red(_center(again))  # cache not poisoned
    assert len(clip._cache) == 1    # same source frame, one entry
    for t in (0.0, 0.5, 1.0, 1.5, 1.9):
        clip.frame_at(t)
    assert len(clip._cache) <= 4    # LRU bound honoured


def test_unprobeable_file_gives_none_not_crash(tmp_path):
    bogus = tmp_path / "not_a_video.mp4"
    bogus.write_bytes(b"this is not a video")
    clip = VideoClip(bogus)
    assert clip.duration is None
    assert clip.fps is None
    assert clip.size is None
    assert clip.effective_duration is None
    with pytest.raises(RuntimeError):
        clip.frame_at(0.0)


def test_video_clip_validation(tmp_path):
    with pytest.raises(FileNotFoundError):
        VideoClip(tmp_path / "missing.mp4")
    real = tmp_path / "x.mp4"
    real.write_bytes(b"x")
    with pytest.raises(ValueError):
        VideoClip(real, speed=0)
    with pytest.raises(ValueError):
        VideoClip(real, start=-1)


def test_video_layer_passes_clip_to_layer(monkeypatch, red_blue_video):
    # Layer(video=...) is wired up by the compositor integration;
    # here a stand-in Layer records exactly what video_layer passes.
    captured = {}

    class FakeLayer:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(video_module, "Layer", FakeLayer)
    layer = video_layer("clip", red_blue_video, x=10, y=20, z=40,
                        width=320, height=240, start=0.5, speed=2.0,
                        loop=True, opacity=0.8)
    assert isinstance(layer, FakeLayer)
    assert (captured["name"], captured["x"], captured["y"],
            captured["z"], captured["width"], captured["height"]) == \
        ("clip", 10, 20, 40, 320, 240)
    assert captured["opacity"] == 0.8          # Layer kwarg
    clip = captured["video"]                   # VideoClip kwarg split
    assert isinstance(clip, VideoClip)
    assert (clip.start, clip.speed, clip.loop) == (0.5, 2.0, True)
    # A ready clip can be passed directly, but not re-parameterised.
    video_layer("ready", clip)
    assert captured["video"] is clip
    with pytest.raises(ValueError):
        video_layer("bad", clip, speed=2.0)


# -- Transition progress --------------------------------------------

def test_transition_progress_ramp():
    tr = Transition("fade", start=1.0, duration=2.0, easing="linear")
    assert transition_progress(tr, 0.5) == 0.0
    assert transition_progress(tr, 1.0) == 0.0
    assert transition_progress(tr, 1.5) == pytest.approx(0.25)
    assert transition_progress(tr, 3.0) == 1.0
    assert transition_progress(tr, 99.0) == 1.0
    eased = Transition("fade", start=0.0, duration=1.0)  # ease_in_out
    assert transition_progress(eased, 0.5) == pytest.approx(0.5)
    assert transition_progress(eased, 0.25) < 0.25  # slow start
    cut = Transition("fade", start=1.0, duration=0.0)
    assert transition_progress(cut, 0.99) == 0.0
    assert transition_progress(cut, 1.0) == 1.0


def test_transition_validation():
    with pytest.raises(ValueError):
        Transition("spin")
    with pytest.raises(ValueError):
        Transition("fade", direction="diagonal")
    with pytest.raises(ValueError):
        Transition("fade", easing="wobbly")
    with pytest.raises(ValueError):
        Transition("fade", duration=-1)
    with pytest.raises(ValueError):
        apply_transition(Image.new("RGB", (8, 8)), Image.new("RGB", (8, 8)),
                         0.5, kind="spin")


# -- apply_transition ------------------------------------------------

RED = (255, 0, 0, 255)
BLUE = (0, 0, 255, 255)


@pytest.fixture
def frames():
    return (Image.new("RGBA", (64, 48), RED),
            Image.new("RGBA", (64, 48), BLUE))


@pytest.mark.parametrize("kind", KINDS)
def test_apply_transition_endpoints(frames, kind):
    a, b = frames
    assert _center(apply_transition(a, b, 0.0, kind)) == RED
    assert _center(apply_transition(a, b, 1.0, kind)) == BLUE
    # Out-of-range progress clamps to the endpoints.
    assert _center(apply_transition(a, b, -1.0, kind)) == RED
    assert _center(apply_transition(a, b, 2.0, kind)) == BLUE


def test_apply_fade_and_blur_midpoint(frames):
    a, b = frames
    for kind in ("fade", "blur"):
        mid = _center(apply_transition(a, b, 0.5, kind))
        assert mid[0] == pytest.approx(127, abs=2)
        assert mid[2] == pytest.approx(127, abs=2)


def test_apply_blur_softens_edges_at_midpoint():
    edge = Image.new("RGBA", (64, 48), (0, 0, 0, 255))
    for x in range(32, 64):
        for y in range(48):
            edge.putpixel((x, y), (255, 255, 255, 255))
    sharp = apply_transition(edge, edge, 0.0, "blur")
    blurred = apply_transition(edge, edge, 0.5, "blur")
    assert sharp.getpixel((30, 24))[0] == 0
    assert blurred.getpixel((30, 24))[0] > 30  # edge bled leftwards


def test_apply_slide_midpoint(frames):
    a, b = frames
    # Travelling left: B enters from the right, pushing A out left.
    mid = apply_transition(a, b, 0.5, "slide", "left")
    assert mid.getpixel((8, 24)) == RED
    assert mid.getpixel((56, 24)) == BLUE
    mid = apply_transition(a, b, 0.5, "slide", "right")
    assert mid.getpixel((8, 24)) == BLUE
    assert mid.getpixel((56, 24)) == RED
    mid = apply_transition(a, b, 0.5, "slide", "up")
    assert mid.getpixel((32, 6)) == RED
    assert mid.getpixel((32, 42)) == BLUE


def test_apply_wipe_midpoint(frames):
    a, b = frames
    mid = apply_transition(a, b, 0.5, "wipe", "left")
    assert mid.getpixel((8, 24)) == RED    # edge has not reached here
    assert mid.getpixel((56, 24)) == BLUE  # revealed from the right
    mid = apply_transition(a, b, 0.5, "wipe", "down")
    assert mid.getpixel((32, 6)) == BLUE   # revealed from the top
    assert mid.getpixel((32, 42)) == RED


def test_apply_zoom_and_circle_midpoint(frames):
    a, b = frames
    for kind in ("zoom", "circle"):
        mid = apply_transition(a, b, 0.5, kind)
        assert _center(mid) == BLUE
        assert mid.getpixel((2, 2)) == RED  # corners not reached yet


def test_apply_dissolve_midpoint(frames):
    a, b = frames
    mid = apply_transition(a, b, 0.5, "dissolve")
    pixels = np.asarray(mid)
    blue_fraction = (pixels[:, :, 2] == 255).mean()
    assert 0.35 < blue_fraction < 0.65
    # Deterministic: same call, same pattern; more progress only
    # ever turns more pixels blue.
    again = apply_transition(a, b, 0.5, "dissolve")
    assert np.array_equal(np.asarray(mid), np.asarray(again))
    later = np.asarray(apply_transition(a, b, 0.8, "dissolve"))
    assert (later[:, :, 2] == 255).mean() > blue_fraction


def test_apply_transition_does_not_mutate_inputs(frames):
    a, b = frames
    apply_transition(a, b, 0.5, "slide", "left")
    assert _center(a) == RED and _center(b) == BLUE
    # Mismatched sizes: B is resized to A.
    small_b = Image.new("RGBA", (16, 16), BLUE)
    assert apply_transition(a, small_b, 1.0, "fade").size == (64, 48)


# -- layer_transition_state ------------------------------------------

def test_layer_state_fade_entering_and_exiting():
    tr = Transition("fade", start=1.0, duration=2.0, easing="linear")
    before = layer_transition_state(tr, 0.0)
    assert before["alpha"] == 0.0 and before["visible"] is False
    mid = layer_transition_state(tr, 2.0)
    assert mid["alpha"] == pytest.approx(0.5)
    assert mid["offset_x"] == 0.0 and mid["scale"] == 1.0
    assert mid["mask_kind"] is None and mid["mask_progress"] is None
    after = layer_transition_state(tr, 3.0)
    assert after["alpha"] == 1.0 and after["visible"] is True
    # Exiting runs the same ramp backwards.
    assert layer_transition_state(tr, 0.0, entering=False)["alpha"] == 1.0
    assert layer_transition_state(tr, 2.0, entering=False)["alpha"] == \
        pytest.approx(0.5)
    gone = layer_transition_state(tr, 3.0, entering=False)
    assert gone["alpha"] == 0.0 and gone["visible"] is False


def test_layer_state_slide_offsets():
    tr = Transition("slide", start=0.0, duration=1.0, direction="left",
                    easing="linear")
    start = layer_transition_state(tr, 0.0)
    assert start["offset_x"] == pytest.approx(1.0)  # one width right
    assert start["alpha"] == 1.0
    assert layer_transition_state(tr, 0.5)["offset_x"] == \
        pytest.approx(0.5)
    assert layer_transition_state(tr, 1.0)["offset_x"] == 0.0
    # Exiting continues leftwards out of the frame.
    assert layer_transition_state(tr, 0.0, entering=False)["offset_x"] == 0.0
    assert layer_transition_state(tr, 1.0, entering=False)["offset_x"] == \
        pytest.approx(-1.0)
    up = Transition("slide", duration=1.0, direction="up",
                    easing="linear")
    state = layer_transition_state(up, 0.0)
    assert state["offset_y"] == pytest.approx(1.0)  # starts below
    assert state["offset_x"] == 0.0


def test_layer_state_zoom_mask_and_blur():
    zoom = Transition("zoom", duration=1.0, easing="linear")
    assert layer_transition_state(zoom, 0.0)["scale"] == 0.0
    assert layer_transition_state(zoom, 0.25)["scale"] == \
        pytest.approx(0.25)
    assert layer_transition_state(zoom, 1.0)["scale"] == 1.0
    for kind in ("wipe", "circle", "dissolve"):
        tr = Transition(kind, duration=1.0, easing="linear")
        state = layer_transition_state(tr, 0.3)
        assert state["mask_kind"] == kind
        assert state["mask_progress"] == pytest.approx(0.3)
        assert state["alpha"] == 1.0
        exiting = layer_transition_state(tr, 0.3, entering=False)
        assert exiting["mask_progress"] == pytest.approx(0.7)
    blur = Transition("blur", duration=1.0, easing="linear")
    assert layer_transition_state(blur, 0.0)["blur_fraction"] == 0.0
    assert layer_transition_state(blur, 0.5)["blur_fraction"] > 0.0
    assert layer_transition_state(blur, 1.0)["blur_fraction"] == 0.0
    assert layer_transition_state(blur, 0.5)["alpha"] == pytest.approx(0.5)
