"""Asset domain interface contract (frozen v1).

Other domains depend ONLY on names exported from ``stratacam.asset``.

Contract summary:
- ``Layer``: one picture/text slab at a 3D position (x, y, z).
- ``Scene``: aggregate root: frame size, layers, camera, focal length.
- ``DrawContext``: what a layer draw callback may inspect.
- Draw callback signature: ``draw(time_seconds, width, height)`` or
  ``draw(time_seconds, width, height, context)`` returning a PIL
  Image (RGBA, width x height).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class DrawContext:
    """Context handed to draw callbacks that ask for it (4th argument).

    time_seconds: current time.
    camera: camera.CameraState at this time (orbit/hitchcock/pan...).
    depth_scale: hitchcock scale for this layer's depth.
    layer_name / layer_z: which layer is being drawn.
    frame_width / frame_height: full frame size in pixels.
    """

    time_seconds: float
    camera: object
    depth_scale: float
    layer_name: str
    layer_z: float
    frame_width: int
    frame_height: int
