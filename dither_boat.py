#!/usr/bin/env python3
"""Dither boat, terminal edition.

A rowboat with a gull on its stern sits in still water; rings spread from the hull.
Everything is dithered into dot glyphs ( · • ● and full cells) between a few palette
tones, with an 8x8 ordered (Bayer) threshold anchored to surface coordinates: the
water's pattern is fixed to the water and the boat's pattern travels with the boat.

Pure standard library, 24-bit ANSI colour.

Keys:  P next palette (day -> sunset -> night)   Space pause   R restart   Q quit

  python3 dither_boat.py                 live, fills the terminal
  python3 dither_boat.py --at 12         print one frame at t = 12 s and exit
  python3 dither_boat.py --at 12 --palette night --size 120x40
  python3 dither_boat.py --bench 5 --size 120x40   time frames (output discarded)
"""

import argparse
import math
import os
import select
import shutil
import signal
import sys
import time

# ---------------------------------------------------------------------------
# palettes (same values as the web version)
# ---------------------------------------------------------------------------
PALETTES = [
    dict(name='day',
         deep='#052e21', base='#145f45', sky='#5f9a78', crest='#e4ecc0', glare='#f6f0b8',
         glare_dir=(-0.6, 0.45, -0.75), glare_amt=0.6, glare_pow=5.0, glitter=0.0,
         light_dir=(-0.55, 0.8, 0.35), light_col='#fff4dc', amb_sky='#a9cbb8', amb_ground='#3d7360',
         rim='#ffffff', rim_amt=0.12, spec=0.35, interior=0.5, refl_amt=0.85,
         stars=0.0, crest_amt=0.9, cam_dist=6.4, cam_elev=38, ink=0.45),
    dict(name='sunset',
         deep='#1a1705', base='#4a3d12', sky='#94722c', crest='#d6d896', glare='#ffd27a',
         glare_dir=(0.1, 0.3, -1.0), glare_amt=0.45, glare_pow=7.0, glitter=0.35,
         light_dir=(0.25, 0.28, -1.0), light_col='#e08a34', amb_sky='#22170a', amb_ground='#0c0802',
         rim='#ff8c26', rim_amt=1.2, spec=0.8, interior=0.45, refl_amt=0.6,
         stars=0.0, crest_amt=0.8, cam_dist=7.4, cam_elev=35, ink=0.4),
    dict(name='night',
         deep='#010208', base='#060c22', sky='#0e1a3c', crest='#3e5ea8', glare='#c8d6ff',
         glare_dir=(0.0, 0.3, -1.0), glare_amt=0.08, glare_pow=8.0, glitter=1.3,
         light_dir=(0.05, 0.32, -1.0), light_col='#5a6ea8', amb_sky='#05080f', amb_ground='#010204',
         rim='#9db8ff', rim_amt=0.2, spec=0.4, interior=0.35, refl_amt=0.35,
         stars=1.0, crest_amt=0.75, cam_dist=9.4, cam_elev=31, ink=0.3),
]

BOAT_LEN, BOAT_BEAM = 3.2, 0.62
BOAT_POS = (-0.35, 0.0, 0.25)
BOAT_YAW = 1.22
CAM_TARGET = (-0.1, 0.1, 0.25)
CAM_FOV = 32.0
TERM_ZOOM = 0.8           # terminal cells are coarse, so frame the boat a little tighter than the web
RING_SPEED, RING_LEN, RING_DECAY, RING_LEAD = 0.36, 1.05, 6.5, 9.0
BOB_OMEGA = 1.1            # rad/s
BOB_PHASES = 12
BOB_SAMPLES = 1.5          # bob amplitude in raster samples (4 samples per cell row)
LEVELS = 4                 # palette tones the dither steps between
SUB_X, SUB_Y = 2, 4        # raster samples per cell (cells are 1:2, so samples are square)
DISSOLVE = 0.9             # seconds for the dither dissolve between palettes
COLORS = {
    'hull': '#dfe5dc', 'floor': '#7d8a80', 'rail': '#f2f2ea', 'seat': '#b9c2b6',
    'gull_body': '#f4f4ef', 'gull_wing': '#8f979e', 'gull_tip': '#1d1f22', 'gull_beak': '#e7b92f',
}
HUD_FG = (201, 210, 196)
HUD_BG = (6, 10, 12)
SLIDER_FG = (232, 226, 200)

# glyph ramp: (glyph, approximate fraction of the cell it lights); index 4 = whole cell
GLYPHS = [' ', '·', '•', '●', ' ']
COVER = [0.0, 0.1, 0.28, 0.55, 1.0]


# ---------------------------------------------------------------------------
# small maths
# ---------------------------------------------------------------------------
def hexrgb(h):
    h = h.lstrip('#')
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def clamp(x, a, b):
    return a if x < a else b if x > b else x


def smooth(a, b, x):
    t = clamp((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def lerp(a, b, t):
    return a + (b - a) * t


def norm(v):
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / n, v[1] / n, v[2] / n)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def hash12(x, y):
    """Deterministic 0..1 hash of a 2D lattice point."""
    h = (int(x) * 374761393 + int(y) * 668265263) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFF) / float(0x1000000)


