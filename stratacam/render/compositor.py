"""Compositor: Scene + time -> one frame (render domain).

Order: background, world layers far-to-near as thick slabs,
blueprint outlines, then screen-space typography on top.
"""
import numpy as np
from PIL import Image, ImageFilter

from ..asset import DrawContext
from ..camera import parallax_factor, project_layer
from ..shared import parse_color
from .blueprint import draw_blueprint
from .geometry_draw import draw_geometry
from .postprocess import apply_post_process
from .slab import draw_slab

_gradient_cache = {}


def _background_image(scene):
    if scene.background_gradient:
        key = (scene.width, scene.height, scene.background_gradient)
        if key not in _gradient_cache:
            top = np.array(parse_color(scene.background_gradient[0])[:3],
                           float)
            bottom = np.array(
                parse_color(scene.background_gradient[1])[:3], float)
            blend = np.linspace(0, 1, scene.height)[:, None, None]
            pixels = (top * (1 - blend) + bottom * blend) \
                .repeat(scene.width, axis=1).astype("uint8")
            _gradient_cache[key] = Image.fromarray(pixels).convert("RGBA")
        return _gradient_cache[key].copy()
    return Image.new("RGBA", (scene.width, scene.height),
                     parse_color(scene.background))


def _content_for_layer(scene, layer, time_seconds, state, rect):
    """Layer picture sized to rect, honouring camera_mode.

    camera_mode="content": slab rect is fixed; the picture inside is
    scaled by hitchcock depth_scale and shifted by pan, center-cropped
    to the slab (PSD region window).
    camera_mode="layer": picture fills the (already transformed) rect.
    """
    width, height = layer.size_in(scene.width, scene.height)
    context = DrawContext(
        time_seconds=time_seconds, camera=state,
        depth_scale=rect.depth_scale, layer_name=layer.name,
        layer_z=layer.z, frame_width=scene.width,
        frame_height=scene.height)
    if layer.camera_mode == "content" and not layer.screen_space:
        content = layer.content_at(time_seconds, width, height, context)
        if not layer.apply_camera_to_content:
            return content.resize(
                (max(1, round(rect.width)), max(1, round(rect.height))),
                Image.BILINEAR)
        scale = rect.depth_scale
        parallax = parallax_factor(layer.z, layer.pan_factor)
        # Pan is in screen pixels; content is in world pixels, which
        # shrink by perspective_scale when placed on screen.
        shift_x = state.pan_x * parallax / rect.perspective_scale
        shift_y = state.pan_y * parallax / rect.perspective_scale
        if scale != 1.0 or shift_x or shift_y:
            center_x, center_y = layer.content_center or (
                width / 2, height / 2)
            scaled = content.resize(
                (max(1, round(width * scale)),
                 max(1, round(height * scale))), Image.BILINEAR) \
                if scale != 1.0 else content
            canvas = Image.new("RGBA", (round(width), round(height)),
                               (0, 0, 0, 0))
            canvas.alpha_composite(
                scaled,
                (round(center_x - center_x * scale + shift_x),
                 round(center_y - center_y * scale + shift_y)))
            content = canvas
        return content.resize(
            (max(1, round(rect.width)), max(1, round(rect.height))),
            Image.BILINEAR)
    return layer.content_at(time_seconds, rect.width, rect.height,
                            context)


def compose_frame(scene, time_seconds):
    """Render one frame of scene at time_seconds. Returns PIL RGB."""
    frame_image = _background_image(scene)
    state = scene.camera.state_at(time_seconds)
    world_layers = [layer for layer in scene.layers
                    if not layer.screen_space]
    screen_layers = [layer for layer in scene.layers
                     if layer.screen_space]
    def effective_z(layer):
        return layer.geometry.z if layer.geometry is not None \
            else layer.z

    # One depth buffer shared by all geometry layers this frame:
    # intersecting solids interleave per pixel, not per layer.
    depth_buffer = np.full((scene.height, scene.width), -np.inf,
                           dtype=np.float64)
    for layer in sorted(world_layers, key=lambda item: -effective_z(item)):
        alpha = layer.reveal_alpha(time_seconds) * layer.opacity
        if alpha <= 0:
            continue
        if layer.geometry is not None:
            draw_geometry(frame_image, scene, layer, state,
                          time_seconds, alpha,
                          depth_buffer=depth_buffer)
            continue
        width, height = layer.size_in(scene.width, scene.height)
        rect = project_layer(
            layer.x, layer.y, layer.z, width, height,
            scene.width, scene.height, scene.focal_length, state,
            apply_hitchcock_to_rect=layer.camera_mode == "layer",
            apply_pan_to_rect=layer.camera_mode == "layer",
            pan_factor=layer.pan_factor)
        content = _content_for_layer(scene, layer, time_seconds, state,
                                     rect)
        if rect.blur_px >= 0.5:
            content = content.filter(ImageFilter.GaussianBlur(rect.blur_px))
        if layer.thickness > 0 or layer.panel_opacity > 0:
            draw_slab(frame_image, layer, content, rect, state, alpha)
        else:
            if alpha < 0.999:
                channel = content.getchannel("A").point(
                    lambda value: int(value * alpha))
                content.putalpha(channel)
            frame_image.alpha_composite(
                content, (round(rect.x), round(rect.y)))
    if scene.show_blueprint:
        draw_blueprint(frame_image, scene, time_seconds, state)
    for layer in sorted(screen_layers, key=lambda item: -item.z):
        alpha = layer.reveal_alpha(time_seconds) * layer.opacity
        if alpha <= 0:
            continue
        width, height = layer.size_in(scene.width, scene.height)
        content = layer.content_at(
            time_seconds, width, height,
            DrawContext(time_seconds=time_seconds, camera=state,
                        depth_scale=1.0, layer_name=layer.name,
                        layer_z=layer.z, frame_width=scene.width,
                        frame_height=scene.height))
        if alpha < 0.999:
            channel = content.getchannel("A").point(
                lambda value: int(value * alpha))
            content.putalpha(channel)
        frame_image.alpha_composite(content,
                                    (round(layer.x), round(layer.y)))
    frame = frame_image.convert("RGB")
    if getattr(scene, "post_process", None):
        frame = apply_post_process(frame, scene.post_process)
    return frame
