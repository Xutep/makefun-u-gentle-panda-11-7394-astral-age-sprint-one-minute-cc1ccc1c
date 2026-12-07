#!/usr/bin/env python3
"""Astral Age — procedural pilot video generator.

Makes a 60-second vertical (1080x1920) 80s New Age space-magic fantasy
pilot, entirely from original procedural art and synthesised sound:
nebula skies, chrome geometry, glowing sigils, a synthwave sun and one
original character — a hooded traveller — who opens the pilot and closes it.

Everything is generated here from a fixed seed: no footage, no images,
no music, no fonts-as-art beyond a plain system sans for the title card,
no borrowed assets of any kind.

Pipeline: render 720x1280 frames with numpy + Pillow, synth a 60 s stereo
WAV with numpy, encode with ffmpeg (libx264 + AAC) upscaled to 1080x1920.
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SEED = 20261207
W, H = 720, 1280
FPS = 24
DUR = 60
NFRAMES = FPS * DUR
SHOT_LEN = DUR / 8.0  # 7.5 s per shot; keyframes sample each shot's centre
FRAMES_DIR = "frames"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

rng = np.random.default_rng(SEED)


# ---------------------------------------------------------------- utilities
def clamp01(x):
    return max(0.0, min(1.0, x))


def lerp(a, b, t):
    return a + (b - a) * t


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- starfield
NSTARS = 260
star_x = rng.uniform(0, W, NSTARS)
star_y = rng.uniform(0, H, NSTARS)
star_r = rng.choice([1, 1, 1, 2, 2, 3], NSTARS)
star_base = rng.uniform(0.35, 1.0, NSTARS)
star_speed = rng.uniform(0.4, 2.2, NSTARS)
star_phase = rng.uniform(0, 2 * math.pi, NSTARS)
star_tint = rng.choice(
    [(255, 255, 255), (200, 225, 255), (255, 230, 200), (190, 240, 255)],
    NSTARS)


def draw_stars(base_img, t, density=1.0, drift=0.0):
    """Twinkling starfield composited over base_img (RGB PIL image)."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    n = int(NSTARS * density)
    for i in range(n):
        tw = 0.55 + 0.45 * math.sin(t * star_speed[i] + star_phase[i])
        a = int(255 * star_base[i] * tw)
        x = (star_x[i] + drift * t * 8) % W
        y = star_y[i]
        r = star_r[i]
        col = tuple(int(v) for v in star_tint[i]) + (a,)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col)
        if r >= 3 and tw > 0.85:  # sparkle cross on the brightest stars
            d.line([x - 6, y, x + 6, y], fill=col, width=1)
            d.line([x, y - 6, x, y + 6], fill=col, width=1)
    return Image.alpha_composite(base_img.convert("RGBA"), ov)