def vnoise(x, y):
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = hash12(ix, iy), hash12(ix + 1, iy)
    c, d = hash12(ix, iy + 1), hash12(ix + 1, iy + 1)
    return lerp(lerp(a, b, ux), lerp(c, d, ux), uy)


def bayer8():
    m = [[0]]
    for _ in range(3):
        n = len(m)
        out = [[0] * (2 * n) for _ in range(2 * n)]
        for y in range(n):
            for x in range(n):
                v = 4 * m[y][x]
                out[y][x] = v
                out[y][x + n] = v + 2
                out[y + n][x] = v + 3
                out[y + n][x + n] = v + 1
        m = out
    return [m[y][x] for y in range(8) for x in range(8)]


BAYER = bayer8()   # ranks 0..63, row-major


def glyph_table():
    """GT[f64][rank] -> glyph index, ordered dither between neighbouring coverages."""
    table = []
    for fi in range(64):
        f = (fi + 0.5) / 64.0
        row = []
        for r in range(64):
            t = (r + 0.5) / 64.0
            k = 0
            while k < 3 and f >= COVER[k + 1]:
                k += 1
            frac = (f - COVER[k]) / (COVER[k + 1] - COVER[k])
            row.append(k + 1 if t < frac else k)
        table.append(row)
    return table


GT = glyph_table()


def sgr(fg, bg):
    return '\x1b[38;2;%d;%d;%dm\x1b[48;2;%d;%d;%dm' % (fg + bg)


def to255(c):
    return (int(clamp(c[0], 0, 1) * 255 + 0.5), int(clamp(c[1], 0, 1) * 255 + 0.5), int(clamp(c[2], 0, 1) * 255 + 0.5))


# ---------------------------------------------------------------------------
# boat geometry (local frame: +z bow, +x starboard, +y up, waterline y = 0)
# ---------------------------------------------------------------------------
def half_beam(u):
    return BOAT_BEAM * (0.76 + 0.24 * smooth(0, 0.4, u)) * (1 - max(0.0, (u - 0.4) / 0.6) ** 1.9)


def sheer(u):
    return 0.3 + 0.2 * u ** 4 + 0.06 * (1 - u) ** 3


def keel(u):
    return lerp(-0.13, -0.2, smooth(0, 0.3, u)) + 0.7 * smooth(0.78, 1, u) ** 1.6


def hull_z(u):
    return (u - 0.5) * BOAT_LEN


def hull_point(u, v, side):
    th = v * math.pi / 2
    k, sh = keel(u), sheer(u)
    return (side * half_beam(u) * math.sin(th) ** 0.85, k + (sh - k) * (1 - math.cos(th)), hull_z(u))


def section_half(u, y):
    k, sh = keel(u), sheer(u)
    if y <= k:
        return 0.0
    th = math.acos(clamp(1 - (y - k) / (sh - k), -1, 1))
    return half_beam(u) * math.sin(th) ** 0.85


def ellipsoid(tris, c, r, mat, rot_x=0.0, seg=10, rings=7):
    cx, cy, cz = c
    co, si = math.cos(rot_x), math.sin(rot_x)

    def p(i, j):
        th = math.pi * j / rings
        ph = 2 * math.pi * i / seg
        x, y, z = r[0] * math.sin(th) * math.cos(ph), r[1] * math.cos(th), r[2] * math.sin(th) * math.sin(ph)
        y, z = y * co - z * si, y * si + z * co
        return (cx + x, cy + y, cz + z)
    for j in range(rings):
        for i in range(seg):
            a, b, c2, d = p(i, j), p(i + 1, j), p(i, j + 1), p(i + 1, j + 1)
            tris.append((a, b, c2, mat))
            tris.append((b, d, c2, mat))


def cone(tris, base_c, tip, radius, mat, seg=8):
    axis = norm(sub(tip, base_c))
    ref = (0, 1, 0) if abs(axis[1]) < 0.9 else (1, 0, 0)
    e1 = norm(cross(axis, ref))
    e2 = cross(axis, e1)
    ring = [tuple(base_c[k] + radius * (math.cos(2 * math.pi * i / seg) * e1[k] + math.sin(2 * math.pi * i / seg) * e2[k]) for k in range(3)) for i in range(seg)]
    for i in range(seg):
        tris.append((ring[i], ring[(i + 1) % seg], tip, mat))
        tris.append((ring[i], ring[(i + 1) % seg], base_c, mat))


def oriented(a, b, c, outward):
    """Swap the winding if needed so the triangle's front face points along `outward`."""
    return (a, b, c) if dot(cross(sub(b, a), sub(c, a)), outward) >= 0 else (a, c, b)


