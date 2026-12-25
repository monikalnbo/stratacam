"""VideoClip: a video file as a frame source (asset domain).

Frames are extracted one at a time with ffmpeg (system ffmpeg if
present, else the imageio-ffmpeg bundle), seeking straight to the
requested time -- no decode of the whole file, no persistent process.
Extracted frames are kept in a small LRU cache, so scrubbing back
and forth over a short range does not re-run ffmpeg.

Time mapping (all seconds)::

    source_time = start + t * speed        (then loop / clamp)

``start`` is the in-point: where in the source file playback begins.
``t`` in ``frame_at(t)`` is scene time measured from when the clip
starts playing. Example: ``VideoClip("a.mp4", start=2.0, speed=2.0)``
shows source time 2.0 at t=0 and source time 4.0 at t=1.
"""
import io
import json
import math
import re
import shutil
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path

from PIL import Image

from .layer import Layer

_CLIP_KWARGS = ("start", "speed", "loop", "cache_size")


def _ffmpeg_exe():
    """ffmpeg executable: system ffmpeg first, imageio bundle next."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _ffprobe_exe():
    """ffprobe executable, or None (imageio-ffmpeg bundles none)."""
    return shutil.which("ffprobe")


class VideoClip:
    """One video file, sampled by time.

    path: video file path (anything ffmpeg can read: mp4, mov,
        webm with alpha, gif, ...).
    start: in-point in source seconds; playback begins here.
    speed: playback rate. 2.0 = twice as fast, 0.5 = slow motion.
    loop: True = wrap back to ``start`` at the end of the file.
        False = hold the last frame past the end.
    cache_size: max extracted frames kept in the LRU cache.

    Properties ``duration`` (source seconds), ``fps`` and ``size``
    ((width, height) pixels) are probed with ffprobe when available,
    else parsed from ``ffmpeg -i`` output. Any of them is None when
    probing fails -- probing never raises.
    """

    def __init__(self, path, start=0.0, speed=1.0, loop=False,
                 cache_size=64):
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"video file not found: {self.path}")
        if start < 0:
            raise ValueError(f"start must be >= 0, got {start}")
        if speed <= 0:
            raise ValueError(f"speed must be > 0, got {speed}")
        if cache_size < 1:
            raise ValueError(f"cache_size must be >= 1, got {cache_size}")
        self.start = float(start)
        self.speed = float(speed)
        self.loop = bool(loop)
        self.cache_size = int(cache_size)
        self._probe_cache = None       # None = not probed yet
        self._cache = OrderedDict()    # frame key -> PIL RGBA
        self._lock = threading.Lock()

    # -- metadata ---------------------------------------------------

    def _probe(self):
        """(duration, fps, size), each possibly None. Never raises."""
        if self._probe_cache is None:
            result = (None, None, None)
            try:
                result = self._probe_ffprobe() or result
            except Exception:
                pass
            if result == (None, None, None):
                try:
                    result = self._probe_ffmpeg_banner() or result
                except Exception:
                    pass
            self._probe_cache = result
        return self._probe_cache

    def _probe_ffprobe(self):
        exe = _ffprobe_exe()
        if not exe:
            return None
        out = subprocess.run(
            [exe, "-v", "quiet", "-print_format", "json",
             "-show_streams", "-show_format", str(self.path)],
            capture_output=True, text=True, timeout=30)
        if out.returncode != 0:
            return None
        data = json.loads(out.stdout)
        stream = next((s for s in data.get("streams", [])
                       if s.get("codec_type") == "video"), None)
        if stream is None:
            return None
        duration = stream.get("duration") \
            or data.get("format", {}).get("duration")
        fps = None
        for rate in (stream.get("avg_frame_rate"),
                     stream.get("r_frame_rate")):
            fps = _parse_rate(rate)
            if fps:
                break
        size = None
        if stream.get("width") and stream.get("height"):
            size = (int(stream["width"]), int(stream["height"]))
        return (_to_float(duration), fps, size)

    def _probe_ffmpeg_banner(self):
        exe = _ffmpeg_exe()
        if not exe:
            return None
        out = subprocess.run([exe, "-hide_banner", "-i", str(self.path)],
                             capture_output=True, text=True, timeout=30)
        text = out.stderr
        duration = None
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
        if match:
            hours, minutes, seconds = match.groups()
            duration = int(hours) * 3600 + int(minutes) * 60 \
                + float(seconds)
        size = fps = None
        video_line = next((line for line in text.splitlines()
                           if "Video:" in line), "")
        match = re.search(r"(\d{2,5})x(\d{2,5})", video_line)
        if match:
            size = (int(match.group(1)), int(match.group(2)))
        match = re.search(r"([\d.]+)\s*fps", video_line) \
            or re.search(r"([\d.]+)\s*tbr", video_line)
        if match:
            fps = _to_float(match.group(1))
        if duration is None and size is None and fps is None:
            return None
        return (duration, fps, size)

    @property
    def duration(self):
        """Full source duration in seconds, or None if unprobeable."""
        return self._probe()[0]

    @property
    def fps(self):
        """Source frames per second, or None if unprobeable."""
        return self._probe()[1]

    @property
    def size(self):
        """Source (width, height) in pixels, or None if unprobeable."""
        return self._probe()[2]

    @property
    def effective_duration(self):
        """Scene seconds the clip plays before ending/looping.

        (duration - start) / speed, or None when duration is unknown.
        """
        if self.duration is None:
            return None
        return max(0.0, (self.duration - self.start) / self.speed)

    # -- frames -----------------------------------------------------

    def source_time(self, t):
        """Source-file seconds shown at scene time t (loop/clamp applied)."""
        source = self.start + max(0.0, float(t)) * self.speed
        duration = self.duration
        if duration is not None and duration > self.start:
            span = duration - self.start
            if self.loop:
                source = self.start + (source - self.start) % span
            else:
                # Hold the last frame: stay a hair inside the file so
                # ffmpeg still returns a frame at/past the end.
                epsilon = 0.5 / self.fps if self.fps else 0.05
                source = min(source, max(self.start, duration - epsilon))
        return source

    def frame_at(self, t):
        """PIL RGBA frame at scene time t seconds.

        Before t=0 the first played frame is returned; past the end
        the clip loops or holds its last frame (see ``loop``). The
        returned image is a copy -- mutating it cannot poison the
        cache. Raises RuntimeError if ffmpeg is missing or cannot
        decode a frame at that time.
        """
        source = self.source_time(t)
        key, seek = self._frame_grid(source)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached.copy()
        frame = self._extract(seek)
        with self._lock:
            self._cache[key] = frame
            self._cache.move_to_end(key)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return frame.copy()

    def clear_cache(self):
        """Drop all cached frames."""
        with self._lock:
            self._cache.clear()

    def _frame_grid(self, source):
        """(cache key, seek seconds) for a source time.

        When fps is known, snap down to the frame covering ``source``
        and seek exactly to its timestamp: ffmpeg input-seeking
        returns the first frame at/after the seek point and drops
        earlier ones, so seeking mid-frame would skip the frame
        actually on screen at that time (and seeking past the last
        frame's timestamp would return nothing at all). Nearby scene
        times landing on one source frame share a cache entry.
        """
        if self.fps:
            index = math.floor(source * self.fps + 1e-6)
            return index, index / self.fps
        return round(source, 3), source

    def _extract(self, source):
        exe = _ffmpeg_exe()
        if not exe:
            raise RuntimeError(
                "ffmpeg not found. Install dependencies: pip install "
                "-e . (imageio-ffmpeg bundles ffmpeg), or install "
                "ffmpeg yourself.")
        # Input seeking (-ss before -i) is frame-accurate in modern
        # ffmpeg and fast; PNG pipe keeps alpha and loses nothing.
        out = subprocess.run(
            [exe, "-v", "error", "-ss", f"{source:.6f}",
             "-i", str(self.path), "-frames:v", "1",
             "-f", "image2pipe", "-vcodec", "png", "-"],
            capture_output=True, timeout=60)
        if out.returncode != 0 or not out.stdout:
            detail = out.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(
                f"ffmpeg could not extract a frame at {source:.3f}s "
                f"from {self.path}" + (f": {detail}" if detail else ""))
        with Image.open(io.BytesIO(out.stdout)) as frame:
            return frame.convert("RGBA")

    def __repr__(self):
        return (f"VideoClip({str(self.path)!r}, start={self.start}, "
                f"speed={self.speed}, loop={self.loop})")


def _parse_rate(rate):
    """ffprobe rate '30000/1001' or '30' -> float fps, or None."""
    if not rate:
        return None
    try:
        if "/" in str(rate):
            numerator, denominator = str(rate).split("/", 1)
            value = float(numerator) / float(denominator)
        else:
            value = float(rate)
    except (ValueError, ZeroDivisionError):
        return None
    return value if value > 0 else None


def _to_float(value):
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def video_layer(name, path, x=0.0, y=0.0, z=0.0, width=None, height=None,
                **kwargs):
    """A Layer playing a video file.

    name, x, y, z, width, height: as in Layer. ``path`` is a video
    file path or a ready VideoClip. Keyword arguments split by name:
    start/speed/loop/cache_size go to VideoClip, everything else
    (opacity, fit, reveal_at, thickness, ...) goes to Layer.
    """
    clip_kwargs = {key: kwargs.pop(key) for key in _CLIP_KWARGS
                   if key in kwargs}
    if isinstance(path, VideoClip):
        if clip_kwargs:
            raise ValueError(
                f"video_layer {name!r}: path is already a VideoClip; "
                f"set {sorted(clip_kwargs)} on the clip itself")
        clip = path
    else:
        clip = VideoClip(path, **clip_kwargs)
    return Layer(name=name, x=x, y=y, z=z, width=width, height=height,
                 video=clip, **kwargs)
