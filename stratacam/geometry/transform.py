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


def _apply_pose(point, pose):
    """Scale, rotate (z,x,y), translate one point by a pose dict."""
    scaled = (point[0] * pose["scale_x"],
              point[1] * pose["scale_y"],
              point[2] * pose["scale_z"])
    rotated = rotate_point(scaled, pose["rotation_x"],
                           pose["rotation_y"], pose["rotation_z"])
    return (rotated[0] + pose["x"], rotated[1] + pose["y"],
            rotated[2] + pose["z"])


def _instance_pose(instance):
    return {
        "x": instance.x, "y": instance.y, "z": instance.z,
        "rotation_x": instance.rotation_x,
        "rotation_y": instance.rotation_y,
        "rotation_z": instance.rotation_z,
        "scale_x": instance.scale * instance.scale_x,
        "scale_y": instance.scale * instance.scale_y,
        "scale_z": instance.scale * instance.scale_z,
    }


def _pose_chain(geometry, time_seconds, instance=None):
    """Poses from innermost to outermost: instance, own, parents."""
    poses = []
    if instance is not None:
        poses.append(_instance_pose(instance))
    node = geometry
    while node is not None:
        poses.append(node.pose_at(time_seconds))
        node = node.parent
    return poses


def transform_vertices(geometry, time_seconds=0.0, instance=None):
    """World-space vertices of a geometry at a time.

    Applies, innermost first: the instance placement (for
    InstancedGeometry), the geometry's own pose (static values,
    keyframe animation, spin speeds, scale), then each parent's
    pose up the scene-graph chain. Returns [(x, y, z), ...] in
    scene pixels, same order as geometry.mesh().vertices.
    """
    poses = _pose_chain(geometry, time_seconds, instance)
    from .skinning import rig_vertices
    local_vertices = rig_vertices(geometry, time_seconds) \
        or geometry.mesh().vertices
    world = []
    for vertex in local_vertices:
        point = vertex
        for pose in poses:
            point = _apply_pose(point, pose)
        world.append(point)
    return world


def vertex_normals(mesh):
    """Per-vertex unit normals: mesh.normals or area-weighted."""
    if mesh.normals is not None:
        return list(mesh.normals)
    accumulated = [[0.0, 0.0, 0.0] for _ in mesh.vertices]
    for face in mesh.faces:
        points = [mesh.vertices[index] for index in face.indices]
        # Newell vector magnitude ~ 2*area: area weighting free.
        nx = ny = nz = 0.0
        for (x1, y1, z1), (x2, y2, z2) in zip(
                points, points[1:] + points[:1]):
            nx += (y1 - y2) * (z1 + z2)
            ny += (z1 - z2) * (x1 + x2)
            nz += (x1 - x2) * (y1 + y2)
        for index in face.indices:
            accumulated[index][0] += nx
            accumulated[index][1] += ny
            accumulated[index][2] += nz
    normals = []
    for nx, ny, nz in accumulated:
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length == 0:
            normals.append((0.0, 0.0, -1.0))
        else:
            normals.append((nx / length, ny / length, nz / length))
    return normals


def transform_normals(geometry, time_seconds=0.0, instance=None):
    """World-space vertex normals (rotation only, renormalised).

    Non-uniform scale skews normals in reality; this approximation
    ignores the skew (documented boundary, fine for mild scales).
    """
    poses = _pose_chain(geometry, time_seconds, instance)
    from .skinning import rig_vertices
    skinned = rig_vertices(geometry, time_seconds)
    if skinned is not None:
        from .contracts import Mesh
        normals = vertex_normals(Mesh(tuple(skinned),
                                      geometry.mesh().faces))
    else:
        normals = vertex_normals(geometry.mesh())
    world = []
    for normal in normals:
        vector = normal
        for pose in poses:
            vector = rotate_point(vector, pose["rotation_x"],
                                  pose["rotation_y"],
                                  pose["rotation_z"])
        length = math.sqrt(sum(c * c for c in vector)) or 1.0
        world.append(tuple(c / length for c in vector))
    return world