def build_boat():
    """Triangles in boat-local space: (a, b, c, material). Hull triangles face outward."""
    tris = []
    NU, NV = 30, 8
    for side in (-1, 1):
        for i in range(NU):
            for j in range(NV):
                u0, u1, v0, v1 = i / NU, (i + 1) / NU, j / NV, (j + 1) / NV
                a, b = hull_point(u0, v0, side), hull_point(u1, v0, side)
                c, d = hull_point(u0, v1, side), hull_point(u1, v1, side)
                um = (u0 + u1) / 2
                ctr = hull_point(um, (v0 + v1) / 2, side)
                out = (ctr[0], ctr[1] - (keel(um) + sheer(um)) / 2, 0.0)
                if abs(out[0]) + abs(out[1]) < 1e-6:
                    out = (side, 0.0, 0.0)
                tris.append(oriented(a, b, c, out) + ('hull',))
                tris.append(oriented(b, d, c, out) + ('hull',))
    # transom
    k0, s0 = keel(0), sheer(0)
    centre = (0.0, (k0 + s0) / 2, hull_z(0))
    ring = [hull_point(0, j / NV, -1) for j in range(NV, -1, -1)] + [hull_point(0, j / NV, 1) for j in range(1, NV + 1)]
    for i in range(len(ring)):
        tris.append(oriented(centre, ring[i], ring[(i + 1) % len(ring)], (0.0, 0.0, -1.0)) + ('hull',))
    # floorboards just above the waterline so the water never shows inside
    fy = 0.07
    for i in range(24):
        u0, u1 = i / 24, (i + 1) / 24
        w0, w1 = section_half(u0, fy) * 0.97, section_half(u1, fy) * 0.97
        a, b = (-w0, fy, hull_z(u0)), (w0, fy, hull_z(u0))
        c, d = (-w1, fy, hull_z(u1)), (w1, fy, hull_z(u1))
        tris.append((a, b, c, 'floor'))
        tris.append((b, d, c, 'floor'))
    # gunwale: a flat ribbon on top of each side and across the stern
    for side in (-1, 1):
        for i in range(30):
            u0, u1 = i / 30, (i + 1) / 30
            o0, o1 = half_beam(u0), half_beam(u1)
            i0, i1 = max(o0 - 0.06, 0.0), max(o1 - 0.06, 0.0)
            y0, y1 = sheer(u0) + 0.03, sheer(u1) + 0.03
            a, b = (side * o0, y0, hull_z(u0)), (side * o1, y1, hull_z(u1))
            c, d = (side * i0, y0, hull_z(u0)), (side * i1, y1, hull_z(u1))
            tris.append((a, b, c, 'rail'))
            tris.append((b, d, c, 'rail'))
    w0, ys = half_beam(0), s0 + 0.03
    z0 = hull_z(0)
    tris.append(((-w0, ys, z0), (w0, ys, z0), (-w0, ys, z0 + 0.06), 'rail'))
    tris.append(((w0, ys, z0), (w0, ys, z0 + 0.06), (-w0, ys, z0 + 0.06), 'rail'))
    # thwarts (top faces and front edges)
    for u in (0.3, 0.62):
        y = sheer(u) - 0.09
        h = section_half(u, y)
        z = hull_z(u)
        a, b, c, d = (-h, y, z - 0.12), (h, y, z - 0.12), (-h, y, z + 0.12), (h, y, z + 0.12)
        tris.append((a, b, c, 'seat'))
        tris.append((b, d, c, 'seat'))
        for zz in (z - 0.12, z + 0.12):
            e, f, g, k = (-h, y, zz), (h, y, zz), (-h, y - 0.04, zz), (h, y - 0.04, zz)
            tris.append((e, f, g, 'seat'))
            tris.append((f, k, g, 'seat'))
    # gull on the stern rail, looking over the port quarter (same placement as the web version)
    g = []
    ellipsoid(g, (0, 0.17, 0), (0.07, 0.068, 0.15), 'gull_body')
    ellipsoid(g, (0, 0.27, 0.11), (0.052, 0.05, 0.058), 'gull_body', seg=8, rings=6)
    for s in (-1, 1):
        ellipsoid(g, (s * 0.055, 0.19, -0.035), (0.035, 0.04, 0.15), 'gull_wing', rot_x=-0.18, seg=8, rings=6)
    cone(g, (0, 0.2, -0.13), (0, 0.17, -0.26), 0.035, 'gull_tip')
    cone(g, (0, 0.262, 0.155), (0, 0.262, 0.225), 0.013, 'gull_beak', seg=6)
    sc, yaw = 1.6, -2.2
    gx, gy, gz = -0.18, sheer(0) + 0.03, hull_z(0) + 0.02
    cy_, sy_ = math.cos(yaw), math.sin(yaw)

    def gt(p):
        x, y, z = p[0] * sc, p[1] * sc, p[2] * sc
        return (x * cy_ + z * sy_ + gx, y + gy, -x * sy_ + z * cy_ + gz)
    for a, b, c, m in g:
        tris.append((gt(a), gt(b), gt(c), m))
    return tris


def boat_to_world(p, mirror=False):
    co, si = math.cos(BOAT_YAW), math.sin(BOAT_YAW)
    x, y, z = p
    wx, wz = x * co + z * si + BOAT_POS[0], -x * si + z * co + BOAT_POS[2]
    wy = y + BOAT_POS[1]
    return (wx, -wy if mirror else wy, wz)


def hull_dist(x, z):
    dx, dz = x - BOAT_POS[0], z - BOAT_POS[2]
    bx, bz = math.sin(BOAT_YAW), math.cos(BOAT_YAW)
    hl = BOAT_LEN / 2
    along = dx * bx + dz * bz
    t = clamp(along, -hl, hl)
    taper = 1.0 - 0.85 * (max(t / hl - 0.15, 0.0) / 0.85) ** 2 - 0.2 * max(-t / hl, 0.0)
    return math.hypot(dx - bx * t, dz - bz * t) - BOAT_BEAM * taper


