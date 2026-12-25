"""Render domain public contract (v2, 0.6.0).

Other domains import ONLY from here: compose_frame, render,
render_scene, ffmpeg_path, BloomPass, ColorGradePass,
VignettePass, apply_post_process.
"""
from .compositor import compose_frame
from .encoder import ffmpeg_path, render, render_scene
from .postprocess import (BloomPass, ColorGradePass, VignettePass,
                          apply_post_process)

__all__ = ["compose_frame", "render", "render_scene", "ffmpeg_path",
           "BloomPass", "ColorGradePass", "VignettePass",
           "apply_post_process"]
