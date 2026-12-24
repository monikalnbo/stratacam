"""Render a Scene to a video file with ffmpeg."""
import shutil
import subprocess
from pathlib import Path

from .scene import Scene


def ffmpeg_path():
    """ffmpeg executable: bundled imageio-ffmpeg first, system ffmpeg next."""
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


def render(scene, out, audio=None, crf=19, preset="medium"):
    """Render scene to a video file and return the output Path.

    scene:  a Scene.
    out:    output file path, e.g. "my-video.mp4".
    audio:  optional audio file path (wav/mp3/...). If the audio is
            shorter than the video, the video is cut to the audio length.
    crf:    H.264 quality, lower = better/larger (18-23 is typical).
    preset: H.264 speed preset: "ultrafast".."veryslow". Faster = larger.
    """
    if not isinstance(scene, Scene):
        raise TypeError(f"render expects a Scene, got {type(scene).__name__}")
    out = Path(out)
    if out.parent != Path("."):
        out.parent.mkdir(parents=True, exist_ok=True)
    command = [ffmpeg_path(), "-y",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{scene.width}x{scene.height}",
               "-r", str(scene.fps), "-i", "-"]
    if audio is not None:
        audio_path = Path(audio)
        if not audio_path.exists():
            raise FileNotFoundError(f"audio file not found: {audio_path}")
        command += ["-i", str(audio_path), "-c:a", "aac", "-shortest"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-crf", str(crf), "-preset", preset, str(out)]

    process = subprocess.Popen(command, stdin=subprocess.PIPE,
                               stderr=subprocess.PIPE)
    frame_count = int(round(scene.fps * scene.duration))
    try:
        for frame_index in range(frame_count):
            picture = scene.frame(frame_index / scene.fps)
            process.stdin.write(picture.tobytes())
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
