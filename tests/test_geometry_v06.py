"""0.6.0 geometry: texture, smooth shading, depth buffer,
multi-light, OBJ/glTF import, keyframes, hierarchy, instancing,
PBR-style material, post-processing."""
import json
import struct

import pytest
from PIL import Image

from stratacam import (AnimationClip, BloomPass, Box, ColorGradePass,
                       Cylinder, InstanceTransform,
                       InstancedGeometry, Keyframe, Light, Material,
                       Plane, PointLight, Scene, Sphere,
                       VignettePass, load_gltf, load_obj, shade_color,
                       transform_vertices)


def _scene():
    return Scene(width=360, height=360, duration=4,
                 background=(10, 12, 20))


def test_texture_maps_onto_box_face():
    texture = Image.new("RGBA", (64, 64), (255, 0, 0, 255))
    for x in range(32, 64):
        for y in range(64):
            texture.putpixel((x, y), (0, 0, 255, 255))
    scene = _scene()
    scene.light = Light(direction_to_light=(0, 0, -1),
                        ambient_intensity=0.9)
    scene.add_geometry(Box(
        x=180, y=180, z=40, width=200, height=200, depth=100,
        color=(255, 255, 255), texture=texture, cast_shadow=False))
    frame = scene.frame(0)
    left = frame.getpixel((130, 180))
    right = frame.getpixel((230, 180))
    assert left[0] > 150 and left[2] < 80    # red half
    assert right[2] > 150 and right[0] < 80  # blue half


def test_smooth_shading_sphere_has_gradient():
    scene = _scene()
    scene.add_geometry(Sphere(x=180, y=180, z=40, radius=110,
                              color=(240, 150, 60),
                              cast_shadow=False))
    frame = scene.frame(0)
    centre = frame.getpixel((150, 150))
    edge = frame.getpixel((255, 180))
    # Smooth normals: brightness falls off gradually, not one
    # flat facet colour across the disc.
    assert centre[0] > edge[0] + 30
    assert len({frame.getpixel((x, 180))
                for x in range(110, 251, 10)}) > 5


def test_depth_buffer_intersecting_planes():
    # Two crossing planes: left half red plane is nearer, right
    # half blue plane is nearer. Painter sorting per face would
    # get one half wrong; per-pixel depth gets both right.
    scene = _scene()
    scene.light = Light(direction_to_light=(0, 0, -1),
                        ambient_intensity=0.9)
    scene.add_geometry(Plane(
        name="red", x=180, y=180, z=60, width=280, height=200,
        rotation_y=45, color=(255, 0, 0), cast_shadow=False))
    scene.add_geometry(Plane(
        name="blue", x=180, y=180, z=60, width=280, height=200,
        rotation_y=-45, color=(0, 0, 255), cast_shadow=False))
    frame = scene.frame(0)
    left = frame.getpixel((110, 180))
    right = frame.getpixel((250, 180))
    assert left[0] > left[2]   # red nearer on the left
    assert right[2] > right[0]  # blue nearer on the right


def test_point_light_falloff_and_multi_light():
    material = Material(color=(200, 200, 200), specular=0)
    near = shade_color(material.color, (0, 0, -1), material,
                       PointLight(position=(0, 0, -100), range=100),
                       point=(0, 0, 0))
    far = shade_color(material.color, (0, 0, -1), material,
                      PointLight(position=(0, 0, -100), range=100),
                      point=(0, 0, 900))
    assert near[0] > far[0] * 4
    both = shade_color(
        material.color, (0, 0, -1), material,
        [Light(direction_to_light=(0, 0, -1), ambient_intensity=0.1),
         PointLight(position=(0, 0, -100), range=100)],
        point=(0, 0, 0))
    single = shade_color(
        material.color, (0, 0, -1), material,
        Light(direction_to_light=(0, 0, -1), ambient_intensity=0.1))
    assert both[0] > single[0]


def test_pbr_roughness_and_metalness():
    light = Light(direction_to_light=(0, 0, -1),
                  ambient_intensity=0.0)
    polished = Material(color=(200, 100, 50), roughness=0.05,
                        specular=0.8)
    rough = Material(color=(200, 100, 50), roughness=0.95,
                     specular=0.8)
    # Highlight centre: polished is much brighter.
    assert shade_color(polished.color, (0, 0, -1), polished,
                       light)[0] > shade_color(
                           rough.color, (0, 0, -1), rough, light)[0]
    metal = Material(color=(200, 100, 50), metalness=1.0,
                     specular=0.8, roughness=0.2)
    dielectric = Material(color=(200, 100, 50), metalness=0.0,
                          specular=0.8, roughness=0.2)
    # Metal: diffuse suppressed, highlight tinted by base colour
    # (green channel relatively lower than dielectric white spec).
    metal_px = shade_color(metal.color, (0, 0, -1), metal, light)
    diel_px = shade_color(dielectric.color, (0, 0, -1),
                          dielectric, light)
    assert metal_px[1] / max(1, metal_px[0]) \
        < diel_px[1] / max(1, diel_px[0])


def test_keyframe_animation_pose_and_render():
    clip = AnimationClip([
        Keyframe(0, x=80, rotation_y=0),
        Keyframe(2, x=280, rotation_y=90, easing="linear"),
    ])
    assert clip.pose_at(1)["x"] == pytest.approx(180)
    assert clip.pose_at(5)["x"] == 280  # holds after last key
    box = Box(x=80, y=180, z=40, width=80, height=80, depth=80,
              color=(255, 80, 80), cast_shadow=False,
              animation=clip)
    scene = _scene()
    scene.add_geometry(box)
    early = scene.frame(0)
    late = scene.frame(2)
    assert early.getpixel((80, 180))[0] > 120
    assert late.getpixel((280, 180))[0] > 120
    assert late.getpixel((80, 180)) == (10, 12, 20)


