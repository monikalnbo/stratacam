"""0.7.0: shadow maps, spot/ambient, AA, normal/env/mirror,
video layer, layer transitions, glTF skin/animation."""
import json
import struct

import numpy as np
from PIL import Image

from stratacam import (AmbientLight, Box, Layer, Light, Material,
                       Plane, Scene, SpotLight, Sphere, Transition,
                       load_gltf)


def _ground_scene(cast_shadow):
    scene = Scene(width=270, height=480, duration=1,
                  background=(30, 30, 40))
    scene.add_light(Light(direction_to_light=(-0.5, -1, -0.2),
                          cast_shadow=cast_shadow,
                          ambient_intensity=0.3))
    scene.add_geometry(Box(
        name="ground", x=135, y=380, z=60, width=270, height=20,
        depth=220, color=(190, 190, 200), cast_shadow=False))
    scene.add_geometry(Box(
        name="box", x=120, y=250, z=40, width=80, height=80,
        depth=80, rotation_y=20, color=(220, 120, 80)))
    return scene


def test_shadow_map_darkens_ground():
    lit = np.asarray(_ground_scene(False).frame(0)).astype(float)
    shadowed = np.asarray(_ground_scene(True).frame(0)).astype(float)
    assert shadowed[365:375].mean() < lit[365:375].mean() - 3


def test_spot_and_ambient_and_reflection():
    scene = Scene(width=270, height=480, duration=1,
                  background=(10, 10, 20))
    scene.add_light(AmbientLight(
        intensity=0.2, sky_color=(180, 200, 255),
        ground_color=(60, 50, 40)))
    scene.add_light(SpotLight(position=(135, 40, -80),
                              target=(135, 260, 40), angle=30,
                              cast_shadow=True, intensity=1.4))
    scene.add_geometry(Sphere(
        name="s", x=135, y=240, z=40, width=130, height=130,
        depth=130, material=Material(
            color=(200, 200, 220), reflectivity=0.7,
            roughness=0.15, metalness=0.6, edge_width=0)))
    frame = np.asarray(scene.frame(0)).astype(float)
    assert frame[200:280, 100:170].mean() > 40


def test_antialias_smooths_edges():
    def edge_steps(antialias):
        scene = Scene(width=270, height=480, duration=1,
                      background=(0, 0, 0), antialias=antialias)
        scene.add_geometry(Box(
            name="b", x=135, y=240, z=40, width=100, height=100,
            depth=100, rotation_z=30, color=(255, 255, 255),
            material=Material(color=(255, 255, 255), diffuse=0,
                              specular=0, edge_width=0),
            cast_shadow=False))
        scene.light = Light(ambient_intensity=1.0)
        row = np.asarray(scene.frame(0))[200, :, 0].astype(float)
        intermediate = ((row > 20) & (row < 235)).sum()
        return intermediate
    assert edge_steps(2) > edge_steps(1)


def test_normal_map_and_mirror():
    normal = Image.new("RGB", (32, 32), (200, 128, 255))
    scene = Scene(width=270, height=480, duration=1,
                  background=(20, 20, 30))
    scene.add_geometry(Box(
        name="b", x=135, y=180, z=40, width=110, height=110,
        depth=60, material=Material(
            color=(180, 160, 140), normal_map=normal,
            normal_strength=1.5, edge_width=0), cast_shadow=False))
    scene.add_geometry(Plane(
        name="mirror", x=135, y=360, z=50, width=220, height=120,
        depth=5, material=Material(color=(160, 180, 200),
                                   mirror=True, reflectivity=0.8,
                                   edge_width=0),
        cast_shadow=False))
    frame = np.asarray(scene.frame(0)).astype(float)
    assert frame[140:220, 90:180].std() > 1
    assert frame[320:400, 60:210].mean() > 25


