"""Render the "A is for Apple / B is for Ball" animation from layered sprites.

Usage (from the repo root, with .venv active):
    python abc-adventure/tools/render_video.py --sheet      # contact sheet
    python abc-adventure/tools/render_video.py --preview 120
    python abc-adventure/tools/render_video.py             # full mp4
"""
import argparse
import json
import math
import os
import subprocess
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SPR = os.path.join(ROOT, "assets", "sprites")
FONTS = os.path.join(ROOT, "assets", "fonts")

W, H = 1920, 1080
FPS = 30
DUR = 11.6
NFRAMES = int(DUR * FPS)

FONT_BODY = os.path.join(FONTS, "fredoka-latin-700-normal.ttf")
FONT_TITLE = os.path.join(FONTS, "baloo-2-latin-800-normal.ttf")


# ---------------------------------------------------------------- easing
def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def smooth(x):
    x = clamp01(x)
    return x * x * (3 - 2 * x)


def ease_out_cubic(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp01(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def back_out(x, s=1.9):
    x = clamp01(x)
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def lerp(a, b, t):
    return a + (b - a) * t


def seg(t, t0, t1):
    if t1 <= t0:
        return 1.0
    return clamp01((t - t0) / (t1 - t0))


# ---------------------------------------------------------------- sprites
class Sprite:
    def __init__(self, name):
        self.name = name
        self.img = Image.open(os.path.join(SPR, name + ".png")).convert("RGBA")
        self.w, self.h = self.img.size
        self._cache = {}

    def at(self, height, sx=1.0, sy=1.0):
        h = max(2, int(round(height * sy)))
        w = max(2, int(round(height * self.w / self.h * sx)))
        key = (h, w)
        c = self._cache.get(key)
        if c is None:
            if len(self._cache) > 400:
                self._cache.clear()
            c = self.img.resize((w, h), Image.LANCZOS)
            self._cache[key] = c
        return c


NAMES = ["bg", "boy", "boy_chew", "girl", "girl_clap",
         "apple", "apple_bitten", "ball", "letter_a", "letter_b"]
SP = {n: Sprite(n) for n in NAMES}


def blit(canvas, spr, cx, cy, height, rot=0.0, sx=1.0, sy=1.0, alpha=1.0, anchor="bottom"):
    """anchor: 'bottom' -> cy is the baseline, 'center' -> cy is the middle."""
    if alpha <= 0.01 or height < 3:
        return
    im = spr.at(height, sx, sy)
    if abs(rot) > 0.05:
        im = im.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 0.999:
        im = im.copy()
        im.putalpha(im.split()[3].point(lambda v: int(v * alpha)))
    x = int(round(cx - im.width / 2))
    y = int(round(cy - im.height if anchor == "bottom" else cy - im.height / 2))
    sx0, sy0 = max(0, -x), max(0, -y)
    sx1 = im.width - max(0, x + im.width - canvas.width)
    sy1 = im.height - max(0, y + im.height - canvas.height)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    if (sx0, sy0, sx1, sy1) != (0, 0, im.width, im.height):
        im = im.crop((sx0, sy0, sx1, sy1))
        x, y = x + sx0, y + sy0
    canvas.alpha_composite(im, (x, y))


# ---------------------------------------------------------------- fx
def make_sparkle(size=96, spikes=4, tight=0.14):
    s = 512
    im = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(im)
    c = s / 2
    pts = []
    for i in range(spikes * 2):
        ang = math.pi * i / spikes - math.pi / 2
        r = c if i % 2 == 0 else c * tight
        pts.append((c + r * math.cos(ang), c + r * math.sin(ang)))
    d.polygon(pts, fill=255)
    im = im.filter(ImageFilter.GaussianBlur(s * 0.010))
    glow = im.filter(ImageFilter.GaussianBlur(s * 0.055)).point(lambda v: int(v * 0.9))
    out = ImageChops.lighter(im, glow)
    return out.resize((size, size), Image.LANCZOS)


SPARK = make_sparkle(256)


def add_glow(canvas, cx, cy, size, alpha=1.0, color=(255, 248, 210)):
    """Additive soft star."""
    if alpha <= 0.02 or size < 3:
        return
    a = SPARK.resize((int(size), int(size)), Image.LANCZOS)
    a = a.point(lambda v: int(v * alpha))
    layer = Image.new("RGB", canvas.size, (0, 0, 0))
    layer.paste(Image.new("RGB", a.size, color), (int(cx - a.width / 2), int(cy - a.height / 2)), a)
    canvas.paste(ImageChops.add(canvas.convert("RGB"), layer).convert("RGBA"))


SHADOW = Image.new("L", (240, 60), 0)
ImageDraw.Draw(SHADOW).ellipse([0, 0, 239, 59], fill=255)
SHADOW = SHADOW.filter(ImageFilter.GaussianBlur(12))


def cast_shadow(canvas, cx, cy, w, alpha=0.28):
    if alpha <= 0.01 or w < 6:
        return
    h = max(6, w * 0.24)
    a = SHADOW.resize((int(w), int(h)), Image.LANCZOS).point(lambda v: int(v * alpha))
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(Image.new("RGB", (int(w), int(h)), (56, 34, 64)),
                (int(cx - w / 2), int(cy - h / 2)), a)
    canvas.alpha_composite(layer)


# ---------------------------------------------------------------- text
_fonts = {}


def font(path, size):
    key = (path, size)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, max(6, int(size)))
    return _fonts[key]


def draw_text(canvas, text, cx, cy, size, fill=(255, 255, 255), path=FONT_TITLE,
              alpha=1.0, scale=1.0, outline=(74, 44, 92), ow=0.13, shadow=True):
    if alpha <= 0.01:
        return
    px = max(8, size * scale)
    f = font(path, px)
    stroke = max(2, int(px * ow))
    probe = ImageDraw.Draw(Image.new("L", (8, 8)))
    box = probe.textbbox((0, 0), text, font=f, stroke_width=stroke)
    tw, th = box[2] - box[0], box[3] - box[1]
    pad = int(px * 0.5 + stroke)
    layer = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    ox, oy = pad - box[0], pad - box[1]
    if shadow:
        sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((ox, oy + stroke * 0.7), text, font=f, fill=(52, 26, 62, 120),
                                stroke_width=stroke, stroke_fill=(52, 26, 62, 120))
        layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(px * 0.025)))
    ImageDraw.Draw(layer).text((ox, oy), text, font=f, fill=fill + (255,),
                               stroke_width=stroke, stroke_fill=outline + (255,))
    if alpha < 0.999:
        layer.putalpha(layer.split()[3].point(lambda v: int(v * alpha)))
    canvas.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