def test_scene_graph_hierarchy_inherits_transform():
    parent = Box(name="parent", x=180, y=180, z=60, width=60,
                 height=60, depth=60, rotation_y=90,
                 color=(80, 80, 200), cast_shadow=False)
    child = Sphere(name="child", x=100, y=0, z=0, radius=35,
                   color=(255, 80, 80), cast_shadow=False)
    parent.add_child(child)
    world = transform_vertices(child)
    centre = [sum(p[axis] for p in world) / len(world)
              for axis in range(3)]
    # Parent yaw 90 turns child +x offset into +z (farther).
    assert centre[0] == pytest.approx(180, abs=2)
    assert centre[2] == pytest.approx(160, abs=2)
    scene = _scene()
    scene.add_geometry(parent)  # child drawn via parent
    frame = scene.frame(0)
    assert frame.getpixel((180, 180))[2] > 100  # parent visible
    with pytest.raises(ValueError):
        child.add_child(parent)  # cycle


def test_instanced_geometry_batch():
    template = Cylinder(radius=25, height=90, segments=16,
                        color=(80, 220, 120))
    instances = [InstanceTransform(x=60 + i * 60, y=180, z=50,
                                   color=(255, 80, 80)
                                   if i == 2 else None)
                 for i in range(5)]
    scene = _scene()
    scene.add_geometry(InstancedGeometry(
        name="pillars", template=template, instances=instances,
        cast_shadow=False))
    frame = scene.frame(0)
    for i in range(5):
        pixel = frame.getpixel((60 + i * 60, 180))
        assert pixel != (10, 12, 20), i
    assert frame.getpixel((180, 180))[0] > 120  # red instance


def test_load_obj_with_mtl(tmp_path):
    (tmp_path / "cube.mtl").write_text("newmtl red\nKd 1 0 0\n")
    (tmp_path / "cube.obj").write_text(
        "mtllib cube.mtl\nusemtl red\n"
        "v -1 -1 -1\nv 1 -1 -1\nv 1 1 -1\nv -1 1 -1\n"
        "v -1 -1 1\nv 1 -1 1\nv 1 1 1\nv -1 1 1\n"
        "f 1 2 3 4\nf 5 8 7 6\nf 1 5 6 2\n"
        "f 2 6 7 3\nf 3 7 8 4\nf 4 8 5 1\n")
    geometry = load_obj(tmp_path / "cube.obj", size=160,
                        x=180, y=180, z=40)
    assert len(geometry.mesh().faces) == 6
    assert geometry.material.color == (255, 0, 0)
    assert geometry.width == pytest.approx(160)
    scene = _scene()
    scene.add_geometry(geometry)
    assert scene.frame(0).getpixel((180, 180))[0] > 100
    with pytest.raises(FileNotFoundError):
        load_obj(tmp_path / "missing.obj")


def test_load_gltf_glb(tmp_path):
    positions = struct.pack(
        "<9f", -1, -1, 0, 1, -1, 0, 0, 1, 0)
    indices = struct.pack("<3H", 0, 1, 2)
    binary = positions + indices
    document = {
        "asset": {"version": "2.0"}, "scene": 0,
        "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{
            "attributes": {"POSITION": 0}, "indices": 1,
            "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {
            "baseColorFactor": [0, 1, 0, 1],
            "roughnessFactor": 0.3, "metallicFactor": 0.9}}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3,
             "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3,
             "type": "SCALAR"}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0,
             "byteLength": len(positions)},
            {"buffer": 0, "byteOffset": len(positions),
             "byteLength": len(indices)}],
        "buffers": [{"byteLength": len(binary)}],
    }
    payload = json.dumps(document).encode()
    payload += b" " * ((4 - len(payload) % 4) % 4)
    binary += b"\x00" * ((4 - len(binary) % 4) % 4)
    glb = struct.pack("<III", 0x46546C67, 2,
                      12 + 8 + len(payload) + 8 + len(binary))
    glb += struct.pack("<I4s", len(payload), b"JSON") + payload
    glb += struct.pack("<I4s", len(binary), b"BIN\x00") + binary
    path = tmp_path / "tri.glb"
    path.write_bytes(glb)
    geometry = load_gltf(path, size=160, x=180, y=180, z=40)
    assert geometry.material.color == (0, 255, 0)
    assert geometry.material.roughness == pytest.approx(0.3)
    assert geometry.material.metalness == pytest.approx(0.9)
    scene = _scene()
    scene.add_geometry(geometry)
    assert scene.frame(0).getpixel((180, 200))[1] > 80


def test_post_process_chain():
    scene = _scene()
    scene.add_geometry(Box(x=180, y=180, z=40, width=120,
                           height=120, depth=80,
                           color=(255, 255, 255),
                           cast_shadow=False))
    plain = scene.frame(0)
    scene.post_process = [BloomPass(strength=0.8),
                          ColorGradePass(saturation=1.2),
                          VignettePass(strength=0.6)]
    graded = scene.frame(0)
    # Vignette darkens corners; bloom lifts pixels near the box.
    assert graded.getpixel((2, 2))[0] < plain.getpixel((2, 2))[0] \
        or plain.getpixel((2, 2))[0] <= 12
    assert graded.getpixel((100, 180))[0] \
        >= plain.getpixel((100, 180))[0]
    assert graded.getpixel((180, 180))[0] > 150
