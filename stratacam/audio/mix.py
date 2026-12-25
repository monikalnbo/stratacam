"""Mixing: place buffers on a timeline, duck music under voice,
normalize loudness. Pure numpy.

Typical voiceover bed::

    from stratacam import pad_music, mix_audio, duck_under_voice
    music = duck_under_voice(pad_music(11.35), voice_buffer)
    final = mix_audio([(voice_buffer, 1.0, 0.0), (music, 0.35, 0.0)],
                      duration=11.35)
    final.save_wav("mix.wav")
"""
import numpy as np

from .buffer import AudioBuffer


def mix_audio(parts, duration=None, sample_rate=44100, normalize=True):
    """Mix buffers onto one stereo timeline.

    parts: list of (AudioBuffer, gain, start_seconds) tuples; gain
        and start may be omitted: (buffer,), (buffer, gain).
    duration: output seconds; default ends at the last part's end.
    normalize: scale so the peak hits 0.95 (prevents clipping).
    """
    placed = []
    end = 0.0
    for part in parts:
        buffer = part[0]
        gain = part[1] if len(part) > 1 else 1.0
        start = part[2] if len(part) > 2 else 0.0
        if buffer.sample_rate != sample_rate:
            buffer = buffer.resample(sample_rate)
        placed.append((buffer.stereo(), gain, start))
        end = max(end, start + buffer.duration)
    duration = duration if duration is not None else end
    frames = int(round(duration * sample_rate))
    mix = np.zeros((frames, 2))
    for buffer, gain, start in placed:
        offset = int(round(start * sample_rate))
        stop = min(frames, offset + len(buffer.samples))
        if stop > offset:
            mix[offset:stop] += buffer.samples[:stop - offset] * gain
    if normalize:
        peak = np.max(np.abs(mix))
        if peak > 0.95:
            mix *= 0.95 / peak
    return AudioBuffer(mix, sample_rate)


def duck_under_voice(music, voice, depth=0.45, attack=0.08,
                     release=0.35):
    """Lower ``music`` while ``voice`` is speaking (sidechain ducking).

    depth: how far the music drops, 0 (no ducking) to 1 (silent
        under voice). attack/release: seconds for the gain to fall /
        recover. Voice loudness is measured in 20ms RMS windows and
        smoothed, so the bed breathes instead of pumping per syllable.
    Returns a new buffer the same length as ``music``.
    """
    if voice.sample_rate != music.sample_rate:
        voice = voice.resample(music.sample_rate)
    rate = music.sample_rate
    frames = len(music.samples)
    mono = voice.mono().samples[:, 0]
    window = max(1, int(0.02 * rate))
    padded = np.pad(mono, (0, (-len(mono)) % window))
    rms = np.sqrt(np.mean(padded.reshape(-1, window) ** 2, axis=1))
    # Voice present when window RMS clears a small threshold.
    presence = np.clip(rms / 0.08, 0.0, 1.0)
    target = np.repeat(1.0 - depth * presence, window)[:frames]
    if len(target) < frames:
        target = np.pad(target, (0, frames - len(target)),
                        constant_values=1.0)
    gain = np.ones(frames)
    attack_step = 1.0 / max(1, int(attack * rate))
    release_step = 1.0 / max(1, int(release * rate))
    current = 1.0
    for index in range(frames):
        step = attack_step if target[index] < current else release_step
        current += np.clip(target[index] - current, -step, step)
        gain[index] = current
    return AudioBuffer(music.samples * gain[:, None], rate)


def normalize_loudness(buffer, target_rms=0.12, peak_ceiling=0.95):
    """Scale to a target RMS loudness without exceeding peak ceiling.

    target_rms 0.12 is roughly -18 dBFS RMS, a sane voiceover level.
    """
    if buffer.rms == 0:
        return AudioBuffer(buffer.samples.copy(), buffer.sample_rate)
    gain = target_rms / buffer.rms
    if buffer.peak * gain > peak_ceiling:
        gain = peak_ceiling / buffer.peak
    return AudioBuffer(buffer.samples * gain, buffer.sample_rate)
