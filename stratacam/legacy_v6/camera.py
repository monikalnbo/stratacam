from .core import *
# ================= camera system (separate from regions) =================
def camera(t):
    """Returns per-depth scale + pan. Subject depth scale is pinned to 1.0
    (dolly-zoom constraint); background stretches, foreground contracts."""
    assembled = easeio((t - 5.3) / 1.0)
    pan = 40 * math.sin(t * 0.6) * assembled
    bg, mid, fg = 1.25, 1.15, 1.15
    if t > 8.1:  # Hitchcock dolly zoom, big displacement
        p = easeio((t - 8.1) / 2.4)
        bg = lerp(1.25, 2.85, p)    # distortion ratio 2.85/1.25 = 2.28x
        mid = lerp(1.15, 1.90, p)
        fg = lerp(1.15, 0.72, p)
        pan = lerp(pan, 0, p)
    return {'bg': bg, 'mid': mid, 'fg': fg, 'pan': pan}

