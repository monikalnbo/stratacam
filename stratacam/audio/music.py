"""Synthetic background music: chord-progression pads, pure numpy.

``pad_music`` renders a slow ambient pad: a chord progression played
by detuned harmonic oscillators with long attack/release envelopes,
a soft sub root, gentle stereo width and a generated-impulse reverb.
It is background texture for voiceover, not a composed song: no
melody, no drums, no samples. Quality boundary: clean synth pad,
comparable to a stock "ambient corporate" loop's harmony layer only.

Example::

    from stratacam import pad_music
    music = pad_music(duration=11.35, tempo=72, key="C", mood="hopeful")
    music.save_wav("pad.wav")
"""
import numpy as np

from .buffer import AudioBuffer

# Semitone offsets from the tonic for each chord in the progression.
# (root offset, chord tones as semitones above the root)
_MOODS = {
    # I - V - vi - IV: bright, forward-moving.
    "hopeful": [(0, (0, 4, 7, 11)), (7, (0, 4, 7, 11)),
                (9, (0, 3, 7, 10)), (5, (0, 4, 7, 11))],
    # I - vi - IV - V: soft, settled.
    "calm": [(0, (0, 4, 7, 11)), (9, (0, 3, 7, 10)),
             (5, (0, 4, 7, 11)), (7, (0, 4, 7, 11))],
    # i - VI - III - VII: minor, cinematic.
    "dark": [(0, (0, 3, 7, 10)), (8, (0, 4, 7, 11)),
             (3, (0, 4, 7, 11)), (10, (0, 4, 7, 11))],
    # I - IV - I - V: plain, neutral bed.
    "neutral": [(0, (0, 4, 7)), (5, (0, 4, 7)),
                (0, (0, 4, 7)), (7, (0, 4, 7))],
}

_NOTE_SEMITONES = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
                   "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
                   "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}


def _frequency(semitones_from_a4):
    return 440.0 * 2.0 ** (semitones_from_a4 / 12.0)


def _reverb(samples, sample_rate, amount, decay_seconds=1.8, seed=7):
    """Stereo reverb via FFT convolution with a decaying noise IR."""
    if amount <= 0:
        return samples
    rng = np.random.default_rng(seed)
    ir_frames = int(decay_seconds * sample_rate)
    time = np.arange(ir_frames) / sample_rate
    envelope = np.exp(-3.0 * time / decay_seconds)
    wet = np.zeros_like(samples)
    for channel in range(samples.shape[1]):
        impulse = rng.standard_normal(ir_frames) * envelope
        impulse /= np.max(np.abs(impulse)) + 1e-9
        size = len(samples) + ir_frames
        spectrum = np.fft.rfft(samples[:, channel], size)
        convolved = np.fft.irfft(
            spectrum * np.fft.rfft(impulse, size), size)
        wet[:, channel] = convolved[:len(samples)]
    wet_peak = np.max(np.abs(wet)) + 1e-9
    dry_peak = np.max(np.abs(samples)) + 1e-9
    return samples + amount * wet * (dry_peak / wet_peak)


def pad_music(duration, tempo=72, key="C", mood="hopeful",
              sample_rate=44100, volume=0.5, reverb=0.35,
              octave=3, seed=7):
    """Render a synthetic pad-music bed as a stereo AudioBuffer.

    duration: seconds of music.
    tempo: beats per minute; one chord lasts one 4/4 bar.
    key: tonic note name, e.g. "C", "F#", "Bb" (major/minor colour
        comes from mood, the tonic is just the root pitch).
    mood: "hopeful" (I-V-vi-IV), "calm" (I-vi-IV-V),
        "dark" (i-VI-III-VII), "neutral" (I-IV-I-V).
    volume: peak-ish output level 0..1 before mixing.
    reverb: wet amount 0..1 (generated impulse, no samples).
    octave: octave of the chord roots (3 = around middle C).
    seed: fixes detune/reverb randomness; same seed, same audio.
    """
    if mood not in _MOODS:
        raise ValueError(f"mood must be one of {sorted(_MOODS)}, "
                         f"got {mood!r}")
    if key not in _NOTE_SEMITONES:
        raise ValueError(f"key must be a note name like 'C' or 'F#', "
                         f"got {key!r}")
    if duration <= 0 or tempo <= 0:
        raise ValueError("duration and tempo must be positive")
    rng = np.random.default_rng(seed)
    frames = int(round(duration * sample_rate))
    mix = np.zeros((frames, 2))
    bar_seconds = 4 * 60.0 / tempo
    tonic = _NOTE_SEMITONES[key] + (octave - 4) * 12 - 9  # rel. to A4
    progression = _MOODS[mood]
    chord_index = 0
    start = 0.0
    while start < duration:
        root_offset, tones = progression[chord_index % len(progression)]
        # Overlap bars by 25% so chords crossfade instead of stepping.
        chord_seconds = bar_seconds * 1.25
        chord_frames = int(chord_seconds * sample_rate)
        time = np.arange(chord_frames) / sample_rate
        envelope = np.minimum(time / (bar_seconds * 0.45), 1.0)
        envelope *= np.minimum(
            (chord_seconds - time) / (bar_seconds * 0.45), 1.0)
        envelope = np.clip(envelope, 0.0, 1.0) ** 1.5
        chord = np.zeros((chord_frames, 2))
        for tone_index, tone in enumerate(tones):
            semitones = tonic + root_offset + tone
            for detune_cents, pan in ((-6, 0.35), (6, 0.65)):
                freq = _frequency(semitones + detune_cents / 100.0)
                phase = rng.uniform(0, 2 * np.pi)
                wave = (np.sin(2 * np.pi * freq * time + phase)
                        + 0.35 * np.sin(4 * np.pi * freq * time + phase)
                        + 0.12 * np.sin(6 * np.pi * freq * time + phase))
                gain = 0.16 / (1 + 0.25 * tone_index)
                chord[:, 0] += wave * gain * (1 - pan)
                chord[:, 1] += wave * gain * pan
        # Sub root one octave down, centred, quiet.
        root_freq = _frequency(tonic + root_offset - 12)
        sub = np.sin(2 * np.pi * root_freq * time) * 0.10
        chord[:, 0] += sub
        chord[:, 1] += sub
        chord *= envelope[:, None]
        offset = int(start * sample_rate)
        end = min(frames, offset + chord_frames)
        mix[offset:end] += chord[:end - offset]
        start += bar_seconds
        chord_index += 1
    # Overall fade in/out so the bed never clicks at the edges.
    fade = min(int(0.8 * sample_rate), frames // 2)
    if fade > 0:
        ramp = np.linspace(0.0, 1.0, fade) ** 2
        mix[:fade] *= ramp[:, None]
        mix[-fade:] *= ramp[::-1][:, None]
    mix = _reverb(mix, sample_rate, reverb, seed=seed)
    peak = np.max(np.abs(mix)) + 1e-9
    return AudioBuffer(mix * (volume / peak), sample_rate)
