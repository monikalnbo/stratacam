"""Audio domain interface contract (frozen v1).

Other domains depend ONLY on names exported from ``stratacam.audio``.

Contract summary:
- ``SubtitleSegment``: one timed line of text (start/end/text).
- ``AudioTrack`` protocol: anything with ``level_at(time_seconds)``
  returning 0..1 loudness, ``duration`` seconds and ``path`` (file to
  mux into the video, or None for silent/synthetic tracks).
"""
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class SubtitleSegment:
    """One subtitle line. start/end in seconds, text is the line."""

    start: float
    end: float
    text: str

    def __post_init__(self):
        if self.end <= self.start:
            raise ValueError(
                f"SubtitleSegment end must be > start, "
                f"got {self.start}..{self.end}")


@runtime_checkable
class AudioTrack(Protocol):
    """What typography/render need from an audio source."""

    duration: float
    path: object  # Path or None

    def level_at(self, time_seconds):
        """Loudness at a time, 0.0 (silent) to ~1.0 (loud)."""
        ...
