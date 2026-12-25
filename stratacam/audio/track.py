"""Audio tracks: real wav files, silence, synthetic voice envelope."""
import math
import wave
from pathlib import Path

import numpy as np

from .contracts import SubtitleSegment


class WavAudioTrack:
    """A real .wav file. level_at follows the actual waveform (RMS).

    path: wav file (16-bit PCM, mono or stereo).
    segments: optional list of SubtitleSegment aligned to the voice.
    """

    def __init__(self, path, segments=None):
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"audio file not found: {self.path}")
        with wave.open(str(self.path)) as wav_file:
            self.sample_rate = wav_file.getframerate()
            channels = wav_file.getnchannels()
            frames = wav_file.getnframes()
            raw = wav_file.readframes(frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
        if channels == 2:
            samples = samples.reshape(-1, 2).mean(1)
        self._samples = samples
        self.duration = frames / self.sample_rate
        self.segments = list(segments or [])

    def level_at(self, time_seconds):
        """RMS loudness around time_seconds, roughly 0..1."""
        index = int(time_seconds * self.sample_rate)
        window = self._samples[max(0, index - 1200):index + 1200]
        if len(window) == 0:
            return 0.0
        return float(np.sqrt(np.mean(window ** 2)))


class SilentAudioTrack:
    """No sound. level_at is always 0. duration in seconds."""

    path = None

    def __init__(self, duration=0.0, segments=None):
        self.duration = float(duration)
        self.segments = list(segments or [])

    def level_at(self, time_seconds):
        return 0.0


class SyntheticVoiceTrack:
    """Fake voice envelope for demos without a real voice file.

    level_at pulses while a subtitle segment is active and is silent
    between segments, so a waveform visual moves like speech. This is
    NOT text-to-speech: there is no audible voice and path is None.
    For real voice, record/TTS a wav and use WavAudioTrack.

    segments: list of SubtitleSegment (or (start, end, text) tuples).
    """

    path = None

    def __init__(self, segments):
        self.segments = [
            segment if isinstance(segment, SubtitleSegment)
            else SubtitleSegment(*segment)
            for segment in segments]
        self.duration = max((s.end for s in self.segments), default=0.0)

    def level_at(self, time_seconds):
        for segment in self.segments:
            if segment.start <= time_seconds <= segment.end:
                pulse = 0.55 + 0.45 * abs(
                    math.sin(time_seconds * 11.0)
                    * math.sin(time_seconds * 3.7 + 1.3))
                return 0.35 * pulse
        return 0.0


class BufferAudioTrack:
    """An in-memory AudioBuffer as a renderable track.

    buffer: AudioBuffer (synthesized music/mix/sfx).
    segments: optional subtitle segments aligned to the audio.
    path is None until save() writes the wav the encoder muxes;
    render() needs a file, so call save() first (or pass the saved
    path). level_at follows the buffer waveform.
    """

    def __init__(self, buffer, segments=None):
        self.buffer = buffer
        self.duration = buffer.duration
        self.segments = list(segments or [])
        self.path = None

    def level_at(self, time_seconds):
        return self.buffer.level_at(time_seconds)

    def save(self, path):
        """Write the buffer to wav and remember it for rendering."""
        self.path = self.buffer.save_wav(path)
        return self
