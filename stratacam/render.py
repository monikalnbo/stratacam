"""v6 side-oblique thick-slab pipeline.

Camera orbits to a side oblique angle (5.3-8.1s): depth layers separate
laterally and every region is a thick slab -- extruded side faces, edge
highlight, drop shadow -- not paper-thin. Then camera returns front for
the Hitchcock dolly zoom. Region-first modelling from v5 retained.

v5 region-first pipeline (lnbo correction).

Correct order:
  1. MODEL  : divide the scene into regions first -- each region declares
              ownership (背景/地面/中景/主体/前景/排版), spatial bounds and
              depth z, before anything is drawn.
  2. DRAW   : each region is drawn separately onto its own transparent layer,
              knowing only its own bounds.
  3. COMPOSITE: layers are assembled back-to-front by depth z.
Camera (pan / dolly-zoom) is a separate system: it only supplies a scale
per depth; regions never know about the camera.
"""
import json, math, random, subprocess, wave
from dataclasses import dataclass, field
from multiprocessing import Pool
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE = Path(__file__).parent
W, H, FPS, DUR = 1080, 1920, 30, 11.35
_FONT_CANDIDATES = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc',
    'C:/Windows/Fonts/msyhbd.ttc',
    'C:/Windows/Fonts/msyh.ttc',
]
_FONT_R_CANDIDATES = [
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
    'C:/Windows/Fonts/msyh.ttc',
]
def _first_existing(paths):
    for p in paths:
        if Path(p).exists():
            return p
    return None
FONT_B = _first_existing(_FONT_CANDIDATES)
FONT_R = _first_existing(_FONT_R_CANDIDATES) or FONT_B
def font(s, b=True):
    path = FONT_B if b else FONT_R
    return ImageFont.truetype(path, s) if path else ImageFont.load_default()
def clamp(t): return max(0.0, min(1.0, t))
def easeio(t): t = clamp(t); return t * t * (3 - 2 * t)
def lerp(a, b, t): return a + (b - a) * t

# Self-contained defaults: the example must run from a fresh clone with no
# voice assets. Drop voice-timeline.json / voice.wav next to this file to
# override with a real voiceover.
_DEFAULT_TIMELINE = [
    {"start": 0.4, "end": 2.704, "text": "每一层都是独立组件"},
    {"start": 2.954, "end": 5.282, "text": "改波浪，不用动字幕"},
    {"start": 5.532, "end": 7.86, "text": "改排版，不用动声音"},
    {"start": 8.11, "end": 10.75, "text": "像 PSD 一样，叠起来"},
]
_timeline_path = BASE / 'voice-timeline.json'
TIMELINE = (json.loads(_timeline_path.read_text())['timeline']
            if _timeline_path.exists() else _DEFAULT_TIMELINE)
_voice_path = BASE / 'voice.wav'
if _voice_path.exists():
    with wave.open(str(_voice_path)) as wf:
        sr = wf.getframerate(); raw = wf.readframes(wf.getnframes()); ch = wf.getnchannels()
    _audio = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    if ch == 2: _audio = _audio.reshape(-1, 2).mean(1)
else:
    sr = 24000
    _audio = np.zeros(int(sr * DUR))
def rms(t):
    i = int(t * sr); seg = _audio[max(0, i - 1200):i + 1200]
    return float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0

# ================= 1. MODEL: regions first =================
@dataclass
class Region:
    name: str            # 区域归属
    z: float             # 景深: larger = farther
    bounds: tuple        # (x, y, w, h) spatial position in scene coords
    color: tuple         # blueprint outline color
    reveal: float        # when this region gets drawn in (seconds)
    draw: object = field(default=None, repr=False)
    label_xy: tuple = None

CARD_W, CARD_H = 720, 520
CARD_X, CARD_Y = (W - CARD_W) // 2, 760   # subject anchor, constant bbox

