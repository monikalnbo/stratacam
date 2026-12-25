"""Layer: one slab in 3D space (x, y, z) with a picture on its face."""
import inspect
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from ..geometry import Geometry
from .contracts import DrawContext


@dataclass
class Layer:
    """One layer of a scene.

    name: label for this layer (debug labels, error messages).
    x, y: top-left corner in scene pixels on the z=0 reference plane.
    z: depth. Larger = farther. Drawn far to near. Text z=0,
        subject z=40, background z=100 is a good starting point.
    width, height: layer size in scene pixels. None = frame size.
    bounds: shorthand (x, y, width, height). Overrides x/y/width/height.
    image: image file path or PIL Image, resized into width/height.
        Use image OR draw, not both.
    draw: callback draw(time_seconds, width, height) -> PIL Image, or
        draw(time_seconds, width, height, context) where context is a
        DrawContext (camera state, depth scale...). Called every
        frame, so it can animate.
    thickness: slab thickness in pixels. >0 draws extruded side faces
        with stripes, edge highlight and drop shadow, so the layer
        looks like a thick card, not paper. Grows in side view.
    color: slab edge/panel color (r, g, b) or "#RRGGBB".
    panel_opacity: 0..1 opacity of the tinted panel behind the
        picture. 0 = no panel, picture floats. >0 = solid slab face.
    corner_radius: rounded corner radius of the slab face, pixels.
    opacity: 0.0 (invisible) to 1.0 (fully visible).
    fit: how image fills width/height: "cover" (crop), "contain"
        (letterbox) or "stretch".
    reveal_at: seconds when the layer starts fading in. Before that
        it is invisible (blueprint outline shows instead, if enabled).
    reveal_duration: fade-in length in seconds.
    camera_mode: "layer" (default) = camera moves/scales the whole
        slab. "content" = slab stays fixed like a window and the
        picture inside pans/scales (PSD region behaviour).
    pan_factor: how much camera pan shifts this layer, as a
        multiplier (screen pixels shifted = pan * pan_factor).
        Near layers usually get a larger factor (foreground 1.6,
        background 0.3). None = default depth-based parallax.
    content_center: (x, y) in content pixels that content scaling
        (camera_mode="content") grows around. None = content center.
        Set it to the scene vanishing point inside the layer so
        background/midground stretch around the same point.
    apply_camera_to_content: camera_mode="content" only. True
        (default) = compositor scales/shifts the picture by the
        camera depth scale and pan. False = picture is used as
        drawn; the draw callback handles the camera itself via
        context.camera / context.depth_scale (needed when the
        content transform is not a uniform scale, e.g. a ground
        grid whose horizon stays fixed while spacing stretches).
    screen_space: True for titles/subtitles: glued to the screen,
        ignores perspective/orbit/hitchcock. x/y/width/height are
        then plain screen pixels.
    show_depth_label: show "name z=.." tag in side-oblique view.
    blueprint: include this layer in the blueprint outline view.
    blueprint_label_x / blueprint_label_y: blueprint label position.
        None = top-left inside the layer.
    shadow: draw a drop shadow under the slab (needs thickness > 0
        or panel_opacity > 0 to be visible in practice).
    static: True if a draw callback always returns the same picture;
        it is cached instead of redrawn. Image layers always cache.
    video: a VideoClip (asset.video) or video file path; frames
        are extracted per time and composited like an image.
        Pass video OR image/draw/geometry.
    transition_in / transition_out: render.Transition applied
        at layer start/end (fade/slide/wipe/zoom/circle/...).
    geometry: a stratacam.geometry shape (Box/Sphere/Plane/Prism/
        Cylinder...) instead of a flat picture. The geometry's own
        centre x/y/z, size, rotation and material are authoritative
        (layer x/y are ignored); layer opacity/reveal_at/shadow
        still apply, and sorting uses geometry.z. Pass geometry
        OR image/draw, not both -- to picture a solid, put the
        image in Material(texture=...) and it maps onto faces.
    """

    name: str
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    width: float = None
    height: float = None
    bounds: tuple = None
    image: object = None
    draw: object = None
    thickness: float = 0.0
    color: tuple = (120, 140, 180)
    panel_opacity: float = 0.0
    corner_radius: float = 24.0
    opacity: float = 1.0
    fit: str = "cover"
    reveal_at: float = 0.0
    reveal_duration: float = 0.6
    camera_mode: str = "layer"
    pan_factor: float = None
    content_center: tuple = None
    apply_camera_to_content: bool = True
    screen_space: bool = False
    show_depth_label: bool = False
    blueprint: bool = True
    blueprint_label_x: float = None
    blueprint_label_y: float = None
    shadow: bool = True
    static: bool = False
    geometry: object = None
    video: object = None
    transition_in: object = None
    transition_out: object = None
    _image_cache: object = field(default=None, repr=False, compare=False)
    _content_cache: dict = field(default_factory=dict, repr=False,
                                 compare=False)
    _draw_arity: int = field(default=0, repr=False, compare=False)

    def __post_init__(self):
        if self.bounds is not None:
            if len(self.bounds) != 4:
                raise ValueError(
                    f"Layer {self.name!r}: bounds must be "
                    f"(x, y, width, height), got {self.bounds!r}")
            self.x, self.y, self.width, self.height = self.bounds
        if self.width is not None and self.width <= 0:
            raise ValueError(f"Layer {self.name!r}: width must be > 0")
        if self.height is not None and self.height <= 0:
            raise ValueError(f"Layer {self.name!r}: height must be > 0")
        if self.geometry is not None:
            if not isinstance(self.geometry, Geometry):
                raise TypeError(
                    f"Layer {self.name!r}: geometry must be a "
                    f"stratacam geometry shape (Box/Sphere/Plane/"
                    f"Prism/Cylinder...), got "
                    f"{type(self.geometry).__name__}")
            if self.image is not None or self.draw is not None \
                    or self.video is not None:
                raise ValueError(
                    f"Layer {self.name!r}: pass geometry or "
                    "image/draw/video, not both (use "
                    "Material(texture=...) to map an image onto "
                    "geometry faces)")
            if self.width is None:
                self.width = self.geometry.width
            if self.height is None:
                self.height = self.geometry.height
        if self.image is not None and self.draw is not None:
            raise ValueError(
                f"Layer {self.name!r}: pass image or draw, not both")
        if self.image is None and self.draw is None \
                and self.geometry is None and self.video is None:
            raise ValueError(
                f"Layer {self.name!r}: pass image=..., draw=..., "
                "video=... or geometry=... (or use "
                "text_layer(...) for text)")
        if self.video is not None and (self.image is not None
                                       or self.draw is not None):
            raise ValueError(
                f"Layer {self.name!r}: pass video or image/draw, "
                "not both")
        if isinstance(self.video, (str, Path)):
            from .video import VideoClip
            self.video = VideoClip(self.video)
        if self.fit not in ("cover", "contain", "stretch"):
            raise ValueError(
                f"Layer {self.name!r}: fit must be 'cover', 'contain' "
                f"or 'stretch', got {self.fit!r}")
        if self.camera_mode not in ("layer", "content"):
            raise ValueError(
                f"Layer {self.name!r}: camera_mode must be 'layer' or "
                f"'content', got {self.camera_mode!r}")
        if not 0.0 <= self.opacity <= 1.0:
            raise ValueError(
                f"Layer {self.name!r}: opacity must be 0..1, "
                f"got {self.opacity}")
        if not 0.0 <= self.panel_opacity <= 1.0:
            raise ValueError(
                f"Layer {self.name!r}: panel_opacity must be 0..1, "
                f"got {self.panel_opacity}")
        if self.draw is not None:
            try:
                self._draw_arity = len(
                    inspect.signature(self.draw).parameters)
            except (TypeError, ValueError):
                self._draw_arity = 3

    @property
    def edge_color(self):
        """Backward-compatible alias for color."""
        return self.color

    def size_in(self, frame_width, frame_height):
        """(width, height) in scene pixels, filling frame if unset."""
        return (self.width if self.width is not None else frame_width,
                self.height if self.height is not None else frame_height)

    def reveal_alpha(self, time_seconds):
        """Fade-in alpha 0..1 at a time (reveal_at/reveal_duration)."""
        if self.reveal_duration <= 0:
            return 1.0 if time_seconds >= self.reveal_at else 0.0
        progress = (time_seconds - self.reveal_at) / self.reveal_duration
        progress = max(0.0, min(1.0, progress))
        return progress * progress * (3 - 2 * progress)

    def _load_image(self):
        if self._image_cache is None:
            if isinstance(self.image, Image.Image):
                self._image_cache = self.image.convert("RGBA")
            else:
                path = Path(self.image)
                if not path.exists():
                    raise FileNotFoundError(
                        f"Layer {self.name!r}: image file not found: {path}")
                with Image.open(path) as opened:
                    self._image_cache = opened.convert("RGBA")
        return self._image_cache

    def content_at(self, time_seconds, width, height, context=None):
        """This layer's picture at a time, sized width x height (RGBA)."""
        width, height = max(1, round(width)), max(1, round(height))
        cacheable = self.static or self.image is not None
        if cacheable and (width, height) in self._content_cache:
            return self._content_cache[(width, height)].copy()
        picture = self._content_uncached(time_seconds, width, height,
                                         context)
        if cacheable:
            self._content_cache[(width, height)] = picture.copy()
        return picture

    def _content_uncached(self, time_seconds, width, height, context):
        if self.video is not None:
            source = self.video.frame_at(time_seconds).convert("RGBA")
            if self.fit == "stretch":
                return source.resize((width, height), Image.LANCZOS)
            scale = (max(width / source.width, height / source.height)
                     if self.fit == "cover"
                     else min(width / source.width,
                              height / source.height))
            resized = source.resize(
                (max(1, round(source.width * scale)),
                 max(1, round(source.height * scale))), Image.LANCZOS)
            canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            canvas.alpha_composite(
                resized, ((width - resized.width) // 2,
                          (height - resized.height) // 2))
            return canvas
        if self.draw is not None:
            if self._draw_arity >= 4:
                if context is None:
                    context = DrawContext(
                        time_seconds=time_seconds, camera=None,
                        depth_scale=1.0, layer_name=self.name,
                        layer_z=self.z, frame_width=width,
                        frame_height=height)
                picture = self.draw(time_seconds, width, height, context)
            else:
                picture = self.draw(time_seconds, width, height)
            if not isinstance(picture, Image.Image):
                raise TypeError(
                    f"Layer {self.name!r}: draw callback must return a "
                    f"PIL Image, got {type(picture).__name__}")
            picture = picture.convert("RGBA")
            if picture.size != (width, height):
                picture = picture.resize((width, height), Image.LANCZOS)
            return picture
        source = self._load_image()
        if self.fit == "stretch":
            return source.resize((width, height), Image.LANCZOS)
        scale = (max(width / source.width, height / source.height)
                 if self.fit == "cover"
                 else min(width / source.width, height / source.height))
        resized = source.resize(
            (max(1, round(source.width * scale)),
             max(1, round(source.height * scale))), Image.LANCZOS)
        canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        canvas.alpha_composite(
            resized, ((width - resized.width) // 2,
                      (height - resized.height) // 2))
        return canvas