# ---------------------------------------------------------------- nebula
def make_nebula(top, bottom, blobs):
    """Soft nebula sky: vertical gradient + coloured gaussian blobs.

    Rendered at half resolution and upscaled per frame (cheap, smooth).
    blobs: list of (cx, cy, sigma, colour, amp) in 0..1 coords.
    """
    sw, sh = W + 40, H + 40
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float64)
    yn = yy / sh
    img = np.zeros((sh, sw, 3), dtype=np.float64)
    for c in range(3):
        img[:, :, c] = lerp(top[c], bottom[c], yn)
    for (cx, cy, sig, col, amp) in blobs:
        g = np.exp(-(((xx / sw - cx) ** 2 + (yy / sh - cy) ** 2) / (2 * sig ** 2)))
        for c in range(3):
            img[:, :, c] += g * col[c] * amp
    img = np.clip(img, 0, 255)
    # gentle large-scale mottling so the sky is never flat
    mott = rng.uniform(0.92, 1.08, (sh // 16 + 1, sw // 16 + 1))
    mott = np.array(Image.fromarray(
        ((mott - 0.92) / 0.16 * 255).astype(np.uint8)).resize(
        (sw, sh), Image.BILINEAR), dtype=np.float64) / 255.0 * 0.16 + 0.92
    img *= mott[:, :, None]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")


def nebula_frame(neb, t, drift_x=6.0, drift_y=4.0):
    """Crop a slowly drifting window out of the oversized nebula canvas."""
    dx = int(20 + drift_x * math.sin(t * 0.11))
    dy = int(20 + drift_y * math.cos(t * 0.09))
    return neb.crop((dx, dy, dx + W, dy + H))


# ---------------------------------------------------------------- glow helper
def glow_layer(draw_fn, blur=18, scale=0.5):
    """Run draw_fn on a half-size RGBA layer, blur it, upscale: cheap glow."""
    lw, lh = int(W * scale), int(H * scale)
    layer = Image.new("RGBA", (lw, lh), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    draw_fn(d, lw, lh, scale)
    layer = layer.filter(ImageFilter.GaussianBlur(blur * scale))
    return layer.resize((W, H), Image.BILINEAR)


def composite(base, layer):
    return Image.alpha_composite(base.convert("RGBA"), layer)


# ---------------------------------------------------------------- chrome geometry
def project_3d(pts, ang_x, ang_y, scale, cx, cy):
    """Rotate 3D points and project to 2D."""
    cxr, syr = math.cos(ang_x), math.sin(ang_x)
    cyr, syr2 = math.cos(ang_y), math.sin(ang_y)
    out = []
    for (x, y, z) in pts:
        y1 = y * cxr - z * syr
        z1 = y * syr + z * cxr
        x2 = x * cyr + z1 * syr2
        z2 = -x * syr2 + z1 * cyr
        persp = 1.0 / (1.0 + z2 * 0.35)
        out.append((cx + x2 * scale * persp, cy + y1 * scale * persp))
    return out


TETRA = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
TETRA_EDGES = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]


def draw_wireframe(base, t, cx, cy, scale, kind="tetra"):
    """Rotating chrome wireframe (tetrahedron or cube) with glow."""
    if kind == "tetra":
        verts, edges = TETRA, TETRA_EDGES
    else:
        verts = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        edges = [(0, 1), (0, 2), (0, 4), (1, 3), (1, 5), (2, 3),
                 (2, 6), (3, 7), (4, 5), (4, 6), (5, 7), (6, 7)]
    pts = project_3d(verts, t * 0.45, t * 0.7, scale, cx, cy)

    def _draw(d, lw, lh, s):
        p2 = [(x * s, y * s) for (x, y) in pts]
        for i, (a, b) in enumerate(edges):
            col = [(0, 255, 240), (255, 80, 220), (160, 140, 255)][i % 3]
            d.line([p2[a], p2[b]], fill=col + (220,), width=max(2, int(5 * s)))

    glow = glow_layer(_draw, blur=14)
    base = composite(base, glow)
    d = ImageDraw.Draw(base)
    for i, (a, b) in enumerate(edges):
        col = [(0, 255, 240), (255, 80, 220), (160, 140, 255)][i % 3]
        d.line([pts[a], pts[b]], fill=col + (255,), width=3)
    for (x, y) in pts:
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(255, 255, 255, 230))
    return base


# ---------------------------------------------------------------- the traveller
def draw_traveller(base, cx, feet_y, height, t, walk=0.0, staff=False,
                   closeup=False, rim=(0, 255, 240)):
    """Original hooded-traveller silhouette. Same cloak, hood and glowing
    eyes in every shot so the character is recognisable from first to last.
    walk: 0..1 gait phase (0 = standing). staff: holds a glowing staff."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    h = float(height)
    sway = math.sin(t * 1.1) * h * 0.006
    bob = abs(math.sin(walk * math.pi)) * h * 0.02 if walk else 0.0
    cx += sway
    feet_y -= bob
    shoulder_y = feet_y - 0.80 * h
    head_cy = feet_y - 0.88 * h
    hem_y = feet_y
    # cloak: shoulders flaring to a wavy hem
    hem_wave = [math.sin(walk * math.pi * 2 + k * 1.7) * h * 0.012
                for k in range(5)]
    cloak = [
        (cx - 0.15 * h, shoulder_y),
        (cx + 0.15 * h, shoulder_y),
        (cx + 0.24 * h, feet_y - 0.35 * h),
        (cx + 0.30 * h + hem_wave[4], hem_y),
        (cx + 0.15 * h + hem_wave[3], hem_y - 0.02 * h),
        (cx + hem_wave[2], hem_y + 0.01 * h),
        (cx - 0.15 * h + hem_wave[1], hem_y - 0.02 * h),
        (cx - 0.30 * h + hem_wave[0], hem_y),
        (cx - 0.24 * h, feet_y - 0.35 * h),
    ]
    # rim light: same shape, slightly offset toward the light
    rim_poly = [(x + 3, y - 2) for (x, y) in cloak]
    d.polygon(rim_poly, fill=rim + (255,))
    d.polygon(cloak, fill=(8, 8, 22, 255))
    # hood: rounded cowl with a small pointed peak
    hood_box = [cx - 0.14 * h, head_cy - 0.20 * h,
                cx + 0.14 * h, head_cy + 0.10 * h]
    d.ellipse([hood_box[0] + 2, hood_box[1] - 2,
               hood_box[2] + 2, hood_box[3] - 2], fill=rim + (255,))
    d.ellipse(hood_box, fill=(10, 10, 26, 255))
    peak = [(cx - 0.05 * h, head_cy - 0.15 * h),
            (cx + 0.05 * h, head_cy - 0.15 * h),
            (cx, head_cy - 0.27 * h)]
    d.polygon([(x + 2, y - 2) for (x, y) in peak], fill=rim + (255,))
    d.polygon(peak, fill=(10, 10, 26, 255))
    # face shadow + glowing eyes (+ forehead sigil on closeup)
    d.ellipse([cx - 0.085 * h, head_cy - 0.09 * h,
               cx + 0.085 * h, head_cy + 0.08 * h], fill=(2, 2, 8, 255))
    eye_y = head_cy - 0.015 * h
    for sgn in (-1, 1):
        ex = cx + sgn * 0.032 * h
        d.ellipse([ex - 0.011 * h, eye_y - 0.007 * h,
                   ex + 0.011 * h, eye_y + 0.007 * h],
                  fill=(180, 255, 245, 255))
    if closeup:
        # small glowing sigil on the forehead
        sy = head_cy - 0.055 * h
        d.ellipse([cx - 0.012 * h, sy - 0.012 * h,
                   cx + 0.012 * h, sy + 0.012 * h],
                  outline=(255, 220, 130, 255), width=2)
        d.line([cx, sy - 0.02 * h, cx, sy + 0.02 * h],
               fill=(255, 220, 130, 255), width=2)
    if staff:
        sx = cx + 0.30 * h
        d.line([sx, feet_y - 1.15 * h, sx, feet_y], fill=(40, 40, 70, 255),
               width=max(3, int(h * 0.012)))
        orb_y = feet_y - 1.18 * h
        d.ellipse([sx - 0.05 * h, orb_y - 0.05 * h,
                   sx + 0.05 * h, orb_y + 0.05 * h],
                  fill=(255, 240, 180, 255))
    base = composite(base, ov)
    if staff:
        # glow around the staff orb
        def _orb(dd, lw, lh, s):
            dd.ellipse([(sx - 0.12 * h) * s, (orb_y - 0.12 * h) * s,
                        (sx + 0.12 * h) * s, (orb_y + 0.12 * h) * s],
                       fill=(255, 220, 140, 160))
        base = composite(base, glow_layer(_orb, blur=16))
    return base


# ---------------------------------------------------------------- shot helpers
def vignette(base, strength=90):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    dx = (xx / W - 0.5) * 2
    dy = (yy / H - 0.5) * 2
    r = np.sqrt(dx ** 2 + dy ** 2)
    mask = np.clip(1.0 - strength / 255.0 * np.clip(r - 0.55, 0, 1) ** 2 * 3,
                   0, 1)
    arr = np.array(base.convert("RGB"), dtype=np.float64)
    arr *= mask[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def perspective_grid(base, horizon_y, t, col=(255, 80, 200), alpha=170):
    """Retro synthwave floor grid receding to a horizon."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    vx, vy = W / 2, horizon_y
    for k in range(-8, 9):
        x_bottom = vx + k * W * 0.22
        d.line([vx, vy, x_bottom, H], fill=col + (alpha,), width=2)
    # horizontal lines: exponential spacing, scrolling toward viewer
    phase = (t * 0.55) % 1.0
    for i in range(14):
        f = (i + phase) / 14.0
        y = vy + (H - vy) * f * f
        a = int(alpha * f)
        d.line([0, y, W, y], fill=col + (a,), width=2)
    return composite(base, ov)


def draw_sun(base, cx, cy, r, t):
    """Striped synthwave sun: gradient disc with widening slits."""
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    n = 60
    for i in range(n):
        f = i / n
        col = mix((255, 214, 90), (255, 60, 140), f)
        y0 = cy - r + 2 * r * f
        y1 = cy - r + 2 * r * (i + 1) / n
        d.rectangle([cx - r, y0, cx + r, y1], fill=col + (255,))
    # horizontal slits, thicker toward the bottom
    for k in range(7):
        f = 0.45 + k * 0.075
        y = cy - r + 2 * r * f
        thick = 2 + k * 3
        d.rectangle([cx - r - 4, y, cx + r + 4, y + thick],
                    fill=(0, 0, 0, 0))
        d.rectangle([cx - r - 4, y, cx + r + 4, y + thick],
                    fill=(5, 5, 20, 255))
    # clip to a disc
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    sun = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sun.paste(ov, (0, 0), mask)
    base = composite(base, sun)

    def _glow(dd, lw, lh, s):
        dd.ellipse([(cx - r * 1.25) * s, (cy - r * 1.25) * s,
                    (cx + r * 1.25) * s, (cy + r * 1.25) * s],
                   fill=(255, 120, 120, 110))
    return composite(base, glow_layer(_glow, blur=22))


def draw_sigil(base, cx, cy, r, t):
    """Rotating glowing sigil: concentric rings, rune ticks, inner star."""
    def _rings(dd, lw, lh, s):
        for rr, a in ((1.00, 200), (0.82, 150), (0.55, 170)):
            dd.ellipse([(cx - r * rr) * s, (cy - r * rr) * s,
                        (cx + r * rr) * s, (cy + r * rr) * s],
                       outline=(255, 215, 130, a), width=max(2, int(6 * s)))
        # rune ticks rotating slowly around the outer ring
        for k in range(24):
            ang = t * 0.25 + k * math.pi / 12
            x0 = cx + math.cos(ang) * r * 0.88
            y0 = cy + math.sin(ang) * r * 0.88
            x1 = cx + math.cos(ang) * r * (1.02 if k % 3 == 0 else 0.96)
            y1 = cy + math.sin(ang) * r * (1.02 if k % 3 == 0 else 0.96)
            dd.line([x0 * s, y0 * s, x1 * s, y1 * s],
                    fill=(255, 215, 130, 210), width=max(2, int(4 * s)))
        # five-pointed star, counter-rotating
        pts = []
        for k in range(10):
            ang = -t * 0.15 + k * math.pi / 5 - math.pi / 2
            rr = r * 0.55 if k % 2 == 0 else r * 0.23
            pts.append(((cx + math.cos(ang) * rr) * s,
                        (cy + math.sin(ang) * rr) * s))
        dd.line(pts + [pts[0]], fill=(140, 255, 240, 220),
                width=max(2, int(4 * s)), joint="curve")
    base = composite(base, glow_layer(_rings, blur=12))
    d = ImageDraw.Draw(base)
    for rr, a in ((1.00, 255), (0.82, 220), (0.55, 240)):
        d.ellipse([cx - r * rr, cy - r * rr, cx + r * rr, cy + r * rr],
                  outline=(255, 215, 130, a), width=3)
    # crisp rune ticks + star on the main layer (glow alone washes out)
    for k in range(24):
        ang = t * 0.25 + k * math.pi / 12
        x0 = cx + math.cos(ang) * r * 0.88
        y0 = cy + math.sin(ang) * r * 0.88
        x1 = cx + math.cos(ang) * r * (1.02 if k % 3 == 0 else 0.96)
        y1 = cy + math.sin(ang) * r * (1.02 if k % 3 == 0 else 0.96)
        d.line([x0, y0, x1, y1], fill=(255, 215, 130, 230), width=3)
    pts = []
    for k in range(10):
        ang = -t * 0.15 + k * math.pi / 5 - math.pi / 2
        rr = r * 0.55 if k % 2 == 0 else r * 0.23
        pts.append((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr))
    d.line(pts + [pts[0]], fill=(140, 255, 240, 255), width=3, joint="curve")
    d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(255, 240, 200, 255))
    return base


