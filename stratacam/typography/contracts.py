"""Typography domain interface contract (frozen v1).

Other domains depend ONLY on names exported from
``stratacam.typography``: get_font, text_layer, subtitle_layer,
waveform_layer. All layer factories return asset.Layer objects with
screen_space=True (glued to the screen, z=0 by default).
"""
