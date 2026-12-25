import time

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from stratacam.render.fastblur import blur_region, fast_gaussian_blur


def _test_image(width=320, height=240, mode="RGB"):
    """Gradient + hard-edged shapes + a little noise: the kind of
    content whose blur error actually shows."""
    rng = np.random.default_rng(0)
    y, x = np.mgrid[0:height, 0:width]
    img = np.stack([x / width * 255, y / height * 255,
                    (np.sin(x / 23) + np.cos(y / 17)) * 60 + 128],
                   axis=-1)
    img = np.clip(img + rng.normal(0, 6, img.shape), 0, 255)
    image = Image.fromarray(img.astype(np.uint8))
    draw = ImageDraw.Draw(image)
    draw.rectangle([40, 30, 150, 110], fill=(235, 40, 40))
    draw.ellipse([170, 90, 290, 210], fill=(30, 200, 90))
    draw.rectangle([90, 150, 240, 175], fill=(250, 250, 250))
    if mode == "RGB":
        return image
    if mode == "RGBA":
        alpha = Image.linear_gradient("L").resize((width, height))
        image.putalpha(alpha)
        return image
    return image.convert(mode)


def _mae(a, b):
    return np.abs(np.asarray(a, dtype=np.float64)
                  - np.asarray(b, dtype=np.float64)).mean()


def test_mean_error_vs_pillow_is_small():
    image = _test_image()
    for radius in (6, 12, 30):
        reference = image.filter(ImageFilter.GaussianBlur(radius))
        result = fast_gaussian_blur(image, radius)
        assert result.size == image.size
        assert result.mode == image.mode
        # Measured ~0.5 grey levels; 2.0 leaves generous headroom
        # while still catching a broken scale factor.
        assert _mae(result, reference) < 2.0


def test_small_radius_is_exact_pillow_blur():
    image = _test_image()
    for radius in (0.5, 1.0, 1.9):
        assert (fast_gaussian_blur(image, radius).tobytes()
                == image.filter(
                    ImageFilter.GaussianBlur(radius)).tobytes())


def test_solid_colour_unchanged():
    for mode, colour in [("RGB", (12, 200, 99)),
                         ("RGBA", (12, 200, 99, 128)),
                         ("L", 77)]:
        image = Image.new(mode, (200, 160), colour)
        for radius in (3, 30, 80):
            result = fast_gaussian_blur(image, radius)
            assert result.mode == mode
            assert result.tobytes() == image.tobytes()


def test_mode_size_preserved_and_input_untouched():
    for mode in ("L", "LA", "RGB", "RGBA"):
        image = _test_image(mode=mode)
        before = image.tobytes()
        result = fast_gaussian_blur(image, 25)
        assert (result.mode, result.size) == (mode, image.size)
        assert image.tobytes() == before
    # Tiny images: factor cap keeps the small image >= 8px, or
    # falls back to a direct blur; either way size/mode survive.
    for size in [(4, 4), (12, 10), (16, 16), (1000, 20)]:
        image = _test_image(*size)
        result = fast_gaussian_blur(image, 30)
        assert (result.mode, result.size) == ("RGB", size)


def test_radius_zero_and_invalid():
    image = _test_image()
    result = fast_gaussian_blur(image, 0)
    assert result is not image
    assert result.tobytes() == image.tobytes()
    with pytest.raises(ValueError):
        fast_gaussian_blur(image, -1)
    with pytest.raises(ValueError):
        fast_gaussian_blur(image.convert("P"), 10)


def test_blur_region_only_touches_box():
    image = _test_image()
    box = (60, 50, 220, 170)
    result = blur_region(image, box, 15)
    assert (result.mode, result.size) == (image.mode, image.size)
    before = np.asarray(image)
    after = np.asarray(result)
    # Outside the box: byte-identical to the input.
    mask = np.ones(before.shape[:2], dtype=bool)
    mask[box[1]:box[3], box[0]:box[2]] = False
    assert (after[mask] == before[mask]).all()
    # Inside: actually blurred, and close to a full-frame blur
    # (the pad gives it the same neighbourhood; a crop without
    # pad would smear the box edge and miss by far more).
    reference = np.asarray(
        image.filter(ImageFilter.GaussianBlur(15)))
    inside = (slice(box[1], box[3]), slice(box[0], box[2]))
    assert _mae(Image.fromarray(after[inside]),
                Image.fromarray(before[inside])) > 1.0
    assert np.abs(after[inside].astype(np.float64)
                  - reference[inside]).mean() < 2.0


def test_blur_region_clipping_and_edges():
    image = _test_image()
    before = image.tobytes()
    # Fully outside / zero radius: unchanged copy.
    for box, radius in [((1000, 1000, 1100, 1100), 10),
                        ((10, 10, 60, 60), 0)]:
        result = blur_region(image, box, radius)
        assert result is not image
        assert result.tobytes() == before
    # Partially outside and corner boxes still work.
    for box in [(-50, -40, 80, 90), (0, 0, 70, 60),
                (280, 200, 999, 999)]:
        result = blur_region(image, box, 12)
        assert (result.mode, result.size) == (image.mode, image.size)
    with pytest.raises(ValueError):
        blur_region(image, (50, 50, 50, 90), 10)
    assert image.tobytes() == before


def test_large_radius_not_slower_than_full_blur():
    image = _test_image(1080, 1920)
    radius = 30
    # Warm up both paths, then interleave rounds and compare
    # best-of-3 so CI jitter cannot flip the result.  Only
    # "not slower" is asserted, no strict speedup factor.
    image.filter(ImageFilter.GaussianBlur(radius))
    fast_gaussian_blur(image, radius)
    full_times, fast_times = [], []
    for _ in range(3):
        start = time.perf_counter()
        image.filter(ImageFilter.GaussianBlur(radius))
        full_times.append(time.perf_counter() - start)
        start = time.perf_counter()
        fast_gaussian_blur(image, radius)
        fast_times.append(time.perf_counter() - start)
    assert min(fast_times) <= min(full_times)
