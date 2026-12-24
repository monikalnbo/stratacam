"""Vertex transforms: local mesh -> world (geometry domain).

Rotation convention (degrees, y down, z farther):
- rotation_z: roll in the screen plane, positive = clockwise.
- rotation_x: pitch around the x axis, positive tilts the top
  toward the viewer (top face becomes visible).
- rotation_y: yaw around the y axis, positive turns the left
  side toward the viewer (left face becomes visible).
Applied in the order z, then x, then y.
"""
import math


def rotate_point(point, rotation_x=0.0, rotation_y=0.0,
                 rotation_z=0.0):
    """Rotate one (x, y, z) point by degrees around the origin."""
    x, y, z = point
    if rotation_z:
        angle = math.radians(rotation_z)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        x, y = x * cos_a - y * sin_a, x * sin_a + y * cos_a
    if rotation_x:
        angle = math.radians(rotation_x)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        # Top (y<0) moves toward viewer (z decreases) for +angle.
        y, z = y * cos_a - z * sin_a, y * sin_a + z * cos_a
    if rotation_y:
        angle = math.radians(rotation_y)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        # Left side (x<0) moves toward viewer for +angle.
        x, z = x * cos_a - z * sin_a, x * sin_a + z * cos_a
    return (x, y, z)


def transform_vertices(geometry, time_seconds=0.0):
    """World-space vertices of a geometry at a time.

    Applies the shape's rotation (plus spin speeds * time) around
    its centre, then translates to (geometry.x, .y, .z).
    Returns a list of (x, y, z) in scene pixels, same order as
    geometry.mesh().vertices.
    """
    rotation_x = geometry.rotation_x \
        + geometry.rotation_x_speed * time_seconds
    rotation_y = geometry.rotation_y \
        + geometry.rotation_y_speed * time_seconds
    rotation_z = geometry.rotation_z \
        + geometry.rotation_z_speed * time_seconds
    world = []
    for vertex in geometry.mesh().vertices:
        rotated = rotate_point(vertex, rotation_x, rotation_y,
                               rotation_z)
        world.append((rotated[0] + geometry.x,
                      rotated[1] + geometry.y,
                      rotated[2] + geometry.z))
    return world


def face_normal(vertices, face):
    """Unit outward normal of a face from its vertex positions.

    vertices: sequence of (x, y, z) the face indices refer to
    (world or camera space). Returns (0, 0, 0) for a degenerate
    (zero-area) face. Normal toward viewer has z < 0.
    """
    points = [vertices[index] for index in face.indices]
    # Newell's method: robust for quads that are not perfectly
    # planar after rotation/projection-free transforms.
    nx = ny = nz = 0.0
    for (x1, y1, z1), (x2, y2, z2) in zip(
            points, points[1:] + points[:1]):
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length == 0:
        return (0.0, 0.0, 0.0)
    return (nx / length, ny / length, nz / length)
