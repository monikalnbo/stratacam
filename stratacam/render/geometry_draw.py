"""Geometry rasterisation (render domain internal).

Pipeline per geometry layer, no faking:
1. World vertices: pose (static + keyframe animation + spin),
   instance placement, scene-graph parent chain
   (geometry.transform_vertices). Children and instances are
   collected and drawn as one batch sharing the depth buffer.
2. Camera orbit: true yaw+pitch rotation of every vertex around
   the orbit pivot (camera.orbit_rotate_point).
3. Shadow: world vertices projected along the first directional
   light (or toward a point light) onto the ground plane, convex
   hull, blurred. Not a shadow map: no self/mutual shadowing.
4. Triangles (faces fan-triangulated) are rasterised per pixel
   with numpy: barycentric coverage, perspective-correct
   interpolation of normals/UVs/positions, a shared per-pixel
   depth buffer across geometry layers (intersecting solids
   interleave correctly), texture sampling (bilinear,
   repeat/clamp), and per-pixel shading accumulating every light
   in scene.lights (directional + point with falloff), with
   flat or smooth (vertex-normal) shading per material.

Limitations: no anti-aliasing, no reflection/refraction or
environment maps; translucent faces depth-test but do not write
depth, so overlapping translucency can still sort wrongly across
layers; flat picture layers do not write the geometry depth
buffer (painter order still decides geometry-vs-picture overlap).
"""
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..camera import (blur_for_depth, hitchcock_depth_scale,
                      orbit_rotate_point, parallax_factor,
                      perspective_scale, project_point)
from ..geometry import (InstancedGeometry, Light, PointLight,
                        SpotLight,
                        face_normal, shade_pixels, transform_normals,
                        transform_vertices)
from ..shared import lerp, parse_color
from .shadow import ShadowMap