def draw_title(base, t):
    """Title card fading in over shot 1, gone before the shot ends."""
    a_in = clamp01(t / 1.5)
    a_out = clamp01((6.8 - t) / 1.2)
    a = int(255 * min(a_in, a_out))
    if a <= 0:
        return base
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f_big = ImageFont.truetype(FONT_BOLD, 92)
    f_small = ImageFont.truetype(FONT, 34)
    f_tiny = ImageFont.truetype(FONT, 26)
    for text, font, y, col in (
            ("ASTRAL AGE", f_big, 430, (210, 245, 255)),
            ("E P I S O D E   O N E", f_small, 560, (255, 220, 150)),
            ("one minute of star magic", f_tiny, 1120, (200, 220, 255))):
        bb = d.textbbox((0, 0), text, font=font)
        tw = bb[2] - bb[0]
        d.text(((W - tw) / 2, y), text, font=font, fill=col + (a,))
    # soft glow behind the big title
    glow = ov.filter(ImageFilter.GaussianBlur(6))
    base = composite(base, glow)
    return composite(base, ov)


# ---------------------------------------------------------------- nebulas per shot
NEBULAS = [
    make_nebula(hex2rgb("#0b1035"), hex2rgb("#1c1048"), [
        (0.25, 0.30, 0.22, (150, 60, 180), 0.85),
        (0.75, 0.22, 0.20, (40, 160, 190), 0.75),
        (0.55, 0.65, 0.26, (190, 70, 120), 0.55),
        (0.15, 0.75, 0.18, (60, 90, 220), 0.6)]),
    make_nebula(hex2rgb("#05081f"), hex2rgb("#241040"), [
        (0.7, 0.3, 0.24, (120, 50, 200), 0.8),
        (0.2, 0.6, 0.22, (30, 140, 180), 0.7),
        (0.5, 0.15, 0.18, (200, 80, 160), 0.5)]),
    make_nebula(hex2rgb("#0a0618"), hex2rgb("#1e0f3a"), [
        (0.5, 0.45, 0.28, (150, 110, 60), 0.6),
        (0.2, 0.25, 0.2, (90, 60, 190), 0.7),
        (0.8, 0.7, 0.2, (40, 150, 170), 0.55)]),
    make_nebula(hex2rgb("#060a26"), hex2rgb("#141a4a"), [
        (0.3, 0.3, 0.24, (70, 90, 220), 0.8),
        (0.75, 0.55, 0.22, (160, 60, 150), 0.6),
        (0.5, 0.8, 0.2, (40, 170, 190), 0.5)]),
    make_nebula(hex2rgb("#080614"), hex2rgb("#241238"), [
        (0.5, 0.4, 0.3, (140, 70, 190), 0.7),
        (0.15, 0.7, 0.2, (50, 160, 180), 0.55),
        (0.85, 0.2, 0.18, (190, 90, 130), 0.5)]),
    make_nebula(hex2rgb("#160a33"), hex2rgb("#3a1040"), [
        (0.5, 0.25, 0.26, (220, 90, 120), 0.7),
        (0.2, 0.6, 0.2, (90, 60, 200), 0.6),
        (0.8, 0.65, 0.2, (230, 140, 70), 0.45)]),
    make_nebula(hex2rgb("#05081f"), hex2rgb("#1a1445"), [
        (0.5, 0.35, 0.3, (160, 130, 60), 0.55),
        (0.2, 0.6, 0.22, (60, 120, 220), 0.7),
        (0.8, 0.25, 0.2, (40, 170, 190), 0.6)]),
    make_nebula(hex2rgb("#0a1030"), hex2rgb("#0d2a33"), [
        (0.3, 0.3, 0.26, (50, 180, 150), 0.7),
        (0.7, 0.2, 0.22, (90, 80, 220), 0.75),
        (0.55, 0.6, 0.24, (60, 200, 170), 0.55),
        (0.2, 0.75, 0.18, (150, 90, 200), 0.5)]),
]


