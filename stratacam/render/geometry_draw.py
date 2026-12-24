"""Geometry rasterisation (render domain internal).

Pipeline per geometry layer, no faking:
1. World vertices: own rotation/spin + translation
   (geometry.transform_vertices).
2. Camera orbit: true yaw+pitch rotation of every vertex around
   the orbit pivot (camera.orbit_rotate_point), so side/top faces
   really appear -- not sideways compression.
3. Shadow: world vertices projected along the light direction
   onto the ground plane, convex hull, blurred.
4. Faces: back-face culled by camera-space normal, sorted far to
   near by mean camera z (painter's algorithm), flat-shaded by
   normal . direction_to_light + Blinn-Phong specular
   (geometry.shade_color), then true perspective divide per
   vertex (camera.project_point).

Limitations: painter sorting has no per-pixel depth buffer, so
intersecting solids can interleave wrongly; flat shading only;
no texture mapping, reflection or refraction.
"""
import math

from PIL import Image, ImageDraw, ImageFilter

from ..camera import (blur_for_depth, hitchcock_depth_scale,
                      orbit_rotate_point, parallax_factor,
                      project_point)
from ..geometry import (Light, face_normal, shade_color,
                        transform_vertices)
from ..shared import parse_color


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


def _shadow_points(world_vertices, geometry, light):
    """World-space shadow hull points on the ground plane.

    Each vertex is cast along -direction_to_light until it hits
    y = geometry.ground_y(). Returns [] when the light comes
    from below (direction_to_light y >= 0: no ground shadow).
    """
    to_light = light.direction_to_light
    length = math.sqrt(sum(c * c for c in to_light)) or 1.0
    lx, ly, lz = (c / length for c in to_light)
    if ly >= -1e-9:
        return []
    ground_y = geometry.ground_y()
    shadow = []
    for x, y, z in world_vertices:
        travel = (ground_y - y) / (-ly)
        if travel < 0:
            travel = 0.0
        shadow.append((x - lx * travel, ground_y, z - lz * travel))
    return shadow


def draw_geometry(frame_image, scene, layer, state, time_seconds,
                  alpha):
    """Draw one geometry layer onto frame_image (RGBA).

    alpha: reveal fade * layer opacity, 0..1.
    """
    geometry = layer.geometry
    light = scene.light if scene.light is not None else Light()
    world = transform_vertices(geometry, time_seconds)
    pivot = (scene.width / 2, scene.height / 2, state.orbit_pivot_z)
    yaw = state.orbit * state.orbit_angle_degrees
    pitch = state.orbit * state.orbit_pitch_degrees
    camera_vertices = [orbit_rotate_point(point, pivot, yaw, pitch)
                       for point in world]
    hitchcock_scale = hitchcock_depth_scale(geometry.z, state)
    parallax = parallax_factor(geometry.z, layer.pan_factor)
    pan_shift = (state.pan_x * parallax, state.pan_y * parallax)

    def project(point):
        return project_point(point, scene.width, scene.height,
                             scene.focal_length, state,
                             hitchcock_scale=hitchcock_scale,
                             pan_shift=pan_shift)

    # --- ground shadow (before the solid) ---
    if geometry.cast_shadow and layer.shadow \
            and geometry.shadow_opacity > 0:
        shadow_world = _shadow_points(world, geometry, light)
        projected = []
        for point in shadow_world:
            rotated = orbit_rotate_point(point, pivot, yaw, pitch)
            screen = project(rotated)
            if screen is not None:
                projected.append(screen)
        hull = _convex_hull(projected)
        if len(hull) >= 3:
            overlay = Image.new("RGBA", frame_image.size, (0, 0, 0, 0))
            darkness = int(255 * geometry.shadow_opacity * alpha)
            ImageDraw.Draw(overlay).polygon(
                hull, fill=(0, 0, 0, darkness))
            if geometry.shadow_blur > 0:
                overlay = overlay.filter(
                    ImageFilter.GaussianBlur(geometry.shadow_blur))
            frame_image.alpha_composite(overlay)

    # --- faces: cull, painter-sort far to near, shade, project ---
    mesh = geometry.mesh()
    material = geometry.material
    drawable = []
    for face in mesh.faces:
        normal = face_normal(camera_vertices, face)
        if normal[2] > 1e-9 and not material.double_sided:
            continue  # back face: normal points away from viewer
        mean_z = sum(camera_vertices[index][2]
                     for index in face.indices) / len(face.indices)
        drawable.append((mean_z, face, normal))
    drawable.sort(key=lambda item: -item[0])

    overlay = Image.new("RGBA", frame_image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(overlay)
    for _mean_z, face, normal in drawable:
        points = []
        for index in face.indices:
            screen = project(camera_vertices[index])
            if screen is None:
                points = None
                break
            points.append(screen)
        if points is None or len(points) < 3:
            continue
        base_color = face.color if face.color is not None \
            else material.color
        # Double-sided back faces: shade with the flipped normal
        # so a plane lit from behind is not pitch black.
        shade_normal = normal
        if normal[2] > 0 and material.double_sided:
            shade_normal = tuple(-c for c in normal)
        fill = shade_color(base_color, shade_normal, material, light)
        fill = fill[:3] + (int(fill[3] * alpha),)
        if material.edge_width > 0:
            if material.edge_color is not None:
                edge = parse_color(material.edge_color)
                edge = edge[:3] + (int(edge[3] * alpha),)
            else:
                edge = tuple(int(c * 0.55) for c in fill[:3]) \
                    + (fill[3],)
            pen.polygon(points, fill=fill, outline=edge,
                        width=max(1, round(material.edge_width)))
        else:
            pen.polygon(points, fill=fill)

    blur_px = blur_for_depth(geometry.z, state)
    if blur_px >= 0.5:
        overlay = overlay.filter(ImageFilter.GaussianBlur(blur_px))
    frame_image.alpha_composite(overlay)
