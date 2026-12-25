"""Geometry domain interface contract (v2, 0.6.0).

Other domains depend ONLY on names exported from
``stratacam.geometry``. They must not import geometry internals.

Contract summary:
- ``Geometry`` subclasses (``Box``, ``Cube``, ``Sphere``, ``Plane``,
  ``Prism``, ``Cylinder``, ``MeshGeometry``, ``InstancedGeometry``):
  solids with a centre position (x, y, z), size (width, height,
  depth), rotation in degrees, scale, optional keyframe
  ``animation`` and optional scene-graph children (``add_child``;
  children inherit the parent transform, Three.js Object3D style).
  Coordinate convention matches the rest of stratacam: x right,
  y DOWN (screen pixels), z larger = farther from the viewer.
  A face whose normal points toward the viewer has normal z < 0.
- ``Mesh`` / ``Face``: local-space vertices + polygonal faces with
  optional per-corner UVs and per-vertex normals.
  ``geometry.mesh()`` returns them; vertices are centred on the
  geometry origin, before rotation/translation.
- ``Material``: surface parameters -- colour, optional image
  ``texture`` mapped through UVs, diffuse/specular, PBR-style
  ``roughness``/``metalness`` (approximation, see Material),
  opacity, edge outline, ``smooth_shading`` (vertex-normal
  interpolation instead of one colour per face).
- ``Light``: directional light. ``PointLight``: positioned light
  with distance falloff. A scene takes a list of either
  (``scene.lights``); shading accumulates per pixel.
- ``Keyframe`` / ``AnimationClip``: position/rotation/scale
  keyframes with easing, sampled by ``transform_vertices``.
- ``InstanceTransform``: one placement of an InstancedGeometry.
- ``load_obj`` / ``load_gltf``: model importers returning a
  ``MeshGeometry`` ready for ``scene.add_geometry(...)``.
- ``transform_vertices`` / ``transform_normals``: local mesh ->
  world (own pose at time t, instance pose, parent chain).
- ``face_normal``: unit normal of a face from world/camera vertices.
- ``shade_color`` / ``shade_pixels``: diffuse + specular shading
  for one colour / a numpy array of pixels, any number of lights.

Honest scope: a small CPU software renderer. Per-pixel depth
buffer and perspective-correct interpolation, but no reflection/
refraction, no environment maps, no shadow maps (ground shadow
is a blurred projected hull), no skeletal animation or physics.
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
    uvs: optional per-corner texture coordinates, same length as
        indices. (0, 0) is the texture's top-left, (1, 1) its
        bottom-right (image convention). None = untextured face
        (drawn with the flat colour even if material has texture).
    """

    indices: tuple
    color: object = None
    uvs: tuple = None


@dataclass(frozen=True)
class Mesh:
    """Local-space mesh: vertices centred on the origin.

    vertices: tuple of (x, y, z) tuples, pixels. y down, z farther.
    faces: tuple of Face.
    normals: optional per-vertex unit normals (same length as
        vertices), used when material.smooth_shading is on.
        None = computed from faces (area-weighted average).
    """

    vertices: tuple
    faces: tuple
    normals: tuple = None


