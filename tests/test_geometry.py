"""Geometry domain: meshes, true orbit rotation, lighting, shadow."""
import pytest
from PIL import Image, ImageDraw

from stratacam import (Box, Camera, Cube, Cylinder, Layer, Light,
                       Material, Plane, Prism, Scene, Sphere,
                       face_normal, shade_color, transform_vertices)


def _inward_faces(shape):
    mesh = shape.mesh()
    inward = 0
    for face in mesh.faces:
        points = [mesh.vertices[i] for i in face.indices]
        centroid = tuple(sum(p[k] for p in points) / len(points)
                         for k in range(3))
        normal = face_normal(mesh.vertices, face)
        if sum(normal[k] * centroid[k] for k in range(3)) < -1e-6:
            inward += 1
    return inward


def test_meshes_have_outward_normals():
    shapes = [
        Box(width=100, height=80, depth=60),
        Cube(size=50),
        Sphere(radius=40),
        Prism(width=100, height=80, depth=60),
        Cylinder(radius=40, height=90),
    ]
    for shape in shapes:
        assert _inward_faces(shape) == 0, type(shape).__name__
    assert len(Box().mesh().faces) == 6
    assert len(Prism().mesh().faces) == 5
    assert len(Plane(width=100, height=60).mesh().faces) == 1


def test_geometry_parameter_validation():
    with pytest.raises(ValueError):
        Sphere(radius=0)
    with pytest.raises(ValueError):
        Material(diffuse=2)
    with pytest.raises(ValueError):
        Light(direction_to_light=(0, 0, 0))
    with pytest.raises(ValueError):
        Layer(name="bad", geometry=Box(),
              image=Image.new("RGBA", (10, 10)))
    with pytest.raises(TypeError):
        Layer(name="bad", geometry="not-a-shape")


def test_rotation_moves_vertices_in_depth():
    box = Box(name="box", x=270, y=480, z=50, width=100,
              height=100, depth=100, rotation_y=90)
    world = transform_vertices(box)
    xs = [p[0] for p in world]
    zs = [p[2] for p in world]
    # A 90-degree yaw swaps width into depth.
    assert max(xs) - min(xs) == pytest.approx(100, abs=1)
    assert max(zs) - min(zs) == pytest.approx(100, abs=1)
    spun = Box(name="spin", x=0, y=0, z=0, width=100, height=10,
               depth=10, rotation_y_speed=90)
    world = transform_vertices(spun, time_seconds=1.0)
    assert max(p[2] for p in world) - min(p[2] for p in world) \
        == pytest.approx(100, abs=1)


def _box_scene():
    scene = Scene(width=540, height=960, duration=4,
                  background=(10, 12, 20))
    scene.add_geometry(Box(
        name="box", x=270, y=480, z=50, width=200, height=200,
        depth=180, color=(45, 180, 190), shadow_ground_y=760))
    return scene


def test_orbit_reveals_side_and_top_faces():
    scene = _box_scene()
    front = scene.frame(0)
    # Front view: only the front face, one flat colour at centre,
    # background just left of the box.
    assert front.getpixel((270, 480))[1] > 100
    assert front.getpixel((150, 480)) == (10, 12, 20)

    scene.camera = Camera().orbit(start=0, duration=1,
                                  angle_degrees=38,
                                  pitch_degrees=22)
    side = scene.frame(1)
    # True rotation: left face now occupies pixels left of the
    # front face, top face pixels above it, each shaded
    # differently from the front face.
    left_face = side.getpixel((180, 500))
    top_face = side.getpixel((270, 380))
    front_face = side.getpixel((320, 500))
    assert left_face != (10, 12, 20)
    assert top_face != (10, 12, 20)
    assert len({left_face, top_face, front_face}) == 3


def test_lighting_faces_toward_light_are_brighter():
    material = Material(color=(200, 100, 50), specular=0)
    light = Light(direction_to_light=(0, 0, -1),
                  ambient_intensity=0.2)
    facing = shade_color(material.color, (0, 0, -1), material, light)
    edge_on = shade_color(material.color, (1, 0, 0), material, light)
    away = shade_color(material.color, (0, 0, 1), material, light)
    assert facing[0] > edge_on[0] > 0
    assert edge_on[0] == away[0]  # ambient only


def test_shadow_lands_on_ground():
    scene = Scene(width=540, height=960, duration=2,
                  background=(200, 200, 200))
    scene.add_geometry(Box(
        name="box", x=270, y=400, z=50, width=160, height=160,
        depth=140, color=(45, 180, 190), shadow_ground_y=700,
        shadow_opacity=0.5, shadow_blur=4))
    frame = scene.frame(0)
    # Shadow cast away from the light onto the ground plane
    # (projected above ground_y on screen: it lands farther away).
    assert frame.getpixel((375, 660))[0] < 170
    # Far from the shadow: untouched background.
    assert frame.getpixel((40, 700)) == (200, 200, 200)


def test_geometry_with_image_card_and_hitchcock():
    card = Image.new("RGBA", (200, 140), (240, 200, 90, 255))
    ImageDraw.Draw(card).ellipse([60, 30, 140, 110],
                                 fill=(200, 80, 60, 255))
    scene = Scene(width=540, height=960, duration=6,
                  background=(12, 14, 24))
    scene.add_geometry(Box(
        name="subject", x=200, y=480, z=40, width=180, height=180,
        depth=160, color=(45, 180, 190), shadow_ground_y=760))
    scene.add_layer(Layer(name="card", x=330, y=760, z=15,
                          width=180, height=126, image=card,
                          thickness=10, reveal_duration=0))
    scene.camera = Camera().hitchcock(
        start=0, duration=2, subject_z=40, background_scale=2.0,
        foreground_scale=0.7)
    before = scene.frame(0)
    after = scene.frame(2)
    # Subject geometry (at subject_z) keeps its screen size:
    # its front-face colour spans about the same width.
    def subject_width(frame):
        row = [frame.getpixel((x, 480)) for x in range(540)]
        lit = [x for x, pixel in enumerate(row) if pixel[1] > 90
               and pixel[2] > 90 and pixel[0] < 120]
        return max(lit) - min(lit) if lit else 0
    assert subject_width(before) > 100
    assert subject_width(after) == pytest.approx(
        subject_width(before), abs=6)
    # Card still drawn after the move.
    assert after.getpixel((420, 820))[0] > 150
