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
