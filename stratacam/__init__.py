"""stratacam: PSD-like layered video / camera engine.

DDD layout -- six domains, each with a frozen interface contract in
its ``contracts.py``; domains communicate only through each other's
public ``__init__`` exports:

- ``stratacam.asset``: Layer (x, y, z slabs) and Scene.
- ``stratacam.camera``: Camera moves + perspective projection.
- ``stratacam.typography``: text / karaoke subtitle / waveform layers.
- ``stratacam.audio``: tracks, subtitle segments, synthetic
  pad music / sound effects / mixing (numpy), optional edge-tts voice.
- ``stratacam.geometry``: Box/Cube/Sphere/Plane/Prism/Cylinder
  solids, textured/PBR-style materials, directional + point
  lights, flat/smooth shading, keyframe animation, scene-graph
  hierarchy, instancing, OBJ/glTF importers.
- ``stratacam.render``: compositor (thick slabs, per-pixel
  geometry rasterisation with depth buffer, blueprint),
  post-process passes (bloom/grade/vignette) + encoder.
- ``stratacam.shared``: shared kernel (easing/color helpers only).
- ``stratacam.legacy_v6``: original hardcoded v6 sample, kept working.

Build your own video::

    from stratacam import Scene, Layer, Camera, text_layer, render

    scene = Scene(width=540, height=960, fps=30, duration=6)
    scene.add_layer(Layer(name="background", x=0, y=0, z=100,
                          width=540, height=960, image="bg.png"))
    scene.add_layer(Layer(name="card", x=70, y=330, z=40,
                          width=400, height=300, image="card.png",
                          thickness=14))
    scene.add_layer(text_layer(name="title", text="Hello",
                               x=40, y=80, width=460, height=90,
                               font_size=56))
    scene.camera = Camera().push(start=0, duration=2, to_scale=1.15)
    render(scene, "out.mp4")

Depth convention: larger z = farther away.
"""
from .asset import DrawContext, Layer, Scene, VideoClip, video_layer
from .audio import (AudioBuffer, AudioTrack, BufferAudioTrack,
                    SilentAudioTrack, SubtitleSegment,
                    SyntheticVoiceTrack, WavAudioTrack, click, ding,
                    duck_under_voice, mix_audio, normalize_loudness,
                    pad_music, pop, riser, synthesize_voice, whoosh)
from .camera import (Camera, CameraState, ProjectedRect,
                     parallax_factor, perspective_scale,
                     project_layer, world_bounds_for_screen)
from .geometry import (AmbientLight, AnimationClip, Box, Cube,
                       Cylinder, Face, Geometry, InstanceTransform,
                       InstancedGeometry, Keyframe, Light, Material,
                       Mesh, MeshGeometry, Plane, PointLight, Prism,
                       Sphere, SpotLight, face_normal, load_fbx,
                       load_glb, load_gltf, load_obj, rotate_point,
                       shade_color, shade_pixels, transform_normals,
                       transform_vertices, vertex_normals)
from .legacy_v6 import REGIONS, Region, camera, frame, render_video
from .render import (BloomPass, ColorGradePass, Transition,
                     VignettePass, apply_post_process,
                     apply_transition, blur_region, compose_frame,
                     fast_gaussian_blur, layer_transition_state,
                     render, render_scene, transition_progress)
from .typography import get_font, subtitle_layer, text_layer, waveform_layer

__version__ = "0.7.0"
__all__ = [
    # asset
    "Scene", "Layer", "DrawContext", "VideoClip", "video_layer",
    # camera
    "Camera", "CameraState", "ProjectedRect", "project_layer",
    "perspective_scale", "world_bounds_for_screen", "parallax_factor",
    # typography
    "text_layer", "subtitle_layer", "waveform_layer", "get_font",
    # audio
    "AudioTrack", "SubtitleSegment", "WavAudioTrack",
    "SilentAudioTrack", "SyntheticVoiceTrack", "BufferAudioTrack",
    "AudioBuffer", "pad_music", "whoosh", "click", "pop", "riser",
    "ding", "mix_audio", "duck_under_voice", "normalize_loudness",
    "synthesize_voice",
    # geometry
    "Geometry", "Box", "Cube", "Sphere", "Plane", "Prism",
    "Cylinder", "MeshGeometry", "InstancedGeometry", "Mesh",
    "Face", "Material", "Light", "PointLight", "SpotLight",
    "AmbientLight", "Keyframe",
    "AnimationClip", "InstanceTransform", "load_obj", "load_gltf",
    "load_glb", "load_fbx", "transform_vertices", "transform_normals",
    "vertex_normals", "rotate_point", "face_normal", "shade_color",
    "shade_pixels",
    # render
    "render", "render_scene", "compose_frame", "BloomPass",
    "ColorGradePass", "VignettePass", "apply_post_process",
    "Transition", "apply_transition", "transition_progress",
    "layer_transition_state", "fast_gaussian_blur", "blur_region",
    # legacy v6 sample
    "render_video", "frame", "camera", "Region", "REGIONS",
]
