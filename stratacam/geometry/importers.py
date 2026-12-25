"""Model importers: OBJ and glTF/GLB -> MeshGeometry.

Loader-interface style (Three.js Loader habit): ``load_obj(path)``
/ ``load_gltf(path)`` return a geometry you can hand straight to
``scene.add_geometry(...)`` and then pose/animate like any shape.

Coordinate conversion: OBJ/glTF are y-up with z toward the viewer;
stratacam is y-down with z farther. Vertices/normals map
(x, y, z) -> (x, -y, -z), a 180-degree rotation about x, so face
winding (outward normals) is preserved. The mesh is recentred on
its bounding-box centre and scaled so its largest dimension is
``size`` pixels (default 220), unless ``scale`` is given.

Honest scope: static meshes only. OBJ: v/vt/vn/f plus .mtl
diffuse colour (Kd) and diffuse map (map_Kd). glTF: nodes with
TRS/matrix transforms, POSITION/NORMAL/TEXCOORD_0, indices,
pbrMetallicRoughness base colour/texture/roughness/metalness,
external .bin, GLB container, data-URI buffers/images. Ignored:
skinning, animation tracks, morph targets, tangents, multiple
textures per model (first material texture wins, other materials
contribute their base colour per face).
"""
import base64
import io
import json
import math
import struct
from pathlib import Path

from PIL import Image

from .contracts import Face, Material, Mesh
from .shapes import MeshGeometry


def _finish(vertices, faces, normals, material, name, size, scale,
            pose, rig=None):
    if not vertices:
        raise ValueError(f"{name}: no vertices found in model")
    if not faces:
        raise ValueError(f"{name}: no faces found in model")
    centre = [0.0, 0.0, 0.0]
    extent = [0.0, 0.0, 0.0]
    for axis in range(3):
        values = [vertex[axis] for vertex in vertices]
        centre[axis] = (max(values) + min(values)) / 2
        extent[axis] = max(values) - min(values)
    factor = scale if scale is not None else (
        size / max(extent) if max(extent) > 0 else 1.0)
    scaled = tuple(
        ((vertex[0] - centre[0]) * factor,
         (vertex[1] - centre[1]) * factor,
         (vertex[2] - centre[2]) * factor)
        for vertex in vertices)
    mesh = Mesh(scaled, tuple(faces),
                tuple(normals) if normals else None)
    geometry = MeshGeometry(name=name, source_mesh=mesh,
                            material=material, **pose)
    if rig is not None:
        rig = dict(rig)
        rig["centre"] = centre
        rig["factor"] = factor
        geometry.rig = rig
    return geometry


def _convert(point):
    """y-up/z-toward-viewer -> stratacam y-down/z-farther."""
    return (point[0], -point[1], -point[2])


# ---------------------------------------------------------------- OBJ

def _parse_mtl(path):
    materials = {}
    current = None
    if not path.exists():
        return materials
    for line in path.read_text(encoding="utf-8",
                               errors="replace").splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "newmtl" and len(parts) > 1:
            current = {}
            materials[parts[1]] = current
        elif current is not None and parts[0] == "Kd" \
                and len(parts) >= 4:
            current["color"] = tuple(
                int(max(0.0, min(1.0, float(value))) * 255)
                for value in parts[1:4])
        elif current is not None and parts[0] == "map_Kd" \
                and len(parts) > 1:
            current["texture"] = parts[-1]
    return materials


