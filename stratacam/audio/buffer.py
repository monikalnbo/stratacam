"""In-memory audio: the currency of the synthesis/mixing API.

Everything the generators (pad music, sound effects, mixing) produce
is an ``AudioBuffer``: float samples in [-1, 1], shape (frames,) for
mono or (frames, 2) for stereo, plus a sample rate. Save it with
``save_wav`` or hand it to ``BufferAudioTrack`` for rendering.
Pure numpy + stdlib wave; no scipy needed.
"""
import wave
from pathlib import Path

import numpy as np


class AudioBuffer:
    """Float audio samples with a sample rate.

    samples: array-like, mono (frames,) or stereo (frames, 2),
        values nominally in [-1, 1] (clipped on save).
    sample_rate: samples per second, e.g. 44100.
    """

    def __init__(self, samples, sample_rate=44100):
        array = np.asarray(samples, dtype=np.float64)
        if array.ndim == 1:
            array = array.reshape(-1, 1)
        if array.ndim != 2 or array.shape[1] not in (1, 2):
            raise ValueError(
                f"samples must be mono or stereo, got shape {array.shape}")
        self.samples = array
        self.sample_rate = int(sample_rate)

    @property
    def channels(self):
        return self.samples.shape[1]

    @property
    def duration(self):
        """Length in seconds."""
        return len(self.samples) / self.sample_rate

    @property
    def peak(self):
        """Largest absolute sample value (0 for silence)."""
        return float(np.max(np.abs(self.samples))) if len(self.samples) else 0.0

    @property
    def rms(self):
        """Root-mean-square loudness over the whole buffer."""
        if not len(self.samples):
            return 0.0
        return float(np.sqrt(np.mean(self.samples ** 2)))

    def mono(self):
        """Downmix to a mono AudioBuffer."""
        return AudioBuffer(self.samples.mean(axis=1), self.sample_rate)

    def stereo(self):
        """Upmix mono to stereo (same signal both sides)."""
        if self.channels == 2:
            return AudioBuffer(self.samples.copy(), self.sample_rate)
        return AudioBuffer(np.repeat(self.samples, 2, axis=1),
                           self.sample_rate)

    def resample(self, sample_rate):
        """Linear-interpolation resample to a new sample rate."""
        sample_rate = int(sample_rate)
        if sample_rate == self.sample_rate:
            return AudioBuffer(self.samples.copy(), sample_rate)
        frames = int(round(self.duration * sample_rate))
        old_x = np.linspace(0.0, 1.0, len(self.samples))
        new_x = np.linspace(0.0, 1.0, frames)
        columns = [np.interp(new_x, old_x, self.samples[:, channel])
                   for channel in range(self.channels)]
        return AudioBuffer(np.stack(columns, axis=1), sample_rate)

    def trimmed(self, duration):
        """Copy cut (or zero-padded) to exactly ``duration`` seconds."""
        frames = int(round(duration * self.sample_rate))
        if len(self.samples) >= frames:
            return AudioBuffer(self.samples[:frames].copy(),
                               self.sample_rate)
        padded = np.zeros((frames, self.channels))
        padded[:len(self.samples)] = self.samples
        return AudioBuffer(padded, self.sample_rate)

    def level_at(self, time_seconds):
        """RMS loudness around a time, roughly 0..1 (waveform layers)."""
        index = int(time_seconds * self.sample_rate)
        window = self.samples[max(0, index - 1200):index + 1200]
        if not len(window):
            return 0.0
        return float(np.sqrt(np.mean(window ** 2)))

    def save_wav(self, path):
        """Write 16-bit PCM wav. Returns the Path."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        clipped = np.clip(self.samples, -1.0, 1.0)
        pcm = (clipped * 32767).astype(np.int16)
        with wave.open(str(path), "wb") as wav_file:
            wav_file.setnchannels(self.channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.sample_rate)
            wav_file.writeframes(pcm.tobytes())
        return path

    @classmethod
    def load_wav(cls, path):
        """Read a 16-bit PCM wav (mono or stereo) into a buffer."""
        with wave.open(str(path)) as wav_file:
            sample_rate = wav_file.getframerate()
            channels = wav_file.getnchannels()
            frames = wav_file.getnframes()
            raw = wav_file.readframes(frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64)
        samples = samples.reshape(-1, channels) / 32768.0
        return cls(samples, sample_rate)

    @classmethod
    def silence(cls, duration, sample_rate=44100, channels=2):
        """A silent buffer of ``duration`` seconds."""
        frames = int(round(duration * sample_rate))
        return cls(np.zeros((frames, channels)), sample_rate)
