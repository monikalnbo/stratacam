"""Text-to-speech voiceover via edge-tts (OPTIONAL dependency).

    pip install "stratacam[tts]"     # or: pip install edge-tts

Honest boundaries: edge-tts calls Microsoft's online speech service,
so synthesis NEEDS NETWORK and the voice catalogue/quality is
theirs, not ours. Offline or without the package this raises a
clear error; nothing is silently faked. For a fully offline voice,
record or generate a wav elsewhere and use WavAudioTrack.

    from stratacam import synthesize_voice
    voice, segments = synthesize_voice(
        ["每一层都是独立组件", "改波浪，不用动字幕"],
        "voice.wav", voice="zh-CN-XiaoxiaoNeural", rate="+8%")
    # voice: WavAudioTrack, segments: [SubtitleSegment, ...] timed
    # to the actual speech, ready for subtitle_layer/waveform_layer.
"""
import asyncio
import shutil
import subprocess
import tempfile
from pathlib import Path

from .buffer import AudioBuffer
from .contracts import SubtitleSegment
from .track import WavAudioTrack


def _ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        found = shutil.which("ffmpeg")
        if not found:
            raise RuntimeError(
                "ffmpeg not found; pip install imageio-ffmpeg "
                "(a stratacam core dependency) or install ffmpeg")
        return found


async def _synthesize_line(text, voice, rate, out_mp3):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(str(out_mp3))


def synthesize_voice(lines, out_wav, voice="zh-CN-XiaoxiaoNeural",
                     rate="+0%", first_start=0.4, gap=0.25,
                     total_seconds=None, sample_rate=44100):
    """Synthesize one voice line per string, timed onto one wav.

    lines: list of strings, spoken in order.
    out_wav: where the combined mono wav is written.
    voice: edge-tts voice name (zh-CN-XiaoxiaoNeural, en-US-AriaNeural,
        ...; full list: ``edge-tts --list-voices``).
    rate: speech rate adjustment like "+8%" or "-10%".
    first_start: seconds of silence before the first line.
    gap: seconds of silence between lines.
    total_seconds: pad/trim the result to this length (default: ends
        0.4s after the last line).
    Returns (WavAudioTrack, [SubtitleSegment]) with segment timing
    measured from the real synthesized audio.
    """
    try:
        import edge_tts  # noqa: F401
    except ModuleNotFoundError:
        raise RuntimeError(
            "edge-tts is not installed (optional dependency). "
            "Run: pip install edge-tts  -- note synthesis needs "
            "network access to Microsoft's speech service.") from None
    if not lines:
        raise ValueError("lines must not be empty")
    out_wav = Path(out_wav)
    segments = []
    placed = []
    cursor = float(first_start)
    with tempfile.TemporaryDirectory() as work:
        for index, text in enumerate(lines):
            mp3 = Path(work) / f"line{index}.mp3"
            wav = Path(work) / f"line{index}.wav"
            try:
                asyncio.run(_synthesize_line(text, voice, rate, mp3))
            except Exception as error:
                raise RuntimeError(
                    f"edge-tts synthesis failed for line {index} "
                    f"({text!r}): {error}. Check network access; "
                    f"the service is online-only.") from error
            subprocess.run(
                [_ffmpeg_exe(), "-y", "-i", str(mp3), "-ar",
                 str(sample_rate), "-ac", "1", str(wav)],
                check=True, capture_output=True)
            buffer = AudioBuffer.load_wav(wav)
            segments.append(SubtitleSegment(
                round(cursor, 3), round(cursor + buffer.duration, 3),
                text))
            placed.append((buffer, cursor))
            cursor += buffer.duration + gap
    total = total_seconds or (cursor - gap + 0.4)
    frames = int(round(total * sample_rate))
    mix = AudioBuffer.silence(total, sample_rate, channels=1)
    samples = mix.samples
    for buffer, start in placed:
        offset = int(round(start * sample_rate))
        stop = min(frames, offset + len(buffer.samples))
        samples[offset:stop] += buffer.mono().samples[:stop - offset]
    AudioBuffer(samples, sample_rate).save_wav(out_wav)
    return WavAudioTrack(out_wav, segments), segments
