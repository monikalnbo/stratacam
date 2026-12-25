"""Render domain interface contract (v2, 0.6.0).

Other domains depend ONLY on names exported from
``stratacam.render``: compose_frame(scene, time_seconds) -> PIL
Image (RGB), render(scene, out, audio=None, ...) -> Path, and the
post-process passes BloomPass/ColorGradePass/VignettePass (each
apply(image) -> Image) run via scene.post_process.
"""
