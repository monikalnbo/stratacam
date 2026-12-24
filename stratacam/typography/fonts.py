"""System font lookup: CJK bold/regular on Linux and Windows."""
from pathlib import Path

from PIL import ImageFont

_BOLD_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/msyh.ttc",
]
_REGULAR_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyh.ttc",
]


def _first_existing(paths):
    for path in paths:
        if Path(path).exists():
            return path
    return None


_BOLD = _first_existing(_BOLD_CANDIDATES)
_REGULAR = _first_existing(_REGULAR_CANDIDATES) or _BOLD


def get_font(size, bold=True):
    """A PIL font at size pixels. Falls back to Pillow's default font
    (small, no CJK) if no system CJK font is found."""
    path = _BOLD if bold else _REGULAR
    if path:
        return ImageFont.truetype(path, int(size))
    return ImageFont.load_default()
