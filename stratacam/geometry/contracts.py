"""Geometry domain interface contract (frozen v1).

Other domains depend ONLY on names exported from
``stratacam.geometry``. They must not import geometry internals.

Contract summary:
- ``Geometry`` subclasses (``Box``, ``Cube``, ``Sphere``, ``Plane``,
  ``Prism``, ``Cylinder``): solid shapes with a centre position
  (x, y, z), size (width, height, depth) and rotation in degrees.
  Coordinate convention matches the rest of stratacam: x right,
  y DOWN (screen pixels), z larger = farther from the viewer.
  A face whose normal points toward the viewer has normal z < 0.
- ``Mesh`` / ``Face``: local-space vertices + polygonal faces.
  ``geometry.mesh()`` returns them; vertices are centred on the
  geometry origin, before rotation/translation.
- ``Material``: flat-shading surface parameters (colour, diffuse,
  specular highlight, opacity, edge outline).
- ``Light``: one directional light. ``direction_to_light`` is the
  vector pointing FROM a surface TOWARD the light, so a face is
  brightest when its normal aligns with it (normal . light = 1).
- ``transform_vertices``: local mesh vertices -> world vertices
  (own rotation, spin over time, translation to x/y/z).
- ``face_normal``: unit normal of a face from world/camera vertices.
- ``shade_color``: flat (per-face) diffuse + specular shading.

Honest scope: this is a small software renderer. Flat shading only,
painter's-algorithm face sorting (no per-pixel depth buffer), no
texture mapping on geometry, no reflection/refraction.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Face:
    """One polygonal face of a mesh.

    indices: vertex indices into Mesh.vertices, wound so the face
        normal (right-hand rule over the winding) points OUTWARD,
        away from the solid's interior.
    color: optional per-face colour override (r, g, b) / "#RRGGBB".
        None = use the material colour.
    """

    indices: tuple
    color: object = None


@dataclass(frozen=True)
class Mesh:
    """Local-space mesh: vertices centred on the origin.

    vertices: tuple of (x, y, z) tuples, pixels. y down, z farther.
    faces: tuple of Face.
    """

    vertices: tuple
    faces: tuple


@dataclass
class Material:
    """Flat-shading surface material.

    color: base colour (r, g, b) or "#RRGGBB".
    diffuse: 0..1 strength of lambertian diffuse lighting
        (normal . direction_to_light). Default 0.85.
    specular: 0..1 strength of the Blinn-Phong highlight.
        Default 0.25. 0 = matte, no highlight.
    shininess: specular exponent. Larger = smaller, tighter
        highlight. Default 24.
    opacity: 0..1. <1 makes faces translucent (painter sorting
        still applies; intersecting translucent solids can sort
        wrong -- there is no per-pixel depth buffer).
    edge_color: outline colour drawn around each face, or None for
        a darkened version of the shaded face colour.
    edge_width: outline width in pixels. 0 = no outline.
    double_sided: draw faces even when their normal points away
        from the viewer. Default False (back faces culled);
        Plane defaults to True.
    """

    color: object = (120, 160, 220)
    diffuse: float = 0.85
    specular: float = 0.25
    shininess: float = 24.0
    opacity: float = 1.0
    edge_color: object = None
    edge_width: float = 1.0
    double_sided: bool = False

    def __post_init__(self):
        for name in ("diffuse", "specular", "opacity"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(
                    f"Material {name} must be 0..1, got {value}")
        if self.shininess <= 0:
            raise ValueError(
                f"Material shininess must be > 0, got {self.shininess}")
        if self.edge_width < 0:
            raise ValueError(
                f"Material edge_width must be >= 0, "
                f"got {self.edge_width}")


@dataclass
class Light:
    """One directional light for geometry shading and shadows.

    direction_to_light: vector pointing from a surface toward the
        light, in camera space (x right, y down, z farther).
        Default (-0.45, -0.75, -0.55) = upper-left, toward viewer.
        It is normalised before use; only direction matters.
    intensity: multiplier on diffuse + specular. Default 1.0.
    ambient_intensity: 0..1 floor brightness so faces turned away
        from the light are dark, not pure black. Default 0.32.
    color: light colour tint (r, g, b) / "#RRGGBB". Default white.
    """

    direction_to_light: tuple = (-0.45, -0.75, -0.55)
    intensity: float = 1.0
    ambient_intensity: float = 0.32
    color: object = (255, 255, 255)

    def __post_init__(self):
        if len(self.direction_to_light) != 3:
            raise ValueError(
                "Light direction_to_light must be (x, y, z), got "
                f"{self.direction_to_light!r}")
        if all(component == 0 for component
               in self.direction_to_light):
            raise ValueError("Light direction_to_light must not be "
                             "the zero vector")
        if not 0.0 <= self.ambient_intensity <= 1.0:
            raise ValueError(
                "Light ambient_intensity must be 0..1, got "
                f"{self.ambient_intensity}")
        if self.intensity < 0:
            raise ValueError(
                f"Light intensity must be >= 0, got {self.intensity}")