def _make_card():
    arr = np.zeros((CARD_H, CARD_W, 3), dtype='uint8')
    for y in range(CARD_H):
        p = y / CARD_H
        arr[y, :] = [int(lerp(30, 255, p * p)), int(lerp(60, 140, p)), int(lerp(160, 90, p))]
    im = Image.fromarray(arr).convert('RGBA'); d = ImageDraw.Draw(im)
    d.ellipse([500, 60, 640, 200], fill=(255, 220, 120, 255))
    d.polygon([(0, 520), (240, 220), (430, 520)], fill=(24, 60, 90, 255))
    d.polygon([(260, 520), (520, 180), (720, 520)], fill=(16, 40, 70, 255))
    d.polygon([(470, 245), (520, 180), (575, 245), (545, 225), (520, 250), (495, 225)],
              fill=(255, 255, 255, 255))
    for i in range(5):
        d.line([(0, 430 + i * 18), (720, 400 + i * 18)], fill=(255, 255, 255, 70), width=2)
    mask = Image.new('L', (CARD_W, CARD_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, CARD_W, CARD_H], radius=28, fill=255)
    im.putalpha(mask)
    return im
CARD = _make_card()

_rng = random.Random(7)
PARTICLES = [(_rng.random() * W, _rng.random() * H, _rng.uniform(2, 6),
              _rng.uniform(15, 50), _rng.random() * 6.28) for _ in range(90)]
BOKEH = [(_rng.random() * W, _rng.random() * H, _rng.uniform(25, 70)) for _ in range(14)]
MID_BOXES = [(120, 420, 150, 260), (810, 380, 170, 320),
             (180, 1350, 200, 180), (760, 1380, 190, 200)]

# ================= camera system (separate from regions) =================
def camera(t):
    """Returns per-depth scale + pan. Subject depth scale is pinned to 1.0
    (dolly-zoom constraint); background stretches, foreground contracts."""
    assembled = easeio((t - 5.3) / 1.0)
    pan = 40 * math.sin(t * 0.6) * assembled
    bg, mid, fg = 1.25, 1.15, 1.15
    if t > 8.1:  # Hitchcock dolly zoom, big displacement
        p = easeio((t - 8.1) / 2.4)
        bg = lerp(1.25, 2.85, p)    # distortion ratio 2.85/1.25 = 2.28x
        mid = lerp(1.15, 1.90, p)
        fg = lerp(1.15, 0.72, p)
        pan = lerp(pan, 0, p)
    return {'bg': bg, 'mid': mid, 'fg': fg, 'pan': pan}

