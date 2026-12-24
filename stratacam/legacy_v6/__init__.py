"""Original v6 fixed-scene sample, kept working (not the general API).

New work should use Scene/Layer/Camera. This package is the hardcoded
sample the general API was migrated from; examples/replica_v6.py
rebuilds the same scene with the general API.
"""
from .regions import REGIONS, Region
from .render import camera, frame, render_video

__all__ = ["render_video", "frame", "camera", "Region", "REGIONS"]
