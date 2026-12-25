"""Transitions: how one frame / layer gives way to the next.

Two levels, one vocabulary:

- ``apply_transition(frame_a, frame_b, progress, kind, direction)``
  blends two whole frames (scene A -> scene B). ``progress`` 0 is
  pure A, 1 is pure B.
- ``layer_transition_state(transition, t, entering)`` describes ONE
  layer entering or leaving (alpha / offset / scale / mask), for the
  compositor to apply while drawing that layer.

Direction is the direction of travel: ``direction="left"`` means the
incoming picture travels leftwards, i.e. it enters from the right
edge (slide/wipe), and an exiting layer leaves through the left
edge. ``"up"`` enters from the bottom, ``"down"`` from the top.
Direction is ignored by fade/zoom/circle/dissolve/blur.

Kinds:
    fade      crossfade A -> B.
    slide     B pushes A out, both moving in ``direction``.
    wipe      hard edge sweeping in ``direction`` reveals B.
    zoom      B grows from the centre (scale = progress) over A.
    circle    circular mask grows from the centre, revealing B.
    dissolve  deterministic random-pixel dissolve (same pattern
              every frame, so pixels only ever switch A -> B).
    blur      crossfade through a blur peak at the midpoint.
"""
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..shared import clamp

KINDS = ("fade", "slide", "wipe", "zoom", "circle", "dissolve", "blur")
DIRECTIONS = ("left", "right", "up", "down")
EASINGS = ("linear", "ease_in", "ease_out", "ease_in_out", "bounce_out")

# Unit travel vector per direction (x right, y down).
_TRAVEL = {"left": (-1.0, 0.0), "right": (1.0, 0.0),
           "up": (0.0, -1.0), "down": (0.0, 1.0)}

# Blur peak as a fraction of the smaller frame/layer dimension.
_BLUR_PEAK_FRACTION = 0.05


@dataclass
class Transition:
    """One transition on the timeline.

    kind: one of KINDS. start: scene seconds when it begins.
    duration: seconds it takes (0 = instant cut at ``start``).
    direction: travel direction, one of DIRECTIONS (slide/wipe).
    easing: one of EASINGS, shaping progress over the duration.
    """

    kind: str = "fade"
    start: float = 0.0
    duration: float = 0.6
    direction: str = "left"
    easing: str = "ease_in_out"

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(
                f"transition kind must be one of {KINDS}, "
                f"got {self.kind!r}")
        if self.direction not in DIRECTIONS:
            raise ValueError(
                f"transition direction must be one of {DIRECTIONS}, "
                f"got {self.direction!r}")
        if self.easing not in EASINGS:
            raise ValueError(
                f"transition easing must be one of {EASINGS}, "
                f"got {self.easing!r}")
        if self.duration < 0:
            raise ValueError(
                f"transition duration must be >= 0, got {self.duration}")


def _ease(name, progress):
    progress = clamp(progress)
    if name == "linear":
        return progress
    if name == "ease_in":
        return progress * progress
    if name == "ease_out":
        return 1.0 - (1.0 - progress) ** 2
    if name == "ease_in_out":
        return progress * progress * (3 - 2 * progress)
    if name == "bounce_out":
        # Classic easeOutBounce.
        n1, d1 = 7.5625, 2.75
        p = progress
        if p < 1 / d1:
            return n1 * p * p
        if p < 2 / d1:
            p -= 1.5 / d1
            return n1 * p * p + 0.75
        if p < 2.5 / d1:
            p -= 2.25 / d1
            return n1 * p * p + 0.9375
        p -= 2.625 / d1
        return n1 * p * p + 0.984375
    raise ValueError(f"unknown easing {name!r}; use one of {EASINGS}")


def transition_progress(transition, t):
    """Eased progress 0..1 at scene time t (entrance semantics).

    0 before ``transition.start``, ramps with the transition's
    easing over ``duration`` seconds, 1 from start+duration on.
    A zero duration is a step: 0 before start, 1 at/after start.
    The same ramp drives exits -- see layer_transition_state.
    """
    if transition.duration <= 0:
        return 1.0 if t >= transition.start else 0.0
    raw = (float(t) - transition.start) / transition.duration
    return _ease(transition.easing, raw)


