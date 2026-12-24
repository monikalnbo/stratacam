"""Camera domain public contract (frozen v1).

Other domains import ONLY from here: Camera, CameraState,
ProjectedRect, project_layer, perspective_scale,
world_bounds_for_screen, hitchcock_depth_scale, blur_for_depth.
"""
from .contracts import CameraState, ProjectedRect
from .moves import Camera
from .projection import (blur_for_depth, hitchcock_depth_scale,
                         parallax_factor, perspective_scale,
                         project_layer, world_bounds_for_screen)

__all__ = [
    "Camera", "CameraState", "ProjectedRect", "project_layer",
    "perspective_scale", "world_bounds_for_screen",
    "hitchcock_depth_scale", "blur_for_depth", "parallax_factor",
]
