"""Render domain interface contract (frozen v1).

Other domains depend ONLY on names exported from ``stratacam.render``:
compose_frame(scene, time_seconds) -> PIL Image (RGB), and
render(scene, out, audio=None, ...) -> Path.
"""