# ---------------------------------------------------------------- the 8 shots
def shot0(t, lt):
    """Opening: ringed planet, nebula, the traveller arrives; title card."""
    img = nebula_frame(NEBULAS[0], t)
    img = draw_stars(img, t)
    # ringed planet, upper right
    px, py, pr = int(W * 0.68), int(H * 0.24), 150
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for i in range(40, 0, -1):
        f = i / 40
        col = mix((230, 200, 255), (120, 90, 190), f)
        d.ellipse([px - pr * f, py - pr * f, px + pr * f, py + pr * f],
                  fill=col + (255,))
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([px - pr * 1.9, py - pr * 0.42, px + pr * 1.9, py + pr * 0.42],
               outline=(200, 230, 255, 220), width=10)
    ring = ring.rotate(-18, center=(px, py), resample=Image.BILINEAR)
    img = composite(img, ov)
    img = composite(img, ring)
    img = draw_traveller(img, W * 0.5, H * 0.86, 430, t)
    img = draw_title(img, lt)
    return img


def shot1(t, lt):
    """Chrome tetrahedron turning above a synthwave grid."""
    img = nebula_frame(NEBULAS[1], t)
    img = draw_stars(img, t, density=0.8)
    img = perspective_grid(img, int(H * 0.62), t, col=(255, 80, 200))
    img = draw_wireframe(img, t, W * 0.5, H * 0.36, 150, kind="tetra")
    # small traveller watching from the grid horizon
    img = draw_traveller(img, W * 0.5, H * 0.66, 130, t)
    return img


