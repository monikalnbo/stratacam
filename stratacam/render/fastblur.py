"""Fast approximate Gaussian blur (render domain, performance).

``fast_gaussian_blur`` trades exactness for speed at large radii:
instead of blurring the full-resolution frame, it downsamples by a
factor proportional to the radius (``factor ~= radius / 3``, so the
residual blur in the small image stays around radius 3), blurs the
small image, and upscales back with Lanczos.  A radius-30 blur of a
1080x1920 frame is roughly 2-3x faster than Pillow's full-frame
``GaussianBlur`` this way, because both the blur and the downsample
touch far fewer pixels; the Lanczos upscale is the remaining cost.

This is an approximation, not a drop-in replacement:

- Results differ slightly from ``ImageFilter.GaussianBlur(radius)``
  (mean absolute error well under 1 grey level on typical frames,
  a few levels at most near hard edges; solid colours are exact).
  Fine periodic detail near the downsample Nyquist limit can alias
  a little, and Lanczos upscaling can overshoot slightly at sharp
  transitions.  Do not use it where pixel-exact output matters.
- Small radii (< 2, and radii whose downsample factor would be 1)
  skip the approximation entirely and call ``GaussianBlur``
  directly, so they are exact.
- Alpha is blurred as a plain channel, exactly like Pillow's
  ``GaussianBlur`` (no premultiplication), so transparent pixels
  bleed their RGB into neighbours the same way.  ``RGBA``/``LA``
  are therefore resampled band by band: Pillow's own resize
  premultiplies alpha, which would shift even a solid
  semi-transparent colour by a level and is markedly slower.

Supported modes are the ones Pillow can both blur and resample:
``L``, ``LA``, ``RGB``, ``RGBA`` and ``CMYK``.  Other modes
(``P``, ``1``, ``I``, ``F``, ...) raise ``ValueError`` -- convert
first.  Size and mode are always preserved and the input image is
never mutated.
"""
import math

from PIL import Image, ImageFilter

__all__ = ["fast_gaussian_blur", "blur_region"]

# Radii below this go straight to GaussianBlur (exact, already fast).
_DIRECT_RADIUS = 2.0
# Downsample factor ~= radius / _RADIUS_PER_FACTOR, keeping the
# residual blur radius in the small image near _RADIUS_PER_FACTOR.
_RADIUS_PER_FACTOR = 3.0
# The downsampled image keeps at least this many pixels per side.
_MIN_SMALL_SIDE = 8
_SUPPORTED_MODES = frozenset({"L", "LA", "RGB", "RGBA", "CMYK"})


def _check(image, radius):
    """Validate radius/mode; return radius as float."""
    radius = float(radius)
    if not math.isfinite(radius) or radius < 0:
        raise ValueError(f"radius must be finite and >= 0, got {radius}")
    if radius > 0 and image.mode not in _SUPPORTED_MODES:
        raise ValueError(
            f"unsupported mode {image.mode!r} for blur; convert to "
            f"one of {sorted(_SUPPORTED_MODES)} first")
    return radius


def _downsample_factor(width, height, radius):
    """Integer downsample factor for ``radius`` on a width x height
    image: proportional to radius, capped so the small image keeps
    at least ``_MIN_SMALL_SIDE`` pixels on its shorter side.
    Returns 1 when downsampling is not worthwhile/possible."""
    factor = round(radius / _RADIUS_PER_FACTOR)
    cap = min(width, height) // _MIN_SMALL_SIDE
    return max(1, min(factor, cap))


def fast_gaussian_blur(image, radius):
    """Approximate ``image.filter(GaussianBlur(radius))``, faster
    at large radii.  See module docstring for the approximation
    contract.  Returns a new image with the same size and mode;
    ``radius == 0`` returns a copy."""
    radius = _check(image, radius)
    if radius == 0:
        return image.copy()
    factor = _downsample_factor(image.width, image.height, radius)
    if radius < _DIRECT_RADIUS or factor < 2:
        return image.filter(ImageFilter.GaussianBlur(radius))
    small_size = (max(_MIN_SMALL_SIDE, round(image.width / factor)),
                  max(_MIN_SMALL_SIDE, round(image.height / factor)))
    # Actual scale after rounding small_size; blur by the radius
    # expressed in small-image pixels.  No correction for the
    # resampling kernels' own blur: measured error is smallest
    # without one (the kernels are much narrower than the blur).
    scale = math.sqrt((image.width / small_size[0])
                      * (image.height / small_size[1]))
    residual = radius / scale
    if image.mode == "RGBA":
        # Colour and alpha separately, avoiding Pillow resize's
        # alpha premultiplication (see module docstring).
        red, green, blue, alpha = image.split()
        result = _resampled_blur(
            Image.merge("RGB", (red, green, blue)), small_size, residual)
        result.putalpha(_resampled_blur(alpha, small_size, residual))
        return result
    if image.mode == "LA":
        luminance, alpha = image.split()
        return Image.merge("LA", [
            _resampled_blur(band, small_size, residual)
            for band in (luminance, alpha)])
    return _resampled_blur(image, small_size, residual)


def _resampled_blur(image, small_size, radius):
    """Downsample to ``small_size``, blur by ``radius`` (in
    small-image pixels), upscale back to the original size."""
    # BOX is an exact area average: the right low-pass before
    # blurring, and the cheapest downsample Pillow offers.
    small = image.resize(small_size, Image.BOX)
    small = small.filter(ImageFilter.GaussianBlur(radius))
    return small.resize(image.size, Image.LANCZOS)


def blur_region(image, box, radius):
    """Blur only ``box`` of ``image``; return the whole image.

    ``box`` is ``(left, upper, right, lower)`` in Pillow
    convention (right/lower exclusive); fractional coordinates are
    rounded outward.  The box is clipped to the image: a partially
    outside box blurs its visible part, a fully outside box (or
    ``radius == 0``) returns a copy unchanged.

    The crop is padded by ``ceil(3 * radius)`` pixels of context
    (clipped at the image edges) before blurring, so pixels inside
    the box are computed from the same neighbourhood a full-frame
    blur would use, instead of smearing the crop edge inward.
    Pixels outside the box are returned exactly as in the input;
    the box boundary is therefore a hard edge (no feathering) --
    composite with a mask afterwards if a soft transition is
    needed.  Inside the box the result approximates the full-frame
    ``fast_gaussian_blur`` (see module docstring).
    """
    radius = _check(image, radius)
    if len(box) != 4:
        raise ValueError(f"box must be (left, upper, right, lower), "
                         f"got {box!r}")
    left, upper = math.floor(box[0]), math.floor(box[1])
    right, lower = math.ceil(box[2]), math.ceil(box[3])
    if right <= left or lower <= upper:
        raise ValueError(f"box must have positive area, got {box!r}")
    # Clip to the image.
    left_c, upper_c = max(0, left), max(0, upper)
    right_c = min(image.width, right)
    lower_c = min(image.height, lower)
    if radius == 0 or right_c <= left_c or lower_c <= upper_c:
        return image.copy()
    pad = math.ceil(3 * radius)
    crop_box = (max(0, left_c - pad), max(0, upper_c - pad),
                min(image.width, right_c + pad),
                min(image.height, lower_c + pad))
    blurred = fast_gaussian_blur(image.crop(crop_box), radius)
    # Cut the requested box back out of the padded, blurred crop.
    inner = blurred.crop((left_c - crop_box[0], upper_c - crop_box[1],
                          right_c - crop_box[0], lower_c - crop_box[1]))
    result = image.copy()
    result.paste(inner, (left_c, upper_c))
    return result
