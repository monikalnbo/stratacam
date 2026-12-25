"""Thick-slab compositing for one layer (render domain internal).

Ported from the v6 sample: drop shadow whose offset grows with
nearness, extruded right/bottom side faces with layered stripes,
edge highlight, tinted rounded panel, depth tag in side view.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..shared import parse_color
from ..typography import get_font
from .fastblur import fast_gaussian_blur

_shadow_cache = {}


def _fade_alpha(picture, alpha):
    if alpha >= 0.999:
        return picture
    channel = picture.getchannel("A").point(lambda v: int(v * alpha))
    picture.putalpha(channel)
    return picture


def _rounded_mask(width, height, radius):
    mask = Image.new("L", (width, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, width, height], radius=radius, fill=255)
    return mask


def draw_slab(frame_image, layer, content, rect, state, alpha):
    """Composite one layer as a thick slab onto frame_image.

    layer: asset.Layer. content: RGBA picture sized to rect.
    rect: camera.ProjectedRect. state: camera.CameraState.
    alpha: reveal fade 0..1.
    """
    frame_width, frame_height = frame_image.size
    x, y = round(rect.x), round(rect.y)
    width, height = max(1, round(rect.width)), max(1, round(rect.height))
    color = parse_color(layer.color)[:3]
    orbit = state.orbit

    # Thickness: base slab + much thicker read from the side.
    thickness = 0.0
    if layer.thickness > 0:
        thickness = layer.thickness + 46.0 * orbit * frame_width / 1080
    extrude_x = round(thickness)
    extrude_y = round(thickness * 0.58)

    # Drop shadow, offset grows with nearness and side view.
    if layer.shadow and (thickness > 0 or layer.panel_opacity > 0):
        offset = round(26 + (100 - layer.z) * 0.35 + 30 * orbit)
        pad = 70
        cache_key = (width, height, layer.corner_radius,
                     round(alpha, 2))
        shadow = _shadow_cache.get(cache_key)
        if shadow is None:
            shadow = Image.new(
                "RGBA", (width + pad * 2, height + pad * 2),
                (0, 0, 0, 0))
            ImageDraw.Draw(shadow).rounded_rectangle(
                [pad, pad, pad + width, pad + height],
                radius=layer.corner_radius,
                fill=(0, 0, 0, int(125 * alpha)))
            shadow = fast_gaussian_blur(shadow, 22)
            if len(_shadow_cache) > 64:
                _shadow_cache.clear()
            _shadow_cache[cache_key] = shadow
        frame_image.alpha_composite(
            shadow, (x + offset - pad, y + offset + 18 - pad))

    # Extruded side faces (right + bottom), darker tint of layer color.
    if thickness > 0:
        overlay = Image.new("RGBA", (frame_width, frame_height),
                            (0, 0, 0, 0))
        pen = ImageDraw.Draw(overlay)
        right_color = tuple(int(c * 0.42) for c in color) \
            + (int(225 * alpha),)
        bottom_color = tuple(int(c * 0.26) for c in color) \
            + (int(225 * alpha),)
        pen.polygon(
            [(x + width - 6, y + 14), (x + width + extrude_x,
                                       y + 14 + extrude_y),
             (x + width + extrude_x, y + height + extrude_y),
             (x + width - 6, y + height)], fill=right_color)
        pen.polygon(
            [(x + 14, y + height - 6), (x + width, y + height - 6),
             (x + width + extrude_x, y + height + extrude_y),
             (x + 14 + extrude_x, y + height + extrude_y)],
            fill=bottom_color)
        for index in range(1, 5):  # stripes across extrusion = thickness
            fraction = index / 5
            pen.line(
                [(x + width - 6 + extrude_x * fraction,
                  y + 14 + extrude_y * fraction),
                 (x + width - 6 + extrude_x * fraction,
                  y + height + extrude_y * fraction)],
                fill=(255, 255, 255, int(70 * alpha)), width=2)
            pen.line(
                [(x + 14 + extrude_x * fraction,
                  y + height - 6 + extrude_y * fraction),
                 (x + width + extrude_x * fraction,
                  y + height - 6 + extrude_y * fraction)],
                fill=(255, 255, 255, int(50 * alpha)), width=2)
        frame_image.alpha_composite(overlay)

    # Front face: tinted panel + content, rounded corners.
    panel = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    if layer.panel_opacity > 0:
        tint = tuple(int(c * 0.16) for c in color)
        panel = Image.new(
            "RGBA", (width, height),
            tint + (round(255 * layer.panel_opacity),))
    if content.size != (width, height):
        content = content.resize((width, height), Image.BILINEAR)
    panel.alpha_composite(content)
    if layer.corner_radius > 0 and (thickness > 0
                                    or layer.panel_opacity > 0):
        mask = _rounded_mask(width, height, layer.corner_radius)
        combined = np.minimum(np.array(panel.getchannel("A")),
                              np.array(mask)).astype("uint8")
        panel.putalpha(Image.fromarray(combined))
    frame_image.alpha_composite(_fade_alpha(panel, alpha), (x, y))

    # Edge highlight: front rim + outer extruded rim.
    if thickness > 0:
        pen = ImageDraw.Draw(frame_image)
        highlight = color + (int(235 * alpha),)
        pen.rounded_rectangle([x, y, x + width, y + height],
                              radius=layer.corner_radius,
                              outline=highlight, width=4)
        pen.line([(x + width, y + 14),
                  (x + width + extrude_x, y + 14 + extrude_y)],
                 fill=(255, 255, 255, int(230 * alpha)), width=4)
        pen.line([(x + width + extrude_x, y + 14 + extrude_y),
                  (x + width + extrude_x, y + height + extrude_y)],
                 fill=highlight, width=4)
        pen.line([(x + 14, y + height),
                  (x + 14 + extrude_x, y + height + extrude_y)],
                 fill=(255, 255, 255, int(200 * alpha)), width=3)
        pen.line([(x + 14 + extrude_x, y + height + extrude_y),
                  (x + width + extrude_x, y + height + extrude_y)],
                 fill=highlight, width=3)

    # Depth tag while separated in side view.
    if layer.show_depth_label and orbit > 0.35:
        pen = ImageDraw.Draw(frame_image)
        label = f"{layer.name}  z={int(layer.z)}"
        typeface = get_font(34)
        text_width = pen.textbbox((0, 0), label, font=typeface)[2]
        label_x, label_y = x + 18, y + 16
        pen.rounded_rectangle(
            [label_x - 12, label_y, label_x + text_width + 12,
             label_y + 58], radius=12,
            fill=(0, 0, 0, int(175 * alpha * orbit)))
        pen.text((label_x, label_y + 10), label, font=typeface,
                 fill=color + (int(255 * alpha * orbit),))