def shot2(t, lt):
    """The sigil: rotating golden rings and a star, traveller below."""
    img = nebula_frame(NEBULAS[2], t)
    img = draw_stars(img, t, density=0.9)
    img = draw_sigil(img, W * 0.5, H * 0.38, 210, t)
    img = draw_traveller(img, W * 0.5, H * 0.88, 260, t)
    return img


def shot3(t, lt):
    """Walking the chrome corridor: monoliths slide past."""
    img = nebula_frame(NEBULAS[3], t)
    img = draw_stars(img, t, density=0.7)
    phase = (lt * 0.45) % 1.0
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for k in range(4):
        f = (k + phase) / 4.0  # 0 far .. 1 near
        depth = f * f
        mw = 40 + 150 * depth
        mh = 260 + 620 * depth
        side = -1 if k % 2 == 0 else 1
        cxm = W / 2 + side * (W * 0.42 * (0.35 + depth))
        top_y = H * 0.30 - 120 * depth
        col = mix((90, 110, 160), (210, 225, 255), depth)
        d.polygon([(cxm - mw / 2, top_y), (cxm + mw / 2, top_y),
                   (cxm + mw / 2 + 14, top_y + mh),
                   (cxm - mw / 2 - 14, top_y + mh)], fill=col + (255,))
        d.line([cxm - mw / 2, top_y, cxm - mw / 2 - 14, top_y + mh],
               fill=(0, 255, 240, 200), width=2)
    img = composite(img, ov)
    img = draw_traveller(img, W * 0.5, H * 0.90, 330, t,
                         walk=(lt / SHOT_LEN))
    return img


