"""Audio domain public contract (frozen v1).

Other domains import ONLY from here: SubtitleSegment, AudioTrack,
WavAudioTrack, SilentAudioTrack, SyntheticVoiceTrack.
"""
from .contracts import AudioTrack, SubtitleSegment
from .track import SilentAudioTrack, SyntheticVoiceTrack, WavAudioTrack

__all__ = [
    "AudioTrack", "SubtitleSegment", "WavAudioTrack",
    "SilentAudioTrack", "SyntheticVoiceTrack",
]
