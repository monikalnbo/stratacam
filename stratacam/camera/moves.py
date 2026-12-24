"""Camera timeline: named moves with intuitive parameters.

    camera = Camera()
    camera.push(start=0, duration=2, from_scale=1.0, to_scale=1.2)
    camera.orbit(start=2, duration=2, return_to_front=True)
    camera.hitchcock(start=4, duration=2, subject_z=40)

Every move takes start/duration in seconds and returns the camera,
so moves chain. Moves apply in the order added.
"""
import math
from dataclasses import dataclass, field

from ..shared import clamp, ease_in_out, lerp
from .contracts import CameraState


@dataclass
class _Move:
    kind: str
    start: float
    duration: float
    params: dict = field(default_factory=dict)

    def progress_at(self, time_seconds):
        if self.duration <= 0:
            return 1.0 if time_seconds >= self.start else 0.0
        return clamp((time_seconds - self.start) / self.duration)


class Camera:
    """Timeline of camera moves. See each method for its parameters."""

    def __init__(self):
        self.moves = []

    def _add(self, kind, start, duration, **params):
        if start < 0:
            raise ValueError(f"{kind}: start must be >= 0 seconds, got {start}")
        if duration <= 0:
            raise ValueError(
                f"{kind}: duration must be > 0 seconds, got {duration}")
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
            from_y=0.0, to_y=0.0, oscillation_amplitude=0.0,
            oscillation_angular_frequency=0.6,
            oscillation_phase=0.0):
        """Shift the view by pixels. Near layers shift more (parallax).

        from_x/to_x, from_y/to_y: linear pan in pixels over duration.
        oscillation_amplitude: if > 0, add a continuous sideways sway
            amplitude * sin(angular_frequency * time + phase) pixels.
            The sway eases in over duration, then keeps oscillating
            (it does not stop at start + duration). This is the slow
            handheld drift used while layers are assembled.
        oscillation_angular_frequency: radians per second (0.6 is a
            slow drift, one full sway about every 10 seconds).
        oscillation_phase: phase offset in radians.
        Per-layer shift = pan * layer.pan_factor (or the default
        parallax factor when pan_factor is None).
        """
        return self._add(
            "pan", start, duration, from_x=from_x, to_x=to_x,
            from_y=from_y, to_y=to_y,
            oscillation_amplitude=oscillation_amplitude,
            oscillation_angular_frequency=oscillation_angular_frequency,
            oscillation_phase=oscillation_phase)

    def orbit(self, start=0.0, duration=2.0, angle_degrees=38.0,
              pivot_z=60.0, separation_px_per_z=None, compress=None,
              height_compress=0.06, vertical_px_per_z=0.35,
              pitch_degrees=20.0,
              return_to_front=False, hold_duration=0.0, out_duration=None):
        """Move to a side-oblique view: layers separate sideways by depth.

        start / duration: when the orbit-in starts / how long it takes.
        angle_degrees: yaw angle of the side view. Width compress and
            separation are derived from it unless overridden below.
        pivot_z: depth that stays in place; farther layers move one
            way, nearer layers the other way.
        separation_px_per_z: sideways pixels per unit of z from pivot.
            Default: derived from angle_degrees (38 deg -> 2.6).
        compress: width shrink at full side view (0.22 = 22%).
            Default: 1 - cos(angle_degrees) (38 deg -> 0.22).
        height_compress: height shrink at full side view.
        vertical_px_per_z: vertical shear per unit of z from z=50.
        return_to_front: orbit back to front view afterwards.
        hold_duration: seconds to hold the side view before returning
            (only with return_to_front).
        out_duration: seconds for the return trip. Default = duration.
        """
        if separation_px_per_z is None:
            separation_px_per_z = math.sin(math.radians(angle_degrees)) * 4.22
        if compress is None:
            compress = 1.0 - math.cos(math.radians(angle_degrees))
        return self._add(
            "orbit", start, duration, angle_degrees=angle_degrees,
            pivot_z=pivot_z, separation_px_per_z=separation_px_per_z,
            compress=compress, height_compress=height_compress,
            vertical_px_per_z=vertical_px_per_z,
            pitch_degrees=pitch_degrees,
            return_to_front=return_to_front, hold_duration=hold_duration,
            out_duration=duration if out_duration is None else out_duration)

    def hitchcock(self, start=0.0, duration=2.0, subject_z=40.0,
                  background_scale=2.0, foreground_scale=0.7,
                  depth_curve=1.0, from_focal_length=None,
                  to_focal_length=None, scale_by_z=None,
                  damp_pan=False):
        """Dolly zoom (Hitchcock): subject keeps its size, depth stretches.

        subject_z: depth pinned to constant screen size/position.
        background_scale: scale far behind the subject at full effect
            (2.0 = background picture twice as large).
        foreground_scale: scale in front of the subject (0.7 = smaller).
        depth_curve: exponent for scale vs depth distance. <1 makes
            mid-depth layers stretch almost as much as the background.
        from_focal_length / to_focal_length: optional physical focal
            length change (pixels) during the move, compensated so the
            subject still does not change size.
        scale_by_z: exact per-depth scales, dict {z: (from, to)}.
            Overrides background/foreground/depth_curve. from applies
            at all times before the move (so a background can sit at
            1.25 before the zoom and stretch to 2.85 during it);
            depths between listed z values interpolate linearly.
            Example: {100: (1.25, 2.85), 60: (1.15, 1.90),
                      40: (1.0, 1.0), 10: (1.15, 0.72)}
        damp_pan: fade any pan added BEFORE this move to zero as the
            dolly zoom progresses, so the shot settles front-on.
        """
        exact = None
        if scale_by_z is not None:
            exact = tuple(sorted(
                (float(z), float(pair[0]), float(pair[1]))
                for z, pair in scale_by_z.items()))
            if not exact:
                raise ValueError("hitchcock: scale_by_z must not be empty")
        return self._add(
            "hitchcock", start, duration, subject_z=subject_z,
            background_scale=background_scale,
            foreground_scale=foreground_scale, depth_curve=depth_curve,
            from_focal_length=from_focal_length,
            to_focal_length=to_focal_length, scale_by_z=exact,
            damp_pan=damp_pan)

    def focal(self, start=0.0, duration=2.0, from_focal_length=600.0,
              to_focal_length=1200.0):
        """Change perspective focal length (pixels).

        Larger focal length = flatter image, layers at different z
        look more alike in size. Smaller = stronger perspective.
        """
        if from_focal_length <= 0 or to_focal_length <= 0:
            raise ValueError("focal: focal lengths must be > 0 pixels")
        return self._add("focal", start, duration,
                         from_focal_length=from_focal_length,
                         to_focal_length=to_focal_length)

    def whip(self, start=0.0, duration=0.5, distance_x=300.0,
             peak_scale=1.15):
        """Fast whip pan: quick sideways sweep and scale pulse, then back."""
        return self._add("whip", start, duration, distance_x=distance_x,
                         peak_scale=peak_scale)

    def breathing(self, start=0.0, duration=4.0, amplitude=0.03,
                  period=2.0):
        """Slow breathing zoom: scale oscillates by +/- amplitude."""
        return self._add("breathing", start, duration,
                         amplitude=amplitude, period=period)

    def rack_focus(self, start=0.0, duration=2.0, from_z=100.0, to_z=40.0,
                   max_blur_px=8.0):
        """Shift sharp focus from depth from_z to depth to_z.

        Layers away from the focus depth blur up to max_blur_px.
        """
        return self._add("rack_focus", start, duration, from_z=from_z,
                         to_z=to_z, max_blur_px=max_blur_px)

    def depth_blur(self, start=0.0, duration=2.0, focus_z=40.0,
                   max_blur_px=8.0, from_max_blur_px=0.0):
        """Depth of field: keep focus_z sharp, blur other depths.

        max_blur_px ramps from from_max_blur_px to max_blur_px over
        the move, then stays. Use rack_focus to move the focus plane.
        """
        return self._add("depth_blur", start, duration, focus_z=focus_z,
                         max_blur_px=max_blur_px,
                         from_max_blur_px=from_max_blur_px)

    def state_at(self, time_seconds):
        """CameraState at a given time in seconds."""
        values = {}
        for move in self.moves:
            p = move.params
            if time_seconds < move.start:
                # Exact hitchcock scales apply their from_scale even
                # before the move starts (background sits stretched).
                if move.kind == "hitchcock" and p.get("scale_by_z"):
                    values.update(
                        hitchcock=0.0,
                        hitchcock_subject_z=p["subject_z"],
                        hitchcock_scale_by_z=p["scale_by_z"])
                continue
            progress = move.progress_at(time_seconds)
            eased = ease_in_out(progress)
            if move.kind in ("push", "pull"):
                values["scale"] = lerp(p["from_scale"], p["to_scale"], eased)
            elif move.kind == "pan":
                pan_x = lerp(p["from_x"], p["to_x"], eased)
                if p.get("oscillation_amplitude"):
                    pan_x += p["oscillation_amplitude"] * math.sin(
                        p["oscillation_angular_frequency"] * time_seconds
                        + p["oscillation_phase"]) * eased
                values["pan_x"] = pan_x
                values["pan_y"] = lerp(p["from_y"], p["to_y"], eased)
            elif move.kind == "orbit":
                amount = self._orbit_amount(move, time_seconds)
                values.update(
                    orbit=amount,
                    orbit_angle_degrees=p["angle_degrees"],
                    orbit_pivot_z=p["pivot_z"],
                    orbit_separation_px_per_z=p["separation_px_per_z"],
                    orbit_compress=p["compress"],
                    orbit_height_compress=p["height_compress"],
                    orbit_vertical_px_per_z=p["vertical_px_per_z"],
                    orbit_pitch_degrees=p.get("pitch_degrees", 20.0))
            elif move.kind == "hitchcock":
                values.update(
                    hitchcock=eased,
                    hitchcock_subject_z=p["subject_z"],
                    hitchcock_background_scale=p["background_scale"],
                    hitchcock_foreground_scale=p["foreground_scale"],
                    hitchcock_depth_curve=p["depth_curve"],
                    hitchcock_scale_by_z=p.get("scale_by_z"))
                if p.get("damp_pan"):
                    values["pan_x"] = values.get("pan_x", 0.0) \
                        * (1.0 - eased)
                    values["pan_y"] = values.get("pan_y", 0.0) \
                        * (1.0 - eased)
                if p["from_focal_length"] and p["to_focal_length"]:
                    values["focal_length"] = lerp(
                        p["from_focal_length"], p["to_focal_length"], eased)
            elif move.kind == "focal":
                values["focal_length"] = lerp(
                    p["from_focal_length"], p["to_focal_length"], eased)
            elif move.kind == "whip":
                if progress < 1.0:
                    pulse = math.sin(math.pi * progress)
                    values["pan_x"] = values.get("pan_x", 0.0) \
                        + pulse * p["distance_x"]
                    values["scale"] = values.get("scale", 1.0) \
                        * lerp(1.0, p["peak_scale"], pulse)
            elif move.kind == "breathing":
                if progress < 1.0:
                    elapsed = time_seconds - move.start
                    values["scale"] = values.get("scale", 1.0) * (
                        1.0 + p["amplitude"] * math.sin(
                            2 * math.pi * elapsed / p["period"]))
            elif move.kind == "rack_focus":
                values["focus_z"] = lerp(p["from_z"], p["to_z"], eased)
                values["max_blur_px"] = p["max_blur_px"]
            elif move.kind == "depth_blur":
                values["focus_z"] = p["focus_z"]
                values["max_blur_px"] = lerp(
                    p["from_max_blur_px"], p["max_blur_px"], eased)
        return CameraState(**values)

    @staticmethod
    def _orbit_amount(move, time_seconds):
        p = move.params
        elapsed = time_seconds - move.start
        if (p["return_to_front"] and p["hold_duration"] <= 0
                and p["out_duration"] == move.duration):
            # Classic out-and-back within one duration (sinusoidal).
            return math.sin(math.pi * clamp(elapsed / move.duration))
        if elapsed <= move.duration:
            return ease_in_out(elapsed / move.duration)
        if not p["return_to_front"]:
            return 1.0
        hold_end = move.duration + p["hold_duration"]
        if p["hold_duration"] > 0 and elapsed <= hold_end:
            return 1.0
        out_progress = (elapsed - hold_end) / p["out_duration"]
        return 1.0 - ease_in_out(out_progress)
