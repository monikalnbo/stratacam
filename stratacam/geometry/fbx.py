"""FBX model importer: binary FBX 7.x / ASCII FBX -> MeshGeometry.

Loader-interface style (same habit as ``load_obj`` / ``load_gltf``
in importers.py): ``load_fbx(path)`` returns a geometry you can
hand straight to ``scene.add_geometry(...)`` and then pose/animate
like any shape. Integration (re-export from
``stratacam.geometry``) is intentionally left to the caller of
this module for now; import it as
``from stratacam.geometry.fbx import load_fbx``.

Coordinate conversion: FBX is assumed y-up with z toward the
viewer (the usual export, GlobalSettings UpAxis is NOT honoured);
stratacam is y-down with z farther. Vertices/normals map
(x, y, z) -> (x, -y, -z), a 180-degree rotation about x, so face
winding (outward normals) is preserved. The merged mesh is
recentred on its bounding-box centre and scaled so its largest
dimension is ``size`` pixels (default 220), unless ``scale`` is
given -- the same ``_finish`` behaviour as importers.py,
reimplemented here so this module cannot create an import cycle
however it gets wired in. A side effect of recentring: a lone
Model's Lcl Translation has no visible effect; translation only
matters as the *relative* offset between several geometries.

Supported (binary 7.x node tree incl. zlib-compressed array
properties and the 64-bit node headers of FBX >= 7500, plus a
simple ASCII FBX reader sharing the same extraction code):

- ``Objects/Geometry``: ``Vertices``, ``PolygonVertexIndex``
  (a negative index ``v`` ends a polygon and means vertex
  ``~v``; polygons are kept as polygons, not triangulated).
- First ``LayerElementNormal`` / ``LayerElementUV`` per geometry:
  MappingInformationType ByPolygonVertex / ByVertex (ByVertice)
  / ByPolygon / AllSame, ReferenceInformationType Direct /
  IndexToDirect. Corner normals that differ at a shared vertex
  split that vertex (same approach as the OBJ loader), so the
  output vertex count can exceed the source vertex count. FBX UV
  v=0 is the image bottom; it is flipped to stratacam's v=0 top.
  A malformed/inconsistent layer is dropped, the mesh still loads.
- ``Objects/Model`` transform: ``Lcl Translation`` /
  ``Lcl Rotation`` (degrees, X applied first, then Y, then Z) /
  ``Lcl Scaling`` from Properties70 (Properties60 also read).
  Geometry->Model and Material->Model association goes through
  ``Connections`` OO links when present; without them the first
  Model's transform applies to every geometry. Several
  geometries are merged into one mesh.
- ``Objects/Material``: basic diffuse colour only
  (``DiffuseColor`` / ``Diffuse``). First material sets the
  material colour; other geometries' materials become per-face
  colours when connections identify them.

Honest scope -- NOT supported, silently ignored: skeletons /
skinning (Deformer, Skin, Cluster), animation (AnimationStack /
curves; the bind/static pose is loaded), textures and every
other material channel (no texture files are opened),
LayerElementMaterial per-polygon material assignment, tangents /
binormals / vertex colours, additional normal/UV layers beyond
the first, ByEdge mapping, Pre/PostRotation, rotation/scaling
pivots, GeometricTranslation/Rotation/Scaling, parent Model
hierarchy transforms (only the Model directly connected to a
geometry is applied, not its ancestors), GlobalSettings axis /
unit conversion (UnitScaleFactor is not applied -- the
size/scale normalisation absorbs uniform units anyway), NURBS /
patch / camera / light objects. Static meshes only, like the
OBJ/glTF loaders.
"""
import math
import re
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .contracts import Face, Material, Mesh
from .shapes import MeshGeometry

_MAGIC = b"Kaydara FBX Binary  \x00\x1a\x00"


@dataclass
class _Node:
    name: str
    props: list = field(default_factory=list)
    children: list = field(default_factory=list)

    def child(self, name):
        for node in self.children:
            if node.name == name:
                return node
        return None

    def children_named(self, name):
        return [node for node in self.children if node.name == name]


# ------------------------------------------------------------- binary

_SCALAR_FORMATS = {"Y": "<h", "C": "<B", "I": "<i", "F": "<f",
                   "D": "<d", "L": "<q"}
_ARRAY_FORMATS = {"f": "f", "d": "d", "l": "q", "i": "i", "b": "B"}


