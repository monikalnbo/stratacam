"""Text, karaoke subtitle and waveform layers (screen-space)."""
import math

from PIL import Image, ImageDraw

from ..asset import Layer
from ..audio import SubtitleSegment
from ..shared import clamp, parse_color
from .fonts import get_font


def _position(bounds, x, y, width, height):
    if bounds is not None:
        return bounds
    return x, y, width, height


def text_layer(name, text, x=0.0, y=0.0, z=0.0, width=None, height=None,
               bounds=None, font_size=48, color=(255, 255, 255, 255),
               align="center", opacity=1.0, bold=True,
               vertical_align="center"):
    """A Layer showing text, glued to the screen.

    name: layer label. text: string, or callable(time_seconds) -> str
        for text that changes over time (e.g. phase labels).
    x / y / width / height: screen rectangle in pixels.
        bounds=(x, y, width, height) is shorthand for the same.
    z: depth, normally 0 (front). font_size: pixels.
    color: (r, g, b) / (r, g, b, a) / "#RRGGBB".
    align: "left", "center" or "right". bold: bold font if available.
    vertical_align: "top", "center" or "bottom" inside the rectangle.
    """
    if vertical_align not in ("top", "center", "bottom"):
        raise ValueError(
            f"text_layer {name!r}: vertical_align must be 'top', "
            f"'center' or 'bottom', got {vertical_align!r}")
    if align not in ("left", "center", "right"):
        raise ValueError(
            f"text_layer {name!r}: align must be 'left', 'center' or "
            f"'right', got {align!r}")
    rgba = parse_color(color)
    x, y, width, height = _position(bounds, x, y, width, height)
    is_dynamic = callable(text)

    def draw_text(time_seconds, layer_width, layer_height):
        content = text(time_seconds) if is_dynamic else text
        picture = Image.new("RGBA", (layer_width, layer_height),
                            (0, 0, 0, 0))
        pen = ImageDraw.Draw(picture)
        typeface = get_font(font_size, bold=bold)
        box = pen.multiline_textbbox((0, 0), content, font=typeface,
                                     align=align)
        text_width, text_height = box[2] - box[0], box[3] - box[1]
        if align == "left":
            text_x = -box[0]
        elif align == "right":
            text_x = layer_width - text_width - box[0]
        else:
            text_x = (layer_width - text_width) // 2 - box[0]
        if vertical_align == "top":
            text_y = 0
        elif vertical_align == "bottom":
            text_y = layer_height - text_height - box[1]
        else:
            text_y = (layer_height - text_height) // 2 - box[1]
        pen.multiline_text((text_x, text_y), content, font=typeface,
                           fill=rgba, align=align)
        return picture

    return Layer(name=name, x=x, y=y, z=z, width=width, height=height,
                 draw=draw_text, opacity=opacity, screen_space=True,
                 blueprint=False, static=not is_dynamic)


def subtitle_layer(name, segments, x=0.0, y=1400.0, z=0.0, width=1080,
                   height=140, bounds=None, font_size=64,
                   color=(255, 255, 255, 255),
                   karaoke_color=(255, 209, 102, 255),
                   background_color=(0, 0, 0, 165),
                   progress_color=(0, 229, 255, 255), hold_seconds=0.15):
    """Karaoke subtitles: timed lines with a color sweep + progress bar.

    segments: list of audio.SubtitleSegment or (start, end, text).
    x / y / width / height: screen rectangle; the line is centered
        in it with a rounded background pill behind the text.
    font_size: pixels. color: unsung text color.
    karaoke_color: sung-so-far text color (sweeps left to right).
    background_color: pill color behind text.
    progress_color: progress bar color under the text.
    hold_seconds: keep the line visible this long after its end.
    """
    parsed = [segment if isinstance(segment, SubtitleSegment)
              else SubtitleSegment(*segment) for segment in segments]
    x, y, width, height = _position(bounds, x, y, width, height)
    text_rgba = parse_color(color)
    karaoke_rgba = parse_color(karaoke_color)
    pill_rgba = parse_color(background_color)
    bar_rgba = parse_color(progress_color)

    def draw_subtitle(time_seconds, layer_width, layer_height):
        picture = Image.new("RGBA", (layer_width, layer_height),
                            (0, 0, 0, 0))
        pen = ImageDraw.Draw(picture)
        typeface = get_font(font_size, bold=True)
        for segment in parsed:
            if not segment.start <= time_seconds <= segment.end \
                    + hold_seconds:
                continue
            box = pen.textbbox((0, 0), segment.text, font=typeface)
            text_width = box[2] - box[0]
            text_x = (layer_width - text_width) // 2
            text_y = (layer_height - font_size) // 2 - 10
            pen.rounded_rectangle(
                [text_x - 36, text_y - 22, text_x + text_width + 36,
                 text_y + font_size + 40], radius=24, fill=pill_rgba)
            progress = clamp((time_seconds - segment.start)
                             / (segment.end - segment.start))
            pen.text((text_x, text_y), segment.text, font=typeface,
                     fill=text_rgba)
            sung = Image.new("RGBA", (layer_width, layer_height),
                             (0, 0, 0, 0))
            ImageDraw.Draw(sung).text((text_x, text_y), segment.text,
                                      font=typeface, fill=karaoke_rgba)
            clip_width = int(text_x + text_width * progress)
            if clip_width > 0:
                picture.alpha_composite(
                    sung.crop((0, 0, clip_width, layer_height)), (0, 0))
                pen = ImageDraw.Draw(picture)
            pen.rectangle(
                [text_x, text_y + font_size + 28,
                 text_x + text_width * progress,
                 text_y + font_size + 34], fill=bar_rgba)
        return picture

    return Layer(name=name, x=x, y=y, z=z, width=width, height=height,
                 draw=draw_subtitle, screen_space=True, blueprint=False)


def waveform_layer(name, audio_track, x=140.0, y=1500.0, z=0.0,
                   width=800, height=120, bounds=None, bar_count=32,
                   color=(0, 229, 255, 220), max_bar_height=90):
    """Audio waveform bars following an audio track's loudness.

    audio_track: audio.AudioTrack (WavAudioTrack for real voice,
        SyntheticVoiceTrack for demos, SilentAudioTrack for flat).
    x / y / width / height: screen rectangle for the bars.
    bar_count: number of bars. color: bar color.
    max_bar_height: tallest bar in pixels at full loudness.
    """
    x, y, width, height = _position(bounds, x, y, width, height)
    bar_rgba = parse_color(color)

    def draw_waveform(time_seconds, layer_width, layer_height):
        picture = Image.new("RGBA", (layer_width, layer_height),
                            (0, 0, 0, 0))
        pen = ImageDraw.Draw(picture)
        level = audio_track.level_at(time_seconds)
        slot = layer_width / bar_count
        bar_width = max(2, int(slot * 0.48))
        center_y = layer_height / 2
        for index in range(bar_count):
            bar_height = 14 + level * max_bar_height * 2.9 * abs(
                math.sin(index * 1.7 + time_seconds * 9))
            bar_height = min(bar_height, layer_height)
            bar_x = index * slot
            pen.rounded_rectangle(
                [bar_x, center_y - bar_height / 2,
                 bar_x + bar_width, center_y + bar_height / 2],
                radius=6, fill=bar_rgba)
        return picture

    return Layer(name=name, x=x, y=y, z=z, width=width, height=height,
                 draw=draw_waveform, screen_space=True, blueprint=False)
