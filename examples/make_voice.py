"""Generate the replica_v6 voiceover with edge-tts (real TTS voice).

    pip install edge-tts
    python examples/make_voice.py

Writes examples/assets/voice.wav (44.1kHz mono) and
examples/assets/voice-timeline.json (subtitle timing aligned to the
voice). Voice: zh-CN-XiaoxiaoNeural, rate +8%, same script and timing
layout as the original v6 sample: first line starts at 0.4s, 0.25s
gap between lines, total length padded to 11.35s.

The generated files are committed to the repo, so replica_v6.py runs
with real voice from a fresh clone; rerun this script only to
regenerate the voice (needs network access to the edge-tts service).
"""
import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
VOICE = "zh-CN-XiaoxiaoNeural"
RATE = "+8%"
LINES = [
    "每一层都是独立组件",
    "改波浪，不用动字幕",
    "改排版，不用动声音",
    "像 PSD 一样，叠起来",
]
FIRST_START = 0.4      # seconds of silence before the first line
GAP = 0.25             # seconds between lines
TOTAL_SECONDS = 11.35  # pad the end to the v6 sample length
SAMPLE_RATE = 44100


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        found = shutil.which("ffmpeg")
        if not found:
            raise RuntimeError("ffmpeg not found; pip install -e . "
                               "(imageio-ffmpeg) or install ffmpeg")
        return found


def duration_of(path):
    out = subprocess.run(
        [ffmpeg_exe(), "-i", str(path), "-f", "null", "-"],
        capture_output=True, text=True)
    for line in out.stderr.splitlines():
        if "Duration:" in line:
            stamp = line.split("Duration:")[1].split(",")[0].strip()
            hours, minutes, seconds = stamp.split(":")
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    raise RuntimeError(f"could not read duration of {path}")


async def synthesize(text, out_mp3):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(out_mp3))


def main():
    try:
        import edge_tts  # noqa: F401
    except ModuleNotFoundError:
        sys.exit("edge-tts is not installed. Run: pip install edge-tts")
    ASSETS.mkdir(exist_ok=True)
    work = ASSETS / "_voice_work"
    work.mkdir(exist_ok=True)
    segments = []
    cursor = FIRST_START
    inputs = []
    for index, text in enumerate(LINES):
        mp3 = work / f"line{index}.mp3"
        asyncio.run(synthesize(text, mp3))
        wav = work / f"line{index}.wav"
        subprocess.run(
            [ffmpeg_exe(), "-y", "-i", str(mp3), "-ar", str(SAMPLE_RATE),
             "-ac", "1", str(wav)], check=True, capture_output=True)
        length = duration_of(wav)
        segments.append({"start": round(cursor, 3),
                         "end": round(cursor + length, 3), "text": text})
        inputs.append((wav, int(cursor * 1000)))
        cursor += length + GAP
    # Mix the lines at their start times onto a silent 11.35s track.
    command = [ffmpeg_exe(), "-y",
               "-f", "lavfi", "-t", str(TOTAL_SECONDS),
               "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono"]
    for wav, _ in inputs:
        command += ["-i", str(wav)]
    filters = []
    labels = ["[0:a]"]
    for index, (_, delay_ms) in enumerate(inputs, start=1):
        filters.append(f"[{index}:a]adelay={delay_ms}[a{index}]")
        labels.append(f"[a{index}]")
    filters.append("".join(labels)
                   + f"amix=inputs={len(labels)}:normalize=0[out]")
    command += ["-filter_complex", ";".join(filters), "-map", "[out]",
                "-t", str(TOTAL_SECONDS), "-ar", str(SAMPLE_RATE),
                "-ac", "1", str(ASSETS / "voice.wav")]
    subprocess.run(command, check=True, capture_output=True)
    timeline = {"tts": f"edge-tts {VOICE} rate{RATE}",
                "totalSec": TOTAL_SECONDS, "timeline": segments}
    (ASSETS / "voice-timeline.json").write_text(
        json.dumps(timeline, ensure_ascii=False, indent=2),
        encoding="utf-8")
    shutil.rmtree(work)
    print("wrote", ASSETS / "voice.wav")
    print(json.dumps(timeline, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