def _convex_hull(points):
    """Monotone-chain convex hull of 2D points."""
    points = sorted(set(points))
    if len(points) <= 2:
        return points

    def cross(origin, a, b):
        return (a[0] - origin[0]) * (b[1] - origin[1]) \
            - (a[1] - origin[1]) * (b[0] - origin[0])

    lower = []
    for point in points:
        while len(lower) >= 2 and cross(
                lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(points):
        while len(upper) >= 2 and cross(
                upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def _shadow_points(world_vertices, geometry, direction_to_light):
    """World-space shadow hull points on the ground plane."""
    length = math.sqrt(sum(c * c for c in direction_to_light)) or 1.0
    lx, ly, lz = (c / length for c in direction_to_light)
    if ly >= -1e-9:
        return []
    ground_y = geometry.ground_y()
    shadow = []
    for x, y, z in world_vertices:
        travel = max(0.0, (ground_y - y) / (-ly))
        shadow.append((x - lx * travel, ground_y, z - lz * travel))
    return shadow


def _image_array(source, owner=None, cache_attr=None):
    if owner is not None and cache_attr:
        cached = getattr(owner, cache_attr, None)
        if cached is not None:
            return cached
    if isinstance(source, Image.Image):
        image = source.convert("RGBA")
    else:
        with Image.open(source) as opened:
            image = opened.convert("RGBA")
    array = np.asarray(image, dtype=np.float64)
    if owner is not None and cache_attr:
        setattr(owner, cache_attr, array)
    return array


def _texture_array(material):
    """RGBA float array for material.texture, cached on material."""
    return _image_array(material.texture, material,
                        "_texture_array_cache")


def _unused_texture_array(material):
    texture = material.texture
    if isinstance(texture, Image.Image):
        image = texture.convert("RGBA")
    else:
        with Image.open(texture) as opened:
            image = opened.convert("RGBA")
    array = np.asarray(image, dtype=np.float64)
    material._texture_array_cache = array
    return array


def _sample_texture(array, u, v, wrap):
    """Bilinear sample at arrays u/v (0..1 across the image)."""
    height, width = array.shape[:2]
    if wrap == "repeat":
        u = u - np.floor(u)
        v = v - np.floor(v)
    else:
        u = np.clip(u, 0.0, 1.0)
        v = np.clip(v, 0.0, 1.0)
    x = u * (width - 1)
    y = v * (height - 1)
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    x1 = np.minimum(x0 + 1, width - 1)
    y1 = np.minimum(y0 + 1, height - 1)
    fx = (x - x0)[:, None]
    fy = (y - y0)[:, None]
    top = array[y0, x0] * (1 - fx) + array[y0, x1] * fx
    bottom = array[y1, x0] * (1 - fx) + array[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _scene_lights(scene):
    if getattr(scene, "lights", None):
        return list(scene.lights)
    if scene.light is not None:
        return [scene.light]
    return [Light()]


def _orbit_lights(lights, pivot, yaw, pitch):
    """Point-light positions rotated with the world for orbit."""
    result = []
    for light in lights:
        if isinstance(light, SpotLight) and (yaw or pitch):
            import dataclasses
            result.append(dataclasses.replace(
                light,
                position=orbit_rotate_point(light.position, pivot,
                                            yaw, pitch),
                target=orbit_rotate_point(light.target, pivot,
                                          yaw, pitch)))
        elif isinstance(light, PointLight) and (yaw or pitch):
            moved = orbit_rotate_point(light.position, pivot,
                                       yaw, pitch)
            result.append(PointLight(
                position=moved, color=light.color,
                intensity=light.intensity,
                ambient_intensity=light.ambient_intensity,
                range=light.range))
        else:
            result.append(light)
    return result


class _Rasterizer:
    """Per-frame triangle rasterizer over an RGBA numpy canvas."""

    def __init__(self, canvas, depth_buffer, focal,
                 shadow_maps=None, env_array=None,
                 receive_shadow=True):
        self.canvas = canvas            # (h, w, 4) uint8, modified
        self.depth = depth_buffer       # (h, w) float, larger=nearer
        self.focal = focal
        self.shadow_maps = shadow_maps or {}
        self.env_array = env_array
        self.receive_shadow = receive_shadow
        self.height, self.width = canvas.shape[:2]
        self.translucent = []

    def triangle(self, screen, scales, camera_points, normals, uvs,
                 tint_rgb, material, lights, alpha):
        """Rasterise one triangle.

        screen: [(x, y)] * 3; scales: per-vertex projection scale
        (perspective-correct interpolation weights); camera_points
        / normals: per-vertex camera-space values; uvs: per-vertex
        (u, v) or None; tint_rgb: base colour multiplier 0..255.
        """
        (x0, y0), (x1, y1), (x2, y2) = screen
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            return
        min_x = max(0, int(math.floor(min(x0, x1, x2))))
        max_x = min(self.width - 1, int(math.ceil(max(x0, x1, x2))))
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(self.height - 1, int(math.ceil(max(y0, y1, y2))))
        if min_x > max_x or min_y > max_y:
            return
        grid_x = np.arange(min_x, max_x + 1,
                           dtype=np.float64)[None, :] + 0.5
        grid_y = np.arange(min_y, max_y + 1,
                           dtype=np.float64)[:, None] + 0.5
        w0 = ((x1 - grid_x) * (y2 - grid_y)
              - (x2 - grid_x) * (y1 - grid_y)) / area
        w1 = ((x2 - grid_x) * (y0 - grid_y)
              - (x0 - grid_x) * (y2 - grid_y)) / area
        w2 = 1.0 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        if not inside.any():
            return
        weights = np.stack([w0, w1, w2])          # (3, h, w)
        scale_arr = np.asarray(scales)[:, None, None]
        persp = weights * scale_arr
        denom = persp.sum(axis=0)
        valid = inside & (np.abs(denom) > 1e-12)
        if not valid.any():
            return
        # Perspective-correct interpolation helper.
        def interp(values):
            arr = np.asarray(values, dtype=np.float64)  # (3, k)
            weighted = (persp[0][:, :, None] * arr[0]
                        + persp[1][:, :, None] * arr[1]
                        + persp[2][:, :, None] * arr[2])
            return weighted / denom[:, :, None]

        z_values = np.array([point[2] for point in camera_points])
        depth_z = np.einsum("ihw,i->hw", persp, z_values) / denom
        depth_key = 1.0 / np.maximum(self.focal + depth_z, 1.0)
        region_depth = self.depth[min_y:max_y + 1, min_x:max_x + 1]
        visible = valid & (depth_key > region_depth + 1e-12)
        if not visible.any():
            return
        rows, cols = np.nonzero(visible)
        needs_points = any(isinstance(light, (PointLight, SpotLight))
                           for light in lights) \
            or bool(self.shadow_maps)
        pixel_points = interp(camera_points)[rows, cols] \
            if needs_points else None
        if normals[0] == normals[1] == normals[2]:
            pixel_normals = np.tile(
                np.asarray(normals[0], dtype=np.float64),
                (len(rows), 1))
        else:
            pixel_normals = interp(normals)[rows, cols]
            lengths = np.linalg.norm(pixel_normals, axis=1,
                                     keepdims=True)
            pixel_normals = pixel_normals / np.maximum(lengths, 1e-9)
        base = np.tile(np.asarray(tint_rgb, dtype=np.float64),
                       (len(rows), 1))
        pixel_alpha = np.full(len(rows), alpha)
        if uvs is not None and material.texture is not None:
            pixel_uv = interp(uvs)[rows, cols]
            repeat_u, repeat_v = material.texture_repeat
            sampled = _sample_texture(
                _texture_array(material),
                pixel_uv[:, 0] * repeat_u,
                pixel_uv[:, 1] * repeat_v, material.texture_wrap)
            base = base * (sampled[:, :3] / 255.0)
            pixel_alpha = pixel_alpha * (sampled[:, 3] / 255.0)
        if uvs is not None and material.normal_map is not None:
            pixel_uv = interp(uvs)[rows, cols]
            sampled_n = _sample_texture(
                _image_array(material.normal_map, material,
                             "_normal_array_cache"),
                pixel_uv[:, 0], pixel_uv[:, 1], "repeat")
            tangent_space = sampled_n[:, :3] / 255.0 * 2.0 - 1.0
            tangent_space[:, :2] *= material.normal_strength
            # Tangent frame from triangle edges + UV deltas.
            e1 = np.asarray(camera_points[1]) - camera_points[0]
            e2 = np.asarray(camera_points[2]) - camera_points[0]
            duv1 = np.asarray(uvs[1]) - uvs[0]
            duv2 = np.asarray(uvs[2]) - uvs[0]
            det = duv1[0] * duv2[1] - duv2[0] * duv1[1]
            if abs(det) > 1e-9:
                tangent = (e1 * duv2[1] - e2 * duv1[1]) / det
                bitangent = (e2 * duv1[0] - e1 * duv2[0]) / det
                tangent /= max(np.linalg.norm(tangent), 1e-9)
                bitangent /= max(np.linalg.norm(bitangent), 1e-9)
                perturbed = (tangent[None, :] * tangent_space[:, 0:1]
                             + bitangent[None, :]
                             * tangent_space[:, 1:2]
                             + pixel_normals
                             * tangent_space[:, 2:3])
                lengths = np.linalg.norm(perturbed, axis=1,
                                         keepdims=True)
                pixel_normals = perturbed / np.maximum(lengths, 1e-9)
        shadow_factors = None
        if self.shadow_maps and self.receive_shadow \
                and pixel_points is not None:
            shadow_factors = np.ones((len(rows), len(lights)))
            for index, shadow_map in self.shadow_maps.items():
                shadow_factors[:, index] = shadow_map.sample(
                    pixel_points)
        env_array = self.env_array
        if material.env_map is not None:
            env_array = _image_array(material.env_map, material,
                                     "_env_array_cache")
        shaded = shade_pixels(base, pixel_normals, pixel_points,
                              material, lights,
                              shadow_factors=shadow_factors,
                              env_array=env_array)
        abs_rows = rows + min_y
        abs_cols = cols + min_x
        opaque = pixel_alpha >= 0.999
        if opaque.any():
            self.canvas[abs_rows[opaque], abs_cols[opaque], :3] = \
                shaded[opaque].astype(np.uint8)
            self.canvas[abs_rows[opaque], abs_cols[opaque], 3] = 255
            self.depth[abs_rows[opaque], abs_cols[opaque]] = \
                depth_key[rows[opaque], cols[opaque]]
        if (~opaque).any():
            mean_z = float(np.mean([p[2] for p in camera_points]))
            self.translucent.append((
                mean_z, abs_rows[~opaque], abs_cols[~opaque],
                shaded[~opaque], pixel_alpha[~opaque]))

    def flush_translucent(self):
        """Blend queued translucent pixels far-to-near."""
        for _z, rows, cols, shaded, alphas in sorted(
                self.translucent, key=lambda item: -item[0]):
            existing = self.canvas[rows, cols].astype(np.float64)
            blend = alphas[:, None]
            mixed = shaded * blend + existing[:, :3] * (1 - blend)
            self.canvas[rows, cols, :3] = mixed.astype(np.uint8)
            self.canvas[rows, cols, 3] = np.maximum(
                existing[:, 3],
                (alphas * 255)).astype(np.uint8)
        self.translucent = []


def build_shadow_maps(scene, state, time_seconds):
    """Shadow maps for cast_shadow lights, scene-wide (mutual)."""
    lights = _scene_lights(scene)
    pivot = (scene.width / 2, scene.height / 2, state.orbit_pivot_z)
    yaw = state.orbit * state.orbit_angle_degrees
    pitch = state.orbit * state.orbit_pitch_degrees
    lights = _orbit_lights(lights, pivot, yaw, pitch)
    shadow_lights = [(index, light) for index, light
                     in enumerate(lights)
                     if getattr(light, "cast_shadow", False)]
    if not shadow_lights:
        return {}
    triangles = []
    for layer in scene.layers:
        if layer.geometry is None or layer.screen_space:
            continue
        if layer.reveal_alpha(time_seconds) * layer.opacity <= 0:
            continue
        for node in layer.geometry.descendants():
            if not node.cast_shadow:
                continue
            instances = node.instances \
                if isinstance(node, InstancedGeometry) else [None]
            for instance in instances:
                world = transform_vertices(node, time_seconds,
                                           instance)
                camera_vertices = [orbit_rotate_point(
                    point, pivot, yaw, pitch) for point in world]
                for face in node.mesh().faces:
                    indices = face.indices
                    for corner in range(1, len(indices) - 1):
                        tri = (indices[0], indices[corner],
                               indices[corner + 1])
                        triangles.append([camera_vertices[i]
                                          for i in tri])
    return {index: ShadowMap(light, triangles,
                             size=light.shadow_map_size)
            for index, light in shadow_lights}


def draw_geometry(frame_image, scene, layer, state, time_seconds,
                  alpha, depth_buffer=None, shadow_maps=None):
    """Draw one geometry layer (with children/instances) on frame.

    alpha: reveal fade * layer opacity, 0..1.
    depth_buffer: shared (h, w) float array across geometry
        layers of one frame; created locally when not given.
    """
    root = layer.geometry
    lights = _scene_lights(scene)
    pivot = (scene.width / 2, scene.height / 2, state.orbit_pivot_z)
    yaw = state.orbit * state.orbit_angle_degrees
    pitch = state.orbit * state.orbit_pitch_degrees
    lights = _orbit_lights(lights, pivot, yaw, pitch)
    focal = state.focal_length or scene.focal_length

    jobs = []
    for node in root.descendants():
        if isinstance(node, InstancedGeometry):
            for instance in node.instances:
                jobs.append((node, instance))
        else:
            jobs.append((node, None))

    # --- ground shadows (before the solids) ---
    shadow_direction = None
    for light in lights:
        if isinstance(light, Light):
            shadow_direction = light.direction_to_light
            break
    for geometry, instance in jobs:
        if shadow_maps:
            break  # shadow maps replace the ground hull
        if not (geometry.cast_shadow and layer.shadow
                and geometry.shadow_opacity > 0):
            continue
        world = transform_vertices(geometry, time_seconds, instance)
        direction = shadow_direction
        if direction is None and lights:
            centre = tuple(
                sum(p[axis] for p in world) / len(world)
                for axis in range(3))
            positioned = [light for light in lights
                          if hasattr(light, "position")]
            if not positioned:
                continue
            position = positioned[0].position
            direction = tuple(position[axis] - centre[axis]
                              for axis in range(3))
        if direction is None:
            continue
        hitchcock_scale = hitchcock_depth_scale(geometry.z, state)
        parallax = parallax_factor(geometry.z, layer.pan_factor)
        pan_shift = (state.pan_x * parallax, state.pan_y * parallax)
        projected = []
        for point in _shadow_points(world, geometry, direction):
            rotated = orbit_rotate_point(point, pivot, yaw, pitch)
            screen = project_point(
                rotated, scene.width, scene.height,
                scene.focal_length, state,
                hitchcock_scale=hitchcock_scale, pan_shift=pan_shift)
            if screen is not None:
                projected.append(screen)
        hull = _convex_hull(projected)
        if len(hull) >= 3:
            pad = int(geometry.shadow_blur * 3) + 2
            left = max(0, int(min(p[0] for p in hull)) - pad)
            top = max(0, int(min(p[1] for p in hull)) - pad)
            right = min(frame_image.width,
                        int(max(p[0] for p in hull)) + pad + 1)
            bottom = min(frame_image.height,
                         int(max(p[1] for p in hull)) + pad + 1)
            if right > left and bottom > top:
                overlay = Image.new("RGBA", (right - left,
                                             bottom - top),
                                    (0, 0, 0, 0))
                darkness = int(255 * geometry.shadow_opacity
                               * alpha)
                ImageDraw.Draw(overlay).polygon(
                    [(x - left, y - top) for x, y in hull],
                    fill=(0, 0, 0, darkness))
                if geometry.shadow_blur > 0:
                    overlay = overlay.filter(ImageFilter.GaussianBlur(
                        geometry.shadow_blur))
                frame_image.alpha_composite(overlay, (left, top))

    # --- solids: per-pixel rasterisation ---
    blur_px = blur_for_depth(root.z, state)
    ss = int(getattr(scene, "antialias", 1) or 1)
    if depth_buffer is None:
        depth_buffer = np.full((scene.height * ss, scene.width * ss),
                               -np.inf, dtype=np.float64)
    if blur_px >= 0.5 or ss > 1:
        canvas = np.zeros((scene.height * ss, scene.width * ss, 4),
                          dtype=np.uint8)
    else:
        canvas = np.asarray(frame_image.convert("RGBA")).copy()
    env_array = None
    if getattr(scene, "environment", None) is not None:
        env_array = _image_array(scene.environment, scene,
                                 "_env_array_cache")
    rasterizer = _Rasterizer(canvas, depth_buffer, focal,
                             shadow_maps=shadow_maps,
                             env_array=env_array)
    edge_draws = []
    mirror_draws = []

    for geometry, instance in jobs:
        material = geometry.material
        mesh = geometry.mesh()
        world = transform_vertices(geometry, time_seconds, instance)
        camera_vertices = [orbit_rotate_point(point, pivot, yaw,
                                              pitch)
                           for point in world]
        vertex_normals = None
        if material.smooth_shading:
            world_normals = transform_normals(
                geometry, time_seconds, instance)
            # Orbit-rotate normals around the origin.
            vertex_normals = [
                orbit_rotate_point(
                    (n[0] + pivot[0], n[1] + pivot[1],
                     n[2] + pivot[2]), pivot, yaw, pitch)
                for n in world_normals]
            vertex_normals = [
                (n[0] - pivot[0], n[1] - pivot[1], n[2] - pivot[2])
                for n in vertex_normals]
        hitchcock_scale = hitchcock_depth_scale(geometry.z, state)
        parallax = parallax_factor(geometry.z, layer.pan_factor)
        pan_shift = (state.pan_x * parallax, state.pan_y * parallax)

        def project(point):
            return project_point(
                point, scene.width, scene.height,
                scene.focal_length, state,
                hitchcock_scale=hitchcock_scale, pan_shift=pan_shift)

        def vertex_scale(point):
            p_scale = perspective_scale(point[2], focal)
            if state.hitchcock > 0 and state.focal_length:
                subject_now = perspective_scale(
                    state.hitchcock_subject_z, focal)
                subject_ref = perspective_scale(
                    state.hitchcock_subject_z, scene.focal_length)
                compensated = p_scale * subject_ref / subject_now
                base = perspective_scale(point[2],
                                         scene.focal_length)
                p_scale = lerp(base, compensated, state.hitchcock)
            return p_scale * state.scale * hitchcock_scale

        rasterizer.receive_shadow = geometry.receive_shadow
        screen_points = [project(point) for point in camera_vertices]
        if ss > 1:
            screen_points = [(point[0] * ss, point[1] * ss)
                             if point is not None else None
                             for point in screen_points]
        scales = [vertex_scale(point) for point in camera_vertices]
        face_alpha = alpha * material.opacity
        for face in mesh.faces:
            normal = face_normal(camera_vertices, face)
            # True back-face test: normal vs direction to camera
            # (pinhole at frame centre, focal px in front of z=0).
            # Normal.z alone leaks horizontal faces (pyramid base).
            centroid = [sum(camera_vertices[index][axis]
                            for index in face.indices)
                        / len(face.indices) for axis in range(3)]
            to_camera = (scene.width / 2 - centroid[0],
                         scene.height / 2 - centroid[1],
                         -(focal + centroid[2]))
            facing = sum(n * v for n, v in zip(normal, to_camera))
            if facing <= 0 and not material.double_sided:
                continue
            shade_normal = normal
            if facing < 0 and material.double_sided:
                shade_normal = tuple(-c for c in normal)
            tint = face.color if face.color is not None \
                else material.color
            if instance is not None and instance.color is not None \
                and face.color is None:
                tint = instance.color
            tint_rgb = parse_color(tint)[:3]
            indices = face.indices
            for corner in range(1, len(indices) - 1):
                tri = (indices[0], indices[corner],
                       indices[corner + 1])
                if any(screen_points[index] is None for index in tri):
                    continue
                if vertex_normals is not None:
                    tri_normals = []
                    for index in tri:
                        n = vertex_normals[index]
                        if facing < 0 and material.double_sided:
                            n = tuple(-c for c in n)
                        tri_normals.append(n)
                else:
                    tri_normals = [shade_normal] * 3
                tri_uvs = None
                if face.uvs is not None:
                    tri_uvs = [face.uvs[0], face.uvs[corner],
                               face.uvs[corner + 1]]
                rasterizer.triangle(
                    [screen_points[index] for index in tri],
                    [scales[index] for index in tri],
                    [camera_vertices[index] for index in tri],
                    tri_normals, tri_uvs, tint_rgb, material,
                    lights, face_alpha)
            if material.edge_width > 0:
                points = [screen_points[index] for index in indices]
                if all(point is not None for point in points):
                    edge_draws.append((points, material, tint_rgb,
                                       face_alpha))
            if material.mirror:
                points = [screen_points[index] for index in indices]
                if all(point is not None for point in points):
                    mirror_draws.append((points, material,
                                         face_alpha))
    rasterizer.flush_translucent()

    result = Image.fromarray(canvas, "RGBA")
    if edge_draws:
        pen = ImageDraw.Draw(result)
        for points, material, tint_rgb, face_alpha in edge_draws:
            if material.edge_color is not None:
                edge = parse_color(material.edge_color)
            else:
                edge = tuple(int(c * 0.55) for c in tint_rgb) + (255,)
            edge = edge[:3] + (int(edge[3] * face_alpha),)
            pen.polygon(points, outline=edge,
                        width=max(1, round(material.edge_width * ss)))
    if ss > 1:
        result = result.resize((scene.width, scene.height),
                               Image.LANCZOS)
        mirror_draws = [([(x / ss, y / ss) for x, y in points],
                         material, face_alpha)
                        for points, material, face_alpha
                        in mirror_draws]
    if blur_px >= 0.5:
        from .fastblur import fast_gaussian_blur
        result = fast_gaussian_blur(result, blur_px)
        frame_image.alpha_composite(result)
    elif ss > 1:
        frame_image.alpha_composite(result)
    else:
        frame_image.paste(result, (0, 0))
    # Planar mirror approximation: reflect the drawn frame across
    # each mirror face's screen polygon (vertical flip in bbox).
    for points, material, face_alpha in mirror_draws:
        left = max(0, int(min(p[0] for p in points)))
        top = max(0, int(min(p[1] for p in points)))
        right = min(frame_image.width,
                    int(max(p[0] for p in points)) + 1)
        bottom = min(frame_image.height,
                     int(max(p[1] for p in points)) + 1)
        if right <= left or bottom <= top:
            continue
        region = frame_image.crop((left, top, right, bottom))
        flipped = region.transpose(Image.FLIP_TOP_BOTTOM)
        mask = Image.new("L", (right - left, bottom - top), 0)
        ImageDraw.Draw(mask).polygon(
            [(x - left, y - top) for x, y in points], fill=255)
        strength = material.reflectivity or 0.6
        mask = mask.point(
            lambda value: int(value * strength * face_alpha))
        frame_image.paste(flipped, (left, top), mask)
