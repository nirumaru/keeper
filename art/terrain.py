"""Shapes the world around the library: a gulf, its islands, and mountains out to the horizon.

    python terrain.py [horizon] [shape] [tiles] [masks] [scatter] [pack]

Metres, X east, Y north, and the library's floor is z = 0. Three nested grids share one land:
'far' is 98 km wide, 'mid' 25 km and 'near' 6 km, each finer than the last. Rivers and rain wear
the land down (erode.c), so valleys, ridges and gullies are where water would really put them.
"""
import ctypes
import heapq
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

import glb

HERE = Path(__file__).parent
OUT = HERE / 'out' / 'world'
SEA = -95.0
EARTH = 6371000.0
START = time.time()
POOL = ThreadPoolExecutor(8)
# name: (cells across, metres per cell)
GRIDS = {'far': (1536, 64.0), 'mid': (3072, 8.0), 'near': (3072, 2.0)}

# The nine lands of the Muses, and where they stand: x, y, height above the library, flat radius, blend
SITES = {
    'library': (0, 0, -0.62, 34, 60),
    'terrace': (33, 24, -0.62, 22, 45),
    'kleio': (520, -560, 26.0, 48, 90),
    'euterpe': (1120, -1330, -32.0, 24, 60),
    'thaleia': (1060, 800, -82.0, 22, 70),
    'melpomene': (420, 640, -34.0, 40, 50),
    'terpsichore': (1960, -330, -66.0, 40, 70),
    'erato': (-30, -760, 34.0, 52, 90),
    'polymnia': (-830, 1330, 96.0, 90, 160),
    'ourania': (-1620, -380, 505.0, 42, 60),
    'kalliope': (2420, 1400, -70.0, 26, 60),
}


# Hills that give the skyline behind the library its shape
HEIGHTS = [(-2350, -1050, 420, 60, 0), (-2450, 420, 460, 60, 0), (-1150, -1080, 215, 40, 0), (-1080, 250, 190, 40, 0), (-3300, -350, 720, 160, 0), (-1900, 1500, 330, 60, 0), (-700, -1900, 160, 80, 0), (200, 1500, 45, 60, 0), (1150, -560, 0, 40, 0), (300, -1500, 70, 60, 0)]


def say(text):
    print(f'{time.time() - START:6.1f}s {text}', flush=True)


@lru_cache
def native():
    """Compiles erode.c when it has changed."""
    src, dll = HERE / 'erode.c', HERE / 'out' / 'erode.dll'
    if not dll.exists() or dll.stat().st_mtime < src.stat().st_mtime:
        bat = r'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat'
        subprocess.run(f'"{bat}" >nul && cl /nologo /O2 /fp:fast /arch:AVX2 /LD "{src}" /Fe:"{dll}" /Fo:"{dll.with_suffix(".obj")}"', shell=True, check=True)
    return ctypes.CDLL(str(dll))


F = np.float32
ptr = lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
cf = ctypes.c_float


