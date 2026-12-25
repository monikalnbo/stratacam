"""glTF rig evaluation: skeletal skinning + animation tracks.

Basic support (documented boundary): JOINTS_0/WEIGHTS_0 linear
blend skinning with inverse bind matrices, node TRS animation
channels (translation/rotation/scale, LINEAR/STEP, slerp for
rotation), looping playback. Morph targets and cubic spline
interpolation are not supported (cubic falls back to linear
between keyframe values).
"""
import math


def _multiply(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4))
             for c in range(4)] for r in range(4)]


def _apply(matrix, point):
    x, y, z = point
    return tuple(matrix[r][0] * x + matrix[r][1] * y
                 + matrix[r][2] * z + matrix[r][3] for r in range(3))


def _node_matrix(trs):
    tx, ty, tz = trs.get("translation", (0, 0, 0))
    qx, qy, qz, qw = trs.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = trs.get("scale", (1, 1, 1))
    if "matrix" in trs:
        flat = trs["matrix"]
        return [[flat[c * 4 + r] for c in range(4)] for r in range(4)]
    rotation = [
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw),
         2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz),
         2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw),
         1 - 2 * (qx * qx + qy * qy)],
    ]
    matrix = [[rotation[r][c] * (sx, sy, sz)[c] for c in range(3)]
              + [(tx, ty, tz)[r]] for r in range(3)]
    matrix.append([0, 0, 0, 1])
    return matrix


def _sample(times, values, time_seconds, interpolation, is_rotation):
    if time_seconds <= times[0]:
        return values[0]
    if time_seconds >= times[-1]:
        return values[-1]
    index = 0
    while index < len(times) - 2 and times[index + 1] < time_seconds:
        index += 1
    span = times[index + 1] - times[index] or 1e-9
    fraction = (time_seconds - times[index]) / span
    if interpolation == "STEP":
        return values[index]
    start, end = values[index], values[index + 1]
    if is_rotation:
        dot = sum(a * b for a, b in zip(start, end))
        if dot < 0:
            end = tuple(-c for c in end)
            dot = -dot
        if dot > 0.9995:
            mixed = tuple(a + (b - a) * fraction
                          for a, b in zip(start, end))
        else:
            theta = math.acos(max(-1.0, min(1.0, dot)))
            sin_theta = math.sin(theta)
            wa = math.sin((1 - fraction) * theta) / sin_theta
            wb = math.sin(fraction * theta) / sin_theta
            mixed = tuple(a * wa + b * wb
                          for a, b in zip(start, end))
        length = math.sqrt(sum(c * c for c in mixed)) or 1.0
        return tuple(c / length for c in mixed)
    return tuple(a + (b - a) * fraction for a, b in zip(start, end))


def rig_vertices(geometry, time_seconds):
    """Local (centred/scaled, stratacam axes) vertices at time.

    Returns None when the geometry has no glTF rig.
    """
    rig = getattr(geometry, "rig", None)
    if not rig:
        return None
    duration = rig.get("duration") or 0.0
    local_time = time_seconds
    if duration > 0 and rig.get("loop", True):
        local_time = time_seconds % duration
    # Animated node TRS overrides.
    overrides = {}
    for channel in rig.get("channels", []):
        value = _sample(channel["times"], channel["values"],
                        local_time, channel.get("interpolation",
                                                "LINEAR"),
                        channel["path"] == "rotation")
        overrides.setdefault(channel["node"], {})[channel["path"]] \
            = value
    nodes = rig["nodes"]
    global_matrices = [None] * len(nodes)

    def global_matrix(index):
        if global_matrices[index] is not None:
            return global_matrices[index]
        node = dict(nodes[index])
        node.update(overrides.get(index, {}))
        node.pop("matrix", None) if index in overrides else None
        local = _node_matrix(node)
        parent = nodes[index].get("parent")
        result = local if parent is None else _multiply(
            global_matrix(parent), local)
        global_matrices[index] = result
        return result

    centre, factor = rig["centre"], rig["factor"]

    def finish(point):
        converted = (point[0], -point[1], -point[2])
        return tuple((converted[axis] - centre[axis]) * factor
                     for axis in range(3))

    raw = rig["raw_vertices"]
    if rig.get("joints") is not None:
        joint_matrices = []
        for joint_node, ibm in zip(rig["joint_nodes"], rig["ibm"]):
            joint_matrices.append(_multiply(
                global_matrix(joint_node), ibm))
        result = []
        for vertex, joints, weights in zip(
                raw, rig["joints"], rig["weights"]):
            total = sum(weights) or 1.0
            blended = [0.0, 0.0, 0.0]
            for joint, weight in zip(joints, weights):
                if weight <= 0:
                    continue
                moved = _apply(joint_matrices[joint], vertex)
                for axis in range(3):
                    blended[axis] += moved[axis] * weight / total
            result.append(finish(blended))
        return result
    # Node animation only: each vertex follows its node's matrix.
    return [finish(_apply(global_matrix(node_index), vertex))
            for vertex, node_index in zip(raw, rig["vertex_node"])]
