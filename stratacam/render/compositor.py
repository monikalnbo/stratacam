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
from .fastblur import fast_gaussian_blur
from .geometry_draw import build_shadow_maps, draw_geometry
from .postprocess import apply_post_process
from .slab import draw_slab
from .transitions import apply_transition, layer_transition_state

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


def _layer_transition(layer, time_seconds):
    """Combined in/out transition state, or None."""
    states = []
    if getattr(layer, "transition_in", None) is not None:
        states.append(layer_transition_state(
            layer.transition_in, time_seconds, entering=True))
    if getattr(layer, "transition_out", None) is not None:
        states.append(layer_transition_state(
            layer.transition_out, time_seconds, entering=False))
    if not states:
        return None
    combined = dict(states[0])
    for state in states[1:]:
        combined["visible"] = combined["visible"] and state["visible"]
        combined["alpha"] *= state["alpha"]
        combined["offset_x"] += state["offset_x"]
        combined["offset_y"] += state["offset_y"]
        combined["scale"] *= state["scale"]
        combined["blur_fraction"] = max(combined["blur_fraction"],
                                        state["blur_fraction"])
        if state["mask_kind"] is not None:
            combined["mask_kind"] = state["mask_kind"]
            combined["mask_progress"] = state["mask_progress"]
            combined["kind"] = state["kind"]
            combined["direction"] = state["direction"]
    return combined


def _apply_layer_transition(content, state):
    """Mask/blur/scale a layer picture per transition state."""
    if state is None:
        return content
    if state["mask_kind"] is not None:
        transparent = Image.new("RGBA", content.size, (0, 0, 0, 0))
        content = apply_transition(
            transparent, content, state["mask_progress"],
            kind=state["mask_kind"], direction=state["direction"])
    if state["blur_fraction"] > 0:
        radius = state["blur_fraction"] * min(content.size)
        if radius >= 0.5:
            content = fast_gaussian_blur(content, radius)
    if state["scale"] != 1.0:
        scale = max(state["scale"], 0.001)
        resized = content.resize(
            (max(1, round(content.width * scale)),
             max(1, round(content.height * scale))), Image.LANCZOS)
        canvas = Image.new("RGBA", content.size, (0, 0, 0, 0))
        canvas.alpha_composite(
            resized, ((content.width - resized.width) // 2,
                      (content.height - resized.height) // 2))
        content = canvas
    return content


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
    ss = int(getattr(scene, "antialias", 1) or 1)
    depth_buffer = np.full((scene.height * ss, scene.width * ss),
                           -np.inf, dtype=np.float64)
    shadow_maps = build_shadow_maps(scene, state, time_seconds)
    for layer in sorted(world_layers, key=lambda item: -effective_z(item)):
        alpha = layer.reveal_alpha(time_seconds) * layer.opacity
        transition = _layer_transition(layer, time_seconds)
        if transition is not None:
            if not transition["visible"] or transition["scale"] <= 0:
                continue
            alpha *= transition["alpha"]
        if alpha <= 0:
            continue
        if layer.geometry is not None:
            root = layer.geometry
            saved = (root.x, root.y, root.scale)
            if transition is not None:
                root.x += transition["offset_x"] * scene.width
                root.y += transition["offset_y"] * scene.height
                root.scale *= transition["scale"]
            try:
                draw_geometry(frame_image, scene, layer, state,
                              time_seconds, alpha,
                              depth_buffer=depth_buffer,
                              shadow_maps=shadow_maps)
            finally:
                root.x, root.y, root.scale = saved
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
        content = _apply_layer_transition(content, transition)
        if transition is not None and (transition["offset_x"]
                                       or transition["offset_y"]):
            import dataclasses
            rect = dataclasses.replace(
                rect,
                x=rect.x + transition["offset_x"] * rect.width,
                y=rect.y + transition["offset_y"] * rect.height)
        if rect.blur_px >= 0.5:
            content = fast_gaussian_blur(content, rect.blur_px)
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
        transition = _layer_transition(layer, time_seconds)
        if transition is not None:
            if not transition["visible"] or transition["scale"] <= 0:
                continue
            alpha *= transition["alpha"]
        if alpha <= 0:
            continue
        width, height = layer.size_in(scene.width, scene.height)
        content = layer.content_at(
            time_seconds, width, height,
            DrawContext(time_seconds=time_seconds, camera=state,
                        depth_scale=1.0, layer_name=layer.name,
                        layer_z=layer.z, frame_width=scene.width,
                        frame_height=scene.height))
        content = _apply_layer_transition(content, transition)
        if alpha < 0.999:
            channel = content.getchannel("A").point(
                lambda value: int(value * alpha))
            content.putalpha(channel)
        offset_x = offset_y = 0
        if transition is not None:
            offset_x = transition["offset_x"] * width
            offset_y = transition["offset_y"] * height
        frame_image.alpha_composite(
            content, (round(layer.x + offset_x),
                      round(layer.y + offset_y)))
    frame = frame_image.convert("RGB")
    if getattr(scene, "post_process", None):
        frame = apply_post_process(frame, scene.post_process)
    return frame