def shot4(t, lt):
    """Close-up: the hood, the glowing eyes, the forehead sigil."""
    img = nebula_frame(NEBULAS[4], t)
    img = draw_stars(img, t, density=0.6)
    # soft bokeh orbs drifting behind the face
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for k in range(7):
        bx = (k * 137 + 90 + t * (6 + k * 2)) % (W + 120) - 60
        by = 180 + (k * 173) % 700
        br = 26 + (k % 3) * 18
        col = [(255, 120, 200), (120, 220, 255), (255, 210, 130)][k % 3]
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=col + (60,))
    img = composite(img, ov.filter(ImageFilter.GaussianBlur(10)))
    img = draw_traveller(img, W * 0.5, H * 1.02, 980, t, closeup=True,
                         rim=(255, 210, 130))
    return img


def shot5(t, lt):
    """Synthwave sun setting over the grid; chrome pyramid below it."""
    img = nebula_frame(NEBULAS[5], t)
    img = draw_stars(img, t, density=0.7)
    img = draw_sun(img, W * 0.5, int(H * 0.40), 210, t)
    img = perspective_grid(img, int(H * 0.68), t, col=(0, 220, 255))
    img = draw_wireframe(img, t, W * 0.5, H * 0.60, 110, kind="cube")
    return img


def shot6(t, lt):
    """The traveller raises the staff; light bursts into a constellation."""
    img = nebula_frame(NEBULAS[6], t)
    img = draw_stars(img, t)
    burst = clamp01((lt - 2.0) / 2.5)  # constellation ignites mid-shot
    cx, cy = W * 0.5, H * 0.34
    # constellation points, appearing one by one
    pts = [(0.22, 0.16), (0.38, 0.10), (0.55, 0.18), (0.72, 0.12),
           (0.82, 0.26), (0.62, 0.32), (0.42, 0.28), (0.30, 0.36)]
    if burst > 0:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        shown = int(burst * len(pts)) + 1
        pp = [(x * W, y * H) for (x, y) in pts[:shown]]
        for a, b in zip(pp, pp[1:]):
            d.line([a, b], fill=(255, 240, 180, 220), width=3)
        for (x, y) in pp:
            d.ellipse([x - 7, y - 7, x + 7, y + 7],
                      fill=(255, 250, 220, 255))
        img = composite(img, ov)
        img = composite(img, glow_layer(
            lambda dd, lw, lh, s: dd.ellipse(
                [(cx - 260) * s, (cy - 260) * s, (cx + 260) * s,
                 (cy + 260) * s], fill=(255, 230, 160, int(120 * burst))),
            blur=26))
    img = draw_traveller(img, W * 0.5, H * 0.88, 400, t, staff=True)
    return img