def test_layer_transitions_and_video(tmp_path):
    import subprocess

    import imageio_ffmpeg
    video = tmp_path / "clip.mp4"
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "lavfi",
         "-i", "color=c=red:s=64x64:d=1:r=10",
         "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=1:r=10",
         "-filter_complex", "[0][1]concat=n=2:v=1:a=0",
         "-pix_fmt", "yuv420p", str(video)],
        check=True, capture_output=True)
    scene = Scene(width=128, height=128, duration=2,
                  background=(0, 0, 0))
    scene.add_layer(Layer(
        name="vid", x=0, y=0, z=10, width=128, height=128,
        video=str(video),
        transition_in=Transition(kind="wipe", start=0, duration=1)))
    early = np.asarray(scene.frame(0.1)).astype(float)
    late = np.asarray(scene.frame(1.5)).astype(float)
    assert late[:, :, 2].mean() > 100  # blue half of the clip
    assert early.mean() < late.mean()


def _write_skinned_gltf(path):
    positions = [(-0.5, 0, 0), (0.5, 0, 0), (0, 1, 0)]
    joints = [(0, 0, 0, 0)] * 3
    weights = [(1, 0, 0, 0)] * 3
    indices = [0, 1, 2]
    times = [0.0, 1.0]
    rotations = [(0, 0, 0, 1), (0, 0, 0.7071, 0.7071)]
    ibm = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    chunks = []
    views, accessors = [], []

    def add(data, component, type_name, count):
        offset = sum(len(chunk) for chunk in chunks)
        chunks.append(data)
        views.append({"buffer": 0, "byteOffset": offset,
                      "byteLength": len(data)})
        accessors.append({"bufferView": len(views) - 1,
                          "componentType": component,
                          "type": type_name, "count": count})
        return len(accessors) - 1

    pos = add(struct.pack("<9f", *[c for p in positions for c in p]),
              5126, "VEC3", 3)
    jnt = add(struct.pack("<12B", *[c for j in joints for c in j]),
              5121, "VEC4", 3)
    wgt = add(struct.pack("<12f", *[c for w in weights for c in w]),
              5126, "VEC4", 3)
    idx = add(struct.pack("<3H", *indices), 5123, "SCALAR", 3)
    tim = add(struct.pack("<2f", *times), 5126, "SCALAR", 2)
    rot = add(struct.pack("<8f", *[c for r in rotations for c in r]),
              5126, "VEC4", 2)
    ibm_acc = add(struct.pack("<16f", *ibm), 5126, "MAT4", 1)
    binary = b"".join(chunks)
    import base64
    document = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0, 1]}],
        "nodes": [{"mesh": 0, "skin": 0}, {"name": "joint"}],
        "meshes": [{"primitives": [{
            "attributes": {"POSITION": pos, "JOINTS_0": jnt,
                           "WEIGHTS_0": wgt},
            "indices": idx}]}],
        "skins": [{"joints": [1], "inverseBindMatrices": ibm_acc}],
        "animations": [{
            "channels": [{"sampler": 0, "target": {
                "node": 1, "path": "rotation"}}],
            "samplers": [{"input": tim, "output": rot,
                          "interpolation": "LINEAR"}]}],
        "buffers": [{"uri": "data:application/octet-stream;base64,"
                      + base64.b64encode(binary).decode(),
                     "byteLength": len(binary)}],
        "bufferViews": views, "accessors": accessors,
    }
    path.write_text(json.dumps(document))


def test_gltf_skin_animation(tmp_path):
    from stratacam.geometry import transform_vertices
    model = tmp_path / "skinned.gltf"
    _write_skinned_gltf(model)
    geometry = load_gltf(model, size=100)
    assert geometry.rig is not None
    at_start = transform_vertices(geometry, 0.0)
    at_end = transform_vertices(geometry, 0.99)
    moved = max(abs(a[axis] - b[axis])
                for a, b in zip(at_start, at_end) for axis in range(3))
    assert moved > 5
