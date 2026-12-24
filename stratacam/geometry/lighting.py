"""Flat per-face lighting: ambient + diffuse + specular.

One directional light, Blinn-Phong highlight, viewer looking
along +z (view direction toward viewer is (0, 0, -1)). No
reflection, refraction, shadows-as-lighting or per-pixel shading:
each face gets ONE colour.
"""
import math

from ..shared import clamp, parse_color


def _normalised(vector):
    length = math.sqrt(sum(component * component
                           for component in vector))
    if length == 0:
        return (0.0, 0.0, 0.0)
    return tuple(component / length for component in vector)


def shade_color(base_color, normal, material, light):
    """Shaded (r, g, b, a) for one face.

    base_color: face/material colour (r, g, b) / "#RRGGBB".
    normal: unit face normal in CAMERA space (toward viewer z<0).
    material: Material (diffuse/specular/shininess/opacity).
    light: Light (direction_to_light/intensity/ambient/color).
    """
    red, green, blue, alpha = parse_color(base_color)
    light_red, light_green, light_blue, _ = parse_color(light.color)
    to_light = _normalised(light.direction_to_light)
    diffuse_amount = max(0.0, sum(
        n * l for n, l in zip(normal, to_light)))
    # Blinn-Phong: half-vector between light and view directions.
    half = _normalised((to_light[0], to_light[1],
                        to_light[2] - 1.0))
    specular_amount = max(0.0, sum(
        n * h for n, h in zip(normal, half))) ** material.shininess
    ambient = light.ambient_intensity
    diffuse = material.diffuse * diffuse_amount * light.intensity
    specular = material.specular * specular_amount * light.intensity

    def channel(base, light_channel):
        value = base * (ambient + diffuse) \
            * (light_channel / 255.0) \
            + 255.0 * specular * (light_channel / 255.0)
        return int(clamp(value, 0.0, 255.0))

    return (channel(red, light_red), channel(green, light_green),
            channel(blue, light_blue),
            int(clamp(alpha * material.opacity, 0.0, 255.0)))
