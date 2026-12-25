"""FBX import: binary 7.x (incl. zlib arrays, 64-bit headers)
and ASCII, built from minimal hand-written files.

The binary writer below is a tiny FBX node encoder, just enough
to produce valid files for load_fbx: header, node records with
typed properties, null-record child terminators.
"""
import struct
import zlib

import pytest

from stratacam.geometry.fbx import load_fbx

# ------------------------------------------------------ FBX writer

_ARRAY_FORMATS = {"f": "f", "d": "d", "l": "q", "i": "i", "b": "B"}


def _prop(kind, value, compress=False):
    if kind == "L":
        return b"L" + struct.pack("<q", value)
    if kind == "I":
        return b"I" + struct.pack("<i", value)
    if kind == "D":
        return b"D" + struct.pack("<d", value)
    if kind == "S":
        raw = value.encode("utf-8")
        return b"S" + struct.pack("<I", len(raw)) + raw
    if kind in _ARRAY_FORMATS:
        fmt = _ARRAY_FORMATS[kind]
        raw = struct.pack("<" + fmt * len(value), *value)
        if compress:
            stored = zlib.compress(raw)
            return (kind.encode()
                    + struct.pack("<III", len(value), 1, len(stored))
                    + stored)
        return (kind.encode()
                + struct.pack("<III", len(value), 0, len(raw))
                + raw)
    raise AssertionError(kind)


def _node(name, props=(), children=(), start=0, version=7400):
    """Encode one node record placed at absolute offset start."""
    wide = version >= 7500
    header = 25 if wide else 13
    props_blob = b"".join(props)
    body_start = start + header + len(name) + len(props_blob)
    children_blob = b""
    pos = body_start
    for child_name, child_props, child_children in children:
        blob = _node(child_name, child_props, child_children,
                     start=pos, version=version)
        children_blob += blob
        pos += len(blob)
    if children:
        children_blob += b"\x00" * header  # null record
    end_offset = body_start + len(children_blob)
    if wide:
        head = struct.pack("<QQQB", end_offset, len(props),
                           len(props_blob), len(name))
    else:
        head = struct.pack("<IIIB", end_offset, len(props),
                           len(props_blob), len(name))
    return head + name.encode() + props_blob + children_blob


def _binary_fbx(objects_children, connections=(), version=7400):
    header = b"Kaydara FBX Binary  \x00\x1a\x00" + struct.pack(
        "<I", version)
    top = [("Objects", (), objects_children)]
    if connections:
        top.append(("Connections", (), connections))
    blob = b""
    pos = len(header)
    for name, props, children in top:
        encoded = _node(name, props, children, start=pos,
                        version=version)
        blob += encoded
        pos += len(encoded)
    blob += b"\x00" * (25 if version >= 7500 else 13)
    return header + blob


def _p_entry(name, values):
    return ("P", (_prop("S", name), _prop("S", name),
                  _prop("S", ""), _prop("S", "A"))
            + tuple(_prop("D", v) for v in values), ())


