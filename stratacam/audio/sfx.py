"""Synthetic sound effects, pure numpy: whoosh/click/riser/pop/ding.

Each returns a stereo AudioBuffer ready for ``mix_audio`` placement.
These are clean synth effects, not recorded samples.
"""
import numpy as np

from .buffer import AudioBuffer


def _finish(samples, sample_rate, volume):
    peak = np.max(np.abs(samples)) + 1e-9
    return AudioBuffer(samples * (volume / peak), sample_rate)


def _stereo(mono, pan=0.5):
    return np.stack([mono * (1 - pan), mono * pan], axis=1) * 2


def whoosh(duration=0.7, sample_rate=44100, volume=0.5, seed=3):
    """Filtered-noise sweep for transitions/camera moves."""
    rng = np.random.default_rng(seed)
    frames = int(duration * sample_rate)
    noise = rng.standard_normal(frames)
    # Sweep a one-pole lowpass cutoff up then down (band-pass feel).
    cutoff = 0.02 + 0.35 * np.sin(np.pi * np.arange(frames) / frames) ** 2
    filtered = np.zeros(frames)
    state = 0.0
    for index in range(frames):
        state += cutoff[index] * (noise[index] - state)
        filtered[index] = state
    envelope = np.sin(np.pi * np.arange(frames) / frames) ** 1.5
    return _finish(_stereo(filtered * envelope), sample_rate, volume)


def click(duration=0.08, sample_rate=44100, volume=0.5, pitch=1800):
    """Short UI click: decaying sine burst at ``pitch`` Hz."""
    frames = int(duration * sample_rate)
    time = np.arange(frames) / sample_rate
    wave = np.sin(2 * np.pi * pitch * time) * np.exp(-time * 90)
    return _finish(_stereo(wave), sample_rate, volume)


def pop(duration=0.18, sample_rate=44100, volume=0.5):
    """Soft pop: sine pitch dropping 600 -> 180 Hz."""
    frames = int(duration * sample_rate)
    time = np.arange(frames) / sample_rate
    freq = 600 * (180 / 600) ** (time / duration)
    phase = 2 * np.pi * np.cumsum(freq) / sample_rate
    wave = np.sin(phase) * np.exp(-time * 18)
    return _finish(_stereo(wave), sample_rate, volume)


def riser(duration=1.2, sample_rate=44100, volume=0.5, seed=5):
    """Rising noise + tone swell, ends abruptly (pre-impact)."""
    rng = np.random.default_rng(seed)
    frames = int(duration * sample_rate)
    time = np.arange(frames) / sample_rate
    noise = rng.standard_normal(frames)
    smoothed = np.convolve(noise, np.ones(64) / 64, mode="same")
    freq = 220 * 4 ** (time / duration)
    phase = 2 * np.pi * np.cumsum(freq) / sample_rate
    wave = 0.6 * np.sin(phase) + 0.4 * smoothed
    envelope = (time / duration) ** 2
    return _finish(_stereo(wave * envelope), sample_rate, volume)


def ding(duration=0.9, sample_rate=44100, volume=0.5, pitch=1318):
    """Bell-like notification ding (E6 by default) with harmonics."""
    frames = int(duration * sample_rate)
    time = np.arange(frames) / sample_rate
    wave = (np.sin(2 * np.pi * pitch * time) * np.exp(-time * 4)
            + 0.5 * np.sin(2 * np.pi * pitch * 2.76 * time)
            * np.exp(-time * 7)
            + 0.25 * np.sin(2 * np.pi * pitch * 5.4 * time)
            * np.exp(-time * 11))
    return _finish(_stereo(wave), sample_rate, volume)
