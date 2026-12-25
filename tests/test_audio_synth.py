"""Audio synthesis/mixing/TTS-interface tests (no network)."""
import numpy as np
import pytest

from stratacam import (AudioBuffer, BufferAudioTrack, click, ding,
                       duck_under_voice, mix_audio, normalize_loudness,
                       pad_music, pop, riser, synthesize_voice, whoosh)


def test_pad_music_shape_and_level():
    music = pad_music(duration=3.0, tempo=72, key="C", mood="hopeful")
    assert music.channels == 2
    assert abs(music.duration - 3.0) < 0.01
    assert 0.3 < music.peak <= 0.51
    assert music.rms > 0.02  # actually sounding, not silence


def test_pad_music_moods_and_keys_differ():
    calm = pad_music(2.0, key="F#", mood="calm")
    dark = pad_music(2.0, key="F#", mood="dark")
    assert not np.allclose(calm.samples, dark.samples)
    with pytest.raises(ValueError):
        pad_music(2.0, mood="epic")
    with pytest.raises(ValueError):
        pad_music(2.0, key="H")


def test_pad_music_deterministic():
    first = pad_music(2.0, seed=11)
    second = pad_music(2.0, seed=11)
    assert np.allclose(first.samples, second.samples)


@pytest.mark.parametrize("effect", [whoosh, click, pop, riser, ding])
def test_sfx(effect):
    sound = effect()
    assert sound.channels == 2
    assert sound.duration > 0
    assert sound.peak > 0.1


def test_mix_places_and_normalizes():
    tone = AudioBuffer(np.ones((4410, 1)) * 0.9, 44100)
    mixed = mix_audio([(tone, 1.0, 0.5), (tone, 1.0, 0.5)], duration=1.0)
    assert abs(mixed.duration - 1.0) < 0.01
    assert mixed.peak <= 0.951
    assert mixed.samples[:1000].max() == 0  # silence before placement


def test_ducking_lowers_music_under_voice():
    music = AudioBuffer(np.ones((44100, 2)) * 0.4, 44100)
    voice = AudioBuffer(np.ones((44100, 1)) * 0.5, 44100)
    ducked = duck_under_voice(music, voice, depth=0.5)
    # After the attack, music sits near half level.
    assert ducked.samples[-1000:].mean() == pytest.approx(0.2, abs=0.02)
    quiet = duck_under_voice(music, AudioBuffer.silence(1.0, channels=1))
    assert quiet.samples.mean() == pytest.approx(0.4, abs=0.01)


def test_normalize_loudness():
    quiet = AudioBuffer(np.ones((4410, 2)) * 0.01, 44100)
    loud = normalize_loudness(quiet, target_rms=0.12)
    assert loud.rms == pytest.approx(0.12, abs=0.005)
    assert loud.peak <= 0.95


def test_buffer_save_load_roundtrip(tmp_path):
    music = pad_music(1.0)
    path = music.save_wav(tmp_path / "pad.wav")
    loaded = AudioBuffer.load_wav(path)
    assert loaded.sample_rate == 44100
    assert loaded.channels == 2
    assert abs(loaded.duration - 1.0) < 0.01


def test_buffer_track(tmp_path):
    track = BufferAudioTrack(pad_music(1.5))
    assert track.path is None
    assert track.level_at(0.75) > 0
    track.save(tmp_path / "bed.wav")
    assert track.path.exists()


def test_tts_without_edge_tts_is_clear_error(tmp_path):
    try:
        import edge_tts  # noqa: F401
        pytest.skip("edge-tts installed; network test not run in CI")
    except ModuleNotFoundError:
        pass
    with pytest.raises(RuntimeError, match="edge-tts"):
        synthesize_voice(["你好"], tmp_path / "voice.wav")