def _read_property(data, pos):
    if pos >= len(data):
        raise ValueError("load_fbx: truncated property")
    kind = chr(data[pos])
    pos += 1
    if kind in _SCALAR_FORMATS:
        fmt = _SCALAR_FORMATS[kind]
        size = struct.calcsize(fmt)
        if pos + size > len(data):
            raise ValueError("load_fbx: truncated property")
        value = struct.unpack_from(fmt, data, pos)[0]
        if kind == "C":
            value = bool(value)
        return value, pos + size
    if kind in ("S", "R"):
        if pos + 4 > len(data):
            raise ValueError("load_fbx: truncated string property")
        length = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        if pos + length > len(data):
            raise ValueError("load_fbx: truncated string property")
        raw = data[pos:pos + length]
        if kind == "S":
            return raw.decode("utf-8", errors="replace"), pos + length
        return raw, pos + length
    if kind in _ARRAY_FORMATS:
        if pos + 12 > len(data):
            raise ValueError("load_fbx: truncated array property")
        count, encoding, stored = struct.unpack_from("<III", data, pos)
        pos += 12
        if pos + stored > len(data):
            raise ValueError("load_fbx: truncated array property")
        raw = data[pos:pos + stored]
        pos += stored
        if encoding == 1:
            try:
                raw = zlib.decompress(raw)
            except zlib.error as error:
                raise ValueError(
                    f"load_fbx: corrupt compressed array: {error}"
                ) from error
        elif encoding != 0:
            raise ValueError(
                f"load_fbx: unknown array encoding {encoding}")
        fmt = _ARRAY_FORMATS[kind]
        size = struct.calcsize(fmt) * count
        if len(raw) < size:
            raise ValueError("load_fbx: short array property")
        values = list(struct.unpack_from(
            "<" + fmt * count, raw)) if count else []
        if kind == "b":
            values = [bool(value) for value in values]
        return values, pos
    raise ValueError(f"load_fbx: unknown property type {kind!r}")


def _read_binary_node(data, pos, wide):
    """One node record; returns (_Node or None for null, new pos)."""
    header = 25 if wide else 13
    if pos + header > len(data):
        raise ValueError("load_fbx: truncated node record")
    if wide:
        end_offset, num_props, _props_len = struct.unpack_from(
            "<QQQ", data, pos)
        name_len = data[pos + 24]
    else:
        end_offset, num_props, _props_len = struct.unpack_from(
            "<III", data, pos)
        name_len = data[pos + 12]
    pos += header
    if end_offset == 0 and num_props == 0 and name_len == 0:
        return None, pos  # null record: end of a child list
    if end_offset > len(data) or end_offset < pos:
        raise ValueError("load_fbx: node end offset out of range")
    if pos + name_len > len(data):
        raise ValueError("load_fbx: truncated node name")
    name = data[pos:pos + name_len].decode("utf-8", errors="replace")
    pos += name_len
    props = []
    for _ in range(num_props):
        value, pos = _read_property(data, pos)
        props.append(value)
    children = []
    while pos < end_offset:
        child, pos = _read_binary_node(data, pos, wide)
        if child is None:
            break
        children.append(child)
    return _Node(name, props, children), end_offset


def _parse_binary(data):
    if len(data) < len(_MAGIC) + 4:
        raise ValueError("load_fbx: truncated FBX header")
    version = struct.unpack_from("<I", data, len(_MAGIC))[0]
    if not 7000 <= version < 8000:
        raise ValueError(
            f"load_fbx: unsupported binary FBX version {version} "
            "(only 7.x is supported)")
    wide = version >= 7500
    pos = len(_MAGIC) + 4
    nodes = []
    header = 25 if wide else 13
    while pos + header <= len(data):
        node, pos = _read_binary_node(data, pos, wide)
        if node is None:
            break  # null record, then the footer: ignored
        nodes.append(node)
    return nodes


# -------------------------------------------------------------- ASCII

_TOKEN_RE = re.compile(r"""
    \s*(?:
        (?P<comment>;[^\n]*)
      | (?P<string>"[^"]*")
      | (?P<number>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
      | (?P<star>\*\d+)
      | (?P<punct>[{}:,])
      | (?P<word>[^\s{}:,;"]+)
    )""", re.VERBOSE)


def _tokenize_ascii(text):
    tokens = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        match = _TOKEN_RE.match(text, pos)
        if match is None:
            raise ValueError(
                f"load_fbx: cannot parse ASCII FBX near "
                f"{text[pos:pos + 40]!r}")
        pos = match.end()
        kind = match.lastgroup
        if kind == "comment":
            continue
        tokens.append((kind, match.group(kind)))
    return tokens


