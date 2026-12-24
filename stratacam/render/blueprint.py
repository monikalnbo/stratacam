"""Blueprint modelling view: region outlines + ownership labels.

Ported from the v6 sample. Outlines fade out as each layer reveals.
"""
from PIL import Image, ImageDraw

from ..camera import project_layer
from ..shared import ease_in_out, parse_color
from ..typography import get_font


def draw_blueprint(frame_image, scene, time_seconds, state):
    """Draw blueprint outlines for blueprint layers onto frame_image."""
    appear = ease_in_out(time_seconds / 0.8)
    overlay = Image.new("RGBA", frame_image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(overlay)
    for layer in scene.layers:
        if not layer.blueprint or layer.screen_space \
                or layer.geometry is not None:
            continue
        alpha = round(230 * (1 - layer.reveal_alpha(time_seconds)))
        if alpha <= 0:
            continue
        width, height = layer.size_in(scene.width, scene.height)
        rect = project_layer(
            layer.x, layer.y, layer.z, width, height,
            scene.width, scene.height, scene.focal_length, state,
            apply_hitchcock_to_rect=layer.camera_mode == "layer",
            apply_pan_to_rect=layer.camera_mode == "layer")
        x, y = rect.x, rect.y
        color = parse_color(layer.color)[:3] + (round(alpha * appear),)
        pen.rounded_rectangle([x, y, x + rect.width, y + rect.height],
                              radius=20, outline=color, width=4)
        tick_x = int(x) + 60
        while tick_x < x + rect.width:
            pen.line([(tick_x, y), (tick_x, y + 26)], fill=color, width=2)
            tick_x += 120
        label = f"{layer.name}  z={int(layer.z)}"
        typeface = get_font(38)
        text_width = pen.textbbox((0, 0), label, font=typeface)[2]
        if layer.blueprint_label_x is not None:
            label_x = layer.blueprint_label_x
        else:
            label_x = min(x + 24, scene.width - text_width - 60)
        label_y = layer.blueprint_label_y \
            if layer.blueprint_label_y is not None else y + 18
        pen.rounded_rectangle(
            [label_x - 14, label_y, label_x + text_width + 14,
             label_y + 66], radius=12,
            fill=(0, 0, 0, round(170 * (1 - layer.reveal_alpha(
                time_seconds)))))
        pen.text((label_x, label_y + 12), label, font=typeface,
                 fill=color)
    frame_image.alpha_composite(overlay)
