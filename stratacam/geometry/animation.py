"""Keyframe animation for geometry poses (geometry domain).

Blender/Three.js style, deliberately small: a clip is a list of
keyframes; each keyframe pins any subset of pose channels
(position x/y/z, rotation_x/y/z in degrees, scale / scale_x/y/z).
Between keyframes channels interpolate with the easing named on
the LATER keyframe. Channels a keyframe does not mention keep
interpolating between the nearest keyframes that do mention them;
outside the keyed range the nearest value holds.
"""
from dataclasses import dataclass

_CHANNELS = ("x", "y", "z", "rotation_x", "rotation_y",
             "rotation_z", "scale", "scale_x", "scale_y", "scale_z")


def _ease(name, progress):
    if name == "linear":
        return progress
    if name == "ease_in":
        return progress * progress
    if name == "ease_out":
        return 1.0 - (1.0 - progress) ** 2
    if name == "ease_in_out":
        return progress * progress * (3 - 2 * progress)
    if name == "bounce_out":
        # Classic easeOutBounce.
        n1, d1 = 7.5625, 2.75
        p = progress
        if p < 1 / d1:
            return n1 * p * p
        if p < 2 / d1:
            p -= 1.5 / d1
            return n1 * p * p + 0.75
        if p < 2.5 / d1:
            p -= 2.25 / d1
            return n1 * p * p + 0.9375
        p -= 2.625 / d1
        return n1 * p * p + 0.984375
    raise ValueError(
        f"unknown easing {name!r}; use linear, ease_in, ease_out, "
        f"ease_in_out or bounce_out")


@dataclass(frozen=True)
class Keyframe:
    """One keyframe: pose channels pinned at ``time`` seconds.

    Any channel left None is not keyed here. ``easing`` shapes the
    interpolation ARRIVING at this keyframe from the previous one.
    Values are absolute pose values (same units as Geometry:
    pixels, degrees, unitless scale), not offsets.
    """

    time: float
    x: float = None
    y: float = None
    z: float = None
    rotation_x: float = None
    rotation_y: float = None
    rotation_z: float = None
    scale: float = None
    scale_x: float = None
    scale_y: float = None
    scale_z: float = None
    easing: str = "ease_in_out"

    def __post_init__(self):
        _ease(self.easing, 0.5)  # validate name early


@dataclass
class AnimationClip:
    """A set of keyframes driving one geometry's pose.

    keyframes: iterable of Keyframe (any order; sorted by time).
    loop: True = repeat with period = last keyframe time.
    Attach with ``geometry.animation = AnimationClip([...])`` or
    pass ``animation=`` to the shape constructor. Keyed channels
    override the shape's static pose values at render time;
    unkeyed channels keep the static values (spin speeds still add
    on top of keyed rotation).
    """

    keyframes: tuple = ()
    loop: bool = False

    def __post_init__(self):
        self.keyframes = tuple(
            sorted(self.keyframes, key=lambda frame: frame.time))
        if not self.keyframes:
            raise ValueError("AnimationClip needs at least one "
                             "keyframe")

    @property
    def duration(self):
        """Time of the last keyframe, seconds."""
        return self.keyframes[-1].time

    def _channel_value(self, channel, time_seconds):
        keyed = [(frame.time, getattr(frame, channel), frame.easing)
                 for frame in self.keyframes
                 if getattr(frame, channel) is not None]
        if not keyed:
            return None
        if time_seconds <= keyed[0][0]:
            return keyed[0][1]
        if time_seconds >= keyed[-1][0]:
            return keyed[-1][1]
        for (t0, v0, _), (t1, v1, easing) in zip(keyed, keyed[1:]):
            if t0 <= time_seconds <= t1:
                if t1 == t0:
                    return v1
                progress = _ease(easing,
                                 (time_seconds - t0) / (t1 - t0))
                return v0 + (v1 - v0) * progress
        return keyed[-1][1]

    def pose_at(self, time_seconds):
        """Dict of keyed channel values at a time (unkeyed absent)."""
        moment = time_seconds
        if self.loop and self.duration > 0:
            moment = time_seconds % self.duration
        pose = {}
        for channel in _CHANNELS:
            value = self._channel_value(channel, moment)
            if value is not None:
                pose[channel] = value
        return pose