# ---------------------------------------------------------------------------
# per-palette precompute
# ---------------------------------------------------------------------------
class Camera:
    def __init__(self, pal, cols, rows):
        aspect = cols / (2.0 * rows)                 # terminal cells are about 1:2
        fit = max(1.0, 1.25 / aspect)
        dist = pal['cam_dist'] * fit * TERM_ZOOM
        el = math.radians(pal['cam_elev'])
        tx, ty, tz = CAM_TARGET
        self.pos = (tx, ty + dist * math.sin(el), tz + dist * math.cos(el))
        self.fwd = norm(sub(CAM_TARGET, self.pos))
        self.right = norm(cross(self.fwd, (0, 1, 0)))
        self.up = cross(self.right, self.fwd)
        self.th = math.tan(math.radians(CAM_FOV) / 2)
        self.aspect = aspect

    def ray(self, xn, yn):
        sx, sy = xn * self.th * self.aspect, yn * self.th
        return norm(tuple(self.fwd[k] + self.right[k] * sx + self.up[k] * sy for k in range(3)))

    def project(self, p):
        d = sub(p, self.pos)
        z = dot(d, self.fwd)
        return dot(d, self.right) / (z * self.th * self.aspect), dot(d, self.up) / (z * self.th), z


def ramp(pal):
    """Water tone ramp: brightness b in 0..1 -> rgb."""
    stops = [(0.0, tuple(c * 0.55 for c in hexrgb(pal['deep']))), (0.22, hexrgb(pal['deep'])), (0.45, hexrgb(pal['base'])),
             (0.68, hexrgb(pal['sky'])), (0.86, hexrgb(pal['crest'])), (1.0, hexrgb(pal['glare']))]

    def at(b):
        for (a, ca), (bb, cb) in zip(stops, stops[1:]):
            if b <= bb:
                t = (b - a) / (bb - a)
                return tuple(lerp(ca[k], cb[k], t) for k in range(3))
        return stops[-1][1]
    return at


def shade(pal, mat, n, wpos, local_y, cam_pos, front):
    albedo = hexrgb(COLORS[mat])
    L = norm(pal['light_dir'])
    lc, sky, gnd, rim = hexrgb(pal['light_col']), hexrgb(pal['amb_sky']), hexrgb(pal['amb_ground']), hexrgb(pal['rim'])
    V = norm(sub(cam_pos, wpos))
    ndl = dot(n, L)
    h = 0.5 + 0.5 * n[1]
    c = [albedo[k] * (lerp(gnd[k], sky[k], h) + lc[k] * max(ndl, 0.0)) for k in range(3)]
    if not front:
        f = pal['interior'] * (0.55 + 0.45 * smooth(-0.05, 0.4, local_y))
        c = [x * f for x in c]
    rail = 1.0 if mat == 'rail' else 0.0
    fres = (1.0 - clamp(dot(n, V), 0.0, 1.0)) ** 4
    behind = clamp(0.5 - 0.5 * dot(V, L), 0.0, 1.0)
    H = norm(tuple(L[k] + V[k] for k in range(3)))
    sp = max(dot(n, H), 0.0) ** 36 * pal['spec'] * (0.35 + rail)
    for k in range(3):
        c[k] += rim[k] * fres * (0.25 + behind) * pal['rim_amt'] * (1.0 + 3.0 * rail) + lc[k] * sp
    return tuple(c)