def rain(dll, h, hard, wear, d, drops, life, strength, seed, strips=16):
    """Every other strip at once, then the rest, so that no two threads touch the same ground."""
    n = len(h)
    edge = [n * i // strips for i in range(strips + 1)]
    one = lambda i: dll.rain(ptr(h), ptr(hard), ptr(wear), n, edge[i], edge[i + 1], cf(d), cf(SEA), ctypes.c_longlong(drops // strips // 4), life, cf(strength), ctypes.c_ulonglong(seed * 1000 + i + 100 * lap))
    for lap in range(4):
        for odd in (0, 1):
            list(POOL.map(one, range(odd, strips, 2)))


def axis(grid):
    n, d = GRIDS[grid]
    return (np.arange(n, dtype=F) - n / 2 + 0.5) * d


def coords(grid):
    a = axis(grid)
    return np.meshgrid(a, a)


def step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise(x, y, size, seed, octaves=5, ridge=False):
    """Fractal noise at world places, so every grid sees the same hills. About -1 to 1."""
    dll, rng = native(), np.random.default_rng(seed)
    x, y = (np.ascontiguousarray(a, F) for a in np.broadcast_arrays(x, y))
    total, amp, norm = np.zeros(x.shape, F), 1.0, 0.0
    cuts = [x.size * i // 8 for i in range(9)]
    at = lambda a, i: ctypes.cast(a.ctypes.data + 4 * i, ctypes.POINTER(ctypes.c_float))
    for o in range(octaves):
        g = rng.standard_normal((256, 256)).astype(F) * 0.6
        ox, oy = rng.random(2) * 256
        run = lambda i: dll.waves(at(x, cuts[i]), at(y, cuts[i]), at(total, cuts[i]), ctypes.c_longlong(cuts[i + 1] - cuts[i]), ptr(g), cf(size), cf(np.cos(o * 0.9)), cf(np.sin(o * 0.9)), cf(ox), cf(oy), cf(amp), int(ridge))
        list(POOL.map(run, range(8)))
        norm += amp
        amp *= 0.5
        size *= 0.5
    return total * F(1.6 / norm)


def blob(x, y, cx, cy, rx, ry=None, turn=0.0):
    """1 at the centre, 0 at the rim, below 0 outside."""
    c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
    u, v = (x - cx) * c + (y - cy) * s, -(x - cx) * s + (y - cy) * c
    return 1 - np.sqrt((u / rx) ** 2 + (v / (ry or rx)) ** 2)


# Lands across the water, in kilometres: x, y, radius, radius, turn, height of the peaks
LANDS = [(25, 18.5, 14, 9, 20, 3000), (15.5, 26, 9, 5, -15, 1300), (9.8, 2.2, 1.5, 0.9, 30, 260), (12.5, 11.8, 2.0, 1.2, -40, 420), (6.2, 5.9, 0.8, 0.45, 60, 130),
         (8.5, -5.5, 3.2, 1.8, 35, 640), (15, -11, 4, 2.6, -25, 900), (5.0, -12, 2.2, 1.6, 10, 430), (20.5, -2.5, 2.0, 1.8, 0, 980), (31, -9, 5, 3, 40, 800),
         (46, -3, 8, 22, 8, 1900), (12, -40, 22, 9, -8, 1700), (3.4, -4.4, 0.55, 0.35, 20, 90), (4.4, 1.2, 0.35, 0.22, 70, 60)]


def far(dll):
    """The whole land at 64 metres: where it rises, and how rivers have cut it."""
    n, d = GRIDS['far']
    x, y = coords('far')
    X, Y = x / 1000, y / 1000
    wx, wy = X + noise(X, Y, 7, 1) * 1.6, Y + noise(X, Y, 7, 2) * 1.6
    # The mainland lies to the west; its coast bends round a bay below the library
    coast = 1.7 - 0.95 * np.exp(-((Y - 0.3) / 0.75) ** 2) + 1.15 * np.exp(-((Y - 1.45) / 0.42) ** 2) + 7.5 * np.exp(-((Y - 9.5) / 3.0) ** 2) - 2.5 * step(3.0, 6.0, -Y) + 5 * step(14, 26, -Y) - 1.2 * step(14, 24, Y)
    near = step(5.0, 2.5, np.hypot(X, Y))
    inland = coast - (X * near + wx * (1 - near)) + noise(X, Y, 1.6, 3) * (0.20 + 0.9 * (1 - near)) + noise(X, Y, 6, 5) * 1.5 * (1 - near)
    main = np.clip(inland / 9, -1, 1)
    spine = np.exp(-(((wx + 7.5 + np.sin(wy * 0.22) * 2.2) / 4.2) ** 2)) + 0.75 * np.exp(-(((wx + 22) / 7) ** 2)) + 0.6 * np.exp(-(((wx + 38) / 7) ** 2))
    up = np.where(inland > 0, 40 + 230 * np.clip(inland / 6, 0, 1) + 1900 * spine * step(0.5, 5, inland), 0) * (0.8 + 0.5 * noise(X, Y, 5, 4))
    land = inland * 1.0
    for i, (cx, cy, rx, ry, turn, peak) in enumerate(LANDS):
        small = min(rx, ry)
        a = min(3.2, small * 0.62)
        b = blob(X + noise(X, Y, small * 1.1, 20 + i, 6) * a, Y + noise(X, Y, small * 1.1, 40 + i, 6) * a, cx, cy, rx, ry, turn)
        land = np.maximum(land, b * small)
        up = np.maximum(up, np.where(b > 0, peak * (0.12 + step(0, 0.9, b) * (0.9 + 0.35 * noise(X, Y, small * 0.8, 60 + i))), 0))
    up = np.maximum(up, 0).astype(F)
    # Sea floor, deepening away from every shore
    depth = -np.clip(-land * 1000, 0, None)
    h = np.where(land > 0, 6 + up * 0.25 * np.clip(1 + 1.3 * noise(X, Y, 2.2, 12, 6), 0.05, 3), np.maximum(depth * 0.05, -420) + noise(X, Y, 3, 9) * 12 * np.clip(-land, 0, 1) - 1.5).astype(F)
    area = np.zeros((n, n), F)
    # Uplift against rivers until the peaks stand as tall as they should
    rate = (up / 1000.0).astype(F)
    # First on a coarse copy, where rivers find their way quickly, then in full
    m = n // 3
    small = lambda a: cv2.resize(a, (m, m), interpolation=cv2.INTER_AREA)
    ch, cr, ca = small(h), small(rate) * np.clip(1 + 0.8 * small(noise(X, Y, 1.5, 13, 5)), 0.2, 3), np.zeros((m, m), F)
    dll.rivers(ptr(ch), ptr(cr), m, cf(d * 3), cf(0), cf(0.0028), cf(0.42), cf(25), 90, cf(0.012), ptr(ca))
    say('far: coarse rivers')
    grown = cv2.resize(ch, (n, n), interpolation=cv2.INTER_CUBIC)
    h = np.where(land > 0, np.maximum(grown, 2) * (1 + 0.10 * noise(X, Y, 0.8, 11)), h).astype(F)
    dll.rivers(ptr(h), ptr(rate), n, cf(d), cf(0), cf(0.0028), cf(0.42), cf(25), 15, cf(0.012), ptr(area))
    ratio = np.percentile(h[land > 0], 99.9) / np.percentile(up[land > 0], 99.9)
    say(f'far: peaks {h.max():.0f} m, {ratio:.2f} of the design')
    say('far: rivers')
    big = cv2.GaussianBlur(up, (0, 0), 14)
    have = cv2.GaussianBlur(cv2.dilate(h, np.ones((9, 9))), (0, 0), 14)
    h = np.where(land > 0, h * np.clip(big / np.maximum(have, 1), 0.4, 3.5), h).astype(F)
    slope = np.full((n, n), 0.95 * d, F)
    dll.slide(ptr(h), ptr(slope), n, 30)
    # Crags and gullies too small for the rivers to have found
    high = np.clip(h / 900, 0, 1.4) * (land > 0)
    h = (h + high * (noise(X, Y, 1.1, 14, 4, ridge=True) * 85 + noise(X, Y, 0.45, 15, 3, ridge=True) * 45)).astype(F)
    say(f'far: peaks {h.max():.0f} m')
    return h + SEA, area


def finer(parent, grid, new):
    """Reads one grid at the cells of a finer one."""
    n0, d0 = GRIDS[grid]
    x, y = coords(new)
    return cv2.remap(parent, x / d0 + n0 / 2 - 0.5, y / d0 + n0 / 2 - 0.5, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def lean(h, x, y, sites):
    """Raises or lowers the land broadly so each site can stand at its own height."""
    d = (x[0, 1] - x[0, 0])
    soft = cv2.GaussianBlur(h, (0, 0), 60 / d)
    pts = np.array([(s[0], s[1]) for s in sites], float)
    off = []
    for sx, sy, z, *_ in sites:
        i, j = int(round((sx - x[0, 0]) / d)), int(round((sy - y[0, 0]) / d))
        off.append(z - soft[j, i])
    # Smooth bumps that together hit every target exactly
    reach = np.array([s[3] * 2.2 + 260 for s in sites])
    k = np.exp(-(np.hypot(*(pts[:, None] - pts[None]).transpose(2, 0, 1)) / reach[None]) ** 2)
    w = np.linalg.solve(k + np.eye(len(k)) * 0.02, np.array(off))
    out = h.copy()
    for (sx, sy), r, a in zip(pts, reach, w):
        out += (a * np.exp(-((x - sx) ** 2 + (y - sy) ** 2) / r ** 2)).astype(F)
    return out


def pillars(h, x, y):
    """Polymnia's stone towers, standing out of their valley like fingers."""
    rng = np.random.default_rng(7)
    cx, cy, base = SITES['polymnia'][:3]
    tops = []
    for i, (dx, dy, r, up) in enumerate([(0, 0, 34, 150), (95, 62, 24, 118), (-88, 74, 28, 172), (-60, -96, 21, 104), (78, -84, 30, 134), (168, -12, 19, 82), (-172, -8, 24, 126), (12, 158, 22, 96), (-150, 150, 18, 74), (165, 130, 16, 60)]):
        px, py = cx + dx, cy + dy
        a = np.arctan2(y - py, x - px)
        wob = 1 + 0.16 * np.sin(a * 2 + i) + 0.10 * np.sin(a * 3 + i * 2.1) + 0.06 * np.sin(a * 7 + i * 1.3) + noise(x, y, 26, 300 + i, 3) * 0.10
        q = np.hypot(x - px, y - py) / (r * wob)
        top = base + up - 5 * q ** 2 * (1 if i else 0.15)
        side = top - 26 * np.clip(q - 1, 0, None) * r / 5
        side = np.where(q < 1, top, np.minimum(top, side + noise(x, y, 9, 330 + i, 3) * 4))
        apron = base + up * 0.22 * np.exp(-((np.clip(q - 1, 0, None)) / 0.9) ** 2)
        h = np.maximum(h, np.where(q < 3.5, np.maximum(side, np.minimum(apron, h + 40)), -999)).astype(F)
        tops.append((px, py, base + up, r))
    return h, tops


def brink(h, x, y):
    """The land falls away before the library's terrace, so that the bay lies open below it."""
    ahead, aside = x * 0.809 + y * 0.588, np.abs(-x * 0.588 + y * 0.809)
    fall = -0.6 - 0.34 * np.clip(ahead - 60, 0, 190) - 0.05 * np.clip(ahead - 250, 0, None)
    fall += np.clip(aside - (24 + 0.30 * ahead), 0, None) * 0.30 + noise(x, y, 70, 120, 4) * 4 * step(70, 130, ahead)
    t = step(40, 75, ahead) * step(620, 430, ahead)
    return np.where(ahead > 40, h * (1 - t) + np.minimum(h, np.maximum(fall, SEA + 8)) * t, h).astype(F)


def flatten(h, x, y, sites):
    for sx, sy, z, r, blend in sites:
        q = np.hypot(x - sx, y - sy) + noise(x, y, 40, 77, 3) * 6 * (r > 30)
        t = step(r + blend, r, q)
        h = h * (1 - t) + z * t
    return h.astype(F)


def route(h, x, y, a, b, wide, seed=0):
    """The easiest way on foot between two places: a list of points."""
    k = 6
    s = cv2.resize(h, None, fx=1 / k, fy=1 / k, interpolation=cv2.INTER_AREA)
    d = (x[0, 1] - x[0, 0]) * k
    n = len(s)
    cell = lambda p: (int(np.clip((p[0] - x[0, 0]) / d, 0, n - 1)), int(np.clip((p[1] - y[0, 0]) / d, 0, n - 1)))
    (ax, ay), (bx, by) = cell(a), cell(b)
    best, back, q = {(ax, ay): 0.0}, {}, [(0.0, ax, ay)]
    moves = [(i, j) for i in range(-2, 3) for j in range(-2, 3) if (i or j) and (abs(i) + abs(j) != 2 or abs(i) == 1) and abs(i) + abs(j) != 4]
    while q:
        c, i, j = heapq.heappop(q)
        if (i, j) == (bx, by):
            break
        if c - 0.9 * np.hypot(i - bx, j - by) * d > best[(i, j)] + 1e-6:
            continue
        for di, dj in moves:
            u, v = i + di, j + dj
            if not (0 <= u < n and 0 <= v < n):
                continue
            run = np.hypot(di, dj) * d
            grade = abs(float(s[v, u]) - float(s[j, i])) / run
            wet = 60.0 if s[v, u] < SEA + 1.0 else 0.0
            cost = best[(i, j)] + run * (1 + (grade / 0.09) ** 2 + wet)
            if cost < best.get((u, v), 1e18):
                best[(u, v)] = cost
                back[(u, v)] = (i, j)
                heapq.heappush(q, (cost + 0.9 * np.hypot(u - bx, v - by) * d, u, v))
    p, pts = (bx, by), []
    while p != (ax, ay):
        pts.append(p)
        p = back[p]
    pts = np.array([a] + [(x[0, 0] + (i + 0.5) * d, y[0, 0] + (j + 0.5) * d) for i, j in pts[::-1]][1:-1] + [b], float)
    for _ in range(6):
        pts[1:-1] = pts[1:-1] * 0.5 + (pts[:-2] + pts[2:]) * 0.25
    # Even steps of two metres
    run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    t = np.arange(0, run[-1], 2.0)
    return np.stack([np.interp(t, run, pts[:, 0]), np.interp(t, run, pts[:, 1])], 1)


def carve(h, x, y, path, wide):
    """Levels a path across the slope, and returns how close each cell is to it (1 on the path)."""
    d = x[0, 1] - x[0, 0]
    px, py = (path[:, 0] - x[0, 0]) / d, (path[:, 1] - y[0, 0]) / d
    z = cv2.remap(cv2.GaussianBlur(h, (0, 0), 3), px.astype(F)[None], py.astype(F)[None], cv2.INTER_LINEAR)[0]
    for _ in range(40):
        z[1:-1] = z[1:-1] * 0.5 + (z[:-2] + z[2:]) * 0.25
    sumz, w, near = np.zeros_like(h), np.zeros_like(h), np.zeros_like(h)
    R = int(np.ceil(wide * 3 / d)) + 1
    oy, ox = np.mgrid[-R:R + 1, -R:R + 1]
    for cx, cy, cz in zip(px, py, z):
        i, j = int(round(cx)), int(round(cy))
        if i - R < 0 or j - R < 0 or i + R >= len(h) or j + R >= len(h):
            continue
        q = np.hypot(ox + i - cx, oy + j - cy) * d / wide
        g = np.exp(-q * q * 1.2).astype(F)
        sl = np.s_[j - R:j + R + 1, i - R:i + R + 1]
        sumz[sl] += g * cz
        w[sl] += g
        near[sl] = np.maximum(near[sl], step(3.0, 0.8, q).astype(F))
    level = np.where(w > 1e-6, sumz / np.maximum(w, 1e-6), h)
    return (h * (1 - near) + level * near).astype(F), near


def horizon():
    OUT.mkdir(parents=True, exist_ok=True)
    h, area = far(native())
    np.save(OUT / 'far.npy', h)
    np.save(OUT / 'far_area.npy', area)


def shape():
    dll, fz = native(), np.load(OUT / 'far.npy')

    n, d = GRIDS['mid']
    x, y = coords('mid')
    h = finer(fz, 'far', 'mid')
    gy, gx = np.gradient(cv2.GaussianBlur(h, (0, 0), 6), d)
    steep = np.hypot(gx, gy)
    dry = h > SEA
    # Capes and coves
    h += noise(x, y, 420, 104, 5) * 13 * np.exp(-((h - SEA) / 22) ** 2)
    h = np.where(dry, h + noise(x, y, 1500, 103, 4) * 42 * step(0, 90, h - SEA) + noise(x, y, 520, 100, 6) * (14 + 130 * np.clip(steep, 0, 0.8)) * step(-5, 40, h - SEA), h + noise(x, y, 400, 101, 4) * 3).astype(F)
    h = lean(h, x, y, list(SITES.values()) + HEIGHTS)
    h = (h + noise(x, y, 260, 105, 5, ridge=True) * 46 * np.clip(steep - 0.25, 0, 0.7) * step(60, 200, h - SEA)).astype(F)
    area, wear, zero = np.zeros((n, n), F), np.zeros((n, n), F), np.zeros((n, n), F)
    say('mid: hills')
    dll.rivers(ptr(h), ptr(zero), n, cf(d), cf(SEA), cf(0.010), cf(0.42), cf(1.0), 5, cf(0.02), ptr(area))
    say('mid: rivers')
    hard = np.clip(0.35 + noise(x, y, 700, 102, 4) * 0.4, 0, 0.85).astype(F)
    rain(dll, h, hard, wear, d, 3_500_000, 64, 1.0, 5)
    talus = (d * (0.75 + 0.55 * hard)).astype(F)
    dll.slide(ptr(h), ptr(talus), n, 24)
    say(f'mid: rain, {h.min():.0f} to {h.max():.0f} m')
    # Meet the far grid at the rim
    rim = np.maximum(np.abs(x), np.abs(y)) / (n * d / 2)
    t = step(0.86, 0.985, rim)
    line = cv2.remap(fz, x / 64 + 768 - 0.5, y / 64 + 768 - 0.5, cv2.INTER_LINEAR)
    h = (h * (1 - t) + line * t).astype(F)

    n2, d2 = GRIDS['near']
    x2, y2 = coords('near')
    g = finer(h, 'mid', 'near')
    gy, gx = np.gradient(cv2.GaussianBlur(g, (0, 0), 10), d2)
    steep = np.hypot(gx, gy)
    dry2 = step(SEA - 1, SEA + 4, g)
    crag = noise(x2, y2, 90, 110, 6, ridge=True)
    g = (g + dry2 * (noise(x2, y2, 130, 111, 6) * (2.2 + 16 * np.clip(steep - 0.05, 0, 0.6)) + crag * 16 * step(0.45, 0.9, steep))).astype(F)
    # Ledges in the steep limestone
    bed = g / 9.0 + noise(x2, y2, 220, 112, 4) * 1.2
    f = bed - np.floor(bed)
    g = (g + (step(0.35, 0.65, f) - f) * 9.0 * 0.55 * step(0.42, 0.8, steep) * dry2).astype(F)
    g = brink(g, x2, y2)
    wear2, area2, zero2 = np.zeros((n2, n2), F), np.zeros((n2, n2), F), np.zeros((n2, n2), F)
    hard2 = np.clip(0.3 + 0.6 * step(0.5, 0.95, steep) + noise(x2, y2, 160, 113, 4) * 0.25, 0, 0.93).astype(F)
    rain(dll, g, hard2, wear2, d2, 5_000_000, 80, 0.9, 9)
    say('near: rain')
    soft = (d2 * (0.62 + 2.2 * step(0.35, 0.75, hard2))).astype(F)
    dll.slide(ptr(g), ptr(soft), n2, 16)
    g, tops = pillars(g, x2, y2)
    g = flatten(g, x2, y2, [s for k, s in SITES.items() if k != 'polymnia'])
    # Paths from the library's terrace to every land
    paths, track = {}, np.zeros((n2, n2), F)
    gate = (56.0, 40.5)
    ends = dict(kleio=gate, erato=gate, euterpe=SITES['kleio'][:2], thaleia=gate, kalliope=SITES['thaleia'][:2], melpomene=gate, terpsichore=SITES['kleio'][:2], polymnia=SITES['melpomene'][:2], ourania=SITES['erato'][:2])
    goal = {k: SITES[k][:2] for k in ends}
    goal['polymnia'] = (SITES['polymnia'][0] + 45, SITES['polymnia'][1] - 30)
    for k, a in ends.items():
        p = route(g, x2, y2, a, goal[k], 2.4)
        g, w = carve(g, x2, y2, p, 1.9)
        track = np.maximum(track, w)
        paths[k] = np.round(p, 2).tolist()
        say(f'path to {k}: {len(p) * 2} m')
    g = flatten(g, x2, y2, [SITES['library'], SITES['terrace']])
    dll.rivers(ptr(g.copy()), ptr(zero2), n2, cf(d2), cf(SEA), cf(0), cf(0.42), cf(1), 0, cf(0), ptr(area2))
    rim = np.maximum(np.abs(x2), np.abs(y2)) / (n2 * d2 / 2)
    t = step(0.88, 0.985, rim)
    line = cv2.remap(h, x2 / d + n / 2 - 0.5, y2 / d + n / 2 - 0.5, cv2.INTER_LINEAR)
    g = (g * (1 - t) + line * t).astype(F)
    np.save(OUT / 'mid.npy', h)
    np.save(OUT / 'near.npy', g)
    np.savez(OUT / 'marks.npz', track=track, wear=wear2, area=area2, wear_mid=wear, area_mid=area)
    (OUT / 'places.json').write_text(json.dumps(dict(sites=SITES, paths=paths, pillars=tops, sea=SEA)))
    say(f'near: {g.min():.0f} to {g.max():.0f} m')


def droop(x, y):
    """How far the round Earth has fallen away below the library's level plane."""
    return (x * x + y * y) / (2 * EARTH)


def tiles():
    """Cuts the three grids into models. Each finer grid fills a hole in the coarser one."""
    mesh = OUT.parent / 'land'
    mesh.mkdir(exist_ok=True)
    for f in mesh.glob('*.glb'):
        f.unlink()
    placed = {}
    hole = dict(far='mid', mid='near', near=None)
    jobs = []
    for grid, (n, d) in GRIDS.items():
        h = np.load(OUT / f'{grid}.npy')
        a = axis(grid)
        gy, gx = np.gradient(h, d)
        # Cell corners sit on whole multiples, so the grids meet exactly
        size = dict(far=512, mid=512, near=512)[grid]
        inner = GRIDS[hole[grid]][0] * GRIDS[hole[grid]][1] / 2 if hole[grid] else 0
        for ty in range(0, n, size):
            for tx in range(0, n, size):
                jobs.append((grid, n, d, h, a, gx, gy, size, inner, tx, ty))

    def one(job):
        grid, n, d, h, a, gx, gy, size, inner, tx, ty = job
        xs, ys = np.s_[tx:min(tx + size + 1, n)], np.s_[ty:min(ty + size + 1, n)]
        X, Y = np.meshgrid(a[xs], a[ys])
        Z = h[ys, xs]
        k, m = Z.shape
        i = np.arange((k - 1) * (m - 1)).reshape(k - 1, m - 1)
        v = (np.arange(k - 1)[:, None] * m + np.arange(m - 1)).astype(np.uint32)
        cx, cy = (X[:-1, :-1] + X[1:, 1:]) / 2, (Y[:-1, :-1] + Y[1:, 1:]) / 2
        # The finer grid's last cell centre lies half a cell inside its edge; a small overlap hides the join
        keep = np.maximum(np.abs(cx), np.abs(cy)) > inner - 1.5 * d if inner else np.ones_like(cx, bool)
        top = np.maximum(np.maximum(Z[:-1, :-1], Z[1:, 1:]), np.maximum(Z[:-1, 1:], Z[1:, :-1]))
        keep &= top > SEA - (45 if grid != 'near' else 60)
        if not keep.any():
            return None
        q = v[keep]
        tri = np.concatenate([np.stack([q, q + 1, q + m + 1], 1), np.stack([q, q + m + 1, q + m], 1)])
        mx, my = float(X.mean()), float(Y.mean())
        used, inv = np.unique(tri, return_inverse=True)
        X, Y, Z = X.ravel()[used], Y.ravel()[used], Z.ravel()[used] - droop(X, Y).ravel()[used]
        if inner:
            # Tuck the overlapping rim just under the finer land
            Z = Z - np.where(np.maximum(np.abs(X), np.abs(Y)) < inner - 0.6 * d, d * 0.35, 0)
        nrm = np.stack([-gx[ys, xs].ravel()[used], -gy[ys, xs].ravel()[used], np.ones(len(used))], 1)
        nrm /= np.linalg.norm(nrm, axis=1)[:, None]
        name = f'Land_{grid}_{tx // size}_{ty // size}'
        glb.write(mesh / f'{name}.glb', [('land', np.stack([X - mx, Y - my, Z], 1), nrm, np.stack([X - mx, Y - my], 1) / 10, inv.reshape(-1, 3))])
        placed[name] = (mx, my, 0.0)
        return len(tri)
    count = sum(filter(None, POOL.map(one, jobs)))
    # The sea: rings that widen toward the horizon, on a round Earth
    r = np.concatenate([[0], np.geomspace(20, 170000, 420)])
    t = np.linspace(0, 2 * np.pi, 361)
    X, Y = np.outer(r, np.cos(t)) + 1200, np.outer(r, np.sin(t)) + 300
    P = np.stack([X, Y, SEA - droop(X, Y)], -1).reshape(-1, 3)
    q = (np.arange(len(r) - 1)[:, None] * 361 + np.arange(360)).ravel()
    tri = np.concatenate([np.stack([q, q + 361, q + 362], 1), np.stack([q, q + 362, q + 1], 1)])
    glb.write(mesh / 'Sea.glb', [('sea', P, np.tile([0, 0, 1.0], (len(P), 1)), P[:, :2] / 100, tri)])
    placed['Sea'] = (0, 0, 0)
    (OUT / 'tiles.json').write_text(json.dumps(placed))
    say(f'{len(placed)} tiles, {count / 1e6:.1f} million triangles')


def woods(x, y, h, steep, area):
    """How thickly trees grow, 0 to 1: in clumps, more by water, none on cliffs, beaches or the high tops."""
    up = h - SEA
    clump = noise(x, y, 420, 200, 5) * 0.75 + noise(x, y, 90, 201, 3) * 0.35
    damp = np.clip(np.log10(np.maximum(area, 1)) / 6 - 0.45, 0, 0.4)
    w = step(-0.05, 0.55, clump + damp + step(150, 600, up) * 0.35)
    return w * step(1.05, 0.6, steep) * step(5, 16, up) * step(1500, 1050, up + noise(x, y, 600, 202, 3) * 200)


def clearings(x, y, track):
    """Open ground round the sites and paths, and before the library's door, where the view is."""
    c = step(0.0, 0.35, track)
    for k, (sx, sy, z, r, blend) in SITES.items():
        c = np.maximum(c, step(r + 26, r + 6, np.hypot(x - sx, y - sy)))
    ahead, aside = x * 0.809 + y * 0.588, -x * 0.588 + y * 0.809
    return np.maximum(c, step(1.0, 0.75, np.abs(aside) / (26 + 0.42 * np.clip(ahead, 0, None))) * step(620, 460, ahead) * (ahead > -20))


def sample(a, x, y, d):
    """Reads a grid of cell size d at any number of places."""
    n = len(a)
    u, v = np.clip(x / d + n / 2 - 0.5, 0, n - 1.001), np.clip(y / d + n / 2 - 0.5, 0, n - 1.001)
    i, j = u.astype(np.int64), v.astype(np.int64)
    p, q = u - i, v - j
    return (a[j, i] * (1 - p) + a[j, i + 1] * p) * (1 - q) + (a[j + 1, i] * (1 - p) + a[j + 1, i + 1] * p) * q


def masks():
    """What grows and lies where, as pictures the ground's material reads: woods, path, stream, meadow. And the height, for the sea's shallows."""
    m = np.load(OUT / 'marks.npz')
    tex = OUT.parent / 'tex'
    byte = lambda a: (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    for grid, side in (('far', 2048), ('mid', 4096), ('near', 4096)):
        n, d = GRIDS[grid]
        h = np.load(OUT / f'{grid}.npy')
        x, y = coords(grid)
        gy, gx = np.gradient(h, d)
        steep = np.hypot(gx, gy)
        area = np.load(OUT / 'far_area.npy') if grid == 'far' else m['area' if grid == 'near' else 'area_mid']
        w = woods(x, y, h, steep, area)
        track = m['track'] if grid == 'near' else np.zeros_like(h)
        if grid == 'near':
            w = w * (1 - clearings(x, y, track))
        stream = step(4.6, 5.6, np.log10(np.maximum(area, 1)) + (0 if grid == 'near' else -0.8)) * step(0.0, 3.0, h - SEA)
        stream = cv2.GaussianBlur(stream.astype(F), (0, 0), 1.2)
        meadow = step(0.75, 0.35, steep) * step(3, 9, h - SEA) * (0.55 + 0.45 * step(-0.4, 0.5, noise(x, y, 60, 210, 4)))
        img = np.stack([byte(v) for v in (stream, track, w, meadow)], -1)
        # OpenCV writes blue first; rows run north to south, as Unreal's Y does
        cv2.imwrite(str(tex / f'land_{grid}_M.png'), cv2.resize(img, (side, side), interpolation=cv2.INTER_LINEAR)[::-1], [cv2.IMWRITE_PNG_COMPRESSION, 2])
        deep = np.clip((h - SEA + 40) / 60, 0, 1)
        cv2.imwrite(str(tex / f'depth_{grid}_H.png'), (cv2.resize(deep, (2048, 2048), interpolation=cv2.INTER_AREA)[::-1] * 65535).astype(np.uint16))
        if grid == 'near':
            np.savez(OUT / 'grow.npz', woods=w, meadow=meadow, stream=stream, steep=steep.astype(F))
    say('masks')


def scatter():
    """Where every tree, bush, rock and tuft of grass stands."""
    rng = np.random.default_rng(31)
    h, g, m = np.load(OUT / 'near.npy'), np.load(OUT / 'grow.npz'), np.load(OUT / 'marks.npz')
    woodland, meadow, steep, stream, track = g['woods'], g['meadow'], g['steep'], g['stream'], m['track']
    n, d = GRIDS['near']
    half = n * d / 2
    gy, gx = np.gradient(h, d)

    read = lambda a, x, y: sample(a, x, y, d)

    def jitter(gap, reach=half - 40):
        a = np.arange(-reach, reach, gap)
        x, y = (v.ravel() for v in np.meshgrid(a, a))
        return x + rng.uniform(-0.45, 0.45, x.size) * gap, y + rng.uniform(-0.45, 0.45, y.size) * gap
    out = {}

    def keep(kind, x, y, scale, spin=None, sink=0.0, lean=0.0):
        z = read(h, x, y) - sink * scale - droop(x, y)
        spin = rng.uniform(0, 360, x.size) if spin is None else spin
        a, b = read(gx, x, y) * lean, read(gy, x, y) * lean
        out[kind] = np.stack([x, y, z, spin, scale, a, b], 1).astype(F)

    clear = clearings(*coords('near'), track)
    # Trees: cypresses stand proud along the edges, pines by the sea, oaks in the damp, olives on the slopes
    x, y = jitter(7.2)
    w = read(woodland, x, y)
    z = read(h, x, y) - SEA
    on = rng.random(x.size) < w * 0.62 + 0.012 * (read(meadow, x, y) > 0.3) * (1 - read(clear, x, y))
    x, y, w, z = x[on], y[on], w[on], z[on]
    taste = np.stack([
        0.55 * step(0.75, 0.15, w) + 0.25 * noise(x, y, 170, 220, 3) + 0.10,
        0.9 * step(130, 25, z) + 0.5 * noise(x, y, 260, 221, 3) + 0.05,
        0.45 + 0.6 * step(0.3, 0.9, w) + 0.4 * noise(x, y, 240, 222, 3) + 0.4 * read(stream, x, y),
        0.60 * step(0.8, 0.2, w) + 0.5 * noise(x, y, 200, 223, 3) + 0.15,
        0.25 + step(260, 520, z) * 1.6]) + rng.gumbel(0, 0.16, (5, x.size))
    kind = taste.argmax(0)
    # Avenues of cypress along the paths near the library, as in every garden of the gods
    row = []
    paths = json.loads((OUT / 'places.json').read_text())['paths']
    for k in ('thaleia', 'kleio'):
        p = np.array(paths[k])
        t = np.gradient(p, axis=0)
        t /= np.linalg.norm(t, axis=1)[:, None]
        for i in range(12, min(len(p) - 10, 170), 5):
            for s in (-1, 1):
                row.append((p[i, 0] - t[i, 1] * s * 4.6, p[i, 1] + t[i, 0] * s * 4.6))
    row = np.array(row)
    row = row[read(track, row[:, 0], row[:, 1]) < 0.3]
    for i, name in enumerate(('Cypress', 'Pine', 'Oak', 'Olive', 'Fir')):
        me = kind == i
        a, b = x[me], y[me]
        size = rng.uniform(0.72, 1.22, a.size)
        if i == 0:
            a, b, size = np.concatenate([a, row[:, 0]]), np.concatenate([b, row[:, 1]]), np.concatenate([size, rng.uniform(0.62, 0.78, len(row))])
        for v in range(2):
            pick = np.arange(a.size) % 2 == v
            keep(f'{name}{v}', a[pick], b[pick], size[pick], sink=0.12)
    # Bushes fill the edges of the woods and the dry slopes
    x, y = jitter(4.6)
    z = read(h, x, y) - SEA
    open_ = (1 - read(clear, x, y)) * step(3, 8, z) * step(1.15, 0.8, read(steep, x, y))
    on = rng.random(x.size) < open_ * (0.05 + 0.30 * step(0.1, 0.5, noise(x, y, 75, 230, 4)) + 0.10 * read(woodland, x, y))
    x, y = x[on], y[on]
    which = (noise(x, y, 60, 231, 3) + rng.normal(0, 0.25, x.size))
    for name, me in (('Bush', which < 0.05), ('Broom', (which >= 0.05) & (which < 0.42)), ('Lavender', which >= 0.42)):
        keep(name, x[me], y[me], rng.uniform(0.6, 1.35, me.sum()), sink=0.05, lean=0.5)
    # Rocks under the cliffs, along streams and at the water's edge
    x, y = jitter(6.5)
    s, z = read(steep, x, y), read(h, x, y) - SEA
    on = rng.random(x.size) < (1 - read(clear, x, y)) * (0.012 + 0.16 * step(0.55, 1.0, s) + 0.10 * read(stream, x, y) + 0.22 * np.exp(-((z - 0.5) / 2.5) ** 2)) * (z > -6)
    x, y = x[on], y[on]
    size = 0.35 + rng.pareto(2.6, x.size).clip(0, 5.5) * 0.9
    which = rng.integers(0, 3, x.size)
    for v in range(3):
        keep(f'Rock{v}', x[which == v], y[which == v], size[which == v], sink=0.25, lean=0.6)
    # Grass wherever the ground is open, thickest where people walk
    x, y = jitter(3.0, 2300)
    near = np.full(x.size, 1e9)
    places = np.concatenate([np.array(p)[::12] for p in paths.values()] + [np.array([s[:2] for s in SITES.values()])])
    for a, b in places:
        np.minimum(near, np.hypot(x - a, y - b), out=near)
    g_ = read(meadow, x, y) * (1 - 0.65 * read(woodland, x, y)) * (1 - step(0.12, 0.5, read(track, x, y))) * (np.hypot(x, y) > 15.5)
    for sx, sy, r in ((33, 24, 19), *[(SITES[k][0], SITES[k][1], SITES[k][3] * 0.55) for k in ('thaleia',)]):
        g_ *= np.hypot(x - sx, y - sy) > r
    on = rng.random(x.size) < g_ * np.where(near < 170, 0.95, np.where(near < 420, 0.5, 0.16))
    x, y = x[on], y[on]
    bloom = noise(x, y, 45, 240, 4) + rng.normal(0, 0.12, x.size)
    for name, me in (('Grass0', bloom < -0.05), ('Grass1', (bloom >= -0.05) & (bloom < 0.42)), ('Poppies', bloom >= 0.42)):
        keep(name, x[me], y[me], rng.uniform(0.75, 1.25, me.sum()), sink=0.02, lean=1.0)
    np.savez(OUT / 'scatter.npz', **out)

    # Woods on the hills farther out, thinner, for the view
    h, area = np.load(OUT / 'mid.npy'), m['area_mid']
    n, d = GRIDS['mid']
    X, Y = coords('mid')
    gy, gx = np.gradient(h, d)
    dens = woods(X, Y, h, np.hypot(gx, gy), area)
    inner = half
    a = np.arange(-8600, 8600, 13.0)
    x, y = (v.ravel() for v in np.meshgrid(a, a))
    x, y = x + rng.uniform(-5.5, 5.5, x.size), y + rng.uniform(-5.5, 5.5, y.size)
    ring = np.maximum(np.abs(x), np.abs(y)) > inner - 40
    x, y = x[ring], y[ring]
    look = lambda a: sample(a, x, y, d)
    on = rng.random(x.size) < look(dens) * 0.8 * step(8600, 6000, np.hypot(x, y))
    x, y = x[on], y[on]
    z = look(h)
    kind = np.where(z - SEA > 420, 4, np.where(rng.random(x.size) < 0.12, 0, np.where(z - SEA < 90, 1, 2)))
    wide = {}
    for i, name in enumerate(('Cypress0', 'Pine0', 'Oak0', '', 'Fir0')):
        me = kind == i
        if name and me.any():
            c = me.sum()
            wide[name] = np.stack([x[me], y[me], z[me] - droop(x[me], y[me]) - 0.5, rng.uniform(0, 360, c), rng.uniform(0.95, 1.5, c), np.zeros(c), np.zeros(c)], 1).astype(F)
    np.savez(OUT / 'scatter_wide.npz', **wide)
    say(str({k: len(v) for k, v in out.items()}) + ' wide ' + str({k: len(v) for k, v in wide.items()}))


def pack():
    """Writes the plants the way Unreal wants them: centimetres and rotators, square by square."""
    book = {}
    for file, step_ in (('scatter', 512), ('scatter_wide', 2048)):
        data, rows, index, at = np.load(OUT / f'{file}.npz'), [], [], 0
        for kind in data.files:
            p = data[kind].astype(float)
            # Straight up leans to the slope's normal, after a spin about the vertical
            n = np.stack([-p[:, 5], -p[:, 6], np.ones(len(p))], 1)
            n /= np.linalg.norm(n, axis=1)[:, None]
            q = np.stack([-n[:, 1], n[:, 0], 1 + n[:, 2]], 1)
            q /= np.linalg.norm(q, axis=1)[:, None]
            s, c = np.sin(np.radians(p[:, 3]) / 2), np.cos(np.radians(p[:, 3]) / 2)
            # Mirrored into Unreal's left-handed space, x and z turn the other way
            x, y, z, w = -(q[:, 0] * c + q[:, 1] * s), q[:, 1] * c - q[:, 0] * s, -q[:, 2] * s, q[:, 2] * c
            pitch = np.degrees(np.arcsin(np.clip(2 * (z * x - w * y), -1, 1)))
            yaw = np.degrees(np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
            roll = np.degrees(np.arctan2(-2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
            cell = np.floor(p[:, :2] / step_).astype(int)
            order = np.lexsort((cell[:, 1], cell[:, 0]))
            r = np.stack([p[:, 0] * 100, -p[:, 1] * 100, p[:, 2] * 100, pitch, yaw, roll, p[:, 4]], 1)[order]
            cuts = np.flatnonzero(np.any(np.diff(cell[order], axis=0), axis=1)) + 1
            for a, b in zip([0, *cuts], [*cuts, len(p)]):
                index.append([kind, *map(int, cell[order[a]]), int(at + a), int(b - a)])
            at += len(p)
            rows.append(r)
        np.concatenate(rows).astype('<f4').tofile(OUT / f'{file}.bin')
        book[file] = index
    (OUT / 'plants.json').write_text(json.dumps(book))
    say(f"{sum(map(len, book.values()))} beds of plants")


if __name__ == '__main__':
    for what in sys.argv[1:] or ['horizon', 'shape', 'tiles', 'masks', 'scatter', 'pack']:
        globals()[what]()