def apply_transition(frame_a, frame_b, progress, kind="fade",
                     direction="left"):
    """Blend frame A into frame B; returns a new PIL RGBA image.

    ``progress`` is already-eased 0..1 (see transition_progress):
    0 returns A unchanged, 1 returns B unchanged, for every kind.
    If the frames differ in size, B is resized to A's size. Neither
    input is mutated.
    """
    if kind not in KINDS:
        raise ValueError(
            f"transition kind must be one of {KINDS}, got {kind!r}")
    if direction not in DIRECTIONS:
        raise ValueError(
            f"transition direction must be one of {DIRECTIONS}, "
            f"got {direction!r}")
    progress = clamp(float(progress))
    a = frame_a.convert("RGBA")
    b = frame_b.convert("RGBA")
    if b.size != a.size:
        b = b.resize(a.size, Image.LANCZOS)
    if progress <= 0.0:
        return a
    if progress >= 1.0:
        return b
    width, height = a.size
    travel_x, travel_y = _TRAVEL[direction]

    if kind == "fade":
        return Image.blend(a, b, progress)

    if kind == "slide":
        # Push: both frames move in the travel direction; B starts
        # one frame-size behind A (opposite the travel direction).
        shift_x = round(travel_x * progress * width)
        shift_y = round(travel_y * progress * height)
        result = Image.new("RGBA", a.size, (0, 0, 0, 0))
        _paste_offset(result, a, shift_x, shift_y)
        _paste_offset(result, b, shift_x - round(travel_x * width),
                      shift_y - round(travel_y * height))
        return result

    if kind == "wipe":
        # B is revealed on the side it enters from; the edge sweeps
        # in the travel direction. direction="left": B occupies the
        # rightmost progress*width columns.
        mask = Image.new("L", a.size, 0)
        draw = ImageDraw.Draw(mask)
        if direction == "left":
            draw.rectangle([width * (1 - progress), 0, width, height],
                           fill=255)
        elif direction == "right":
            draw.rectangle([0, 0, width * progress, height], fill=255)
        elif direction == "up":
            draw.rectangle([0, height * (1 - progress), width, height],
                           fill=255)
        else:  # down
            draw.rectangle([0, 0, width, height * progress], fill=255)
        return Image.composite(b, a, mask)

    if kind == "zoom":
        scaled = b.resize(
            (max(1, round(width * progress)),
             max(1, round(height * progress))), Image.LANCZOS)
        result = a.copy()
        result.alpha_composite(
            scaled, ((width - scaled.width) // 2,
                     (height - scaled.height) // 2))
        return result

    if kind == "circle":
        # Radius reaches the corners exactly at progress=1.
        radius = progress * math.hypot(width, height) / 2
        mask = Image.new("L", a.size, 0)
        ImageDraw.Draw(mask).ellipse(
            [width / 2 - radius, height / 2 - radius,
             width / 2 + radius, height / 2 + radius], fill=255)
        return Image.composite(b, a, mask)

    if kind == "dissolve":
        # Fixed-seed noise: the same threshold field every call, so
        # as progress grows pixels switch A -> B and never back.
        noise = np.random.RandomState(0).random_sample((height, width))
        mask = Image.fromarray(
            np.where(noise < progress, 255, 0).astype("uint8"))
        return Image.composite(b, a, mask)

    # blur: crossfade through a blur peak at the midpoint; radius is
    # 0 at both ends, so the endpoints stay exact.
    radius = math.sin(math.pi * progress) \
        * _BLUR_PEAK_FRACTION * min(width, height)
    if radius < 0.5:
        return Image.blend(a, b, progress)
    blur = ImageFilter.GaussianBlur(radius)
    return Image.blend(a.filter(blur), b.filter(blur), progress)


def _paste_offset(canvas, image, offset_x, offset_y):
    """Alpha-composite image onto canvas at a possibly negative offset."""
    left = max(0, -offset_x)
    top = max(0, -offset_y)
    right = min(image.width, canvas.width - offset_x)
    bottom = min(image.height, canvas.height - offset_y)
    if right <= left or bottom <= top:
        return
    canvas.alpha_composite(
        image.crop((left, top, right, bottom)),
        (offset_x + left, offset_y + top))


def layer_transition_state(transition, t, entering=True):
    """How one layer looks mid-transition, for the compositor.

    ``entering=True``: the layer arrives over the transition (before
    ``start`` it is absent, after start+duration fully present).
    ``entering=False``: the layer leaves over the transition (fully
    present before ``start``, absent after), continuing in the
    transition's travel direction for slide.

    Returns a dict, always with every key; neutral values mean
    "no effect", so the compositor can apply them unconditionally:

    progress      eased transition progress 0..1 (the raw ramp).
    present       0..1 how present the layer is (progress when
                  entering, 1-progress when exiting).
    visible       False when the layer contributes nothing; the
                  compositor may skip drawing it entirely.
    alpha         opacity multiplier 0..1 (fade/blur; else 1).
    offset_x      horizontal shift as a fraction of layer width
    offset_y      vertical shift as a fraction of layer height
                  (slide; else 0). Multiply by the layer rect size.
    scale         size multiplier about the layer centre (zoom;
                  else 1). 0 means collapsed -- skip drawing.
    mask_kind     "wipe" / "circle" / "dissolve" when the layer is
                  revealed through a mask, else None. The mask
                  shapes match apply_transition, with mask_progress
                  in place of progress and the layer as frame B.
    mask_progress mask reveal 0..1 (present-ness); None if no mask.
    blur_fraction Gaussian blur radius as a fraction of the smaller
                  layer dimension (blur; else 0). Peaks mid-way.
    kind, direction  echoed from the transition, for mask drawing.
    """
    progress = transition_progress(transition, t)
    present = progress if entering else 1.0 - progress
    state = {
        "progress": progress,
        "present": present,
        "visible": present > 0.0,
        "alpha": 1.0,
        "offset_x": 0.0,
        "offset_y": 0.0,
        "scale": 1.0,
        "mask_kind": None,
        "mask_progress": None,
        "blur_fraction": 0.0,
        "kind": transition.kind,
        "direction": transition.direction,
    }
    kind = transition.kind
    if kind in ("fade", "blur"):
        state["alpha"] = present
        if kind == "blur" and 0.0 < progress < 1.0:
            state["blur_fraction"] = math.sin(math.pi * progress) \
                * _BLUR_PEAK_FRACTION
    elif kind == "slide":
        travel_x, travel_y = _TRAVEL[transition.direction]
        # Entering: start one layer-size behind (opposite travel).
        # Exiting: end one layer-size along travel. Both pass
        # through offset 0 when fully present.
        sign = -1.0 if entering else 1.0
        state["offset_x"] = sign * travel_x * (1.0 - present)
        state["offset_y"] = sign * travel_y * (1.0 - present)
    elif kind == "zoom":
        state["scale"] = present
    elif kind in ("wipe", "circle", "dissolve"):
        state["mask_kind"] = kind
        state["mask_progress"] = present
    return state