class PaletteData:
    """Everything static for one palette at one terminal size."""

    def __init__(self, pal, cols, rows, tris):
        self.pal = pal
        self.cols, self.rows = cols, rows
        cam = self.cam = Camera(pal, cols, rows)
        n = cols * rows
        tone = ramp(pal)
        self.level_rgb = [to255(tone(i / LEVELS)) for i in range(LEVELS + 1)]
        # escape string per (level, glyph) for water cells
        self.full = []
        self.glyph_only = []
        for lo in range(LEVELS):
            fg, bg = self.level_rgb[lo + 1], self.level_rgb[lo]
            for k in range(5):
                if k == 4:
                    self.full.append(sgr(fg, fg) + ' ')
                else:
                    self.full.append(sgr(fg, bg) + GLYPHS[k])
                self.glyph_only.append(GLYPHS[k])
        top = sgr(self.level_rgb[LEVELS], self.level_rgb[LEVELS]) + ' '
        self.full += [top] * 5
        self.glyph_only += [' '] * 5

        gd = norm(pal['glare_dir'])
        # water fields
        self.b0, self.b1, self.dw, self.env, self.n5 = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
        self.dist = [0.0] * n
        self.sa, self.sb, self.sc, self.sd = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
        self.bay = [0] * n
        self.glit = []      # (index, spec*column) for cells that can sparkle
        self.stars = []     # (index, twinkle rate, phase)
        hit = []
        for r in range(rows):
            yn = 1.0 - (r + 0.5) / rows * 2.0
            for c in range(cols):
                xn = (c + 0.5) / cols * 2.0 - 1.0
                d = cam.ray(xn, yn)
                t = -cam.pos[1] / d[1] if d[1] < -1e-4 else 400.0
                hit.append((cam.pos[0] + d[0] * t, cam.pos[2] + d[2] * t, d))
        bx, bz = BOAT_POS[0], BOAT_POS[2]
        to_boat = norm((bx - cam.pos[0], 0.0, bz - cam.pos[2]))
        for i, (x, z, d) in enumerate(hit):
            r, c = divmod(i, cols)
            dh = hull_dist(x, z)
            self.dist[i] = dh
            wob = 0.32 * (vnoise(x * 0.55, z * 0.55) - 0.5)
            dw = dh + wob
            self.dw[i] = dw / RING_LEN
            self.env[i] = math.exp(-max(dw, 0.0) / RING_DECAY) * smooth(0.02, 0.4, dw) * pal['crest_amt']
            self.n5[i] = 0.45 + 1.1 * vnoise(x * 5.0 + 3.0, z * 5.0 + 3.0)
            V = (-d[0], -d[1], -d[2])
            fres = 0.04 + 0.96 * (1.0 - max(V[1], 0.0)) ** 5
            m = clamp(fres * 1.1, 0.0, 0.5)
            R = (d[0], -d[1], d[2])
            glare = 0.35 * pal['glare_amt'] * max(dot(R, gd), 0.0) ** pal['glare_pow']
            shadow = 1.0 - 0.5 * math.exp(-max(dh, 0.0) / 0.25)
            self.b0[i] = ((0.3005 * (1 - m) + 0.68 * m) + glare) * shadow
            self.b1[i] = 0.1495 * (1 - m) * shadow
            # streak noise coordinates (table units: 4 samples per lattice step)
            self.sa[i], self.sb[i] = x * 0.45 * 4, z * 7.0 * 4
            self.sc[i], self.sd[i] = x * 1.2 * 4, z * 19.0 * 4
            # surface-anchored Bayer index: octave chosen from this cell's footprint on the water
            xr = hit[i + 1][0] if c + 1 < cols else 2 * x - hit[i - 1][0]
            zd = hit[i + cols][1] if r + 1 < rows else 2 * z - hit[i - cols][1]
            csx = 2.0 ** round(math.log2(max(abs(xr - x), 1e-4)))
            csz = 2.0 ** round(math.log2(max(abs(zd - z), 1e-4)))
            self.bay[i] = BAYER[(int(math.floor(z / csz)) & 7) * 8 + (int(math.floor(x / csx)) & 7)]
            # moon/sun glitter, kept to the column between camera and boat
            relx, relz = x - cam.pos[0], z - cam.pos[2]
            lat = abs(relx * to_boat[2] - relz * to_boat[0])
            width = 0.16 * max(relx * to_boat[0] + relz * to_boat[2], 0.5) + 0.25
            col_mask = math.exp(-(lat / width) ** 2)
            # flat water cannot tilt toward a low moon near the camera, so glitter strength falls off
            # gently instead of following the exact specular lobe; the streak peaks decide which cells flash
            spec = 0.4 + 0.6 * max(dot(R, gd), 0.0) ** 18
            if pal['glitter'] > 0 and col_mask > 0.05:
                self.glit.append((i, spec, col_mask * pal['glitter'] * 0.55))
            if pal['stars'] > 0 and dh > 0.6 and hash12(c * 3 + 11, r * 7 + 5) > 0.985:
                self.stars.append((i, 1.5 + 3.0 * hash12(c, r + 99), 40.0 * hash12(c + 7, r)))
        self.raster(tris)

    # --- boat and its reflection --------------------------------------------
    def raster(self, tris):
        cam, pal = self.cam, self.pal
        SW, SH = self.cols * SUB_X, self.rows * SUB_Y
        self.sw, self.sh = SW, SH
        foot = 2.0 * math.dist(cam.pos, BOAT_POS) * cam.th / self.rows     # world size of a cell row near the boat
        self.boat_cs = 2.0 ** round(math.log2(foot))
        bufs = {}
        for mirror in (False, True):
            depth = {}
            col = {}
            coord = {}
            for a, b, c, mat in tris:
                wa, wb, wc = boat_to_world(a, mirror), boat_to_world(b, mirror), boat_to_world(c, mirror)
                n = norm(cross(sub(wb, wa), sub(wc, wa)))
                if mirror:
                    n = (-n[0], -n[1], -n[2])          # mirroring flips the winding
                pa, pb, pc = cam.project(wa), cam.project(wb), cam.project(wc)
                xs = [(p[0] * 0.5 + 0.5) * SW for p in (pa, pb, pc)]
                ys = [(0.5 - p[1] * 0.5) * SH for p in (pa, pb, pc)]
                area = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
                if abs(area) < 1e-9:
                    continue
                cen = tuple((wa[k] + wb[k] + wc[k]) / 3 for k in range(3))
                front = dot(n, sub(cam.pos, cen)) > 0
                nn = n if front else (-n[0], -n[1], -n[2])
                local_y = (a[1] + b[1] + c[1]) / 3
                # only the hull has a meaningful inside; other parts are lit from whichever side we see
                rgb = shade(pal, mat, nn, cen, local_y, cam.pos, front or mat != 'hull')
                # triplanar boat-local coordinate for the dither (dominant local normal axis)
                ln = norm(cross(sub(b, a), sub(c, a)))
                ax = max(range(3), key=lambda k: abs(ln[k]))
                x0, x1 = max(int(min(xs)), 0), min(int(max(xs)) + 1, SW)
                y0, y1 = max(int(min(ys)), 0), min(int(max(ys)) + 1, SH)
                for sy in range(y0, y1):
                    py = sy + 0.5
                    for sx in range(x0, x1):
                        px = sx + 0.5
                        w0 = ((xs[1] - px) * (ys[2] - py) - (xs[2] - px) * (ys[1] - py)) / area
                        w1 = ((xs[2] - px) * (ys[0] - py) - (xs[0] - px) * (ys[2] - py)) / area
                        w2 = 1.0 - w0 - w1
                        if w0 < 0 or w1 < 0 or w2 < 0:
                            continue
                        wy = w0 * wa[1] + w1 * wb[1] + w2 * wc[1]
                        if (not mirror and wy < 0.0) or (mirror and wy > 0.02):
                            continue                    # under the water plane (or its mirror)
                        z = w0 * pa[2] + w1 * pb[2] + w2 * pc[2]
                        key = sy * SW + sx
                        if z < depth.get(key, 1e9):
                            depth[key] = z
                            col[key] = rgb
                            lp = tuple(w0 * a[k] + w1 * b[k] + w2 * c[k] for k in range(3))
                            coord[key] = (lp[2], lp[1]) if ax == 0 else (lp[0] + 31.7, lp[2]) if ax == 1 else (lp[0], lp[1] + 57.3)
            bufs[mirror] = (col, coord)
        self.boat_samples, self.refl_samples = bufs[False], bufs[True]
        self.phases = [self.cells_for_phase(k) for k in range(BOB_PHASES)]

    def cells_for_phase(self, k):
        """Aggregate the sample buffers, shifted by this bob phase, into terminal cells."""
        dy = int(round(BOB_SAMPLES * math.sin(2 * math.pi * k / BOB_PHASES)))
        cols, pal = self.cols, self.pal
        SW = self.sw
        boat = {}
        col, coord = self.boat_samples
        cells = {}
        for key, rgb in col.items():
            sy, sx = divmod(key, SW)
            ty = sy - dy
            if ty < 0 or ty >= self.sh:
                continue
            ci = (ty // SUB_Y) * cols + sx // SUB_X
            cells.setdefault(ci, []).append((rgb, coord[key]))
        need = SUB_X * SUB_Y // 2
        ink = pal['ink']
        for ci, lst in cells.items():
            if len(lst) < need:
                continue
            r = sum(s[0][0] for s in lst) / len(lst)
            g = sum(s[0][1] for s in lst) / len(lst)
            b = sum(s[0][2] for s in lst) / len(lst)
            u, v = lst[len(lst) // 2][1]
            rank = BAYER[(int(math.floor(v / self.boat_cs)) & 7) * 8 + (int(math.floor(u / self.boat_cs)) & 7)]
            boat[ci] = self.dither_rgb((r, g, b), rank, ink)
        # reflection: per cell brightness and coverage (moves opposite to the boat)
        refl = {}
        rcol, _ = self.refl_samples
        acc = {}
        for key, rgb in rcol.items():
            sy, sx = divmod(key, SW)
            ty = sy + dy
            if ty < 0 or ty >= self.sh:
                continue
            ci = (ty // SUB_Y) * cols + sx // SUB_X
            a = acc.setdefault(ci, [0.0, 0])
            a[0] += 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
            a[1] += 1
        for ci, (ysum, cnt) in acc.items():
            refl[ci] = (min(ysum / cnt * 1.1, 1.0), cnt / (SUB_X * SUB_Y) * pal['refl_amt'])
        return boat, refl

    @staticmethod
    def dither_rgb(c, rank, ink):
        """Hue-preserving luminance dither of one boat cell -> escape string + glyph."""
        Y = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
        if Y > 0.94:
            c = tuple(x * 0.94 / Y for x in c)
            Y = 0.94
        Yd = max(Y, 1e-3)
        y = Y ** 0.8 * LEVELS
        lo = int(y)
        k = GT[min(int((y - lo) * 64), 63)][rank]
        hue = tuple(x / Yd for x in c)
        hi_q = ((lo + 1) / LEVELS) ** 1.25
        lo_q = (lo / LEVELS) ** 1.25
        fg = to255(tuple(h * hi_q for h in hue))
        bg = to255(tuple(h * lo_q for h in hue)) if lo > 0 else to255(tuple(x * ink for x in c))
        if k == 4:
            return sgr(fg, fg) + ' '
        return sgr(fg, bg) + GLYPHS[k]


# ---------------------------------------------------------------------------
# frame
# ---------------------------------------------------------------------------
def noise_table(size=256, lattice=64):
    tab = []
    step = size // lattice
    for y in range(size):
        for x in range(size):
            gx, gy = x / step, y / step
            ix, iy = int(gx), int(gy)
            fx, fy = gx - ix, gy - iy
            ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
            h = lambda a, b: hash12(a % lattice, b % lattice)
            tab.append(lerp(lerp(h(ix, iy), h(ix + 1, iy), ux), lerp(h(ix, iy + 1), h(ix + 1, iy + 1), ux), uy))
    return tab


NOISE = noise_table()
CREST = [(0.5 + 0.5 * math.cos(2 * math.pi * i / 256)) ** 3 for i in range(256)]   # wider than the web's, so cells catch it


def water_cells(pd, t):
    """List of (key or -1, string) for every cell in palette pd at time t."""
    n = pd.cols * pd.rows
    NZ, CR, GTb = NOISE, CREST, GT
    b0, b1, dw, env, n5 = pd.b0, pd.b1, pd.dw, pd.env, pd.n5
    sa, sb, sc, sd, bay = pd.sa, pd.sb, pd.sc, pd.sd, pd.bay
    o1x, o1y = t * 0.11 * 4, t * 0.45 * 4
    o2x, o2y = -t * 0.17 * 4, t * 0.9 * 4
    ring_shift = t * RING_SPEED / RING_LEN
    front = (t + RING_LEAD) * RING_SPEED / RING_LEN
    L = LEVELS
    bval = [0.0] * n
    sval = [0.0] * n
    rval = [0.0] * n
    for i in range(n):
        s0 = 0.6 * NZ[((int(sb[i] + o1y) & 255) << 8) | (int(sa[i] + o1x) & 255)] \
            + 0.4 * NZ[((int(sd[i] + o2y) & 255) << 8) | (int(sc[i] + o2x) & 255)]
        b = b0[i] + b1[i] * s0
        d = dw[i]
        e = env[i]
        if e > 0.002:
            if d > front - 1.0:
                e *= clamp(front - d, 0.0, 1.0)
            r = CR[int((d - ring_shift) * 256) & 255] * e
            k = r * n5[i]
            if k > 1.0:
                k = 1.0
            b += (0.86 - b) * k
            rval[i] = r
        bval[i] = b
        sval[i] = s0
    boat, refl = pd.phases[int((t * BOB_OMEGA / (2 * math.pi)) * BOB_PHASES) % BOB_PHASES]
    for ci, (rb, a) in refl.items():
        w = a * smooth(0.15, 0.75, sval[ci] + 0.25 * rval[ci])
        bval[ci] += (rb - bval[ci]) * w
    for i, spec, amt in pd.glit:
        bval[i] += amt * spec * 1.3 * smooth(0.5, 0.72, sval[i])
    for i, rate, ph in pd.stars:
        bval[i] += 0.45 * (0.5 + 0.5 * math.sin(t * rate + ph))
    out = [None] * n
    for i in range(n):
        y = bval[i] * L
        if y < 0.0:
            y = 0.0
        elif y >= L:
            y = L - 1e-6
        lo = int(y)
        out[i] = lo * 5 + GTb[int((y - lo) * 64)][bay[i]]
    for ci, s in boat.items():
        out[ci] = s
    return out


def compose(pd, keys):
    """Turn per-cell keys/strings into one escape-coded frame."""
    cols, rows = pd.cols, pd.rows
    full, gly = pd.full, pd.glyph_only
    lines = []
    for r in range(rows):
        parts = []
        prev = -1
        base = r * cols
        for c in range(cols):
            k = keys[base + c]
            if k.__class__ is int:
                if k == prev:
                    parts.append(gly[k])
                else:
                    parts.append(full[k])
                    prev = k
            else:
                parts.append(k)
                prev = -1
        lines.append(''.join(parts))
    return '\x1b[0m\n'.join(lines) + '\x1b[0m'


def overlay(cols, rows, hud_text, slider):
    """HUD in the top-right corner and the time-of-day slider on the left (cursor-positioned)."""
    out = []
    hud_s = sgr(HUD_FG, HUD_BG)
    for i, line in enumerate(hud_text):
        if i >= rows:
            break
        col = max(1, cols - len(line) - 1)
        out.append('\x1b[%d;%dH%s %s \x1b[0m' % (i + 1, col, hud_s, line[:cols - 2]))
    h = max(5, min(rows - 4, int(rows * 0.55)))
    top = max(1, (rows - h) // 2 + 1)
    st = sgr(SLIDER_FG, HUD_BG)
    thumb_row = int(round((1.0 - slider) * (h - 3)))
    for j in range(h):
        if j == 0:
            ch = ' ☽ '            # moon
        elif j == h - 1:
            ch = ' ☼ '            # sun
        elif j - 1 == thumb_row:
            ch = ' ▬ '            # thumb
        else:
            ch = ' │ '            # track
        out.append('\x1b[%d;2H%s%s\x1b[0m' % (top + j, st, ch))
    return ''.join(out)


class App:
    def __init__(self, cols, rows, palette=0):
        self.tris = build_boat()
        self.pal_idx = palette
        self.prev_idx = palette
        self.trans = 1.0
        self.time = 0.0
        self.paused = False
        self.fps = 0.0
        self.resize(cols, rows)

    def resize(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.data = {}
        self.rank = [hash12(i % cols * 13 + 1, i // cols * 17 + 3) for i in range(cols * rows)]
        self.get(self.pal_idx)

    def get(self, idx):
        if idx not in self.data:
            self.data[idx] = PaletteData(PALETTES[idx], self.cols, self.rows, self.tris)
        return self.data[idx]

    def slider(self):
        a, b = self.prev_idx / 2.0, self.pal_idx / 2.0
        return lerp(a, b, smooth(0, 1, self.trans))

    def frame(self, t):
        pd = self.get(self.pal_idx)
        keys = water_cells(pd, t)
        out = compose(pd, keys)
        if self.trans < 1.0:
            old = self.get(self.prev_idx)
            okeys = water_cells(old, t)
            # dither dissolve: each cell switches when the progress passes its fixed random rank
            mixed = []
            for i in range(len(keys)):
                if self.rank[i] < self.trans:
                    k = keys[i]
                    mixed.append(pd.full[k] if k.__class__ is int else k)
                else:
                    k = okeys[i]
                    mixed.append(old.full[k] if k.__class__ is int else k)
            cols = self.cols
            out = '\x1b[0m\n'.join(''.join(mixed[r * cols:(r + 1) * cols]) for r in range(self.rows)) + '\x1b[0m'
        return out

    def hud(self):
        name = PALETTES[self.pal_idx]['name']
        fps = '%.0f fps' % self.fps if self.fps else '-- fps'
        return ['dither boat · %s%s' % (name, ' · paused' if self.paused else ''),
                't %.1f s · %s · %dx%d' % (self.time, fps, self.cols, self.rows),
                'P palette · Space pause · R restart · Q quit']


# ---------------------------------------------------------------------------
# terminal plumbing
# ---------------------------------------------------------------------------
def parse_size(s):
    try:
        w, h = s.lower().split('x')
        return max(20, int(w)), max(10, int(h))
    except ValueError:
        raise argparse.ArgumentTypeError('size must look like 120x40')


def palette_index(name):
    names = [p['name'] for p in PALETTES]
    if name not in names:
        raise argparse.ArgumentTypeError('palette must be one of ' + ', '.join(names))
    return names.index(name)


def run_live(app):
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    out = sys.stdout
    resized = [False]

    def on_winch(_s, _f):
        resized[0] = True
    signal.signal(signal.SIGWINCH, on_winch)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda n, _: sys.exit(128 + n))
    try:
        tty.setcbreak(fd)
        out.write('\x1b[?1049h\x1b[?25l\x1b[2J')
        out.flush()
        last = time.perf_counter()
        target = 1.0 / 30
        while True:
            now = time.perf_counter()
            dt = min(0.1, now - last)
            last = now
            if not app.paused:
                app.time += dt
            if app.trans < 1.0:
                app.trans = min(1.0, app.trans + dt / DISSOLVE)
            if resized[0]:
                resized[0] = False
                size = shutil.get_terminal_size()
                app.resize(size.columns, size.lines)
                out.write('\x1b[2J')
            frame = app.frame(app.time)
            out.write('\x1b[H' + frame + overlay(app.cols, app.rows, app.hud(), app.slider()))
            out.flush()
            if dt > 1e-3:                       # the very first pass has no real frame time yet
                app.fps = lerp(app.fps, 1.0 / dt, 0.1) if app.fps else 1.0 / dt
            wait = max(0.0, target - (time.perf_counter() - now))
            ready, _, _ = select.select([sys.stdin], [], [], wait)
            if ready:
                for ch in os.read(fd, 64).decode('utf-8', 'ignore'):
                    c = ch.lower()
                    if c == 'q' or ch == '\x03':
                        return
                    if c == 'p':
                        if app.trans < 1.0:
                            app.trans = 1.0
                        app.prev_idx = app.pal_idx
                        app.pal_idx = (app.pal_idx + 1) % len(PALETTES)
                        app.get(app.pal_idx)
                        app.trans = 0.0
                    elif ch == ' ':
                        app.paused = not app.paused
                    elif c == 'r':
                        app.time = 0.0
                        app.paused = False
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write('\x1b[0m\x1b[?25h\x1b[?1049l')
        out.flush()


def main():
    ap = argparse.ArgumentParser(description='Dithered rowboat on rippling water, in the terminal.')
    ap.add_argument('--at', type=float, metavar='T', help='print one frame at time T seconds and exit')
    ap.add_argument('--palette', type=palette_index, default=0, metavar='NAME', help='day, sunset or night (default day)')
    ap.add_argument('--size', type=parse_size, metavar='WxH', help='cells to render (default: the terminal size)')
    ap.add_argument('--bench', type=float, metavar='SECONDS', help='render frames for this long, discard them, print timing')
    args = ap.parse_args()

    if args.size:
        cols, rows = args.size
    else:
        size = shutil.get_terminal_size((120, 40))
        cols, rows = size.columns, size.lines
    t0 = time.perf_counter()
    app = App(cols, rows, args.palette)
    setup = time.perf_counter() - t0

    if args.bench is not None:
        frames, t_end = 0, time.perf_counter() + args.bench
        start = time.perf_counter()
        sink = open(os.devnull, 'w', encoding='utf-8')
        worst = 0.0
        while time.perf_counter() < t_end:
            f0 = time.perf_counter()
            sink.write('\x1b[H' + app.frame(frames / 30.0) + overlay(cols, rows, app.hud(), app.slider()))
            worst = max(worst, time.perf_counter() - f0)
            frames += 1
        el = time.perf_counter() - start
        print('size %dx%d palette %s: setup %.2f s, %d frames in %.2f s = %.1f fps (mean %.1f ms, worst %.1f ms)'
              % (cols, rows, PALETTES[args.palette]['name'], setup, frames, el, frames / el, el / frames * 1000, worst * 1000))
        return
    if args.at is not None:
        app.time = args.at
        sys.stdout.write(app.frame(args.at) + '\n')
        sys.stdout.flush()
        return
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print('live mode needs a terminal; use --at T for a snapshot', file=sys.stderr)
        sys.exit(2)
    run_live(app)


if __name__ == '__main__':
    main()