@dataclass
class Material:
    """Surface material (flat or smooth shading, optional texture).

    color: base colour (r, g, b) or "#RRGGBB". Multiplies the
        texture when one is set (white = texture unchanged).
    texture: image file path or PIL Image mapped onto faces
        through their UVs (perspective-correct, bilinear).
        Faces without UVs ignore it. None = plain colour.
    texture_repeat: (repeat_u, repeat_v) tiling multipliers.
    texture_wrap: "repeat" (tile) or "clamp" (edge pixels stretch).
    diffuse: 0..1 strength of lambertian diffuse lighting
        (normal . direction_to_light). Default 0.85.
    specular: 0..1 strength of the Blinn-Phong highlight.
        Default 0.25. 0 = matte, no highlight.
    shininess: specular exponent. Larger = smaller, tighter
        highlight. Default 24. Scaled by roughness (below).
    roughness: 0..1 PBR-style roughness (Three.js/Blender
        semantics): 0 = polished, tight bright highlight;
        1 = rough, highlight spread out and dimmed. This is an
        approximation of a BSDF, not energy-conserving PBR.
        Default 0.55.
    metalness: 0..1 PBR-style metalness: metals tint their
        specular highlight with the base colour and lose diffuse.
        Approximation, see roughness. Default 0 (dielectric).
    opacity: 0..1. <1 makes faces translucent (depth-tested,
        blended far-to-near; does not write depth).
    edge_color: outline colour drawn around each face, or None for
        a darkened version of the shaded face colour.
    edge_width: outline width in pixels. 0 = no outline.
    double_sided: draw faces even when their normal points away
        from the viewer. Default False (back faces culled);
        Plane defaults to True.
    smooth_shading: True = interpolate vertex normals across each
        face (sphere/cylinder look round). False = one flat colour
        per face (faceted). Sphere/Cylinder default True.
    normal_map: tangent-space normal map image (path or PIL),
        sampled through UVs; perturbs the shading normal.
        Approximation: tangent frame derived from face UVs.
    normal_strength: 0..2 normal-map effect strength.
    reflectivity: 0..1 environment/planar reflection blend.
        With env_map (or scene.environment) the reflected view
        direction samples the environment; without one a sky/
        ground gradient approximation is used.
    env_map: equirectangular environment image for reflections
        and image-based ambient. None = scene.environment.
    env_intensity: multiplier for environment contribution.
    refraction: 0..1 refraction approximation: blends the
        environment sampled along the refracted view direction
        (no scene-behind sampling; documented approximation).
    ior: index of refraction for the refraction approximation.
    mirror: planar-reflection approximation for flat faces:
        reflects the already-drawn frame across the face's
        screen polygon (screen-space, not true ray tracing).
    """

    color: object = (120, 160, 220)
    texture: object = None
    texture_repeat: tuple = (1.0, 1.0)
    texture_wrap: str = "repeat"
    diffuse: float = 0.85
    specular: float = 0.25
    shininess: float = 24.0
    roughness: float = 0.55
    metalness: float = 0.0
    opacity: float = 1.0
    edge_color: object = None
    edge_width: float = 1.0
    double_sided: bool = False
    smooth_shading: bool = False
    normal_map: object = None
    normal_strength: float = 1.0
    reflectivity: float = 0.0
    env_map: object = None
    env_intensity: float = 1.0
    refraction: float = 0.0
    ior: float = 1.45
    mirror: bool = False

    def __post_init__(self):
        for name in ("diffuse", "specular", "opacity",
                     "roughness", "metalness", "reflectivity",
                     "refraction"):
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
        if self.texture_wrap not in ("repeat", "clamp"):
            raise ValueError(
                f"Material texture_wrap must be 'repeat' or 'clamp', "
                f"got {self.texture_wrap!r}")
        if not 0.0 <= self.normal_strength <= 2.0:
            raise ValueError("Material normal_strength must be 0..2")
        if self.ior < 1.0:
            raise ValueError("Material ior must be >= 1.0")
        if len(self.texture_repeat) != 2:
            raise ValueError(
                "Material texture_repeat must be (u, v), got "
                f"{self.texture_repeat!r}")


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
        With several lights the largest ambient wins.
    color: light colour tint (r, g, b) / "#RRGGBB". Default white.
    cast_shadow: render a shadow map from this light so geometry
        shadows itself and other geometry (self/mutual shadow),
        replacing the ground-hull approximation for this light.
    shadow_map_size: shadow map resolution (square). Default 512.
    shadow_bias: depth bias against shadow acne, in pixels of
        light-space depth. Default 2.0.
    shadow_softness: PCF radius in shadow-map texels (0 = hard).
    """

    direction_to_light: tuple = (-0.45, -0.75, -0.55)
    intensity: float = 1.0
    ambient_intensity: float = 0.32
    color: object = (255, 255, 255)
    cast_shadow: bool = False
    shadow_map_size: int = 512
    shadow_bias: float = 2.0
    shadow_softness: int = 1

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


@dataclass
class PointLight:
    """A positioned light with distance falloff (Three.js style).

    position: (x, y, z) in scene pixels (same space as geometry
        centres; y down, z farther). Camera orbit rotates it
        around the orbit pivot with the rest of the world.
    color: light colour tint. Default white.
    intensity: multiplier on diffuse + specular. Default 1.0.
    ambient_intensity: 0..1 brightness floor. Default 0 (a point
        light usually adds to a directional light's ambient).
    range: falloff distance in pixels. Brightness scales by
        1 / (1 + (distance / range) ** 2): full near the light,
        half at distance == range, fading beyond. Default 600.
    """

    position: tuple = (0.0, 0.0, 0.0)
    color: object = (255, 255, 255)
    intensity: float = 1.0
    ambient_intensity: float = 0.0
    range: float = 600.0

    def __post_init__(self):
        if len(self.position) != 3:
            raise ValueError(
                f"PointLight position must be (x, y, z), got "
                f"{self.position!r}")
        if not 0.0 <= self.ambient_intensity <= 1.0:
            raise ValueError(
                "PointLight ambient_intensity must be 0..1, got "
                f"{self.ambient_intensity}")
        if self.intensity < 0:
            raise ValueError(
                f"PointLight intensity must be >= 0, "
                f"got {self.intensity}")
        if self.range <= 0:
            raise ValueError(
                f"PointLight range must be > 0, got {self.range}")


@dataclass(frozen=True)
class InstanceTransform:
    """One placement of an InstancedGeometry template.

    x, y, z: instance centre in scene pixels (relative to the
        InstancedGeometry root, whose own pose/parents also apply).
    rotation_x/y/z: degrees, same convention as Geometry.
    scale: uniform scale; scale_x/y/z multiply per axis.
    color: optional per-instance base colour override.
    """

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    rotation_x: float = 0.0
    rotation_y: float = 0.0
    rotation_z: float = 0.0
    scale: float = 1.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    scale_z: float = 1.0
    color: object = None


@dataclass
class SpotLight:
    """A cone light (Three.js SpotLight style).

    position: (x, y, z) scene pixels. target: point the cone
        aims at. angle: cone half-angle in DEGREES. penumbra:
        0..1 soft edge fraction. range: distance falloff like
        PointLight. cast_shadow: shadow map from the cone apex.
    """

    position: tuple = (0.0, 0.0, 0.0)
    target: tuple = (0.0, 100.0, 40.0)
    angle: float = 35.0
    penumbra: float = 0.4
    color: object = (255, 255, 255)
    intensity: float = 1.0
    ambient_intensity: float = 0.0
    range: float = 900.0
    cast_shadow: bool = False
    shadow_map_size: int = 512
    shadow_bias: float = 2.0
    shadow_softness: int = 1

    def __post_init__(self):
        if len(self.position) != 3 or len(self.target) != 3:
            raise ValueError("SpotLight position/target must be (x,y,z)")
        if not 0 < self.angle < 90:
            raise ValueError("SpotLight angle must be 0..90 degrees")
        if not 0.0 <= self.penumbra <= 1.0:
            raise ValueError("SpotLight penumbra must be 0..1")
        if self.range <= 0:
            raise ValueError("SpotLight range must be > 0")


@dataclass
class AmbientLight:
    """Flat ambient light: lifts every face equally.

    color / intensity: ambient = color * intensity added to the
        base colour. Hemisphere style: pass sky_color/ground_color
        to tint by normal.y (up-facing gets sky, down gets ground).
    """

    color: object = (255, 255, 255)
    intensity: float = 0.25
    sky_color: object = None
    ground_color: object = None