def _cube_geometry(geo_id=100, normals=True, uvs=True,
                   compress_vertices=False):
    # Unit cube centred on origin, 6 quad faces, outward winding.
    vertices = [
        -0.5, -0.5, -0.5, 0.5, -0.5, -0.5,
        0.5, 0.5, -0.5, -0.5, 0.5, -0.5,
        -0.5, -0.5, 0.5, 0.5, -0.5, 0.5,
        0.5, 0.5, 0.5, -0.5, 0.5, 0.5,
    ]
    faces = [(0, 1, 2, 3), (5, 4, 7, 6), (4, 0, 3, 7),
             (1, 5, 6, 2), (3, 2, 6, 7), (4, 5, 1, 0)]
    indices = []
    for face in faces:
        indices.extend(face[:-1])
        indices.append(~face[-1])  # negative = polygon end
    children = [
        ("Vertices",
         (_prop("d", vertices, compress=compress_vertices),), ()),
        ("PolygonVertexIndex", (_prop("i", indices),), ()),
    ]
    if normals:
        face_normals = [(0, 0, -1), (0, 0, 1), (-1, 0, 0),
                        (1, 0, 0), (0, 1, 0), (0, -1, 0)]
        flat = []
        for normal in face_normals:
            flat.extend(normal * 4)  # ByPolygonVertex: per corner
        children.append(("LayerElementNormal", (), (
            ("MappingInformationType",
             (_prop("S", "ByPolygonVertex"),), ()),
            ("ReferenceInformationType",
             (_prop("S", "Direct"),), ()),
            ("Normals", (_prop("d", [float(v) for v in flat]),), ()),
        )))
    if uvs:
        # One UV per corner, IndexToDirect into a 4-entry table.
        table = [0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
        uv_index = [0, 1, 2, 3] * 6
        children.append(("LayerElementUV", (), (
            ("MappingInformationType",
             (_prop("S", "ByPolygonVertex"),), ()),
            ("ReferenceInformationType",
             (_prop("S", "IndexToDirect"),), ()),
            ("UV", (_prop("d", table),), ()),
            ("UVIndex", (_prop("i", uv_index),), ()),
        )))
    return ("Geometry",
            (_prop("L", geo_id),
             _prop("S", "Cube\x00\x01Geometry"),
             _prop("S", "Mesh")),
            tuple(children))


def _model(model_id=200, translation=(0, 0, 0), rotation=(0, 0, 0),
           scaling=(1, 1, 1)):
    return ("Model",
            (_prop("L", model_id),
             _prop("S", "Cube\x00\x01Model"),
             _prop("S", "Mesh")),
            (("Properties70", (), (
                _p_entry("Lcl Translation", translation),
                _p_entry("Lcl Rotation", rotation),
                _p_entry("Lcl Scaling", scaling),
            )),))


def _material(material_id=300, diffuse=(1.0, 0.5, 0.0)):
    return ("Material",
            (_prop("L", material_id),
             _prop("S", "Mat\x00\x01Material"),
             _prop("S", "")),
            (("Properties70", (), (
                _p_entry("DiffuseColor", diffuse),)),))


def _oo(child_id, parent_id):
    return ("C", (_prop("S", "OO"), _prop("L", child_id),
                  _prop("L", parent_id)), ())


def _write(tmp_path, data, name="cube.fbx"):
    path = tmp_path / name
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_bytes(data)
    return path


# ------------------------------------------------------------ tests

def test_binary_cube_normals_uvs_material(tmp_path):
    data = _binary_fbx(
        [_cube_geometry(compress_vertices=True), _model(),
         _material()],
        connections=[_oo(100, 200), _oo(300, 200)])
    geometry = load_fbx(_write(tmp_path, data), size=200,
                        x=180, y=180)
    mesh = geometry.mesh()
    assert geometry.name == "cube"
    assert geometry.x == 180
    # 6 quad faces kept as polygons; corner normals split the
    # 8 source vertices into 24 (4 per face).
    assert len(mesh.faces) == 6
    assert all(len(face.indices) == 4 for face in mesh.faces)
    assert len(mesh.vertices) == 24
    assert mesh.normals is not None
    assert len(mesh.normals) == 24
    assert geometry.material.smooth_shading is True
    # DiffuseColor (1, 0.5, 0) -> RGB bytes.
    assert geometry.material.color == (255, 127, 0)
    # Largest dimension scaled to size, centred on origin.
    for axis in range(3):
        values = [v[axis] for v in mesh.vertices]
        assert max(values) - min(values) == pytest.approx(200)
        assert (max(values) + min(values)) / 2 == pytest.approx(0)
    # UV v flipped: file (0, 0) -> stratacam (0, 1).
    assert mesh.faces[0].uvs[0] == (0.0, 1.0)
    assert mesh.faces[0].uvs[2] == (1.0, 0.0)
    # Coordinate conversion (x, -y, -z): the -z face in FBX is
    # the +z (far) face in stratacam, its normal flips with it.
    assert mesh.normals[0] == (0.0, 0.0, 1.0)


def test_binary_model_scaling_and_rotation(tmp_path):
    # No Connections: first Model applies. Non-uniform scaling
    # survives the size normalisation as proportions.
    data = _binary_fbx(
        [_cube_geometry(normals=False, uvs=False),
         _model(translation=(10, 20, 30), scaling=(2, 1, 1))])
    geometry = load_fbx(_write(tmp_path, data), size=200)
    mesh = geometry.mesh()
    assert len(mesh.vertices) == 8  # no normals: no splitting
    assert len(mesh.faces) == 6
    assert mesh.normals is None
    extents = [max(v[a] for v in mesh.vertices)
               - min(v[a] for v in mesh.vertices) for a in range(3)]
    assert extents == pytest.approx([200, 100, 100])

    # 90-degree rotation about z swaps x/y extents of the
    # x-stretched cube.
    data = _binary_fbx(
        [_cube_geometry(normals=False, uvs=False),
         _model(rotation=(0, 0, 90), scaling=(2, 1, 1))])
    geometry = load_fbx(_write(tmp_path, data, "rot.fbx"),
                        size=200)
    mesh = geometry.mesh()
    extents = [max(v[a] for v in mesh.vertices)
               - min(v[a] for v in mesh.vertices) for a in range(3)]
    assert extents == pytest.approx([100, 200, 100])


def test_binary_7500_wide_headers_tetrahedron(tmp_path):
    vertices = [0.0, 0.0, 0.0, 2.0, 0.0, 0.0,
                0.0, 2.0, 0.0, 0.0, 0.0, 2.0]
    indices = [0, 2, ~1, 0, 1, ~3, 0, 3, ~2, 1, 2, ~3]
    geometry_node = (
        "Geometry",
        (_prop("L", 100), _prop("S", "Tet\x00\x01Geometry"),
         _prop("S", "Mesh")),
        (("Vertices", (_prop("d", vertices, compress=True),), ()),
         ("PolygonVertexIndex",
          (_prop("i", indices, compress=True),), ())))
    data = _binary_fbx([geometry_node], version=7700)
    geometry = load_fbx(_write(tmp_path, data, "tet.fbx"),
                        scale=10)
    mesh = geometry.mesh()
    assert len(mesh.vertices) == 4
    assert len(mesh.faces) == 4
    # scale=10 overrides size; centred: x spans -10..10.
    xs = [v[0] for v in mesh.vertices]
    assert min(xs) == pytest.approx(-10)
    assert max(xs) == pytest.approx(10)
    # (x, -y, -z): source +y vertex ends up at negative y.
    ys = sorted(v[1] for v in mesh.vertices)
    assert ys[0] == pytest.approx(-10)


ASCII_FBX = """; FBX 7.4.0 project file
FBXHeaderExtension:  {
    FBXHeaderVersion: 1003
    FBXVersion: 7400
}
Objects:  {
    Geometry: 100, "Geometry::Tet", "Mesh" {
        Vertices: *12 {
            a: 0,0,0,2,0,0,0,2,0,0,0,2
        }
        PolygonVertexIndex: *12 {
            a: 0,2,-2,0,1,-4,0,3,-3,1,2,-4
        }
        LayerElementNormal: 0 {
            MappingInformationType: "ByVertex"
            ReferenceInformationType: "Direct"
            Normals: *12 {
                a: 0,0,1,0,0,1,0,0,1,0,0,1
            }
        }
    }
    Model: 200, "Model::Tet", "Mesh" {
        Properties70:  {
            P: "Lcl Scaling", "Lcl Scaling", "", "A",1,2,1
        }
    }
}
Connections:  {
    C: "OO",100,200
}
"""


def test_ascii_fbx(tmp_path):
    geometry = load_fbx(_write(tmp_path, ASCII_FBX, "tet.fbx"),
                        size=100)
    mesh = geometry.mesh()
    assert len(mesh.vertices) == 4
    assert len(mesh.faces) == 4
    assert mesh.normals is not None
    # ByVertex normal (0,0,1) -> converted (0,0,-1).
    assert mesh.normals[0] == pytest.approx((0.0, 0.0, -1.0))
    # Lcl Scaling y x2: y is the largest dimension (= size),
    # x extent is half of it.
    extents = [max(v[a] for v in mesh.vertices)
               - min(v[a] for v in mesh.vertices) for a in range(3)]
    assert extents[1] == pytest.approx(100)
    assert extents[0] == pytest.approx(50)


def test_binary_cube_renders(tmp_path):
    from stratacam import Scene

    data = _binary_fbx(
        [_cube_geometry(), _model(rotation=(20, 30, 0)),
         _material()],
        connections=[_oo(100, 200), _oo(300, 200)])
    geometry = load_fbx(_write(tmp_path, data), size=200,
                        x=180, y=180, z=40)
    scene = Scene(width=360, height=360, duration=1)
    scene.add_geometry(geometry)
    frame = scene.frame(0)
    colours = {frame.getpixel((x, y))
               for x in range(90, 271, 15)
               for y in range(90, 271, 15)}
    assert len(colours) > 3  # shaded cube, not a blank frame


def test_load_fbx_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_fbx(tmp_path / "missing.fbx")
    garbage = _write(tmp_path, b"not a model at all", "bad.fbx")
    with pytest.raises(ValueError):
        load_fbx(garbage)
    empty = _write(tmp_path, _binary_fbx([]), "empty.fbx")
    with pytest.raises(ValueError):
        load_fbx(empty)
    truncated = _write(
        tmp_path,
        _binary_fbx([_cube_geometry()])[:60], "cut.fbx")
    with pytest.raises(ValueError):
        load_fbx(truncated)
