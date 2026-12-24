"""Encode a Scene to a video file with ffmpeg (render domain)."""
import multiprocessing
import shutil
import subprocess
from pathlib import Path

from .compositor import compose_frame

_worker_scene = None


def ffmpeg_path():
    """ffmpeg executable: bundled imageio-ffmpeg first, system next."""
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        found = shutil.which("ffmpeg")
        if found:
            return found
        raise RuntimeError(
            "ffmpeg not found. Install dependencies: pip install -e . "
            "(imageio-ffmpeg bundles ffmpeg), or install ffmpeg yourself.")


def _init_worker(scene):
    global _worker_scene
    _worker_scene = scene


def _frame_bytes(time_seconds):
    return compose_frame(_worker_scene, time_seconds).tobytes()


def render(scene, out, audio=None, crf=19, preset="medium", workers=1):
    """Render scene to a video file and return the output Path.

    scene: an asset.Scene.
    out: output file path, e.g. "my-video.mp4".
    audio: optional audio file path, or an audio.AudioTrack with a
        file path (WavAudioTrack). If the audio is shorter than the
        video, the video is cut to the audio length.
    crf: H.264 quality, lower = better/larger (18-23 is typical).
    preset: H.264 speed preset "ultrafast".."veryslow".
    workers: parallel frame processes. >1 needs fork (Linux/macOS);
        on Windows it falls back to 1. Draw callbacks must not rely
        on shared mutable state when workers > 1.
    """
    from ..asset import Scene
    if not isinstance(scene, Scene):
        raise TypeError(f"render expects a Scene, got {type(scene).__name__}")
    out = Path(out)
    if out.parent != Path("."):
        out.parent.mkdir(parents=True, exist_ok=True)
    audio_path = None
    if audio is not None:
        audio_path = Path(getattr(audio, "path", None) or audio)
        if not audio_path.exists():
            raise FileNotFoundError(f"audio file not found: {audio_path}")
    command = [ffmpeg_path(), "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{scene.width}x{scene.height}",
               "-r", str(scene.fps), "-i", "-"]
    if audio_path is not None:
        command += ["-i", str(audio_path), "-c:a", "aac", "-shortest"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-crf", str(crf), "-preset", preset, str(out)]

    frame_count = int(round(scene.fps * scene.duration))
    times = [index / scene.fps for index in range(frame_count)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    try:
        if workers and workers > 1 and "fork" in \
                multiprocessing.get_all_start_methods():
            context = multiprocessing.get_context("fork")
            with context.Pool(workers, initializer=_init_worker,
                              initargs=(scene,)) as pool:
                for picture_bytes in pool.imap(_frame_bytes, times,
                                               chunksize=2):
                    process.stdin.write(picture_bytes)
        else:
            for time_seconds in times:
                process.stdin.write(
                    compose_frame(scene, time_seconds).tobytes())
        process.stdin.close()
    except BrokenPipeError:
        pass
    stderr = process.stderr.read().decode("utf-8", "replace")
    process.wait()
    if process.returncode != 0:
        raise RuntimeError(
            f"ffmpeg failed (exit {process.returncode}):\n{stderr[-2000:]}")
    if not out.exists() or out.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg reported success but {out} is missing/empty")
    return out


# Alias with a longer, unambiguous name.
render_scene = render
