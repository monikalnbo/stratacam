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
from .contracts import AmbientLight, PointLight, SpotLight


def _as_light_list(light):
    if light is None:
        from .contracts import Light
        return [Light()]
    if isinstance(light, (list, tuple)):
        return list(light)
    return [light]


def _env_sample(env_array, directions):
    """Sample equirect env (or sky/ground gradient) by direction."""
    dirs = np.asarray(directions, dtype=np.float64)
    lengths = np.maximum(np.linalg.norm(dirs, axis=1, keepdims=True), 1e-9)
    dirs = dirs / lengths
    if env_array is None:
        # Gradient approximation: sky above (y<0), ground below.
        t = np.clip(0.5 - dirs[:, 1] * 0.5, 0, 1)[:, None]
        sky = np.array([170.0, 200.0, 235.0])
        horizon = np.array([235.0, 240.0, 245.0])
        ground = np.array([90.0, 80.0, 70.0])
        upper = horizon * (1 - t) + sky * t
        lower = ground * (1 - t) + horizon * t
        return np.where(dirs[:, 1:2] < 0, upper, lower)
    height, width = env_array.shape[:2]
    u = 0.5 + np.arctan2(dirs[:, 0], -dirs[:, 2]) / (2 * np.pi)
    v = 0.5 - np.arcsin(np.clip(dirs[:, 1], -1, 1)) / np.pi
    x = np.clip(u, 0, 1) * (width - 1)
    y = np.clip(v, 0, 1) * (height - 1)
    x0, y0 = x.astype(int), y.astype(int)
    x1, y1 = np.minimum(x0 + 1, width - 1), np.minimum(y0 + 1, height - 1)
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    top = env_array[y0, x0, :3] * (1 - fx) + env_array[y0, x1, :3] * fx
    bottom = env_array[y1, x0, :3] * (1 - fx) + env_array[y1, x1, :3] * fx
    return top * (1 - fy) + bottom * fy


def shade_pixels(base_rgb, normals, points, material, lights,
                 shadow_factors=None, env_array=None):
    """Shade an array of pixels. Returns float RGB array 0..255.

    base_rgb: (N, 3) float base colours (texture already sampled).
    normals: (N, 3) unit normals in camera space (toward viewer
        z < 0).
    points: (N, 3) camera-space positions (for point lights);
        may be None when no point lights are present.
    material: Material. lights: Light/PointLight/SpotLight/
        AmbientLight or a list.
    shadow_factors: optional (N, n_lights) 0..1 visibility per
        light from shadow maps (1 = lit, 0 = fully shadowed).
    env_array: optional equirect environment RGB(A) float array
        for material reflectivity/refraction; gradient fallback.
    """
    base = np.asarray(base_rgb, dtype=np.float64)
    normal = np.asarray(normals, dtype=np.float64)
    light_list = _as_light_list(lights)
    ambient = max((getattr(light, "ambient_intensity", 0.0)
                   for light in light_list), default=0.0)
    # PBR-style approximation parameters.
    roughness = material.roughness
    metalness = material.metalness
    exponent = max(1.0, material.shininess
                   * (1.0 - roughness) ** 2 * 4.0)
    specular_strength = material.specular * (1.0 - 0.7 * roughness)
    diffuse_strength = material.diffuse * (1.0 - 0.85 * metalness)

    result = base * ambient
    for light_index, light in enumerate(light_list):
        if isinstance(light, AmbientLight):
            if light.sky_color is not None or light.ground_color is not None:
                sky = np.array(parse_color(
                    light.sky_color or light.color)[:3], float) / 255.0
                ground = np.array(parse_color(
                    light.ground_color or light.color)[:3], float) / 255.0
                mix = np.clip(0.5 - normal[:, 1] * 0.5, 0, 1)[:, None]
                tint = ground * (1 - mix) + sky * mix
            else:
                tint = np.array(parse_color(light.color)[:3],
                                float) / 255.0
            result = result + base * light.intensity * tint
            continue
        light_rgb = np.array(parse_color(light.color)[:3],
                             dtype=np.float64) / 255.0
        if isinstance(light, (PointLight, SpotLight)):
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
            if isinstance(light, SpotLight):
                axis = np.asarray(light.target, float) \
                    - np.asarray(light.position, float)
                axis = axis / max(np.linalg.norm(axis), 1e-9)
                cos_angle = np.einsum("ij,j->i", -to_light, axis)
                cos_outer = np.cos(np.radians(light.angle))
                cos_inner = np.cos(np.radians(
                    light.angle * (1.0 - light.penumbra)))
                cone = np.clip((cos_angle - cos_outer)
                               / max(cos_inner - cos_outer, 1e-6),
                               0.0, 1.0)
                falloff = falloff * cone * cone * (3 - 2 * cone)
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
        if shadow_factors is not None:
            strength = strength * shadow_factors[:, light_index]
        diffuse = diffuse_strength * diffuse_amount * strength
        specular = specular_strength * specular_amount * strength
        # Dielectric highlight is white; metal tints it by base.
        spec_tint = (1.0 - metalness) + metalness * (base / 255.0)
        result = result \
            + base * diffuse[:, None] * light_rgb[None, :] \
            + 255.0 * specular[:, None] * spec_tint \
            * light_rgb[None, :]
    view_dir = np.array([0.0, 0.0, 1.0])  # viewer -> surface
    fresnel = (1.0 - np.maximum(0.0, -normal[:, 2])) ** 3
    if material.reflectivity > 0:
        reflect_dir = view_dir - 2.0 * np.einsum(
            "ij,j->i", normal, view_dir)[:, None] * normal
        env_rgb = _env_sample(env_array, reflect_dir)
        amount = material.reflectivity * material.env_intensity \
            * (0.35 + 0.65 * fresnel)
        tint = (1.0 - metalness) + metalness * (base / 255.0)
        result = result * (1 - amount[:, None]) \
            + env_rgb * tint * amount[:, None]
    if material.refraction > 0:
        eta = 1.0 / material.ior
        cos_i = np.maximum(0.0, -np.einsum("ij,j->i", normal, view_dir))
        k = 1.0 - eta * eta * (1.0 - cos_i * cos_i)
        refract_dir = eta * view_dir + (
            eta * cos_i - np.sqrt(np.maximum(k, 0.0)))[:, None] * normal
        env_rgb = _env_sample(env_array, refract_dir)
        amount = material.refraction * material.env_intensity
        result = result * (1 - amount) + env_rgb * amount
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
