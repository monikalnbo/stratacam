"""Scene and Layer: the things you build a video from.

    from stratacam import Scene, Layer, Camera, text_layer, render

    scene = Scene(width=540, height=960, fps=30, duration=6)
    scene.add_layer(Layer(name="background", z=100, image="bg.png"))
    scene.add_layer(Layer(name="card", z=40, image="card.png",
                          bounds=(70, 300, 400, 300), thickness=14))
    scene.add_layer(text_layer(name="title", text="Hello", z=0,
                               bounds=(40, 80, 460, 90), font_size=56))
    scene.camera = Camera().push(start=0, duration=2, to_scale=1.15)
    render(scene, "out.mp4")

Depth convention: larger ``z`` = farther away. Layers are drawn far to
near, so text/foreground normally use z=0 and background z=100.
"""
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .camera_moves import Camera, _clamp, _lerp
from .core import font as _font


def _parse_color(color):
    if isinstance(color, str):
        text = color.lstrip("#")
        if len(text) == 6:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
        if len(text) == 8:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4, 6))
        raise ValueError(f"color string must be #RRGGBB or #RRGGBBAA, got {color!r}")
    values = tuple(int(v) for v in color)
    if len(values) == 3:
        return values + (255,)
    if len(values) == 4:
        return values
    raise ValueError(f"color must be (r, g, b) or (r, g, b, a), got {color!r}")


@dataclass
class Layer:
    """One layer of a scene.

    name:      label for this layer (shown in errors/debug).
    z:         depth. Larger = farther. Drawn far to near.
    image:     path to an image file, or a PIL Image. Resized into bounds.
    draw:      callback draw(time_seconds, width, height) -> PIL Image
               (RGBA, size = bounds width/height). Called every frame,
               so it can animate. Use image OR draw, not both.
    bounds:    (x, y, width, height) in scene pixels. None = full frame.
    thickness: slab thickness in pixels. >0 draws an extruded side/shadow
               so the layer looks like a thick card, not paper.
    opacity:   0.0 (invisible) to 1.0 (fully visible).
    fit:       how image fills bounds: "cover" (crop), "contain"
               (letterbox), or "stretch".
    edge_color: color of the extruded side when thickness > 0.
    static:    True if a draw callback always returns the same picture;
               stratacam caches it instead of redrawing every frame.
               Image layers are always cached.
    """

    name: str
    z: float = 0.0
    image: object = None
    draw: object = None
    bounds: tuple = None
    thickness: float = 0.0
    opacity: float = 1.0
    fit: str = "cover"
    edge_color: tuple = (28, 30, 44, 255)
    static: bool = False  # True = content never changes; cache it (faster)
    _image_cache: object = field(default=None, repr=False, compare=False)
    _content_cache: dict = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self):
        if self.image is not None and self.draw is not None:
            raise ValueError(
                f"Layer {self.name!r}: pass image or draw, not both")
        if self.image is None and self.draw is None:
            raise ValueError(
                f"Layer {self.name!r}: pass image=... or draw=... "
                "(or use text_layer(...) for text)")
        if self.fit not in ("cover", "contain", "stretch"):
            raise ValueError(
                f"Layer {self.name!r}: fit must be 'cover', 'contain' or "
                f"'stretch', got {self.fit!r}")
        if not 0.0 <= self.opacity <= 1.0:
            raise ValueError(
                f"Layer {self.name!r}: opacity must be 0..1, got {self.opacity}")
        if self.bounds is not None:
            if len(self.bounds) != 4:
                raise ValueError(
                    f"Layer {self.name!r}: bounds must be "
                    f"(x, y, width, height), got {self.bounds!r}")
            if self.bounds[2] <= 0 or self.bounds[3] <= 0:
                raise ValueError(
                    f"Layer {self.name!r}: bounds width/height must be > 0")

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

    def content_at(self, time_seconds, width, height):
        """This layer's picture at a time, sized width x height (RGBA)."""
        cacheable = self.static or self.image is not None
        if cacheable and (width, height) in self._content_cache:
            return self._content_cache[(width, height)].copy()
        picture = self._content_uncached(time_seconds, width, height)
        if cacheable:
            self._content_cache[(width, height)] = picture.copy()
        return picture

    def _content_uncached(self, time_seconds, width, height):
        if self.draw is not None:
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


def text_layer(name, text, z=0.0, bounds=None, font_size=48,
               color=(255, 255, 255, 255), align="center", opacity=1.0,
               thickness=0.0):
    """A Layer showing text. align: "left", "center" or "right"."""
    if align not in ("left", "center", "right"):
        raise ValueError(f"text_layer {name!r}: align must be 'left', "
                         f"'center' or 'right', got {align!r}")
    rgba = _parse_color(color)

    def draw_text(time_seconds, width, height):
        picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        pen = ImageDraw.Draw(picture)
        typeface = _font(font_size, b=True)
        box = pen.multiline_textbbox((0, 0), text, font=typeface, align=align)
        text_width, text_height = box[2] - box[0], box[3] - box[1]
        if align == "left":
            x = -box[0]
        elif align == "right":
            x = width - text_width - box[0]
        else:
            x = (width - text_width) // 2 - box[0]
        y = (height - text_height) // 2 - box[1]
        pen.multiline_text((x, y), text, font=typeface, fill=rgba, align=align)
        return picture

    return Layer(name=name, z=z, draw=draw_text, bounds=bounds,
                 opacity=opacity, thickness=thickness, static=True)


