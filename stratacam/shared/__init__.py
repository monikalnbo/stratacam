"""Shared kernel (public contract): easing/clamp/lerp/color helpers."""
from .kernel import clamp, ease_in_out, lerp, parse_color

__all__ = ["clamp", "ease_in_out", "lerp", "parse_color"]
