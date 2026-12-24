"""stratacam: layered video / camera engine, Python first version."""
from . import render
from .render import render_video, frame, camera, Region, REGIONS

__version__ = "0.1.0"
__all__ = ["render", "render_video", "frame", "camera", "Region", "REGIONS"]
