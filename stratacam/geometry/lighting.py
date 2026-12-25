"""Per-pixel lighting: ambient + diffuse + specular, many lights.

Directional Light + PointLight (distance falloff), Blinn-Phong
highlight, viewer looking along +z (view direction toward viewer
is (0, 0, -1)). Material.roughness/metalness give a PBR-style
approximation (Three.js MeshStandardMaterial parameter semantics,
not an energy-conserving BSDF): roughness spreads and dims the
highlight, metalness tints it with the base colour and suppresses
diffuse. No reflection, refraction or environment lighting.
"""
import numpy as np

from ..shared import parse_color
from .contracts import PointLight


def _as_light_list(light):
    if light is None:
        from .contracts import Light
        return [Light()]
    if isinstance(light, (list, tuple)):
        return list(light)
    return [light]


def shade_pixels(base_rgb, normals, points, material, lights):
    """Shade an array of pixels. Returns float RGB array 0..255.

    base_rgb: (N, 3) float base colours (texture already sampled).
    normals: (N, 3) unit normals in camera space (toward viewer
        z < 0).
    points: (N, 3) camera-space positions (for point lights);
        may be None when no point lights are present.
    material: Material. lights: Light/PointLight or a list.
    """
    base = np.asarray(base_rgb, dtype=np.float64)
    normal = np.asarray(normals, dtype=np.float64)
    light_list = _as_light_list(lights)
    ambient = max((light.ambient_intensity for light in light_list),
                  default=0.0)
    # PBR-style approximation parameters.
    roughness = material.roughness
    metalness = material.metalness
    exponent = max(1.0, material.shininess
                   * (1.0 - roughness) ** 2 * 4.0)
    specular_strength = material.specular * (1.0 - 0.7 * roughness)
    diffuse_strength = material.diffuse * (1.0 - 0.85 * metalness)

    result = base * ambient
    for light in light_list:
        light_rgb = np.array(parse_color(light.color)[:3],
                             dtype=np.float64) / 255.0
        if isinstance(light, PointLight):
            if points is None:
                raise ValueError(
                    "PointLight shading needs pixel positions")
            to_light_vec = np.asarray(light.position,
                                      dtype=np.float64) \
                - np.asarray(points, dtype=np.float64)
            distance = np.sqrt(np.einsum(
                "ij,ij->i", to_light_vec, to_light_vec))
            distance = np.maximum(distance, 1e-6)
            to_light = to_light_vec / distance[:, None]
            falloff = 1.0 / (1.0 + (distance / light.range) ** 2)
        else:
            direction = np.asarray(light.direction_to_light,
                                   dtype=np.float64)
            direction = direction / np.linalg.norm(direction)
            to_light = np.broadcast_to(direction, normal.shape)
            falloff = np.ones(len(normal))
        diffuse_amount = np.maximum(
            0.0, np.einsum("ij,ij->i", normal, to_light))
        half = to_light + np.array([0.0, 0.0, -1.0])
        half_len = np.sqrt(np.einsum(
            "ij,ij->i", half, half))[:, None]
        half = half / np.maximum(half_len, 1e-9)
        specular_amount = np.maximum(
            0.0, np.einsum("ij,ij->i", normal, half)) ** exponent
        strength = light.intensity * falloff
        diffuse = diffuse_strength * diffuse_amount * strength
        specular = specular_strength * specular_amount * strength
        # Dielectric highlight is white; metal tints it by base.
        spec_tint = (1.0 - metalness) + metalness * (base / 255.0)
        result = result \
            + base * diffuse[:, None] * light_rgb[None, :] \
            + 255.0 * specular[:, None] * spec_tint \
            * light_rgb[None, :]
    return np.clip(result, 0.0, 255.0)


def shade_color(base_color, normal, material, light, point=None):
    """Shaded (r, g, b, a) for one face/pixel.

    base_color: face/material colour (r, g, b) / "#RRGGBB".
    normal: unit normal in CAMERA space (toward viewer z<0).
    material: Material. light: Light, PointLight, or a list.
    point: camera-space position, required with PointLight.
    """
    red, green, blue, alpha = parse_color(base_color)
    points = None if point is None else [point]
    shaded = shade_pixels([(red, green, blue)], [normal], points,
                          material, light)[0]
    opacity = material.opacity
    return (int(shaded[0]), int(shaded[1]), int(shaded[2]),
            int(max(0.0, min(255.0, alpha * opacity))))
