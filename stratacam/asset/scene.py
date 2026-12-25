"""Scene aggregate root: frame, layers, camera, focal length."""
from dataclasses import dataclass, field

from ..camera import Camera


@dataclass
class Scene:
    """A video scene.

    width / height: frame size in pixels (even numbers, for H.264).
    fps: frames per second.
    duration: length in seconds.
    background: color behind all layers: (r, g, b) or "#RRGGBB".
    background_gradient: optional (top_color, bottom_color) vertical
        gradient behind all layers. Overrides background.
    focal_length: perspective focal length in pixels. A layer at
        depth z scales by focal_length / (focal_length + z).
        Larger = flatter. Default 900.
    layers: list of Layer. Or use scene.add_layer(...).
    camera: a Camera with moves. None = static camera.
    show_blueprint: draw region outlines + "name z=.." labels that
        fade out as each layer reveals (modelling view).
    light: a stratacam.geometry Light for geometry layers
        (direction_to_light/intensity/ambient). None = default
        upper-left light. Flat picture layers ignore it.
    lights: list of Light/PointLight for multi-light shading.
        Non-empty overrides ``light``. Or scene.add_light(...).
    post_process: list of render passes (BloomPass,
        ColorGradePass, VignettePass) applied in order to the
        finished frame. Empty = no post-processing.
    environment: equirectangular environment image (path/PIL)
        for material reflections/refraction/image-based ambient.
    antialias: geometry supersampling factor 1, 2 or 4.
        2 = render geometry at 2x and downsample (edge AA),
        roughly 4x geometry cost. Default 1 (off).
    """

    width: int = 1080
    height: int = 1920
    fps: int = 30
    duration: float = 5.0
    background: object = (10, 12, 20)
    background_gradient: tuple = None
    focal_length: float = 900.0
    layers: list = field(default_factory=list)
    camera: object = None
    show_blueprint: bool = False
    light: object = None
    lights: list = field(default_factory=list)
    post_process: list = field(default_factory=list)
    environment: object = None
    antialias: int = 1

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Scene width/height must be > 0")
        if self.width % 2 or self.height % 2:
            raise ValueError(
                f"Scene width/height must be even for H.264, "
                f"got {self.width}x{self.height}")
        if self.fps <= 0:
            raise ValueError(f"Scene fps must be > 0, got {self.fps}")
        if self.duration <= 0:
            raise ValueError(
                f"Scene duration must be > 0, got {self.duration}")
        if self.focal_length <= 0:
            raise ValueError(
                f"Scene focal_length must be > 0, got {self.focal_length}")
        if self.antialias not in (1, 2, 4):
            raise ValueError("Scene antialias must be 1, 2 or 4")
        if self.camera is None:
            self.camera = Camera()

    def add_layer(self, layer):
        """Add a Layer and return it."""
        from .layer import Layer
        if not isinstance(layer, Layer):
            raise TypeError(
                f"add_layer expects a Layer, got {type(layer).__name__}")
        self.layers.append(layer)
        return layer

    def add_geometry(self, geometry, name=None, **layer_kwargs):
        """Add a geometry shape as a layer and return the Layer.

        Equivalent to add_layer(Layer(name=..., geometry=...)).
        Extra keyword arguments go to Layer (opacity, reveal_at,
        shadow...). The geometry's own x/y/z centre is used.
        """
        from .layer import Layer
        layer_kwargs.setdefault("reveal_duration", 0.0)
        layer = Layer(name=name or geometry.name, z=geometry.z,
                      geometry=geometry, **layer_kwargs)
        self.layers.append(layer)
        return layer

    def add_light(self, light):
        """Add a Light/PointLight to scene.lights; returns it."""
        self.lights.append(light)
        return light

    def frame(self, time_seconds):
        """Render one frame at time_seconds. Returns a PIL Image (RGB).

        Delegates to the render domain (its public contract only).
        """
        from ..render import compose_frame
        return compose_frame(self, time_seconds)
