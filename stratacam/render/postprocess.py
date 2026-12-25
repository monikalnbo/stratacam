"""Post-processing chain (render domain): EffectComposer-style.

Attach passes to a scene and they run in order on the finished
frame (after all layers, including titles -- like a real
composer chain; put title layers in a second scene if they must
stay clean):

    scene.post_process = [BloomPass(strength=0.6),
                          ColorGradePass(saturation=1.1),
                          VignettePass(strength=0.35)]

Basic passes only: no depth/normal buffers, no temporal effects,
no ACES filmic curve (ColorGrade is a simple grade).
"""
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

from .fastblur import fast_gaussian_blur

_vignette_cache = {}


@dataclass
class BloomPass:
    """Glow around bright areas (threshold + blur + screen blend).

    threshold: 0..1 luminance above which pixels bloom.
    strength: 0..2 blend amount of the blurred highlights.
    radius: blur radius in pixels.
    """

    threshold: float = 0.65
    strength: float = 0.6
    radius: float = 12.0

    def apply(self, image):
        rgb = np.asarray(image.convert("RGB"), dtype=np.float64)
        luminance = rgb @ np.array([0.2126, 0.7152, 0.0722]) / 255.0
        mask = np.clip((luminance - self.threshold)
                       / max(1e-6, 1.0 - self.threshold), 0, 1)
        highlights = Image.fromarray(
            (rgb * mask[:, :, None]).astype(np.uint8))
        blurred = fast_gaussian_blur(highlights,
                                     max(0.1, self.radius))
        glow = np.asarray(blurred, dtype=np.float64) * self.strength
        screened = 255.0 - (255.0 - rgb) * (255.0 - np.clip(
            glow, 0, 255)) / 255.0
        return Image.fromarray(
            np.clip(screened, 0, 255).astype(np.uint8), "RGB")


@dataclass
class ColorGradePass:
    """Simple colour grade: brightness/contrast/saturation/temp.

    brightness: multiplier (1 = unchanged).
    contrast: multiplier around mid grey (1 = unchanged).
    saturation: 0 = greyscale, 1 = unchanged, >1 = vivid.
    temperature: -1 (cool/blue) .. 1 (warm/orange), 0 = neutral.
    """

    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    temperature: float = 0.0

    def apply(self, image):
        rgb = np.asarray(image.convert("RGB"), dtype=np.float64)
        rgb = rgb * self.brightness
        rgb = (rgb - 127.5) * self.contrast + 127.5
        grey = (rgb @ np.array([0.2126, 0.7152, 0.0722]))[:, :, None]
        rgb = grey + (rgb - grey) * self.saturation
        rgb[:, :, 0] += self.temperature * 18.0
        rgb[:, :, 2] -= self.temperature * 18.0
        return Image.fromarray(
            np.clip(rgb, 0, 255).astype(np.uint8), "RGB")


@dataclass
class VignettePass:
    """Darken frame corners.

    strength: 0..1 darkness at the extreme corners.
    radius: 0..1 distance from centre where darkening starts
        (fraction of the half-diagonal).
    """

    strength: float = 0.35
    radius: float = 0.55

    def apply(self, image):
        rgb = np.asarray(image.convert("RGB"), dtype=np.float64)
        height, width = rgb.shape[:2]
        cache_key = (width, height, self.strength, self.radius)
        factor = _vignette_cache.get(cache_key)
        if factor is None:
            grid_y, grid_x = np.mgrid[0:height, 0:width]
            dx = (grid_x - width / 2) / (width / 2)
            dy = (grid_y - height / 2) / (height / 2)
            distance = np.sqrt(dx * dx + dy * dy) / np.sqrt(2.0)
            falloff = np.clip((distance - self.radius)
                              / max(1e-6, 1.0 - self.radius), 0, 1)
            factor = 1.0 - self.strength * falloff ** 2
            _vignette_cache[cache_key] = factor
        return Image.fromarray(
            np.clip(rgb * factor[:, :, None], 0, 255).astype(
                np.uint8), "RGB")


def apply_post_process(image, passes):
    """Run passes in order; each needs apply(image) -> Image."""
    for post_pass in passes or []:
        image = post_pass.apply(image)
    return image
