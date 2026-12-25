"""v6 replica with the full Python audio chain: voice + pad + sfx.

    python examples/replica_v6_audio.py
    # writes examples/assets/mix.wav and examples/replica_v6_audio.mp4

Audio is generated/mixed entirely in Python (numpy):
- voice: committed edge-tts wav (regenerate any time with
  ``pip install edge-tts`` + stratacam.synthesize_voice, see
  examples/make_voice.py; synthesis itself is online-only),
- music: stratacam.pad_music synth pad, ducked under the voice,
- sfx: whoosh into the side-orbit (5.3s), riser into the
  Hitchcock zoom (8.1s),
- mix: stratacam.mix_audio + normalize_loudness.

The scene itself is examples/replica_v6.py's build_scene(), so the
picture is the v6 replica; only the soundtrack is new.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from replica_v6 import VOICE_PATH, build_scene, load_segments  # noqa: E402
from stratacam import (AudioBuffer, duck_under_voice, mix_audio,  # noqa: E402
                       normalize_loudness, pad_music, render, riser,
                       whoosh)

HERE = Path(__file__).parent
DURATION = 11.35


def build_mix():
    """Voice + ducked pad + transition sfx -> stereo AudioBuffer."""
    voice = AudioBuffer.load_wav(VOICE_PATH).trimmed(DURATION)
    music = pad_music(duration=DURATION, tempo=72, key="C",
                      mood="hopeful", volume=0.5)
    music = duck_under_voice(music, voice, depth=0.55)
    mixed = mix_audio(
        [(voice, 1.0, 0.0),
         (music, 0.38, 0.0),
         (whoosh(duration=0.9), 0.35, 5.0),
         (riser(duration=1.1), 0.30, 7.1)],
        duration=DURATION)
    return normalize_loudness(mixed, target_rms=0.12)


def main():
    if not VOICE_PATH.exists():
        sys.exit("examples/assets/voice.wav missing; run "
                 "examples/make_voice.py first (needs edge-tts)")
    mix = build_mix()
    mix_path = mix.save_wav(HERE / "assets" / "mix.wav")
    print(f"mix: {mix_path} duration={mix.duration:.2f}s "
          f"rate={mix.sample_rate} channels={mix.channels} "
          f"peak={mix.peak:.3f} rms={mix.rms:.3f}")
    scene, _voice = build_scene()
    out = render(scene, HERE / "replica_v6_audio.mp4", audio=mix_path,
                 workers=min(4, os.cpu_count() or 1))
    print("done", out)


if __name__ == "__main__":
    main()
