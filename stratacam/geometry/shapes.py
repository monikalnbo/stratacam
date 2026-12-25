"""Geometry shapes: Box/Cube/Sphere/Plane/Prism/Cylinder,
MeshGeometry (imported/custom mesh), InstancedGeometry.

Every shape shares the same placement parameters (see Geometry).
Local mesh coordinates are centred on the shape origin:
x right, y down, z farther from the viewer. Face winding makes
normals point outward (toward the viewer = normal z < 0).
"""
import math
from dataclasses import dataclass, field

from .contracts import Face, Material, Mesh


@dataclass
class Geometry:
    """Base placement parameters shared by every shape.

    name: label (errors, debugging).
    x, y: CENTRE of the shape in scene pixels (unlike Layer, whose
        x/y is the top-left corner). y grows downward.
    z: centre depth. Larger = farther. Subject z=40, background
        z=100 matches the layer convention.
    width, height, depth: size in pixels along x, y, z.
    rotation_x, rotation_y, rotation_z: rotation in DEGREES around
        the shape centre. Positive rotation_y turns the shape's
        left side toward the viewer; positive rotation_x tilts the
        top toward the viewer (top face becomes visible);
        positive rotation_z rolls clockwise on screen.
        Applied in the order z, then x, then y.
    rotation_x_speed, rotation_y_speed, rotation_z_speed: extra
        rotation in degrees per second, added as time passes
        (spin). Default 0 = still.
    color: base colour (r, g, b) / "#RRGGBB". Convenience shortcut
        that overrides material.color when given.
    material: a Material (diffuse/specular/opacity/edges...).
        None = default Material with this shape's color.
    cast_shadow: cast shadows: shadow-map casting when a light
        has cast_shadow, else blurred ground hull. Default True.
    receive_shadow: receive shadow-map shadows. Default True.
    shadow_ground_y: y of the ground plane the shadow lands on, in
        scene pixels. None = just below the shape
        (y + height/2 + 40).
    shadow_opacity: 0..1 shadow darkness. Default 0.35.
    shadow_blur: shadow blur radius in pixels. Default 18.
    scale: uniform scale multiplier. scale_x/y/z multiply per
        axis (applied before rotation). Default 1.
    texture: convenience shortcut for material.texture (image
        path or PIL Image mapped through the shape's UVs).
    animation: an AnimationClip keyframing pose channels
        (position/rotation/scale over time). None = static pose
        plus spin speeds.
    parent / children: scene-graph hierarchy (Three.js Object3D
        style). Use add_child(); a child's x/y/z is then relative
        to the parent centre and inherits the parent's rotation
        and scale. Only the root needs scene.add_geometry(...).
    """

    name: str = "geometry"
    x: float = 0.0
    y: float = 0.0
    z: float = 40.0
    width: float = 100.0
    height: float = 100.0
    depth: float = 100.0
    rotation_x: float = 0.0
    rotation_y: float = 0.0
    rotation_z: float = 0.0
    rotation_x_speed: float = 0.0
    rotation_y_speed: float = 0.0
    rotation_z_speed: float = 0.0
    color: object = None
    material: object = None
    cast_shadow: bool = True
    receive_shadow: bool = True
    shadow_ground_y: float = None
    shadow_opacity: float = 0.35
    shadow_blur: float = 18.0
    scale: float = 1.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    scale_z: float = 1.0
    texture: object = None
    animation: object = None
    parent: object = field(default=None, repr=False, compare=False)
    children: list = field(default_factory=list, repr=False,
                           compare=False)
    _mesh_cache: object = field(default=None, repr=False,
                                 compare=False)

    def __post_init__(self):
        for name in ("width", "height", "depth"):
            if getattr(self, name) < 0:
                raise ValueError(
                    f"{type(self).__name__} {self.name!r}: {name} "
                    f"must be >= 0, got {getattr(self, name)}")
        if not 0.0 <= self.shadow_opacity <= 1.0:
            raise ValueError(
                f"{type(self).__name__} {self.name!r}: "
                f"shadow_opacity must be 0..1, "
                f"got {self.shadow_opacity}")
        if self.material is None:
            self.material = Material()
        if self.color is not None:
            self.material.color = self.color
        if self.texture is not None:
            self.material.texture = self.texture

    def mesh(self):
        """Local-space Mesh (vertices centred on origin). Cached."""
        if self._mesh_cache is None:
            self._mesh_cache = self._build_mesh()
        return self._mesh_cache

    def _build_mesh(self):
        raise NotImplementedError

    def add_child(self, child):
        """Attach a child geometry; returns the child.

        The child's pose becomes relative to this geometry: it
        inherits this geometry's position, rotation, scale and
        keyframe animation, then applies its own. Cycles raise.
        """
        node = self
        while node is not None:
            if node is child:
                raise ValueError(
                    f"add_child would create a cycle at "
                    f"{child.name!r}")
            node = node.parent
        if child.parent is not None:
            child.parent.children.remove(child)
        child.parent = self
        self.children.append(child)
        return child

    def descendants(self):
        """This geometry and all children, depth-first."""
        yield self
        for child in self.children:
            yield from child.descendants()

    def pose_at(self, time_seconds=0.0):
        """Effective pose dict at a time (static + keyframes+spin).

        Keys: x, y, z, rotation_x/y/z (degrees), scale_x/y/z
        (uniform scale already folded in).
        """
        pose = {
            "x": self.x, "y": self.y, "z": self.z,
            "rotation_x": self.rotation_x
            + self.rotation_x_speed * time_seconds,
            "rotation_y": self.rotation_y
            + self.rotation_y_speed * time_seconds,
            "rotation_z": self.rotation_z
            + self.rotation_z_speed * time_seconds,
            "scale": self.scale,
            "scale_x": self.scale_x, "scale_y": self.scale_y,
            "scale_z": self.scale_z,
        }
        if self.animation is not None:
            keyed = self.animation.pose_at(time_seconds)
            for channel, value in keyed.items():
                if channel.startswith("rotation_"):
                    speed = getattr(self, channel + "_speed")
                    pose[channel] = value + speed * time_seconds
                else:
                    pose[channel] = value
        uniform = pose.pop("scale")
        pose["scale_x"] *= uniform
        pose["scale_y"] *= uniform
        pose["scale_z"] *= uniform
        return pose

    def ground_y(self):
        """Y of the shadow ground plane for this shape."""
        if self.shadow_ground_y is not None:
            return self.shadow_ground_y
        return self.y + self.height / 2 + 40.0


