"""Render domain public contract (v3, 0.7.0).

Other domains import ONLY from here: compose_frame, render,
render_scene, ffmpeg_path, BloomPass, ColorGradePass,
VignettePass, apply_post_process, Transition, apply_transition,
transition_progress, layer_transition_state, fast_gaussian_blur,
blur_region.
"""
from .compositor import compose_frame
from .encoder import ffmpeg_path, render, render_scene
from .fastblur import blur_region, fast_gaussian_blur
from .postprocess import (BloomPass, ColorGradePass, VignettePass,
                          apply_post_process)
from .transitions import (Transition, apply_transition,
                          layer_transition_state,
                          transition_progress)

__all__ = ["compose_frame", "render", "render_scene", "ffmpeg_path",
           "BloomPass", "ColorGradePass", "VignettePass",
           "apply_post_process", "Transition", "apply_transition",
           "transition_progress", "layer_transition_state",
           "fast_gaussian_blur", "blur_region"]
