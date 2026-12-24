from .core import *
from .camera import camera
from .regions import *
from .slab import *
def frame(t):
    img = BASE_IMG.copy()
    cam = camera(t)
    for region in sorted(REGIONS, key=lambda r: -r.z):   # far -> near
        if region.z == 0:
            continue                                     # typography last
        a = easeio((t - region.reveal) / 0.6)            # region drawn in
        if a <= 0:
            continue
        draw_slab(img, region, region.draw(t, cam), t, a)
    img.alpha_composite(draw_blueprint(t))               # modelling outlines
    img.alpha_composite(draw_typography(t, cam))
    return img.convert('RGB').tobytes()

def _ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return 'ffmpeg'

def render_video(out='sample-layered-v6.mp4', audio=None, workers=4):
    """Render the layered sample to a video file. Callable from user scripts."""
    out = Path(out)
    cmd = [_ffmpeg_exe(), '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', '-']
    _mix = Path(audio) if audio else BASE / 'mix.wav'
    if _mix.exists():
        cmd += ['-i', str(_mix), '-c:a', 'aac', '-shortest']
    cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '19', '-preset', 'medium',
            str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    times = [i / FPS for i in range(int(FPS * DUR))]
    with Pool(workers) as pool:
        for buf in pool.imap(frame, times, chunksize=4):
            proc.stdin.write(buf)
    proc.stdin.close(); proc.wait()
    return out

if __name__ == '__main__':
    print('done', render_video(BASE / 'sample-layered-v6.mp4'))
    raise SystemExit
    out = BASE / 'sample-layered-v6.mp4'
    cmd = [_ffmpeg_exe(), '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', '-']
    _mix = BASE / 'mix.wav'
    if _mix.exists():
        cmd += ['-i', str(_mix), '-c:a', 'aac', '-shortest']
    cmd += ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '19', '-preset', 'medium',
            str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    times = [i / FPS for i in range(int(FPS * DUR))]
    with Pool(4) as pool:
        for i, buf in enumerate(pool.imap(frame, times, chunksize=4)):
            proc.stdin.write(buf)
            if i % 60 == 0:
                print(i, flush=True)
    proc.stdin.close(); proc.wait()
    print('done', out)