def draw_pill(canvas, cx, cy, w, h, alpha=1.0, fill=(255, 253, 240), edge=(255, 190, 84)):
    if alpha <= 0.01:
        return
    pad = 40
    layer = Image.new("RGBA", (int(w) + pad * 2, int(h) + pad * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([pad + 3, pad + 8, pad + w + 3, pad + h + 8],
                                         radius=h / 2, fill=(54, 30, 64, 95))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle([pad, pad, pad + w, pad + h], radius=h / 2, fill=fill + (255,),
                        outline=edge + (255,), width=6)
    if alpha < 0.999:
        layer.putalpha(layer.split()[3].point(lambda v: int(v * alpha)))
    canvas.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


# ---------------------------------------------------------------- geometry
BG = SP["bg"].img.resize((W, H), Image.LANCZOS).convert("RGBA")
FLOOR = 956.0


def anchor(spr, obj_cx, baseline, height, px, py):
    """Map a pixel inside the sprite (sprite coords) into canvas coords."""
    k = height / spr.h
    x = obj_cx + (px - spr.w / 2) * k
    y = baseline - (spr.h - py) * k
    return x, y


LETTER_A = dict(cx=272, base=FLOOR - 8, h=612)
LETTER_B = dict(cx=1648, base=FLOOR - 8, h=584)
BOY = dict(cx=700, base=FLOOR, h=566)
GIRL = dict(cx=1168, base=FLOOR, h=556)

BOY_HANDS = (462, 452)     # sprite px: cupped palms
GIRL_HANDS = (716, 292)    # sprite px: between the raised palms
APPLE_H = 196
BALL_H = 172


def build_glitter():
    rs = np.random.RandomState(5)
    pts = []
    for _ in range(30):
        pts.append((rs.uniform(60, W - 60), rs.uniform(250, 930), rs.uniform(0, 6.28),
                    rs.uniform(0.7, 1.8), rs.uniform(18, 44)))
    return pts


GLITTER = build_glitter()


# ---------------------------------------------------------------- audio
def build_audio(path, duration=DUR, sr=44100):
    n = int(duration * sr)
    mix = np.zeros(n)

    def note(freq, start, length, amp=0.2, kind="marimba"):
        i0 = int(start * sr)
        if i0 >= n or i0 < 0:
            return
        ln = min(int(length * sr), n - i0)
        tt = np.arange(ln) / sr
        if kind == "marimba":
            env = np.exp(-tt * 7.0) * (1 - np.exp(-tt * 400))
            w = (np.sin(2 * np.pi * freq * tt)
                 + 0.35 * np.sin(2 * np.pi * freq * 2 * tt) * np.exp(-tt * 9)
                 + 0.15 * np.sin(2 * np.pi * freq * 3 * tt) * np.exp(-tt * 14))
        elif kind == "pad":
            env = np.clip(np.minimum(tt / 0.4, 1) * np.minimum((length - tt) / 0.7, 1), 0, 1)
            w = (np.sin(2 * np.pi * freq * tt) * 0.5
                 + np.sin(2 * np.pi * freq * 2 * tt) * 0.12
                 + np.sin(2 * np.pi * freq * 3 * tt) * 0.05)
        elif kind == "bell":
            env = np.exp(-tt * 3.2) * (1 - np.exp(-tt * 300))
            w = (np.sin(2 * np.pi * freq * tt) + 0.5 * np.sin(2 * np.pi * freq * 2.02 * tt)
                 + 0.22 * np.sin(2 * np.pi * freq * 3.01 * tt))
        elif kind == "pop":
            env = np.exp(-tt * 26)
            f = freq * (1 + 0.9 * np.exp(-tt * 30))
            w = np.sin(2 * np.pi * np.cumsum(f) / sr)
        elif kind == "thump":
            env = np.exp(-tt * 15) * (1 - np.exp(-tt * 900))
            f = freq * (1 + 0.7 * np.exp(-tt * 45))
            w = np.sin(2 * np.pi * np.cumsum(f) / sr)
        elif kind == "chomp":
            env = np.exp(-tt * 20)
            b = np.convolve(np.random.RandomState(3).randn(ln), np.ones(40) / 40, mode="same")
            w = b * 0.8 + np.sin(2 * np.pi * 190 * tt) * 0.35
        elif kind == "clap":
            env = np.exp(-tt * 45) * (1 - np.exp(-tt * 1800))
            b = np.convolve(np.random.RandomState(7).randn(ln), np.ones(16) / 16, mode="same")
            w = b * 1.3
        else:
            env = np.exp(-tt * 6)
            w = np.sin(2 * np.pi * freq * tt)
        mix[i0:i0 + ln] += w * env * amp

    chords = [(130.81, 196.0, 261.63), (146.83, 196.0, 293.66),
              (164.81, 220.0, 329.63), (174.61, 220.0, 349.23)]
    for k, ch in enumerate(chords):
        for f in ch:
            note(f, k * duration / 4, duration / 4 + 0.5, amp=0.022, kind="pad")

    pent = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    rs = np.random.RandomState(11)
    tt, idx, prev = 1.2, 2, 1.2
    while tt < duration - 0.8:
        idx = int(np.clip(idx + rs.choice([-2, -1, 1, 1, 2, 0]), 0, len(pent) - 1))
        note(pent[idx], tt, 0.7, amp=0.07, kind="marimba")
        if rs.rand() < 0.35:
            note(pent[min(idx + 2, len(pent) - 1)], tt + 0.18, 0.5, amp=0.04, kind="marimba")
        tt += 0.4 if rs.rand() < 0.55 else 0.6

    note(760, 0.55, 0.22, amp=0.26, kind="pop")
    note(620, 0.82, 0.24, amp=0.24, kind="pop")
    note(1318.5, 0.58, 1.0, amp=0.045, kind="bell")
    note(1567.98, 0.86, 1.0, amp=0.045, kind="bell")
    note(880, 1.02, 0.22, amp=0.15, kind="pop")
    note(988, 1.22, 0.22, amp=0.15, kind="pop")

    note(300, 2.94, 0.18, amp=0.24, kind="chomp")
    note(250, 3.08, 0.16, amp=0.17, kind="chomp")

    note(182, 4.96, 0.36, amp=0.32, kind="thump")
    note(196, 5.50, 0.32, amp=0.24, kind="thump")
    note(212, 6.00, 0.30, amp=0.18, kind="thump")

    for ct in [4.72, 5.12, 5.52, 5.92, 6.32, 6.72, 7.12]:
        note(1200, ct, 0.12, amp=0.10, kind="clap")

    for i, f in enumerate([523.25, 659.25, 783.99, 1046.5]):
        note(f, 8.85 + i * 0.12, 1.3, amp=0.10, kind="bell")

    env = np.ones(n)
    fi, fo = int(0.6 * sr), int(1.1 * sr)
    env[:fi] = np.linspace(0, 1, fi) ** 1.5
    env[-fo:] = np.linspace(1, 0, fo) ** 1.2
    mix *= env

    d = int(0.010 * sr)
    left = mix
    right = np.concatenate([np.zeros(d), mix[:-d]])
    peak = max(1e-6, float(np.max(np.abs(np.stack([left, right])))))
    stereo = np.stack([left, right], 1) * (0.89 / peak)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------- frame
TOSS = 4.62
BITE = 3.0
CLAPS = [4.75, 5.15, 5.55, 5.95, 6.35, 6.75, 7.15]
HOPS = [(4.62, 4.96, 0), (4.96, 5.50, 300), (5.50, 6.00, 200), (6.00, 6.46, 108)]


def ball_state(t):
    """Returns centre x, centre y, height, rotation, squash."""
    hx, hy = anchor(SP["girl"], GIRL["cx"], GIRL["base"], GIRL["h"], *GIRL_HANDS)
    hy -= -6
    floor_y = FLOOR - BALL_H * 0.5 - 6
    landing_x = 1000
    if t < TOSS:
        return hx + 5 * math.sin(t * 2 * math.pi * 0.9), hy + 6 * math.sin(t * 2 * math.pi * 1.1), 0.0, 1.0, 1.0
    if t < HOPS[0][1]:
        p = seg(t, TOSS, HOPS[0][1])
        return (lerp(hx, landing_x, p), lerp(hy, floor_y, p ** 1.4), -30 * p, 1.0, 1.0)
    for i, (t0, t1, apex) in enumerate(HOPS[1:]):
        if t0 <= t < t1:
            p = seg(t, t0, t1)
            y = floor_y - apex * 4 * p * (1 - p)
            contact = math.exp(-(min(p, 1 - p) ** 2) / 0.0013)
            sy = 1 - 0.24 * contact
            sx = 1 + 0.18 * contact
            rot = -30 - 25 * (i + 1) - 40 * p
            return landing_x + 26 * p, y, rot, sx, sy
    # resting / tiny idle bounce
    p = seg(t, HOPS[-1][1], HOPS[-1][1] + 0.3)
    y = floor_y - 12 * ease_out_cubic(p) - 4 * math.sin((t - 7.0) * 2 * math.pi * 1.1)
    return landing_x, y, -30 - 125, 1.0, 1.0


def render_frame(t):
    canvas = BG.copy()

    # letters ------------------------------------------------------------
    for spr, geo, t0 in ((SP["letter_a"], LETTER_A, 0.55), (SP["letter_b"], LETTER_B, 0.82)):
        p = seg(t, t0, t0 + 0.5)
        if p <= 0:
            continue
        s = back_out(p, 2.3)
        wob = math.sin((t - t0) * 9) * 0.02 * math.exp(-(t - t0) * 3)
        bob = 8 * math.sin((t - t0) * 2.2) * smooth(seg(t, t0 + 0.5, t0 + 1.1))
        cast_shadow(canvas, geo["cx"], geo["base"] - 2, 330 * s, 0.22)
        blit(canvas, spr, geo["cx"], geo["base"] + bob, geo["h"] * s * (1 + wob),
             rot=2.0 * math.sin((t - t0) * 1.6) * smooth(seg(t, t0 + 0.5, t0 + 1.4)),
             alpha=min(1.0, p * 2.2))

    # characters ---------------------------------------------------------
    cast_shadow(canvas, BOY["cx"], FLOOR - 4, 320, 0.30)
    cast_shadow(canvas, GIRL["cx"], FLOOR - 4, 350, 0.30)

    boy_lift = 7 * math.sin(t * 2 * math.pi * 0.75)
    boy_h = BOY["h"] * (1 + 0.008 * math.sin(t * 2 * math.pi * 0.75))
    boy_base = BOY["base"] + boy_lift
    dt_bite = t - BITE
    chew = dt_bite >= 0
    if chew:
        # hard swap on the bite; a quick squash sells the change of pose
        k = math.exp(-(dt_bite ** 2) / 0.010)
        blit(canvas, SP["boy_chew"], BOY["cx"], boy_base,
             boy_h * (1 - 0.022 * k) * (1 + 0.008 * math.sin(t * 2 * math.pi * 2.2)),
             sx=1 + 0.012 * k, sy=1 - 0.010 * k)
    else:
        blit(canvas, SP["boy"], BOY["cx"], boy_base, boy_h)

    # apple --------------------------------------------------------------
    hand_x, hand_y = anchor(SP["boy"], BOY["cx"], boy_base, boy_h, *BOY_HANDS)
    apple_cx = hand_x + 6
    apple_cy = hand_y + 84
    appear = back_out(seg(t, 1.05, 1.45), 2.0)
    # lift toward the mouth for the bite, then settle
    lift = math.sin(math.pi * seg(t, 2.30, 3.60)) ** 1.1
    mouth_x, mouth_y = anchor(SP["boy"], BOY["cx"], boy_base, boy_h, 300, 330)
    apple_cx = lerp(apple_cx, mouth_x + 58, lift)
    apple_cy = lerp(apple_cy, mouth_y - 4, lift)
    apple_cy += 11 * math.sin(t * 2 * math.pi * 1.35)
    chomp = math.exp(-((t - BITE - 0.02) ** 2) / 0.005)
    bitten = t > BITE
    spr = SP["apple_bitten"] if bitten else SP["apple"]
    width_match = 0.885 / 0.939 if bitten else 1.0
    if appear > 0.02:
        blit(canvas, spr, apple_cx, apple_cy, APPLE_H * max(0.0, appear),
             rot=-5 * lift + 2.5 * math.sin(t * 2 * math.pi * 1.35), sx=1 + 0.08 * chomp, sy=width_match * (1 - 0.10 * chomp),
             anchor="center", alpha=min(1.0, appear * 1.6))

    # girl ---------------------------------------------------------------
    girl_lift = 7 * math.sin(t * 2 * math.pi * 0.75 + 1.2)
    girl_h = GIRL["h"] * (1 + 0.008 * math.sin(t * 2 * math.pi * 0.75 + 1.2))
    girl_base = GIRL["base"] + girl_lift
    if t >= TOSS + 0.04:
        pulse = max([math.exp(-((t - c) ** 2) / 0.003) for c in CLAPS] + [0.0])
        settle = 1 - math.exp(-(t - TOSS - 0.04) * 9)  # small hop as she brings her hands together
        blit(canvas, SP["girl_clap"], GIRL["cx"], girl_base + 12 * settle + 6 * pulse,
             girl_h * (0.985 + 0.015 * settle) * (1 - 0.010 * pulse),
             sx=1 + 0.018 * pulse, sy=1 - 0.014 * pulse)
    else:
        blit(canvas, SP["girl"], GIRL["cx"], girl_base, girl_h)

    # ball ---------------------------------------------------------------
    appear = back_out(seg(t, 1.22, 1.62), 2.0)
    bx, by, rot, bsx, bsy = ball_state(t)
    if appear > 0.02:
        rest = FLOOR - BALL_H * 0.5 - 6
        off = max(0.0, rest - by) / 320.0
        cast_shadow(canvas, bx, FLOOR - 6, 190 * (1 + 0.35 * off), 0.24 * max(0.25, 1 - off))
        blit(canvas, SP["ball"], bx, by, BALL_H * max(0.0, appear), rot=rot,
             sx=bsx, sy=bsy, anchor="center", alpha=min(1.0, appear * 1.6))

    # sparkles -----------------------------------------------------------
    for spr, geo, t0 in ((SP["letter_a"], LETTER_A, 0.55), (SP["letter_b"], LETTER_B, 0.82)):
        dt = t - t0
        if -0.05 < dt < 1.7:
            cx = geo["cx"]
            cy = geo["base"] - geo["h"] * 0.62
            for k in range(7):
                ang = k * 2 * math.pi / 7 + t0 * 4
                rad = 150 + 330 * ease_out_cubic(seg(dt, 0.05, 1.2))
                life = 1 - seg(dt, 0.1, 1.6)
                if life > 0:
                    add_glow(canvas, cx + rad * math.cos(ang) * 0.8, cy + rad * math.sin(ang) * 0.8,
                             34 + 62 * life, alpha=0.95 * life, color=(255, 246, 196))

    # bite pop + ball toss sparkles
    for t0, px_, py_, n, col in ((BITE, apple_cx, apple_cy - 40, 9, (255, 236, 190)),
                                 (TOSS + 0.02, ball_state(TOSS + 0.02)[0], ball_state(TOSS + 0.02)[1], 8, (210, 236, 255))):
        dt = t - t0
        if -0.02 < dt < 0.7:
            for k in range(n):
                ang = k * 2 * math.pi / n + 0.4
                rad = 60 + 190 * ease_out_cubic(seg(dt, 0.0, 0.55))
                life = 1 - seg(dt, 0.05, 0.7)
                if life > 0:
                    add_glow(canvas, px_ + rad * math.cos(ang), py_ + rad * math.sin(ang) * 0.9,
                             26 + 44 * life, alpha=0.9 * life, color=col)

    for (gx, gy, ph, sp, sz) in GLITTER:
        v = 0.5 + 0.5 * math.sin(t * sp + ph)
        tw = max(0.0, v - 0.55) / 0.45
        if tw > 0.05:
            add_glow(canvas, gx + 10 * math.sin(t * 0.6 + ph), gy - 8 * math.sin(t * 0.45 + ph),
                     sz * (0.6 + 0.5 * tw), alpha=0.45 * tw)

    # captions -----------------------------------------------------------
    cap_y = H - 112
    c1 = smooth(seg(t, 1.55, 1.95)) * (1 - smooth(seg(t, 3.95, 4.35)))
    c2 = smooth(seg(t, 4.70, 5.10)) * (1 - smooth(seg(t, 7.55, 7.95)))
    c3 = smooth(seg(t, 8.55, 9.05))
    if c1 > 0.01:
        draw_pill(canvas, W / 2, cap_y, 470, 88, alpha=c1)
        draw_text(canvas, "A is for Apple!", W / 2, cap_y, 62, fill=(238, 62, 58),
                  alpha=c1, scale=1 + 0.05 * (1 - c1), outline=(124, 28, 40), path=FONT_TITLE)
    if c2 > 0.01:
        draw_pill(canvas, W / 2, cap_y, 430, 88, alpha=c2)
        draw_text(canvas, "B is for Ball!", W / 2, cap_y, 62, fill=(40, 116, 232),
                  alpha=c2, scale=1 + 0.05 * (1 - c2), outline=(20, 50, 118), path=FONT_TITLE)
    if c3 > 0.01:
        draw_pill(canvas, W / 2, cap_y, 800, 88, alpha=c3)
        draw_text(canvas, "A is for Apple  ·  B is for Ball", W / 2, cap_y, 52,
                  fill=(104, 60, 186), alpha=c3, scale=1 + 0.05 * (1 - c3),
                  outline=(58, 30, 112), path=FONT_TITLE)

    # opening title -------------------------------------------------------
    ti = smooth(seg(t, 0.06, 0.42)) * (1 - smooth(seg(t, 0.92, 1.30)))
    if ti > 0.01:
        draw_text(canvas, "ABC Adventure", W / 2, 168, 116, fill=(255, 238, 146),
                  alpha=ti, scale=1 + 0.08 * (1 - ti), outline=(126, 62, 22), path=FONT_TITLE)

    # camera push-in ------------------------------------------------------
    zoom = 1.0 + 0.035 * ease_in_out(seg(t, 0, DUR))
    cw, chh = W / zoom, H / zoom
    x0, y0 = (W - cw) / 2, (H - chh) * 0.5
    canvas = canvas.crop((int(x0), int(y0), int(x0 + cw), int(y0 + chh))).resize((W, H), Image.LANCZOS)

    out = canvas.convert("RGB")
    f = smooth(seg(t, 0, 0.5)) * (1 - smooth(seg(t, DUR - 0.85, DUR - 0.02)))
    if f < 0.999:
        out = Image.blend(Image.new("RGB", out.size, (255, 251, 245)), out, f)
    return out


# ---------------------------------------------------------------- cli
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=int, default=-1, help="only render this frame index")
    ap.add_argument("--time", type=float, default=None, help="only render this timestamp")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--out", default=os.path.join(ROOT, "AB_Adventure.mp4"))
    args = ap.parse_args()

    os.makedirs(os.path.join(ROOT, "assets", "previews"), exist_ok=True)

    if args.time is not None or args.preview >= 0:
        tt = args.time if args.time is not None else args.preview / FPS
        im = render_frame(tt)
        p = os.path.join(ROOT, "assets", "previews", f"t{tt:05.2f}.png")
        im.save(p)
        print("wrote", p)
        return

    if args.sheet:
        times = [0.25, 0.75, 1.35, 2.0, 2.9, 3.1, 4.4, 4.75, 5.1, 5.6, 6.2, 9.3]
        cols, rows, tw, th = 4, 3, 480, 270
        sheet = Image.new("RGB", (cols * tw, rows * th), (255, 255, 255))
        d = ImageDraw.Draw(sheet)
        for i, tt in enumerate(times):
            im = render_frame(tt).resize((tw, th), Image.LANCZOS)
            sheet.paste(im, ((i % cols) * tw, (i // cols) * th))
            d.text(((i % cols) * tw + 8, (i // cols) * th + 8), f"{tt:.2f}s", fill=(255, 0, 0))
        p = os.path.join(ROOT, "assets", "contact_sheet.png")
        sheet.save(p)
        print("wrote", p)
        return

    audio = os.path.join(ROOT, "assets", "audio.wav")
    build_audio(audio)
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ffmpeg, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", audio,
           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", args.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE)
    for i in range(NFRAMES):
        proc.stdin.write(render_frame(i / FPS).tobytes())
        if i % 60 == 0:
            print(f"frame {i}/{NFRAMES}", flush=True)
    proc.stdin.close()
    err = proc.stderr.read().decode(errors="replace")
    proc.wait()
    if proc.returncode:
        print(err[-1500:])
    print("wrote", args.out)


if __name__ == "__main__":
    main()