def shot7(t, lt):
    """Finale: the traveller on a cliff edge under the aurora — bookend."""
    img = nebula_frame(NEBULAS[7], t)
    img = draw_stars(img, t)
    # aurora bands: wavy translucent ribbons
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for band, col, base_y, amp in (
            ((60, 220, 170), 0.22, 300, 46),
            ((90, 160, 255), 0.16, 420, 60),
            ((190, 120, 255), 0.12, 520, 40)):
        pts = []
        for x in range(0, W + 20, 20):
            y = base_y + amp * math.sin(x / 170.0 + t * 0.35 + band[0])
            pts.append((x, y))
        pts += [(W, base_y + 130), (0, base_y + 130)]
        d.polygon(pts, fill=band + (int(255 * col),))
    img = composite(img, ov.filter(ImageFilter.GaussianBlur(14)))
    # cliff
    d2 = ImageDraw.Draw(img)
    d2.polygon([(0, H), (0, H * 0.86), (W * 0.42, H * 0.82),
                (W * 0.75, H * 0.88), (W, H * 0.84), (W, H)],
               fill=(6, 8, 18, 255))
    img = draw_traveller(img, W * 0.46, H * 0.845, 360, t)
    return img


SHOTS = [shot0, shot1, shot2, shot3, shot4, shot5, shot6, shot7]


def render_frame(idx):
    """Render one frame (with a short crossfade at shot boundaries)."""
    t = idx / FPS
    s = min(7, int(t / SHOT_LEN))
    lt = t - s * SHOT_LEN
    img = SHOTS[s](t, lt)
    fade = 0.45  # seconds of crossfade at each cut
    if s > 0 and lt < fade:
        prev = SHOTS[s - 1](t - fade, SHOT_LEN - fade + lt)
        a = lt / fade
        img = Image.blend(prev.convert("RGB"), img.convert("RGB"), a)
    return vignette(img.convert("RGB"))