@dataclass
class Box(Geometry):
    """Rectangular box: width (x) by height (y) by depth (z).

    Six flat faces. Orbiting the camera reveals the left and top
    faces for real (vertex rotation), not a fake extrusion.
    """

    def _build_mesh(self):
        w, h, d = self.width / 2, self.height / 2, self.depth / 2
        # 0..3 front (z=-d, toward viewer), 4..7 back (z=+d).
        vertices = (
            (-w, -h, -d), (w, -h, -d), (w, h, -d), (-w, h, -d),
            (-w, -h, d), (w, -h, d), (w, h, d), (-w, h, d),
        )
        # Each face maps the whole texture (0,0 top-left).
        quad_uv = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0))
        faces = (
            Face((0, 3, 2, 1), uvs=quad_uv),   # front, normal -z
            Face((4, 5, 6, 7), uvs=quad_uv),   # back, normal +z
            Face((0, 4, 7, 3), uvs=quad_uv),   # left, normal -x
            Face((1, 2, 6, 5), uvs=quad_uv),   # right, normal +x
            Face((0, 1, 5, 4), uvs=quad_uv),   # top, normal -y
            Face((3, 7, 6, 2), uvs=quad_uv),   # bottom, normal +y
        )
        return Mesh(vertices, faces)


@dataclass
class Cube(Box):
    """Cube: Box with width = height = depth = size.

    size: edge length in pixels. Overrides width/height/depth.
    """

    size: float = 100.0

    def __post_init__(self):
        self.width = self.height = self.depth = self.size
        super().__post_init__()