@dataclass
class Scene:
    """A video scene.

    width/height: frame size in pixels (even numbers, for H.264).
    fps:          frames per second.
    duration:     length in seconds.
    background:   color behind all layers: (r, g, b) or "#RRGGBB".
    layers:       list of Layer. Or use scene.add_layer(...).
    camera:       a Camera with moves. None = static camera.
    """

    width: int = 1080
    height: int = 1920
    fps: int = 30
    duration: float = 5.0
    background: object = (10, 12, 20)
    layers: list = field(default_factory=list)
    camera: object = None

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
            raise ValueError(f"Scene duration must be > 0, got {self.duration}")
        if self.camera is None:
            self.camera = Camera()

    def add_layer(self, layer):
        """Add a Layer and return it."""
        if not isinstance(layer, Layer):
            raise TypeError(f"add_layer expects a Layer, got "
                            f"{type(layer).__name__}")
        self.layers.append(layer)
        return layer

    def frame(self, time_seconds):
        """Render one frame at time_seconds. Returns a PIL Image (RGB)."""
        frame_image = Image.new(
            "RGBA", (self.width, self.height), _parse_color(self.background))
        state = self.camera.state_at(time_seconds)
        for layer in sorted(self.layers, key=lambda item: -item.z):
            self._draw_layer(frame_image, layer, time_seconds, state)
        return frame_image.convert("RGB")

    def _draw_layer(self, frame_image, layer, time_seconds, state):
        x, y, width, height = layer.bounds or (0, 0, self.width, self.height)
        content = layer.content_at(time_seconds, width, height)

        # Depth scale: Hitchcock pins the subject, stretches background.
        depth_scale = 1.0
        if state.hitchcock > 0:
            distance = _clamp(abs(layer.z - state.hitchcock_subject_z) / 60.0)
            if layer.z > state.hitchcock_subject_z:
                target = _lerp(1.0, state.hitchcock_background_scale, distance)
            elif layer.z < state.hitchcock_subject_z:
                target = _lerp(1.0, state.hitchcock_foreground_scale, distance)
            else:
                target = 1.0
            depth_scale = _lerp(1.0, target, state.hitchcock)
        scale = state.scale * depth_scale

        # Orbit: side-oblique separation by depth; text (z=0) stays put.
        orbit_offset_x = 0.0
        width_scale = scale
        is_full_frame = (x, y, width, height) == (0, 0, self.width, self.height)
        if state.orbit > 0 and layer.z > 0 and not is_full_frame:
            orbit_offset_x = ((layer.z - state.hitchcock_subject_z)
                              * state.orbit_separation_px_per_z * state.orbit)
            width_scale = scale * (1.0 - state.orbit_compress * state.orbit)

        # Pan with parallax: near layers move more than far layers.
        parallax = _clamp(1.2 - layer.z / 100.0, 0.2, 1.2)
        center_x = x + width / 2 + state.pan_x * parallax + orbit_offset_x
        center_y = y + height / 2 + state.pan_y * parallax
        new_width = max(1, round(width * width_scale))
        new_height = max(1, round(height * scale))
        if (new_width, new_height) != content.size:
            content = content.resize((new_width, new_height), Image.LANCZOS)
        paste_x = round(center_x - new_width / 2)
        paste_y = round(center_y - new_height / 2)

        # Rack focus blur for layers away from the focus depth.
        if state.focus_z is not None and state.max_blur_px > 0:
            blur = state.max_blur_px * _clamp(
                abs(layer.z - state.focus_z) / 60.0)
            if blur >= 0.5:
                content = content.filter(ImageFilter.GaussianBlur(blur))

        if layer.opacity < 1.0:
            alpha = content.getchannel("A").point(
                lambda value: int(value * layer.opacity))
            content.putalpha(alpha)

        # Slab thickness: extruded dark side behind the face.
        if layer.thickness > 0:
            silhouette = Image.new("RGBA", content.size,
                                   _parse_color(layer.edge_color))
            silhouette.putalpha(content.getchannel("A"))
            steps = max(1, int(layer.thickness // 4))
            for step in range(steps, 0, -1):
                offset = layer.thickness * step / steps
                frame_image.alpha_composite(
                    silhouette,
                    (paste_x + round(offset), paste_y + round(offset * 0.6)))
        frame_image.alpha_composite(content, (paste_x, paste_y))
