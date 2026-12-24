from .core import *
from .camera import camera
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