# ================= 2. DRAW: each region separately =================
def draw_background(t, cam):
    """背景区域: aurora sky, drawn only inside its own layer."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    ov = Image.new('RGBA', (W // 3, H // 3), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    for i, c in enumerate([(0, 229, 255), (255, 64, 180), (124, 77, 255)]):
        cx = ov.width * (0.3 + 0.4 * (i % 2)) + 60 * math.sin(t * 0.5 + i * 1.7)
        cy = ov.height * (0.2 + 0.25 * i) + 50 * math.cos(t * 0.4 + i * 2.1)
        r = 150 + 30 * math.sin(t * 0.7 + i)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c + (80,))
    aurora = ov.filter(ImageFilter.GaussianBlur(18)).resize((W, H), Image.BILINEAR)
    s = cam['bg']; nw, nh = int(W * s), int(H * s)
    big = aurora.resize((nw, nh), Image.BILINEAR)
    layer.alpha_composite(big, (int(W // 2 - nw / 2 + cam['pan'] * 0.3), int(1020 - nh / 2)))
    return layer

def draw_ground(t, cam):
    """地面区域: perspective grid below horizon y=1280."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    horizon, spacing, pan = 1280, 90 * cam['bg'], cam['pan'] * 0.5
    for i in range(-8, 9):
        d.line([(W // 2 + i * spacing * 0.25 + pan, horizon),
                (W // 2 + i * spacing + pan, H)], fill=(0, 229, 255, 130), width=2)
    for i in range(6):
        y = horizon + (i * i) * 14 * cam['bg']
        if y < H:
            d.line([(0, y), (W, y)], fill=(124, 77, 255, 100), width=2)
    return layer

def draw_midground(t, cam):
    """中景区域: coarse-model boxes at their modelled positions."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    s, pan = cam['mid'], cam['pan'] * 0.7
    for bx, by, bw, bh in MID_BOXES:
        x = W // 2 + (bx - W // 2) * s + pan
        y = 1020 + (by - 1020) * s
        d.rounded_rectangle([x, y, x + bw * s, y + bh * s], radius=18,
                            fill=(20, 30, 70, 90), outline=(255, 255, 255, 140), width=3)
    return layer

def draw_subject(t, cam):
    """主体区域: picture card. Bbox constant -- camera never scales it."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    for i in range(6, 0, -1):  # extruded depth layers behind subject
        off = i * 14
        d.rounded_rectangle([CARD_X + off, CARD_Y + off,
                             CARD_X + CARD_W + off, CARD_Y + CARD_H + off],
                            radius=28, fill=(10, 16, 44, 160),
                            outline=(0, 229, 255, 120), width=2)
    layer.alpha_composite(CARD, (CARD_X, CARD_Y))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([CARD_X, CARD_Y, CARD_X + CARD_W, CARD_Y + CARD_H],
                        radius=28, outline=(255, 255, 255, 230), width=4)
    return layer

def draw_foreground(t, cam):
    """前景区域: particles + bokeh, nearest to camera."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    s, pan = cam['fg'], cam['pan'] * 1.6
    for x, y, r in BOKEH:
        xx = W // 2 + (x - W // 2) * s + pan; yy = 1020 + (y - 1020) * s
        d.ellipse([xx - r * s, yy - r * s, xx + r * s, yy + r * s], fill=(255, 255, 255, 26))
    layer = layer.filter(ImageFilter.GaussianBlur(10))
    d = ImageDraw.Draw(layer)
    for x, y, r, sp, ph in PARTICLES:
        yy = (y - sp * t) % H
        xx = W // 2 + (x - W // 2) * s + 28 * math.sin(t * 1.3 + ph) + pan
        a = int(80 + 120 * (0.5 + 0.5 * math.sin(t * 2 + ph)))
        d.ellipse([xx - r * s, yy - r * s, xx + r * s, yy + r * s], fill=(255, 255, 255, a))
    return layer

def _text_c(d, y, s, f, fill):
    bb = d.textbbox((0, 0), s, font=f)
    d.text(((W - (bb[2] - bb[0])) / 2, y), s, font=f, fill=fill)

def phase_label(t):
    if t < 2.8: return '先建模 · 划分区域'
    if t < 5.3: return '每个区域单独绘制'
    if t < 8.1: return '侧面斜视角 · 层层分离'
    return '主体不变 · 背景拉伸'

def draw_typography(t, cam):
    """排版区域: screen-space, always on top."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    _text_c(d, 280, '镜头 × 建模 × 分层', font(92), (255, 255, 255, 255))
    _text_c(d, 415, phase_label(t), font(54), (255, 209, 102, 255))
    for seg in TIMELINE:  # captions karaoke, aligned to voice timeline
        if seg['start'] <= t <= seg['end'] + 0.15:
            s, f = seg['text'], font(64)
            bb = d.textbbox((0, 0), s, font=f); tw = bb[2] - bb[0]
            x, y = (W - tw) // 2, 1420
            d.rounded_rectangle([x - 36, y - 22, x + tw + 36, y + 104],
                                radius=24, fill=(0, 0, 0, 165))
            p = clamp((t - seg['start']) / (seg['end'] - seg['start']))
            d.text((x, y), s, font=f, fill=(255, 255, 255, 255))
            clip = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(clip).text((x, y), s, font=f, fill=(255, 209, 102, 255))
            layer.alpha_composite(clip.crop((0, 0, int(x + tw * p), H)), (0, 0))
            d = ImageDraw.Draw(layer)
            d.rectangle([x, y + 92, x + tw * p, y + 98], fill=(0, 229, 255, 255))
    level = rms(t)  # waveform follows real voice
    for i in range(32):
        x = 140 + i * 25; h = 14 + level * 260 * abs(math.sin(i * 1.7 + t * 9))
        d.rounded_rectangle([x, 1560 - h / 2, x + 12, 1560 + h / 2],
                            radius=6, fill=(0, 229, 255, 220))
    _text_c(d, 1640, '样片 · 脱敏演示', font(40, False), (180, 200, 230, 220))
    return layer

# The modelled scene: ownership + bounds + depth decided BEFORE drawing.
REGIONS = [
    Region('背景 · 天空极光', 100, (70, 180, 940, 980), (0, 229, 255), 2.8, draw_background),
    Region('地面 · 透视网格',  80, (70, 1160, 940, 420), (124, 77, 255), 3.3, draw_ground),
    Region('中景 · 粗模建筑',  60, (90, 360, 900, 1220), (255, 64, 180), 3.8, draw_midground),
    Region('主体 · 图片卡片',  40, (CARD_X, CARD_Y, CARD_W, CARD_H), (255, 209, 102), 4.3, draw_subject),
    Region('前景 · 粒子光斑',  10, (90, 220, 900, 1280), (120, 255, 170), 4.8, draw_foreground, (600, H - 130)),
    Region('排版 · 标题字幕',   0, (40, 240, W - 80, 420), (255, 255, 255), 0.0, draw_typography),
]

def draw_blueprint(t):
    """Modelling view: region bounds + ownership + depth, before drawing."""
    layer = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
    for r in REGIONS:
        if r.z == 0:
            continue
        drawn = easeio((t - r.reveal) / 0.6)          # fade outline as region is drawn
        alpha = int(230 * (1 - drawn))
        if alpha <= 0:
            continue
        appear = easeio(t / 0.8)
        x, y, w, h = r.bounds
        c = r.color + (int(alpha * appear),)
        d.rounded_rectangle([x, y, x + w, y + h], radius=20, outline=c, width=4)
        for gx in range(int(x) + 60, int(x + w), 120):  # blueprint grid ticks
            d.line([(gx, y), (gx, y + 26)], fill=c, width=2)
        label = f'{r.name}  z={int(r.z)}'
        tw = d.textbbox((0, 0), label, font=font(38))[2]
        lx, ly = r.label_xy if r.label_xy else (min(x + 24, W - tw - 60), y + 18)
        d.rounded_rectangle([lx - 14, ly, lx + tw + 14, ly + 66],
                            radius=12, fill=(0, 0, 0, int(170 * (1 - drawn))))
        d.text((lx, ly + 12), label, font=font(38), fill=c)
    return layer

# ================= 3. COMPOSITE: assemble by depth =================
_top = np.array([8, 12, 36], float); _bot = np.array([24, 10, 48], float)
_grad = np.linspace(0, 1, H)[:, None, None]
BASE_IMG = Image.fromarray(
    (_top * (1 - _grad) + _bot * _grad).repeat(W, axis=1).astype('uint8')).convert('RGBA')

def _fade(layer, a):
    if a >= 0.999:
        return layer
    alpha = layer.getchannel('A').point(lambda v: int(v * a))
    layer.putalpha(alpha)
    return layer

def side_amount(t):
    """Camera orbit to side oblique: in 5.3-6.7s, hold, back front by 8.8s
    so the Hitchcock segment reads front-on with subject bbox pinned."""
    return easeio((t - 5.3) / 1.4) * (1 - easeio((t - 7.9) / 0.9))

_PANEL_FILL = {100: 165, 80: 140, 60: 35, 40: 0, 10: 22}

def draw_slab(img, region, content, t, alpha):
    """Composite one region as a THICK slab: drop shadow, extruded right
    and bottom side faces with layered stripes, edge highlight, front face.
    Side view separates slabs laterally by depth and foreshortens width."""
    side = side_amount(t)
    x, y, w, h = region.bounds
    sep = (60 - region.z) * 2.6 * side          # far left, near right
    nw, nh = int(w * (1 - 0.22 * side)), int(h * (1 - 0.06 * side))
    nx = int(x + w / 2 + sep - nw / 2)
    ny = int(y + h / 2 + (region.z - 50) * 0.35 * side - nh / 2)
    # front face: tinted panel + region content, rounded corners
    tint = tuple(int(c * 0.16) for c in region.color)
    panel = Image.new('RGBA', (nw, nh), tint + (_PANEL_FILL.get(int(region.z), 80),))
    panel.alpha_composite(content.crop((x, y, x + w, y + h)).resize((nw, nh), Image.BILINEAR))
    mask = Image.new('L', (nw, nh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, nw, nh], radius=24, fill=255)
    panel.putalpha(np.minimum(np.array(panel.getchannel('A')), np.array(mask)).astype('uint8')
                   if False else Image.fromarray(
                       np.minimum(np.array(panel.getchannel('A')),
                                  np.array(mask)).astype('uint8')))
    # thickness: base slab + much thicker read from the side
    th = int(10 + 46 * side + (100 - region.z) * 0.12)
    tx, ty = th, int(th * 0.58)
    # drop shadow, offset grows with nearness (投影落差)
    sh = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    so = int(26 + (100 - region.z) * 0.35 + 30 * side)
    ImageDraw.Draw(sh).rounded_rectangle(
        [nx + so, ny + so + 18, nx + nw + so, ny + nh + so + 18],
        radius=28, fill=(0, 0, 0, int(125 * alpha)))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)))
    # extruded side faces (right + bottom), darker tint of region color
    ov = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    rc = tuple(int(c * 0.42) for c in region.color) + (int(225 * alpha),)
    bc = tuple(int(c * 0.26) for c in region.color) + (int(225 * alpha),)
    d.polygon([(nx + nw - 6, ny + 14), (nx + nw + tx, ny + 14 + ty),
               (nx + nw + tx, ny + nh + ty), (nx + nw - 6, ny + nh)], fill=rc)
    d.polygon([(nx + 14, ny + nh - 6), (nx + nw, ny + nh - 6),
               (nx + nw + tx, ny + nh + ty), (nx + 14 + tx, ny + nh + ty)], fill=bc)
    for i in range(1, 5):  # layered stripes across the extrusion = thickness
        f = i / 5
        d.line([(nx + nw - 6 + tx * f, ny + 14 + ty * f),
                (nx + nw - 6 + tx * f, ny + nh + ty * f)],
               fill=(255, 255, 255, int(70 * alpha)), width=2)
        d.line([(nx + 14 + tx * f, ny + nh - 6 + ty * f),
                (nx + nw + tx * f, ny + nh - 6 + ty * f)],
               fill=(255, 255, 255, int(50 * alpha)), width=2)
    img.alpha_composite(ov)
    img.alpha_composite(_fade(panel, alpha), (nx, ny))
    # edge highlight: front rim + outer extruded rim
    d = ImageDraw.Draw(img)
    hi = region.color + (int(235 * alpha),)
    d.rounded_rectangle([nx, ny, nx + nw, ny + nh], radius=24, outline=hi, width=4)
    d.line([(nx + nw, ny + 14), (nx + nw + tx, ny + 14 + ty)], fill=(255, 255, 255, int(230 * alpha)), width=4)
    d.line([(nx + nw + tx, ny + 14 + ty), (nx + nw + tx, ny + nh + ty)], fill=hi, width=4)
    d.line([(nx + 14, ny + nh), (nx + 14 + tx, ny + nh + ty)], fill=(255, 255, 255, int(200 * alpha)), width=3)
    d.line([(nx + 14 + tx, ny + nh + ty), (nx + nw + tx, ny + nh + ty)], fill=hi, width=3)
    if side > 0.35 and region.z not in (60, 80):  # depth tag while separated, reads the layer order
        label = f'{region.name}  z={int(region.z)}'
        tw = d.textbbox((0, 0), label, font=font(34))[2]
        lx, ly = nx + 18, (ny + nh - 74 if region.z in (60, 80) else ny + 16)
        d.rounded_rectangle([lx - 12, ly, lx + tw + 12, ly + 58], radius=12,
                            fill=(0, 0, 0, int(175 * alpha * side)))
        d.text((lx, ly + 10), label, font=font(34),
               fill=region.color + (int(255 * alpha * side),))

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
