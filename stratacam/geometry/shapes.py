"""Geometry shapes: Box/Cube/Sphere/Plane/Prism/Cylinder.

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
    cast_shadow: project a blurred shadow hull onto the ground
        plane (see shadow_ground_y). Default True.
    shadow_ground_y: y of the ground plane the shadow lands on, in
        scene pixels. None = just below the shape
        (y + height/2 + 40).
    shadow_opacity: 0..1 shadow darkness. Default 0.35.
    shadow_blur: shadow blur radius in pixels. Default 18.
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
    shadow_ground_y: float = None
    shadow_opacity: float = 0.35
    shadow_blur: float = 18.0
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

    def mesh(self):
        """Local-space Mesh (vertices centred on origin). Cached."""
        if self._mesh_cache is None:
            self._mesh_cache = self._build_mesh()
        return self._mesh_cache

    def _build_mesh(self):
        raise NotImplementedError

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
        faces = (
            Face((0, 3, 2, 1)),   # front, normal -z
            Face((4, 5, 6, 7)),   # back, normal +z
            Face((0, 4, 7, 3)),   # left, normal -x
            Face((1, 2, 6, 5)),   # right, normal +x
            Face((0, 1, 5, 4)),   # top, normal -y
            Face((3, 7, 6, 2)),   # bottom, normal +y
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
    Shading is FLAT per facet (faceted look at low segment
    counts); there is no smooth per-vertex shading yet.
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

        faces = []
        for segment in range(self.segments):
            faces.append(Face((0, ring_vertex(1, segment),
                               ring_vertex(1, segment + 1))))
        for ring in range(1, self.rings - 1):
            for segment in range(self.segments):
                faces.append(Face((
                    ring_vertex(ring, segment),
                    ring_vertex(ring + 1, segment),
                    ring_vertex(ring + 1, segment + 1),
                    ring_vertex(ring, segment + 1))))
        last = self.rings - 1
        for segment in range(self.segments):
            faces.append(Face((bottom, ring_vertex(last, segment + 1),
                               ring_vertex(last, segment))))
        return Mesh(tuple(vertices), tuple(faces))


@dataclass
class Plane(Geometry):
    """Flat plane: width by height, depth ignored (0-thick quad).

    Double-sided by default. Rotate it (rotation_x for a floor,
    rotation_y for a side wall) and perspective foreshortens it
    for real. One flat colour; no texture mapping.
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
        return Mesh(vertices, (Face((0, 3, 2, 1)),))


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
        faces = (
            Face((0, 2, 1)),       # front triangle, normal -z
            Face((3, 4, 5)),       # back triangle, normal +z
            Face((0, 1, 4, 3)),    # right slope
            Face((0, 3, 5, 2)),    # left slope
            Face((1, 2, 5, 4)),    # bottom, normal +y
        )
        return Mesh(vertices, faces)


@dataclass
class Cylinder(Geometry):
    """Cylinder standing upright (axis along y).

    radius: cap radius in pixels; width/depth derive from it
        unless given explicitly (elliptical cylinder).
    height: length along y.
    segments: divisions around the axis. Default 28.
    Flat shading per facet; caps are triangle fans.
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
            faces.append(Face((0, top(segment), top(segment + 1))))
            faces.append(Face((1, bottom(segment + 1),
                               bottom(segment))))
            faces.append(Face((top(segment), bottom(segment),
                               bottom(segment + 1), top(segment + 1))))
        return Mesh(tuple(vertices), tuple(faces))