# ---------------------------------------------------------------- audio
def synth_audio(path):
    """Original synth-pad score: slow chord pads + pentatonic plucks.
    Chords (15 s each): Am9 – Fmaj7 – Cmaj7 – G6. All sine-based, no samples."""
    sr = 44100
    n = sr * DUR
    tt = np.arange(n, dtype=np.float64) / sr
    out = np.zeros(n, dtype=np.float64)
    chords = [
        [110.00, 130.81, 164.81, 246.94],   # A2 C3 E3 B3  (Am9)
        [87.31, 110.00, 130.81, 164.81],   # F2 A2 C3 E3  (Fmaj7)
        [130.81, 164.81, 196.00, 246.94],  # C3 E3 G3 B3  (Cmaj7)
        [98.00, 123.47, 146.83, 164.81],   # G2 B2 D3 E3  (G6)
    ]
    for ci, freqs in enumerate(chords):
        seg = slice(ci * 15 * sr, (ci + 1) * 15 * sr)
        seg_t = tt[seg] - ci * 15
        env = np.minimum(1.0, seg_t / 3.0) * np.minimum(
            1.0, (15 - seg_t) / 3.0)
        pad = np.zeros_like(seg_t)
        for f in freqs:
            for mult, amp in ((1.0, 0.20), (2.0, 0.06), (3.0, 0.02)):
                pad += amp * np.sin(2 * np.pi * f * mult * seg_t
                                    + 0.3 * np.sin(2 * np.pi * 0.07 * seg_t))
        # slow beating between two detuned copies
        pad *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.11 * seg_t)
        out[seg] += pad * env
    # pentatonic plucks, one every 0.75 s, wandering up and down
    penta = [220.00, 261.63, 293.66, 329.63, 392.00, 440.00, 523.25]
    notes = [0, 2, 4, 3, 5, 4, 6, 5, 3, 2, 4, 6, 5, 3, 1, 2]
    for k, deg in enumerate(notes * 5):
        start = int((k * 0.75 + 0.4) * sr)
        if start >= n:
            break
        ln = int(0.7 * sr)
        nt = np.arange(ln) / sr
        f = penta[deg % len(penta)]
        pluck = (np.sin(2 * np.pi * f * nt)
                 + 0.4 * np.sin(2 * np.pi * f * 2 * nt)) \
            * np.exp(-nt * 5.0)
        avail = min(ln, n - start)
        out[start:start + avail] += pluck[:avail] * 0.16
    # gentle shimmer: very quiet high sine with slow tremolo
    out += 0.015 * np.sin(2 * np.pi * 3520 * tt) \
        * (0.5 + 0.5 * np.sin(2 * np.pi * 0.05 * tt))
    # master: fade in/out, normalise to -3 dB
    fade = np.minimum(1.0, np.arange(n) / sr) \
        * np.minimum(1.0, (n - np.arange(n)) / sr)
    out *= fade
    peak = np.max(np.abs(out))
    out = out / peak * 0.7
    stereo = np.stack([out, out * 0.94], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print("wrote", path)


# ---------------------------------------------------------------- main
def main():
    os.makedirs(FRAMES_DIR, exist_ok=True)
    for i in range(NFRAMES):
        img = render_frame(i)
        img.save(os.path.join(FRAMES_DIR, "frame_%04d.png" % i))
        if i % 240 == 0:
            print("frame %d/%d" % (i, NFRAMES), flush=True)
    synth_audio("audio.wav")
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-framerate", str(FPS), "-i",
        os.path.join(FRAMES_DIR, "frame_%04d.png"),
        "-i", "audio.wav",
        "-vf", "scale=1080:1920:flags=lanczos",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart",
        "-shortest", "video.mp4",
    ]
    subprocess.run(cmd, check=True)
    print("wrote video.mp4")


if __name__ == "__main__":
    main()