@dataclass
class Sphere(Geometry):
    """Sphere (or ellipsoid) built from latitude/longitude facets.

    radius: sphere radius in pixels. Sets width/height/depth to
        2*radius unless they are given explicitly, in which case
        the sphere is scaled into an ellipsoid of that size.
    segments: longitude divisions around the y axis. More =
        rounder silhouette, more faces. Default 28.
    rings: latitude divisions from top pole to bottom pole.
        Default 18.
    Smooth shading by default (vertex normals interpolated, so
    it looks round); pass Material(smooth_shading=False) for the
    faceted look. Texture UVs are equirectangular.
    """

    radius: float = 50.0
    segments: int = 28
    rings: int = 18

    def __post_init__(self):
        material_was_default = self.material is None
        if self.radius <= 0:
            raise ValueError(
                f"Sphere {self.name!r}: radius must be > 0, "
                f"got {self.radius}")
        if self.segments < 3 or self.rings < 2:
            raise ValueError(
                f"Sphere {self.name!r}: segments >= 3 and "
                f"rings >= 2 required, got segments={self.segments} "
                f"rings={self.rings}")
        # Geometry defaults are 100; treat untouched size as
        # "derive from radius".
        if self.width == 100.0:
            self.width = 2 * self.radius
        if self.height == 100.0:
            self.height = 2 * self.radius
        if self.depth == 100.0:
            self.depth = 2 * self.radius
        super().__post_init__()
        if material_was_default:
            # Facet outlines turn a sphere into a wireframe ball.
            self.material.edge_width = 0.0
            self.material.smooth_shading = True

    def _build_mesh(self):
        rx, ry, rz = self.width / 2, self.height / 2, self.depth / 2
        vertices = [(0.0, -ry, 0.0)]          # top pole (y down)
        for ring in range(1, self.rings):
            phi = math.pi * ring / self.rings  # 0 top .. pi bottom
            y = -ry * math.cos(phi)
            ring_radius = math.sin(phi)
            for segment in range(self.segments):
                theta = 2 * math.pi * segment / self.segments
                vertices.append((
                    rx * ring_radius * math.sin(theta), y,
                    -rz * ring_radius * math.cos(theta)))
        bottom = len(vertices)
        vertices.append((0.0, ry, 0.0))        # bottom pole

        def ring_vertex(ring, segment):
            # ring 1..rings-1, segment wraps around.
            return 1 + (ring - 1) * self.segments \
                + segment % self.segments

        def uv(ring, segment):
            return (segment / self.segments, ring / self.rings)

        faces = []
        for segment in range(self.segments):
            faces.append(Face(
                (0, ring_vertex(1, segment),
                 ring_vertex(1, segment + 1)),
                uvs=(uv(0, segment + 0.5), uv(1, segment),
                     uv(1, segment + 1))))
        for ring in range(1, self.rings - 1):
            for segment in range(self.segments):
                faces.append(Face((
                    ring_vertex(ring, segment),
                    ring_vertex(ring + 1, segment),
                    ring_vertex(ring + 1, segment + 1),
                    ring_vertex(ring, segment + 1)),
                    uvs=(uv(ring, segment), uv(ring + 1, segment),
                         uv(ring + 1, segment + 1),
                         uv(ring, segment + 1))))
        last = self.rings - 1
        for segment in range(self.segments):
            faces.append(Face(
                (bottom, ring_vertex(last, segment + 1),
                 ring_vertex(last, segment)),
                uvs=(uv(self.rings, segment + 0.5),
                     uv(last, segment + 1), uv(last, segment))))
        # Analytic ellipsoid normals: gradient of (x/rx)^2+... .
        normals = []
        for x, y, z in vertices:
            nx = x / (rx * rx) if rx else 0.0
            ny = y / (ry * ry) if ry else 0.0
            nz = z / (rz * rz) if rz else 0.0
            length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            normals.append((nx / length, ny / length, nz / length))
        return Mesh(tuple(vertices), tuple(faces), tuple(normals))


@dataclass
class Plane(Geometry):
    """Flat plane: width by height, depth ignored (0-thick quad).

    Double-sided by default. Rotate it (rotation_x for a floor,
    rotation_y for a side wall) and perspective foreshortens it
    for real. Texture maps across the whole quad.
    """

    depth: float = 0.0

    def __post_init__(self):
        material_was_default = self.material is None
        super().__post_init__()
        if material_was_default:
            # Planes have no interior: show both sides unless the
            # caller built a Material asking otherwise.
            self.material.double_sided = True

    def _build_mesh(self):
        w, h = self.width / 2, self.height / 2
        vertices = ((-w, -h, 0.0), (w, -h, 0.0),
                    (w, h, 0.0), (-w, h, 0.0))
        quad_uv = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0))
        return Mesh(vertices, (Face((0, 3, 2, 1), uvs=quad_uv),))


@dataclass
class Prism(Geometry):
    """Triangular prism: triangle cross-section extruded along z.

    The triangle points up: apex at top centre, base along the
    bottom, spanning width (x) and height (y); the extrusion
    length is depth (z). Five faces.
    """

    def _build_mesh(self):
        w, h, d = self.width / 2, self.height / 2, self.depth / 2
        # Front triangle (z=-d): apex, bottom-right, bottom-left.
        # Back triangle (z=+d): same order.
        vertices = (
            (0.0, -h, -d), (w, h, -d), (-w, h, -d),
            (0.0, -h, d), (w, h, d), (-w, h, d),
        )
        quad_uv = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0))
        tri_uv = ((0.5, 0.0), (0.0, 1.0), (1.0, 1.0))
        faces = (
            Face((0, 2, 1), uvs=tri_uv),    # front, normal -z
            Face((3, 4, 5), uvs=tri_uv),    # back, normal +z
            Face((0, 1, 4, 3), uvs=quad_uv),  # right slope
            Face((0, 3, 5, 2), uvs=quad_uv),  # left slope
            Face((1, 2, 5, 4), uvs=quad_uv),  # bottom, normal +y
        )
        return Mesh(vertices, faces)


