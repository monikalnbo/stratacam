"""Audio domain public contract.

Tracks: SubtitleSegment, AudioTrack, WavAudioTrack,
SilentAudioTrack, SyntheticVoiceTrack, BufferAudioTrack.
Synthesis (pure numpy): AudioBuffer, pad_music (background music),
whoosh/click/pop/riser/ding (sound effects).
Mixing: mix_audio, duck_under_voice, normalize_loudness.
Voice: synthesize_voice (edge-tts, optional dependency, online).
"""
from .buffer import AudioBuffer
from .contracts import AudioTrack, SubtitleSegment
from .mix import duck_under_voice, mix_audio, normalize_loudness
from .music import pad_music
from .sfx import click, ding, pop, riser, whoosh
from .track import (BufferAudioTrack, SilentAudioTrack,
                    SyntheticVoiceTrack, WavAudioTrack)
from .tts import synthesize_voice

__all__ = [
    "AudioTrack", "SubtitleSegment", "WavAudioTrack",
    "SilentAudioTrack", "SyntheticVoiceTrack", "BufferAudioTrack",
    "AudioBuffer", "pad_music",
    "whoosh", "click", "pop", "riser", "ding",
    "mix_audio", "duck_under_voice", "normalize_loudness",
    "synthesize_voice",
]
