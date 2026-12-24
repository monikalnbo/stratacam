"""Shared kernel: tiny value helpers every domain may use.

This is the only code shared across domains. It contains no domain
logic: easing, clamping, interpolation and color parsing only.
"""


def clamp(value, low=0.0, high=1.0):
    """Clamp value into [low, high]."""
    return max(low, min(high, value))


def ease_in_out(progress):
    """Smoothstep easing: slow start, slow end. progress is 0..1."""
    progress = clamp(progress)
    return progress * progress * (3 - 2 * progress)


def lerp(start_value, end_value, progress):
    """Linear interpolation from start_value to end_value."""
    return start_value + (end_value - start_value) * progress


def parse_color(color):
    """Parse a color into an (r, g, b, a) tuple.

    Accepts (r, g, b), (r, g, b, a), "#RRGGBB" or "#RRGGBBAA".
    """
    if isinstance(color, str):
        text = color.lstrip("#")
        if len(text) == 6:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
        if len(text) == 8:
            return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4, 6))
        raise ValueError(
            f"color string must be #RRGGBB or #RRGGBBAA, got {color!r}")
    values = tuple(int(v) for v in color)
    if len(values) == 3:
        return values + (255,)
    if len(values) == 4:
        return values
    raise ValueError(f"color must be (r, g, b) or (r, g, b, a), got {color!r}")
