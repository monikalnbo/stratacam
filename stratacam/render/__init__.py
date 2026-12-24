"""Render domain public contract (frozen v1).

Other domains import ONLY from here: compose_frame, render,
render_scene, ffmpeg_path.
"""
from .compositor import compose_frame
from .encoder import ffmpeg_path, render, render_scene

__all__ = ["compose_frame", "render", "render_scene", "ffmpeg_path"]