def _parse_ascii_nodes(tokens, pos):
    """Nodes until '}' or end of input; returns (nodes, pos)."""
    nodes = []
    while pos < len(tokens):
        kind, value = tokens[pos]
        if value == "}":
            return nodes, pos + 1
        if kind != "word":
            raise ValueError(
                f"load_fbx: expected node name, got {value!r}")
        name = value
        pos += 1
        if pos >= len(tokens) or tokens[pos][1] != ":":
            raise ValueError(
                f"load_fbx: expected ':' after {name!r}")
        pos += 1
        props = []
        while pos < len(tokens):
            kind, value = tokens[pos]
            if value == "{" or value == "}":
                break
            if kind == "word":
                break  # next node's name: this node had no value
            if value == ",":
                pos += 1
                continue
            if kind == "string":
                props.append(value[1:-1])
            elif kind == "star":
                props.append(int(value[1:]))
            elif kind == "number":
                props.append(float(value) if any(
                    c in value for c in ".eE") else int(value))
            else:
                raise ValueError(
                    f"load_fbx: unexpected token {value!r}")
            pos += 1
            # A value list continues only across a comma; without
            # one the next word starts a new node.
            if pos < len(tokens) and tokens[pos][1] == ",":
                pos += 1
                continue
            break
        children = []
        if pos < len(tokens) and tokens[pos][1] == "{":
            children, pos = _parse_ascii_nodes(tokens, pos + 1)
        nodes.append(_Node(name, props, children))
    return nodes, pos


def _parse_ascii(text):
    nodes, _pos = _parse_ascii_nodes(_tokenize_ascii(text), 0)
    return nodes


# --------------------------------------------------------- extraction

def _numbers(node):
    """Flat numeric list of a Vertices-style node.

    Binary: one array property. ASCII: ``*N { a: ... }`` (the
    count is the node's own property, values live in child
    ``a``) or, in old files, plain comma-separated properties.
    """
    if node is None:
        return None
    array_child = node.child("a")
    if array_child is not None:
        return [float(value) for value in array_child.props
                if isinstance(value, (int, float))]
    for prop in node.props:
        if isinstance(prop, list):
            return prop
    values = [prop for prop in node.props
              if isinstance(prop, (int, float))]
    return values or None


def _triples(values):
    if values is None or len(values) % 3:
        return None
    return [tuple(float(c) for c in values[i:i + 3])
            for i in range(0, len(values), 3)]


def _pairs(values):
    if values is None or len(values) % 2:
        return None
    return [(float(values[i]), float(values[i + 1]))
            for i in range(0, len(values), 2)]


def _property_table(object_node):
    """Properties70/60 of a Model/Material -> {name: [values]}."""
    table = {}
    props70 = object_node.child("Properties70")
    if props70 is not None:
        for entry in props70.children_named("P"):
            if entry.props and isinstance(entry.props[0], str):
                # P: name, type, label, flags, value...
                table[entry.props[0]] = entry.props[4:]
    props60 = object_node.child("Properties60")
    if props60 is not None:
        for entry in props60.children_named("Property"):
            if entry.props and isinstance(entry.props[0], str):
                # Property: name, type, flags, value...
                table.setdefault(entry.props[0], entry.props[3:])
    return table


def _vec3(table, name, default):
    values = table.get(name) or []
    numbers = [float(v) for v in values
               if isinstance(v, (int, float))]
    if len(numbers) < 3:
        return default
    return tuple(numbers[:3])


def _model_transform(model_node):
    table = _property_table(model_node)
    return (_vec3(table, "Lcl Translation", (0.0, 0.0, 0.0)),
            _vec3(table, "Lcl Rotation", (0.0, 0.0, 0.0)),
            _vec3(table, "Lcl Scaling", (1.0, 1.0, 1.0)))


def _diffuse_color(material_node):
    table = _property_table(material_node)
    for key in ("DiffuseColor", "Diffuse"):
        values = table.get(key) or []
        numbers = [float(v) for v in values
                   if isinstance(v, (int, float))]
        if len(numbers) >= 3:
            return tuple(int(max(0.0, min(1.0, c)) * 255)
                         for c in numbers[:3])
    return None