def load_obj(path, size=220.0, scale=None, name=None, **pose):
    """Load a Wavefront .obj model as a MeshGeometry.

    path: .obj file. A sibling .mtl (mtllib) contributes diffuse
        colour/texture of the first material used; other materials
        set per-face colours.
    size: largest dimension in scene pixels after scaling.
    scale: explicit unit->pixel factor, overrides size.
    name: geometry name. Default: file stem.
    **pose: Geometry pose parameters (x, y, z, rotation_y, ...).
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"load_obj: no such file: {path}")
    raw_vertices, raw_uvs, raw_normals = [], [], []
    vertices, normals = [], []
    vertex_index = {}
    faces = []
    mtl_materials = {}
    current_material = None
    first_material = None

    def vertex_for(v_index, vt_index, vn_index):
        key = (v_index, vt_index, vn_index)
        if key not in vertex_index:
            vertex_index[key] = len(vertices)
            vertices.append(_convert(raw_vertices[v_index]))
            if vn_index is not None:
                normals.append(_convert(raw_normals[vn_index]))
        return vertex_index[key]

    for line in path.read_text(encoding="utf-8",
                               errors="replace").splitlines():
        parts = line.split()
        if not parts:
            continue
        keyword = parts[0]
        if keyword == "v" and len(parts) >= 4:
            raw_vertices.append(tuple(float(v) for v in parts[1:4]))
        elif keyword == "vt" and len(parts) >= 3:
            # OBJ v=0 is the image bottom; stratacam v=0 is top.
            raw_uvs.append((float(parts[1]), 1.0 - float(parts[2])))
        elif keyword == "vn" and len(parts) >= 4:
            raw_normals.append(tuple(float(v) for v in parts[1:4]))
        elif keyword == "mtllib" and len(parts) > 1:
            mtl_materials = _parse_mtl(path.parent / parts[1])
        elif keyword == "usemtl" and len(parts) > 1:
            current_material = parts[1]
            if first_material is None:
                first_material = current_material
        elif keyword == "f" and len(parts) >= 4:
            corners = []
            for token in parts[1:]:
                fields = token.split("/")

                def resolve(field, count):
                    if not field:
                        return None
                    index = int(field)
                    return index - 1 if index > 0 else count + index

                corners.append((
                    resolve(fields[0], len(raw_vertices)),
                    resolve(fields[1], len(raw_uvs))
                    if len(fields) > 1 else None,
                    resolve(fields[2], len(raw_normals))
                    if len(fields) > 2 else None))
            indices = tuple(vertex_for(*corner) for corner in corners)
            uvs = None
            if all(corner[1] is not None for corner in corners):
                uvs = tuple(raw_uvs[corner[1]] for corner in corners)
            color = None
            if current_material is not None \
                    and current_material != first_material:
                color = mtl_materials.get(
                    current_material, {}).get("color")
            faces.append(Face(indices, color=color, uvs=uvs))
    material = Material(smooth_shading=bool(normals))
    if first_material is not None:
        spec = mtl_materials.get(first_material, {})
        if "color" in spec:
            material.color = spec["color"]
        if "texture" in spec:
            texture_path = path.parent / spec["texture"]
            if texture_path.exists():
                material.texture = str(texture_path)
    if normals and len(normals) != len(vertices):
        normals = []  # partial normals: compute from faces instead
    return _finish(vertices, faces, normals, material,
                   name or path.stem, size, scale, pose)


# --------------------------------------------------------------- glTF

_COMPONENT_FORMATS = {5120: "b", 5121: "B", 5122: "h", 5123: "H",
                      5125: "I", 5126: "f"}
_TYPE_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
                "MAT4": 16}


def _read_accessor(document, buffers, accessor_index):
    accessor = document["accessors"][accessor_index]
    view = document["bufferViews"][accessor["bufferView"]]
    buffer = buffers[view.get("buffer", 0)]
    fmt = _COMPONENT_FORMATS[accessor["componentType"]]
    count = _TYPE_COUNTS[accessor["type"]]
    stride = view.get("byteStride") or struct.calcsize(fmt) * count
    offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    values = []
    for item in range(accessor["count"]):
        start = offset + item * stride
        values.append(struct.unpack_from(
            "<" + fmt * count, buffer, start))
    if accessor.get("normalized"):
        divisor = {5120: 127, 5121: 255, 5122: 32767,
                   5123: 65535}.get(accessor["componentType"])
        if divisor:
            values = [tuple(max(-1.0, value / divisor)
                            for value in item) for item in values]
    if count == 1:
        return [item[0] for item in values]
    return values


def _node_matrix(node):
    """4x4 row-major matrix from glTF node TRS or matrix."""
    if "matrix" in node:
        flat = node["matrix"]  # column-major in glTF
        return [[flat[col * 4 + row] for col in range(4)]
                for row in range(4)]
    tx, ty, tz = node.get("translation", (0, 0, 0))
    qx, qy, qz, qw = node.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = node.get("scale", (1, 1, 1))
    rotation = [
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw),
         2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz),
         2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw),
         1 - 2 * (qx * qx + qy * qy)],
    ]
    matrix = [[rotation[row][col] * (sx, sy, sz)[col]
               for col in range(3)] + [(tx, ty, tz)[row]]
              for row in range(3)]
    matrix.append([0, 0, 0, 1])
    return matrix


def _multiply(a, b):
    return [[sum(a[row][k] * b[k][col] for k in range(4))
             for col in range(4)] for row in range(4)]


def _apply_matrix(matrix, point):
    x, y, z = point
    return tuple(
        matrix[row][0] * x + matrix[row][1] * y
        + matrix[row][2] * z + matrix[row][3] for row in range(3))


def _apply_matrix_direction(matrix, vector):
    x, y, z = vector
    result = tuple(
        matrix[row][0] * x + matrix[row][1] * y
        + matrix[row][2] * z for row in range(3))
    length = math.sqrt(sum(c * c for c in result)) or 1.0
    return tuple(c / length for c in result)


def _load_gltf_document(path):
    data = path.read_bytes()
    if data[:4] == b"glTF":  # GLB container
        _magic, _version, _length = struct.unpack_from("<III", data)
        offset = 12
        document, binary = None, b""
        while offset < len(data):
            chunk_length, chunk_type = struct.unpack_from(
                "<I4s", data, offset)
            chunk = data[offset + 8: offset + 8 + chunk_length]
            if chunk_type == b"JSON":
                document = json.loads(chunk.decode("utf-8"))
            elif chunk_type == b"BIN\x00":
                binary = chunk
            offset += 8 + chunk_length
        if document is None:
            raise ValueError(f"load_gltf: GLB without JSON chunk: "
                             f"{path}")
        return document, binary
    return json.loads(data.decode("utf-8")), None


def _load_buffers(document, path, glb_binary):
    buffers = []
    for spec in document.get("buffers", []):
        uri = spec.get("uri")
        if uri is None:
            buffers.append(glb_binary or b"")
        elif uri.startswith("data:"):
            buffers.append(base64.b64decode(uri.split(",", 1)[1]))
        else:
            buffers.append((path.parent / uri).read_bytes())
    return buffers


def _gltf_texture(document, buffers, path, material_spec):
    pbr = material_spec.get("pbrMetallicRoughness", {})
    texture_ref = pbr.get("baseColorTexture")
    if texture_ref is None:
        return None
    texture = document["textures"][texture_ref["index"]]
    image_spec = document["images"][texture["source"]]
    uri = image_spec.get("uri")
    if uri is not None and not uri.startswith("data:"):
        image_path = path.parent / uri
        return str(image_path) if image_path.exists() else None
    if uri is not None:  # data URI
        raw = base64.b64decode(uri.split(",", 1)[1])
        return Image.open(io.BytesIO(raw)).convert("RGBA")
    view = document["bufferViews"][image_spec["bufferView"]]
    buffer = buffers[view.get("buffer", 0)]
    start = view.get("byteOffset", 0)
    raw = buffer[start:start + view["byteLength"]]
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def load_gltf(path, size=220.0, scale=None, name=None, **pose):
    """Load a glTF 2.0 (.gltf/.glb) static model as MeshGeometry.

    Merges every mesh primitive in the default scene, applying
    node transforms. Material: first material's base colour /
    texture / roughness / metalness; other materials contribute
    per-face base colours. Skinning and animation tracks are
    ignored (documented boundary).
    size/scale/name/**pose: as load_obj.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"load_gltf: no such file: {path}")
    document, glb_binary = _load_gltf_document(path)
    buffers = _load_buffers(document, path, glb_binary)
    vertices, normals, faces = [], [], []
    raw_vertices, vertex_joints, vertex_weights = [], [], []
    vertex_node = []
    material = Material(smooth_shading=True)
    material_seen = False
    animation_index = pose.pop("animation", 0)
    loop_animation = pose.pop("loop_animation", True)

    def add_primitive(primitive, matrix, node_index=None,
                      skin_index=None):
        nonlocal material_seen
        attributes = primitive["attributes"]
        positions = _read_accessor(document, buffers,
                                   attributes["POSITION"])
        base = len(vertices)
        for position in positions:
            vertices.append(_convert(
                _apply_matrix(matrix, position)))
            raw_vertices.append(tuple(position))
            vertex_node.append(node_index if node_index is not None
                               else 0)
        if "JOINTS_0" in attributes and "WEIGHTS_0" in attributes:
            vertex_joints.extend(_read_accessor(
                document, buffers, attributes["JOINTS_0"]))
            vertex_weights.extend(_read_accessor(
                document, buffers, attributes["WEIGHTS_0"]))
        else:
            vertex_joints.extend([(0, 0, 0, 0)] * len(positions))
            vertex_weights.extend([(0.0, 0.0, 0.0, 0.0)]
                                  * len(positions))
        if "NORMAL" in attributes:
            for normal in _read_accessor(document, buffers,
                                         attributes["NORMAL"]):
                normals.append(_convert(_apply_matrix_direction(
                    matrix, normal)))
        uvs = None
        if "TEXCOORD_0" in attributes:
            uvs = _read_accessor(document, buffers,
                                 attributes["TEXCOORD_0"])
        if "indices" in primitive:
            indices = _read_accessor(document, buffers,
                                     primitive["indices"])
        else:
            indices = list(range(len(positions)))
        color = None
        if "material" in primitive:
            spec = document["materials"][primitive["material"]]
            pbr = spec.get("pbrMetallicRoughness", {})
            factor = pbr.get("baseColorFactor", (1, 1, 1, 1))
            rgb = tuple(int(max(0.0, min(1.0, c)) * 255)
                        for c in factor[:3])
            if not material_seen:
                material_seen = True
                material.color = rgb
                material.roughness = pbr.get("roughnessFactor", 1.0)
                material.metalness = pbr.get("metallicFactor", 1.0)
                material.opacity = factor[3] if len(factor) > 3 else 1.0
                if spec.get("doubleSided"):
                    material.double_sided = True
                texture = _gltf_texture(document, buffers, path,
                                        spec)
                if texture is not None:
                    material.texture = texture
            else:
                color = rgb
        for start in range(0, len(indices) - 2, 3):
            tri = indices[start:start + 3]
            face_uvs = tuple(uvs[index] for index in tri) \
                if uvs is not None else None
            faces.append(Face(
                tuple(base + index for index in tri),
                color=color, uvs=face_uvs))

    identity = [[1 if row == col else 0 for col in range(4)]
                for row in range(4)]

    def walk(node_index, parent_matrix):
        node = document["nodes"][node_index]
        matrix = _multiply(parent_matrix, _node_matrix(node))
        if "mesh" in node:
            for primitive in document["meshes"][node["mesh"]][
                    "primitives"]:
                add_primitive(primitive, matrix,
                              node_index=node_index,
                              skin_index=node.get("skin"))
        for child in node.get("children", []):
            walk(child, matrix)

    scenes = document.get("scenes", [])
    if scenes:
        scene = scenes[document.get("scene", 0)]
        for node_index in scene.get("nodes", []):
            walk(node_index, identity)
    else:  # no scene: take every mesh at identity
        for mesh in document.get("meshes", []):
            for primitive in mesh["primitives"]:
                add_primitive(primitive, identity)
    if normals and len(normals) != len(vertices):
        normals = []
    rig = None
    animations = document.get("animations", [])
    skins = document.get("skins", [])
    has_skin = bool(skins) and any(
        sum(weights) > 0 for weights in vertex_weights)
    if has_skin or animations:
        nodes = []
        parents = {}
        for index, node in enumerate(document.get("nodes", [])):
            for child in node.get("children", []):
                parents[child] = index
        for index, node in enumerate(document.get("nodes", [])):
            entry = {key: node[key] for key in
                     ("translation", "rotation", "scale", "matrix")
                     if key in node}
            entry["parent"] = parents.get(index)
            nodes.append(entry)
        channels = []
        duration = 0.0
        if animations and 0 <= animation_index < len(animations):
            animation = animations[animation_index]
            for channel in animation.get("channels", []):
                sampler = animation["samplers"][channel["sampler"]]
                times = _read_accessor(document, buffers,
                                       sampler["input"])
                values = _read_accessor(document, buffers,
                                        sampler["output"])
                if channel["target"]["path"] == "weights":
                    continue  # morph targets: documented boundary
                duration = max(duration, max(times) if times else 0)
                channels.append({
                    "node": channel["target"]["node"],
                    "path": channel["target"]["path"],
                    "times": list(times),
                    "values": [tuple(value) for value in values],
                    "interpolation": sampler.get("interpolation",
                                                 "LINEAR"),
                })
        rig = {"nodes": nodes, "channels": channels,
               "duration": duration, "loop": loop_animation,
               "raw_vertices": raw_vertices,
               "vertex_node": vertex_node}
        if has_skin:
            skin = skins[0]
            ibm = []
            if "inverseBindMatrices" in skin:
                for flat in _read_accessor(
                        document, buffers,
                        skin["inverseBindMatrices"]):
                    ibm.append([[flat[c * 4 + r] for c in range(4)]
                                for r in range(4)])
            else:
                ibm = [[[1 if r == c else 0 for c in range(4)]
                        for r in range(4)]
                       for _ in skin["joints"]]
            rig.update({"joint_nodes": list(skin["joints"]),
                        "ibm": ibm, "joints": vertex_joints,
                        "weights": vertex_weights})
    return _finish(vertices, faces, normals, material,
                   name or path.stem, size, scale, pose, rig=rig)


load_glb = load_gltf