@dataclass
class Cylinder(Geometry):
    """Cylinder standing upright (axis along y).

    radius: cap radius in pixels; width/depth derive from it
        unless given explicitly (elliptical cylinder).
    height: length along y.
    segments: divisions around the axis. Default 28.
    Smooth shading by default; caps are triangle fans. Side
    texture wraps around once.
    """

    radius: float = 50.0
    segments: int = 28

    def __post_init__(self):
        material_was_default = self.material is None
        if self.radius <= 0:
            raise ValueError(
                f"Cylinder {self.name!r}: radius must be > 0, "
                f"got {self.radius}")
        if self.segments < 3:
            raise ValueError(
                f"Cylinder {self.name!r}: segments >= 3 required, "
                f"got {self.segments}")
        if self.width == 100.0:
            self.width = 2 * self.radius
        if self.depth == 100.0:
            self.depth = 2 * self.radius
        super().__post_init__()
        if material_was_default:
            self.material.edge_width = 0.0
            self.material.smooth_shading = True

    def _build_mesh(self):
        rx, rz, h = self.width / 2, self.depth / 2, self.height / 2
        vertices = [(0.0, -h, 0.0), (0.0, h, 0.0)]  # cap centres
        for segment in range(self.segments):
            theta = 2 * math.pi * segment / self.segments
            x = rx * math.sin(theta)
            z = -rz * math.cos(theta)
            vertices.append((x, -h, z))   # top ring
            vertices.append((x, h, z))    # bottom ring

        def top(segment):
            return 2 + 2 * (segment % self.segments)

        def bottom(segment):
            return 3 + 2 * (segment % self.segments)

        faces = []
        for segment in range(self.segments):
            u0 = segment / self.segments
            u1 = (segment + 1) / self.segments
            faces.append(Face(
                (0, top(segment), top(segment + 1)),
                uvs=((0.5, 0.5), (u0, 0.0), (u1, 0.0))))
            faces.append(Face(
                (1, bottom(segment + 1), bottom(segment)),
                uvs=((0.5, 0.5), (u1, 1.0), (u0, 1.0))))
            faces.append(Face(
                (top(segment), bottom(segment),
                 bottom(segment + 1), top(segment + 1)),
                uvs=((u0, 0.0), (u0, 1.0), (u1, 1.0), (u1, 0.0))))
        normals = [(0.0, -1.0, 0.0), (0.0, 1.0, 0.0)]
        for segment in range(self.segments):
            theta = 2 * math.pi * segment / self.segments
            radial = (math.sin(theta), 0.0, -math.cos(theta))
            normals.append(radial)   # top ring
            normals.append(radial)   # bottom ring
        return Mesh(tuple(vertices), tuple(faces), tuple(normals))


@dataclass
class MeshGeometry(Geometry):
    """A geometry wrapping an arbitrary Mesh (imported or custom).

    source_mesh: the Mesh (local vertices centred on origin).
    rig: optional glTF skin/animation data (see skinning.py);
        load_gltf fills it when the model is skinned/animated.
        load_obj()/load_gltf() return this type; you can also
        build Mesh(vertices, faces) yourself. width/height/depth
        derive from the mesh bounds unless given explicitly.
    """

    source_mesh: object = None
    rig: object = None

    def __post_init__(self):
        if self.source_mesh is None:
            raise ValueError(
                "MeshGeometry needs source_mesh=Mesh(...); use "
                "load_obj()/load_gltf() for model files")
        if self.source_mesh.vertices:
            for axis, name in ((0, "width"), (1, "height"),
                               (2, "depth")):
                values = [v[axis] for v in self.source_mesh.vertices]
                if getattr(self, name) == 100.0:
                    setattr(self, name, max(values) - min(values))
        super().__post_init__()

    def _build_mesh(self):
        return self.source_mesh


@dataclass
class InstancedGeometry(Geometry):
    """One template geometry drawn many times (InstancedMesh).

    template: a Geometry whose mesh/material are shared.
    instances: list of InstanceTransform placements (relative to
        this root's pose). Each instance may override colour.
    The root's own pose/animation/parents apply on top of every
    instance. Shadows: one hull per instance when cast_shadow.
    """

    template: object = None
    instances: tuple = ()

    def __post_init__(self):
        if self.template is None:
            raise ValueError(
                "InstancedGeometry needs template=<Geometry> and "
                "instances=[InstanceTransform(...), ...]")
        if not self.instances:
            raise ValueError(
                "InstancedGeometry needs at least one instance")
        self.instances = tuple(self.instances)
        if self.material is None:
            self.material = self.template.material
        if self.color is None:
            self.color = self.template.color
        for name in ("width", "height", "depth"):
            if getattr(self, name) == 100.0:
                setattr(self, name, getattr(self.template, name))
        super().__post_init__()

    def _build_mesh(self):
        return self.template.mesh()