def _layer_values(geometry, layer_name, data_name, index_name,
                  width):
    """First layer element -> (mapping, reference, data, indices)
    or None when absent/inconsistent (layer dropped)."""
    layer = geometry.child(layer_name)
    if layer is None:
        return None
    mapping_node = layer.child("MappingInformationType")
    reference_node = layer.child("ReferenceInformationType")
    mapping = (mapping_node.props[0]
               if mapping_node is not None and mapping_node.props
               else "ByPolygonVertex")
    reference = (reference_node.props[0]
                 if reference_node is not None
                 and reference_node.props else "Direct")
    if mapping not in ("ByPolygonVertex", "ByVertex", "ByVertice",
                       "ByPolygon", "AllSame"):
        return None  # e.g. ByEdge: unsupported, drop the layer
    raw = _numbers(layer.child(data_name))
    data = _triples(raw) if width == 3 else _pairs(raw)
    if not data:
        return None
    indices = None
    if reference == "IndexToDirect":
        raw_indices = _numbers(layer.child(index_name))
        if raw_indices is None:
            return None
        indices = [int(v) for v in raw_indices]
    elif reference != "Direct":
        return None
    return mapping, indices, data


def _layer_lookup(layer, corner, vertex, polygon):
    """Layer value for one polygon corner, or None if out of
    range (caller drops the whole layer then)."""
    if layer is None:
        return None
    mapping, indices, data = layer
    if mapping == "ByPolygonVertex":
        slot = corner
    elif mapping in ("ByVertex", "ByVertice"):
        slot = vertex
    elif mapping == "ByPolygon":
        slot = polygon
    else:  # AllSame
        slot = 0
    if indices is not None:
        if not 0 <= slot < len(indices):
            return None
        slot = indices[slot]
    if not 0 <= slot < len(data):
        return None
    return data[slot]


def _rotate(point, rotation_degrees):
    """Euler degrees, X applied first, then Y, then Z."""
    x, y, z = point
    rx, ry, rz = (math.radians(a) for a in rotation_degrees)
    cos, sin = math.cos(rx), math.sin(rx)
    y, z = y * cos - z * sin, y * sin + z * cos
    cos, sin = math.cos(ry), math.sin(ry)
    x, z = x * cos + z * sin, -x * sin + z * cos
    cos, sin = math.cos(rz), math.sin(rz)
    x, y = x * cos - y * sin, x * sin + y * cos
    return (x, y, z)


def _convert(point):
    """y-up/z-toward-viewer -> stratacam y-down/z-farther."""
    return (point[0], -point[1], -point[2])


def _finish(vertices, faces, normals, material, name, size, scale,
            pose):
    """Centre + scale to size, as importers._finish does."""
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
    return MeshGeometry(name=name, source_mesh=mesh,
                        material=material, **pose)


def _object_id(node):
    if node.props and isinstance(node.props[0], int):
        return node.props[0]
    return None


