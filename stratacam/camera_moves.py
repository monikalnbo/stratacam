"""Camera moves for stratacam.

A Camera is a timeline of moves. Each move has a clear name and clear
parameters: when it starts (``start``, seconds), how long it lasts
(``duration``, seconds), and what it changes.

Example::

    camera = Camera()
    camera.push(start=0, duration=2, from_scale=1.0, to_scale=1.2)
    camera.orbit(start=2, duration=2, separation_px_per_z=2)
    camera.hitchcock(start=4, duration=2, subject_z=40)

Depth convention (same as the v6 sample): larger ``z`` = farther away.
Typical values: text/foreground z=0, subject z=40, background z=100.
"""
from dataclasses import dataclass, field


def _clamp(value, low=0.0, high=1.0):
    return max(low, min(high, value))


def _ease(progress):
    progress = _clamp(progress)
    return progress * progress * (3 - 2 * progress)


def _lerp(start_value, end_value, progress):
    return start_value + (end_value - start_value) * progress


@dataclass
class CameraState:
    """What the camera is doing at one instant. Produced by Camera.state_at."""

    scale: float = 1.0          # overall zoom (1.0 = no zoom)
    pan_x: float = 0.0          # horizontal shift, pixels
    pan_y: float = 0.0          # vertical shift, pixels
    orbit: float = 0.0          # 0 = front view, 1 = full side-oblique view
    orbit_separation_px_per_z: float = 2.0
    orbit_compress: float = 0.22
    hitchcock: float = 0.0      # 0 = off, 1 = full dolly-zoom distortion
    hitchcock_subject_z: float = 40.0
    hitchcock_background_scale: float = 2.0
    hitchcock_foreground_scale: float = 0.7
    focus_z: float = None       # depth that stays sharp (rack focus)
    max_blur_px: float = 0.0    # blur applied to far-from-focus layers


@dataclass
class _Move:
    kind: str
    start: float
    duration: float
    params: dict = field(default_factory=dict)

    def progress_at(self, time_seconds):
        if self.duration <= 0:
            return 1.0 if time_seconds >= self.start else 0.0
        return _clamp((time_seconds - self.start) / self.duration)


class Camera:
    """Timeline of camera moves. Every method returns self, so moves chain."""

    def __init__(self):
        self.moves = []

    def _add(self, kind, start, duration, **params):
        if start < 0:
            raise ValueError(f"{kind}: start must be >= 0 seconds, got {start}")
        if duration <= 0:
            raise ValueError(f"{kind}: duration must be > 0 seconds, got {duration}")
        self.moves.append(_Move(kind, float(start), float(duration), params))
        return self

    def push(self, start=0.0, duration=2.0, from_scale=1.0, to_scale=1.2):
        """Dolly/zoom in: overall scale goes from_scale -> to_scale."""
        return self._add("push", start, duration,
                         from_scale=from_scale, to_scale=to_scale)

    def pull(self, start=0.0, duration=2.0, from_scale=1.2, to_scale=1.0):
        """Dolly/zoom out: overall scale goes from_scale -> to_scale."""
        return self._add("pull", start, duration,
                         from_scale=from_scale, to_scale=to_scale)

    def pan(self, start=0.0, duration=2.0, from_x=0.0, to_x=0.0,
            from_y=0.0, to_y=0.0):
        """Shift the view by pixels. Near layers shift more (parallax)."""
        return self._add("pan", start, duration, from_x=from_x, to_x=to_x,
                         from_y=from_y, to_y=to_y)

    def orbit(self, start=0.0, duration=2.0, separation_px_per_z=2.0,
              compress=0.22, return_to_front=False):
        """Move to a side-oblique view: layers separate sideways by depth.

        separation_px_per_z: sideways pixels per unit of z difference.
        compress: how much layer widths shrink sideways (0.22 = 22%).
        return_to_front: if True, orbit goes out and comes back within
        the same duration.
        """
        return self._add("orbit", start, duration,
                         separation_px_per_z=separation_px_per_z,
                         compress=compress, return_to_front=return_to_front)

    def hitchcock(self, start=0.0, duration=2.0, subject_z=40.0,
                  background_scale=2.0, foreground_scale=0.7):
        """Dolly zoom: the layer at subject_z keeps its size while the
        background stretches to background_scale and the foreground
        contracts to foreground_scale."""
        return self._add("hitchcock", start, duration, subject_z=subject_z,
                         background_scale=background_scale,
                         foreground_scale=foreground_scale)

    def whip(self, start=0.0, duration=0.5, distance_x=300.0, peak_scale=1.15):
        """Fast whip pan: quick sideways sweep and scale pulse, then back."""
        return self._add("whip", start, duration, distance_x=distance_x,
                         peak_scale=peak_scale)

    def breathing(self, start=0.0, duration=4.0, amplitude=0.03, period=2.0):
        """Slow breathing zoom: scale oscillates by +/- amplitude."""
        return self._add("breathing", start, duration,
                         amplitude=amplitude, period=period)

    def rack_focus(self, start=0.0, duration=2.0, from_z=100.0, to_z=40.0,
                   max_blur_px=8.0):
        """Shift sharp focus from depth from_z to depth to_z; layers away
        from the focus depth blur up to max_blur_px."""
        return self._add("rack_focus", start, duration, from_z=from_z,
                         to_z=to_z, max_blur_px=max_blur_px)

    def state_at(self, time_seconds):
        """CameraState at a given time in seconds."""
        import math

        state = CameraState()
        for move in self.moves:
            if time_seconds < move.start:
                continue
            progress = move.progress_at(time_seconds)
            eased = _ease(progress)
            p = move.params
            if move.kind in ("push", "pull"):
                state.scale = _lerp(p["from_scale"], p["to_scale"], eased)
            elif move.kind == "pan":
                state.pan_x = _lerp(p["from_x"], p["to_x"], eased)
                state.pan_y = _lerp(p["from_y"], p["to_y"], eased)
            elif move.kind == "orbit":
                amount = eased
                if p["return_to_front"]:
                    amount = math.sin(math.pi * progress)
                state.orbit = amount
                state.orbit_separation_px_per_z = p["separation_px_per_z"]
                state.orbit_compress = p["compress"]
            elif move.kind == "hitchcock":
                state.hitchcock = eased
                state.hitchcock_subject_z = p["subject_z"]
                state.hitchcock_background_scale = p["background_scale"]
                state.hitchcock_foreground_scale = p["foreground_scale"]
            elif move.kind == "whip":
                if progress < 1.0:
                    pulse = math.sin(math.pi * progress)
                    state.pan_x += pulse * p["distance_x"]
                    state.scale *= _lerp(1.0, p["peak_scale"], pulse)
            elif move.kind == "breathing":
                if progress < 1.0:
                    elapsed = time_seconds - move.start
                    state.scale *= 1.0 + p["amplitude"] * math.sin(
                        2 * math.pi * elapsed / p["period"])
            elif move.kind == "rack_focus":
                state.focus_z = _lerp(p["from_z"], p["to_z"], eased)
                state.max_blur_px = p["max_blur_px"]
        return state
