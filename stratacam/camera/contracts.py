"""Camera domain interface contract (frozen v1).

Other domains may depend ONLY on the names exported from
``stratacam.camera`` (this contract). They must not import camera
internals. Changing a field here is a breaking change.

Contract summary:
- ``CameraState``: what the camera is doing at one instant.
- ``ProjectedRect``: where a layer lands on screen after projection.
- Depth convention everywhere: larger ``z`` = farther away.
  Typical values: text/foreground z=0, subject z=40, background z=100.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class CameraState:
    """Camera state at one instant. Produced by Camera.state_at(t).

    scale: overall zoom (1.0 = no zoom).
    pan_x / pan_y: view shift in pixels. Near layers shift more.
    orbit: 0 = front view, 1 = full side-oblique view.
    orbit_angle_degrees: side-oblique yaw angle at orbit=1.
    orbit_pivot_z: depth that stays in place while orbiting.
    orbit_separation_px_per_z: sideways pixels per unit of z from pivot.
    orbit_compress: width shrink at orbit=1 (0.22 = 22% narrower).
    orbit_height_compress: height shrink at orbit=1.
    orbit_vertical_px_per_z: vertical shear pixels per unit of z.
    orbit_pitch_degrees: pitch angle at orbit=1. Geometry layers
        truly rotate by orbit_angle_degrees yaw + this pitch, so
        side AND top faces appear. Flat slabs ignore pitch.
    hitchcock: 0 = off, 1 = full dolly-zoom distortion.
    hitchcock_subject_z: depth pinned to constant screen size.
    hitchcock_background_scale: content/layer scale far behind subject.
    hitchcock_foreground_scale: content/layer scale in front of subject.
    hitchcock_depth_curve: exponent shaping scale vs depth distance.
    hitchcock_scale_by_z: exact per-depth scales as a tuple of
        (z, from_scale, to_scale), or None for the curve model.
        from_scale applies before the move starts, to_scale at full
        effect; depths between listed z values interpolate.
    focal_length: perspective focal length in pixels, or None to use
        the scene default. Larger = flatter (less perspective).
    focus_z: depth that stays sharp, or None for no depth blur.
    max_blur_px: blur radius for layers far from focus_z.
    """

    scale: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    orbit: float = 0.0
    orbit_angle_degrees: float = 38.0
    orbit_pivot_z: float = 60.0
    orbit_separation_px_per_z: float = 2.6
    orbit_compress: float = 0.22
    orbit_height_compress: float = 0.06
    orbit_vertical_px_per_z: float = 0.35
    orbit_pitch_degrees: float = 20.0
    hitchcock: float = 0.0
    hitchcock_subject_z: float = 40.0
    hitchcock_background_scale: float = 2.0
    hitchcock_foreground_scale: float = 0.7
    hitchcock_depth_curve: float = 1.0
    hitchcock_scale_by_z: tuple = None
    focal_length: float = None
    focus_z: float = None
    max_blur_px: float = 0.0


@dataclass(frozen=True)
class ProjectedRect:
    """Screen placement of one layer after perspective + camera moves.

    x / y: top-left corner on screen, pixels.
    width / height: size on screen, pixels.
    depth_scale: hitchcock scale for this depth (1.0 = unchanged).
    perspective_scale: focal/(focal+z) for this depth.
    blur_px: depth-of-field blur radius for this layer.
    """

    x: float
    y: float
    width: float
    height: float
    depth_scale: float = 1.0
    perspective_scale: float = 1.0
    blur_px: float = 0.0