def load_fbx(path, size=220.0, scale=None, name=None, **pose):
    """Load an FBX 7.x model (binary or ASCII) as a MeshGeometry.

    Merges every ``Objects/Geometry`` mesh, applying its Model's
    Lcl Translation/Rotation/Scaling (via Connections, else the
    first Model), first normal/UV layer and basic diffuse colour.
    See the module docstring for the honest scope (no skeleton,
    animation or textures).
    size: largest dimension in scene pixels after scaling.
    scale: explicit unit->pixel factor, overrides size.
    name: geometry name. Default: file stem.
    **pose: Geometry pose parameters (x, y, z, rotation_y, ...).
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"load_fbx: no such file: {path}")
    data = path.read_bytes()
    if data.startswith(_MAGIC):
        roots = _parse_binary(data)
    else:
        text = data.decode("utf-8", errors="replace")
        if "Objects" not in text and "FBX" not in text:
            raise ValueError(f"load_fbx: not an FBX file: {path}")
        roots = _parse_ascii(text)

    objects = None
    connections_node = None
    for node in roots:
        if node.name == "Objects":
            objects = node
        elif node.name == "Connections":
            connections_node = node
    if objects is None:
        raise ValueError(f"load_fbx: no Objects section in {path}")

    geometries = [node for node in objects.children_named("Geometry")
                  if node.child("Vertices") is not None
                  and node.child("PolygonVertexIndex") is not None]
    if not geometries:
        raise ValueError(
            f"load_fbx: no Geometry with Vertices/"
            f"PolygonVertexIndex in {path}")
    models = {_object_id(node): node
              for node in objects.children_named("Model")}
    materials = {_object_id(node): node
                 for node in objects.children_named("Material")}

    # Connections OO: child id -> parent id (Geometry->Model,
    # Material->Model, Model->Model, ...). OP links (properties)
    # are not object parenting and are skipped.
    parent_of = {}
    if connections_node is not None:
        for link in connections_node.children_named("C"):
            if (len(link.props) >= 3 and link.props[0] == "OO"
                    and isinstance(link.props[1], int)
                    and isinstance(link.props[2], int)):
                parent_of.setdefault(link.props[1], link.props[2])
    first_model = next(iter(models.values()), None)
    # model id -> diffuse colour of a Material connected to it
    model_color = {}
    for material_id, material_node in materials.items():
        color = _diffuse_color(material_node)
        if color is not None and material_id in parent_of:
            model_color.setdefault(parent_of[material_id], color)
    first_color = None
    for material_node in materials.values():
        first_color = _diffuse_color(material_node)
        if first_color is not None:
            break

    vertices, normals, faces = [], [], []
    vertex_index = {}
    normals_ok = True
    base_color = None

    for geo_number, geometry in enumerate(geometries):
        positions = _triples(_numbers(geometry.child("Vertices")))
        raw_indices = _numbers(
            geometry.child("PolygonVertexIndex"))
        if not positions or raw_indices is None:
            raise ValueError(
                f"load_fbx: malformed Vertices/"
                f"PolygonVertexIndex in {path}")
        polygons = []
        current = []
        for value in raw_indices:
            index = int(value)
            if index < 0:
                current.append(~index)
                polygons.append(current)
                current = []
            else:
                current.append(index)
        if current:  # unterminated tail: keep it if usable
            polygons.append(current)
        polygons = [poly for poly in polygons if len(poly) >= 3]
        if not polygons:
            raise ValueError(
                f"load_fbx: no polygons in a Geometry in {path}")
        for poly in polygons:
            for index in poly:
                if not 0 <= index < len(positions):
                    raise ValueError(
                        f"load_fbx: polygon vertex index {index} "
                        f"out of range in {path}")

        model = models.get(parent_of.get(_object_id(geometry)),
                           first_model)
        if model is not None:
            translation, rotation, scaling = _model_transform(model)
        else:
            translation = (0.0, 0.0, 0.0)
            rotation = (0.0, 0.0, 0.0)
            scaling = (1.0, 1.0, 1.0)
        flip_winding = scaling[0] * scaling[1] * scaling[2] < 0

        def place(point):
            scaled = tuple(point[axis] * scaling[axis]
                           for axis in range(3))
            rotated = _rotate(scaled, rotation)
            return _convert(tuple(rotated[axis] + translation[axis]
                                  for axis in range(3)))

        def place_normal(normal):
            # Inverse-transpose of scale+rotation, then normalise.
            divided = tuple(
                normal[axis] / scaling[axis]
                if scaling[axis] else normal[axis]
                for axis in range(3))
            rotated = _convert(_rotate(divided, rotation))
            length = math.sqrt(sum(c * c for c in rotated)) or 1.0
            return tuple(c / length for c in rotated)

        normal_layer = _layer_values(
            geometry, "LayerElementNormal", "Normals",
            "NormalsIndex", 3)
        uv_layer = _layer_values(
            geometry, "LayerElementUV", "UV", "UVIndex", 2)
        if normal_layer is None:
            normals_ok = False

        color = model_color.get(_object_id(model)) \
            if model is not None else None
        if geo_number == 0:
            base_color = color if color is not None else first_color
            face_color = None
        else:
            face_color = color if color != base_color else None

        corner = 0
        for polygon_number, poly in enumerate(polygons):
            corners = []
            for index in poly:
                normal = _layer_lookup(normal_layer, corner, index,
                                       polygon_number)
                if normal_layer is not None and normal is None:
                    normals_ok = False  # inconsistent: drop layer
                    normal_layer = None
                uv = _layer_lookup(uv_layer, corner, index,
                                   polygon_number)
                if uv_layer is not None and uv is None:
                    uv_layer = None
                placed_normal = (place_normal(normal)
                                 if normal is not None else None)
                key = (geo_number, index, placed_normal)
                if key not in vertex_index:
                    vertex_index[key] = len(vertices)
                    vertices.append(place(positions[index]))
                    if placed_normal is not None:
                        normals.append(placed_normal)
                corners.append((vertex_index[key],
                                (uv[0], 1.0 - uv[1])
                                if uv is not None else None))
                corner += 1
            if flip_winding:
                corners.reverse()
            uvs = (tuple(uv for _index, uv in corners)
                   if all(uv is not None for _index, uv in corners)
                   else None)
            faces.append(Face(
                tuple(index for index, _uv in corners),
                color=face_color, uvs=uvs))

    if not normals_ok or len(normals) != len(vertices):
        normals = []
    material = Material(smooth_shading=bool(normals))
    if base_color is not None:
        material.color = base_color
    return _finish(vertices, faces, normals, material,
                   name or path.stem, size, scale, pose)
