"""Shapes the world around the library, out of a real place: Yosemite Valley, drowned to make a fjord.

    python terrain.py [shape] [cliffs] [tiles] [masks] [scatter] [pack]     (add closer to redo the masks of the two finest grids only)

Metres, X east, Y north, and the library's floor is z = 0. The library stands on a wooded point in the
lake below El Capitan. Four nested grids share the land: 'far' is 98 km wide, 'mid' 25 km, 'near' 6 km
and 'home' 1.5 km, each finer than the last. The measured land comes from fetch.py.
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
SRC = HERE / 'src'
EARTH = 6371000.0
START = time.time()
POOL = ThreadPoolExecutor(8)
# name: (cells across, metres per cell)
GRIDS = {'far': (1536, 64.0), 'mid': (3072, 8.0), 'near': (3072, 2.0), 'home': (2048, 0.75)}

# Where the library stands on the measured land, how that land is turned, and the heights of floor and lake
SPOT, TURN, FLOOR, LAKE = (4400.0, 300.0), np.radians(62.0), 1223.0, 1207.0
SEA = LAKE - FLOOR


def here(x, y):
    """From the measured land's metres (east and north of Tunnel View) to the library's."""
    x, y = np.asarray(x, float) - SPOT[0], np.asarray(y, float) - SPOT[1]
    return x * np.cos(TURN) + y * np.sin(TURN), -x * np.sin(TURN) + y * np.cos(TURN)


def there(x, y):
    return SPOT[0] + x * np.cos(TURN) - y * np.sin(TURN), SPOT[1] + x * np.sin(TURN) + y * np.cos(TURN)


def site(x, y, z, r, blend):
    a, b = here(x, y)
    return round(float(a), 1), round(float(b), 1), z, r, blend


# The nine lands of the Muses: x and y on the measured land, height above the library (None: as it lies), flat radius, blend
SITES = {
    'library': (0, 0, -0.62, 34, 60),
    'terrace': (33, 24, -0.62, 22, 45),
    'kleio': site(4850, 262, -7.0, 32, 60),
    'euterpe': site(4155, 585, SEA + 2.4, 15, 16),
    'thaleia': site(4205, 95, None, 16, 40),
    'melpomene': site(4672, 48, None, 32, 40),
    'terpsichore': site(4545, 492, SEA + 2.2, 28, 40),
    'erato': site(4622, 268, -4.5, 38, 55),
    'polymnia': site(4405, -175, None, 0, 0),
    'ourania': (662, 962, 953.0, 34, 46),
    'kalliope': site(3300, 322, SEA + 7.0, 27, 34),
}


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


def measured(x, y):
    """The real land's height at these places, from the finest map that covers them."""
    X, Y = there(x, y)
    total = None
    for name, d, reach in (('far', 75.0, None), ('mid', 5.0, 14900.0), ('near', 1.5, 5950.0)):
        near = None if reach is None else np.maximum(np.abs(X), np.abs(Y))
        if reach and near.min() > reach:
            continue
        a = np.load(SRC / 'land' / f'{name}.npy')
        n = len(a)
        h = cv2.remap(a, (X / d + n / 2 - 0.5).astype(F), (Y / d + n / 2 - 0.5).astype(F), cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        total = h if total is None else total + (h - total) * step(reach, reach * 0.93, near)
    return (total - FLOOR).astype(F)


def lake(h, x, y):
    """The measured lake bed is a flooded meadow; a real lake deepens away from its shores."""
    d = x[0, 1] - x[0, 0]
    wet = (cv2.GaussianBlur(h, (0, 0), max(4 / d, 0.6)) < SEA).astype(np.uint8)
    off = cv2.distanceTransform(wet, cv2.DIST_L2, 5) * d
    return np.where(wet > 0, np.minimum(h, SEA - 0.05) - np.minimum(off * 0.075, 11) * (0.8 + 0.3 * noise(x, y, 90, 21, 3)), h).astype(F)


def knoll(h, x, y):
    """The rise the library stands on: a broad green shoulder that comes down to the shore in soft steps."""
    q = np.hypot(x - 14, y - 10) * (1 + 0.16 * noise(x, y, 95, 31, 3))
    t = step(178, 52, q)
    rise = h + (-0.9 - h) * t ** 0.85
    return np.where(q < 180, np.maximum(rise, h * (1 - t) + rise * t) + noise(x, y, 26, 32, 4) * 0.55 * t * step(48, 70, q), h).astype(F)


def pillars(h, x, y):
    """Polymnia's stone towers, standing out of the slope like the rocks of Meteora."""
    cx, cy = SITES['polymnia'][:2]
    tops = []
    soft = cv2.GaussianBlur(h, (0, 0), 14 / (x[0, 1] - x[0, 0]))
    d = x[0, 1] - x[0, 0]
    low = lambda a, b: float(soft[int(round((b - y[0, 0]) / d)), int(round((a - x[0, 0]) / d))])
    for i, (dx, dy, r, up) in enumerate([(0, 0, 27, 96), (74, 38, 19, 78), (-66, 52, 22, 112), (-44, -70, 17, 70), (56, -62, 22, 84), (118, -10, 14, 54), (-122, 4, 18, 84), (8, 104, 17, 62)]):
        px, py = cx + dx, cy + dy
        base = low(px, py)
        a = np.arctan2(y - py, x - px)
        wob = 1 + 0.16 * np.sin(a * 2 + i) + 0.10 * np.sin(a * 3 + i * 2.1) + 0.06 * np.sin(a * 7 + i * 1.3) + noise(x, y, 26, 300 + i, 3) * 0.10
        q = np.hypot(x - px, y - py) / (r * wob)
        top = base + up - 4 * q ** 2 * (1 if i else 0.15)
        side = np.where(q < 1, top, top - 26 * np.clip(q - 1, 0, None) * r / 4 + noise(x, y, 9, 330 + i, 3) * 3)
        apron = h + up * 0.16 * np.exp(-((np.clip(q - 1, 0, None)) / 0.6) ** 2)
        h = np.maximum(h, np.where(q < 3.5, np.maximum(side, apron), -9999)).astype(F)
        tops.append((px, py, base + up, r))
    return h, tops


def levels(h, x, y):
    """Fills in the heights of sites that take the land as they find it, and moves the observatory to its cliff."""
    d = x[0, 1] - x[0, 0]
    soft = cv2.GaussianBlur(h, (0, 0), 12 / d)
    for k, (sx, sy, z, r, blend) in SITES.items():
        if z is None:
            SITES[k] = (sx, sy, round(float(soft[int(round((sy - y[0, 0]) / d)), int(round((sx - x[0, 0]) / d))]), 2), r, blend)


# Falls, from the lip down: where the water goes over on the measured land, how wide it is, and a name
FALLS = [('Bride', 2712, -345, 9.0), ('Mane', 4118, 1395, 6.5), ('Ribbon', 3010, 1790, 5.5), ('Hall', 3985, -330, 5.0), ('Great', 7230, 4105, 14.0)]


def shape():
    for folder in (OUT, OUT.parent / 'land'):
        folder.mkdir(parents=True, exist_ok=True)
    x, y = coords('far')
    np.save(OUT / 'far.npy', measured(x, y))
    x, y = coords('mid')
    h = measured(x, y)
    np.save(OUT / 'mid.npy', lake(h, x, y))
    say('far and mid')
    n2, d2 = GRIDS['near']
    x2, y2 = coords('near')
    g = measured(x2, y2)
    levels(g, x2, y2)
    say(str({k: v[:3] for k, v in SITES.items()}))
    g = lake(g, x2, y2)
    # The lyre's islet rises from the shallows
    ex, ey = SITES['euterpe'][:2]
    q = np.hypot(x2 - ex, y2 - ey) * (1 + 0.22 * noise(x2, y2, 24, 33, 3))
    g = np.maximum(g, SEA + 2.8 - 9 * step(12, 46, q) - np.clip(q - 46, 0, None)).astype(F)
    g = knoll(g, x2, y2)
    g, tops = pillars(g, x2, y2)
    g = flatten(g, x2, y2, [s for k, s in SITES.items() if k != 'polymnia'])
    paths, track = {}, np.zeros((n2, n2), F)
    gate = (56.0, 40.5)
    foot = (tops[0][0] + 24, tops[0][1] + 66)
    goal = {k: SITES[k][:2] for k in SITES} | dict(polymnia=foot)
    for k, a in dict(erato=gate, kleio=SITES['erato'][:2], melpomene=SITES['erato'][:2], terpsichore=gate, thaleia=gate, polymnia=SITES['thaleia'][:2], kalliope=SITES['thaleia'][:2]).items():
        p = route(g, x2, y2, a, goal[k], 2.4)
        g, w = carve(g, x2, y2, p, 1.9)
        track = np.maximum(track, w)
        paths[k] = np.round(p, 2).tolist()
        say(f'path to {k}: {len(p) * 2} m')
    g = flatten(g, x2, y2, [SITES['library'], SITES['terrace']])
    rim = np.maximum(np.abs(x2), np.abs(y2)) / (n2 * d2 / 2)
    np.save(OUT / 'near.npy', g)
    # The finest grid takes the near one's shape and adds the measured bumps too small for it
    x3, y3 = coords('home')
    fine = measured(x3, y3)
    big = cv2.remap(g, (x3 / d2 + n2 / 2 - 0.5).astype(F), (y3 / d2 + n2 / 2 - 0.5).astype(F), cv2.INTER_CUBIC)
    bumps = fine - cv2.GaussianBlur(fine, (0, 0), 4.0)
    calm = np.zeros_like(big)
    for k, (sx, sy, z, r, blend) in SITES.items():
        calm = np.maximum(calm, step(r + blend * 0.6, r + 3, np.hypot(x3 - sx, y3 - sy)))
    t3 = cv2.remap(track, (x3 / d2 + n2 / 2 - 0.5).astype(F), (y3 / d2 + n2 / 2 - 0.5).astype(F), cv2.INTER_LINEAR)
    edge = step(768, 720, np.maximum(np.abs(x3), np.abs(y3)))
    bed = big < SEA - 0.3
    home = big + (np.clip(bumps, -1.5, 1.5) * (1 - bed) + noise(x3, y3, 7, 41, 4) * 0.10 + noise(x3, y3, 1.9, 42, 2) * 0.035) * (1 - calm) * (1 - t3 * 0.85) * edge
    np.save(OUT / 'home.npy', home.astype(F))
    for f in OUT.glob('*_dry.npy'):
        f.unlink()
    np.savez(OUT / 'marks.npz', track=track, track_home=t3)
    (OUT / 'places.json').write_text(json.dumps(dict(sites=SITES, paths=paths, pillars=tops, sea=SEA, falls=[(k, *map(float, here(a, b)), w) for k, a, b, w in FALLS])))
    say(f'near: {g.min():.0f} to {g.max():.0f} m')


def droop(x, y):
    """How far the round Earth has fallen away below the library's level plane."""
    return (x * x + y * y) / (2 * EARTH)


def tiles():
    """Cuts the four grids into models. Each finer grid fills a hole in the coarser one, and the cliffs' own skins fill theirs."""
    mesh = OUT.parent / 'land'
    for f in mesh.glob('*.glb'):
        if not f.stem.startswith('Cliff'):
            f.unlink()
    placed = json.loads((OUT / 'cliffs.json').read_text())
    bare = np.load(OUT / 'bare.npz')
    hole = dict(far='mid', mid='near', near='home', home=None)
    jobs = []
    for grid, (n, d) in GRIDS.items():
        h = np.load(OUT / f'{grid}.npy')
        a = axis(grid)
        gy, gx = np.gradient(h, d)
        size = 512
        inner = GRIDS[hole[grid]][0] * GRIDS[hole[grid]][1] / 2 if hole[grid] else 0
        open_ = bare[grid] if grid in bare.files else None
        if grid == 'home':
            x, y = coords('home')
            open_ = cv2.erode(cv2.remap(bare['near'], (x / 2 + 1535.5).astype(F), (y / 2 + 1535.5).astype(F), cv2.INTER_NEAREST), np.ones((3, 3)))
        for ty in range(0, n, size):
            for tx in range(0, n, size):
                jobs.append((grid, n, d, h, a, gx, gy, size, inner, open_, tx, ty))

    def one(job):
        grid, n, d, h, a, gx, gy, size, inner, open_, tx, ty = job
        xs, ys = np.s_[tx:min(tx + size + 1, n)], np.s_[ty:min(ty + size + 1, n)]
        X, Y = np.meshgrid(a[xs], a[ys])
        Z = h[ys, xs]
        k, m = Z.shape
        v = (np.arange(k - 1)[:, None] * m + np.arange(m - 1)).astype(np.uint32)
        cx, cy = (X[:-1, :-1] + X[1:, 1:]) / 2, (Y[:-1, :-1] + Y[1:, 1:]) / 2
        # The finer grid's last cell centre lies half a cell inside its edge; a small overlap hides the join
        keep = np.maximum(np.abs(cx), np.abs(cy)) > inner - 1.5 * d if inner else np.ones_like(cx, bool)
        top = np.maximum(np.maximum(Z[:-1, :-1], Z[1:, 1:]), np.maximum(Z[:-1, 1:], Z[1:, :-1]))
        keep &= top > SEA - 60
        if open_ is not None:
            o = open_[ys, xs]
            keep &= ~((o[:-1, :-1] & o[1:, 1:] & o[:-1, 1:] & o[1:, :-1]) > 0)
        if not keep.any():
            return 0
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
    count = sum(POOL.map(one, jobs))
    # The water: rings that widen toward the horizon, on a round Earth
    r = np.concatenate([[0], np.geomspace(12, 170000, 760)])
    t = np.linspace(0, 2 * np.pi, 721)
    X, Y = np.outer(r, np.cos(t)) + 60, np.outer(r, np.sin(t)) + 200
    P = np.stack([X, Y, SEA - droop(X, Y)], -1).reshape(-1, 3)
    q = (np.arange(len(r) - 1)[:, None] * 721 + np.arange(720)).ravel()
    tri = np.concatenate([np.stack([q, q + 721, q + 722], 1), np.stack([q, q + 722, q + 1], 1)])
    glb.write(mesh / 'Sea.glb', [('sea', P, np.tile([0, 0, 1.0], (len(P), 1)), P[:, :2] / 100, tri)])
    placed['Sea'] = (0, 0, 0)
    placed |= water(mesh)
    (OUT / 'tiles.json').write_text(json.dumps(placed))
    say(f'{len(placed)} tiles, {count / 1e6:.1f} million triangles')


def downhill(h, x, y, reach=9000):
    """The way water takes from a point to the lake, a step at a time."""
    n, d = GRIDS['near']
    look = lambda a, b: sample(h, np.asarray(a, float), np.asarray(b, float), d)
    pts, way = [(x, y)], None
    ang = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    for _ in range(1500):
        x, y = pts[-1]
        z = float(look(x, y))
        if z < SEA + 0.4 or max(abs(x), abs(y)) > n * d / 2 - 60:
            break
        for r in (5.0, 9.0, 16.0, 28.0, 50.0, 90.0):
            zs = look(x + np.cos(ang) * r, y + np.sin(ang) * r)
            score = (zs - z) / r
            if way is not None:
                score = score - 0.05 * np.cos(ang - way)
            i = int(score.argmin())
            if zs[i] < z - 0.02 * r:
                break
        way = ang[i]
        for t in np.arange(4.0, r + 0.1, 4.0) if r > 5 else (r,):
            pts.append((x + np.cos(way) * t, y + np.sin(way) * t))
    p = np.array(pts)
    for _ in range(3):
        p[1:-1] = p[1:-1] * 0.5 + (p[:-2] + p[2:]) * 0.25
    return p


def drop(t, limit=27.0):
    """How far water has fallen after t seconds, held back by the air."""
    return limit ** 2 / 9.81 * np.log(np.cosh(9.81 * t / limit))


def leap(d):
    """How far from the lip falling water has been carried by its own run."""
    return 2.6 * np.sqrt(np.minimum(d, 50) / 4.9) + 0.02 * d


def brooks():
    """Finds each fall and its way to the lake, digs a pool where it lands, and a bed that goes down in steps, pool after pool."""
    rng = np.random.default_rng(77)
    # Always dig in the dry land that shape() left
    H = {}
    for grid in ('near', 'home'):
        dry = OUT / f'{grid}_dry.npy'
        if not dry.exists():
            np.save(dry, np.load(OUT / f'{grid}.npy'))
        H[grid] = np.load(dry)
    h = H['near']
    n, d = GRIDS['near']
    soft = cv2.GaussianBlur(h, (0, 0), 1.2)
    info = json.loads((OUT / 'places.json').read_text())
    info['found'], ways = [], {}
    built = OUT.parent / 'lands.json'
    homes = [(*i['at'][:2], 12.5) for i in json.loads(built.read_text()) if i['mesh'].startswith(('House', 'Windmill'))] if built.exists() else []
    for name, x, y, wide in info['falls']:
        if max(abs(x), abs(y)) > n * d / 2 - 100:
            continue
        # The true lip near the marked place: the highest edge with the deepest drop beside it
        g = np.arange(-90, 91, 6.0)
        gx, gy = (v.ravel() for v in np.meshgrid(g + x, g + y))
        a = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        fell = np.max([sample(soft, gx, gy, d) - sample(soft, gx + np.cos(q) * 45, gy + np.sin(q) * 45, d) for q in a], axis=0)
        if fell[len(fell) // 2] < 60:
            i = int((fell - 0.5 * np.hypot(gx - x, gy - y)).argmax())
            x, y = gx[i], gy[i]
        p = downhill(soft, x, y)
        run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        z = sample(h, p[:, 0], p[:, 1], d)
        slope = -np.gradient(z, np.maximum(run, 1e-3) + np.arange(len(run)) * 1e-6)
        a = max(np.flatnonzero(slope > 1.3)[0] - 1, 0)
        flat = [i for i in range(a + 2, len(p) - 6) if slope[i:i + 5].max() < 0.95]
        b = flat[0] if flat else len(p) - 1
        top, lip = float(z[a]), p[a]
        out = p[b] - lip
        reach = np.hypot(*out)
        out = out / reach
        # The water lands where its leap or the wall's own slope takes it, and the pool lies just beyond
        R = wide * 0.75 + 3.5
        land = max(reach, leap(top - z[b]))
        centre = lip + out * (land + R * 0.35)
        level = float(sample(soft, *centre, d)) - 0.7
        # From the pool on: a point every metre, with a little wander
        rest = p[b:][np.hypot(*(p[b:] - centre).T) > R * 0.8]
        q = np.concatenate([[centre - out * R, centre, centre + (rest[0] - centre) / np.hypot(*(rest[0] - centre)) * R], rest])
        run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
        s = np.arange(0, run[-1], 1.0)
        q = np.stack([np.interp(s, run, q[:, k]) for k in (0, 1)], 1)
        side = np.gradient(q, axis=0)[:, ::-1] * [-1, 1]
        side /= np.linalg.norm(side, axis=1)[:, None]
        sway = noise(s, s * 0 + wide * 91, 26, 81, 2) * 3.2 * step(R * 2, R * 2 + 25, s)
        q = q + side * sway[:, None]
        # Round the houses, not through them
        for _ in range(60):
            for hx, hy, r in homes:
                o = q - [hx, hy]
                l = np.hypot(*o.T)
                on = l < r
                if on.any():
                    i = np.flatnonzero(on)
                    # All of the bend goes past on the same side
                    way = np.sign(np.sum(o[i] * side[i], 1).sum()) or 1
                    q[i] += side[i] * (way * np.minimum(r - l[i], 0.6))[:, None]
            q[1:-1] = q[1:-1] * 0.5 + (q[:-2] + q[2:]) * 0.25
        for _ in range(3):
            q[1:-1] = q[1:-1] * 0.5 + (q[:-2] + q[2:]) * 0.25
        ground = sample(soft, q[:, 0], q[:, 1], d)
        steep = np.clip(-np.gradient(cv2.GaussianBlur(ground.astype(F)[:, None], (1, 0), 0, sigmaY=6)[:, 0]), 0.01, 1.2)
        zs, now, since, room = np.empty(len(q)), level, 0.0, 5.0
        for i in range(len(q)):
            want = float(ground[i]) - 0.40
            # Little pools and drops no higher than a step; between them the water slides down with the slope
            if s[i] > 2 * R and (since > room and want < now - 0.12 or want < now - 0.55):
                now, since, room = want, 0.0, rng.uniform(2.5, 8)
            since += 1
            now = max(now - (0.012 if s[i] < 2 * R else 0.012 + 0.6 * max(steep[i] - 0.05, 0)), SEA)
            zs[i] = now = min(now, zs[i - 1]) if i else now
            if now <= SEA and s[i] > 2 * R:
                break
        # A little way on under the lake
        m = min(i + 12, len(q))
        zs[i:m] = SEA
        q, zs, s, steep = q[:m], zs[:m], s[:m], steep[:m]
        w = (wide * 0.26 + 1.0) * (1 + 0.28 * noise(s, s * 0 + 5, 11, 82, 2))
        basin = np.sqrt(np.clip(1 - ((s - R) / R) ** 2, 0, 1)) * R
        w = np.maximum(w * step(R, R * 2, s), basin)
        deep = np.where(s < 2 * R, 0.6 + 1.3 * basin / R, 0.55)
        ways[name] = np.stack([q[:, 0], q[:, 1], zs, w, deep, steep, s], 1)
        info['found'].append(dict(name=name, top=[*map(float, lip), top], foot=[*map(float, lip + out * land), level], out=[*map(float, out)], land=float(land), pool=[*map(float, centre), float(R)], wide=wide))
        say(f'{name}: falls {top - level:.0f} m into a pool, then {len(q)} m of stream, {int((np.diff(zs) < -0.15).sum())} steps')
    for grid, g in H.items():
        n, d = GRIDS[grid]
        x0 = (-n / 2 + 0.5) * d
        near, lev, bed = np.full((n, n), 9, F), np.zeros((n, n), F), np.zeros((n, n), F)
        for way in ways.values():
            for px, py, z, w, deep in way[:, :5]:
                w = max(w, 1.3 * d)
                R = int(np.ceil(w * 3.2 / d)) + 1
                i, j = int(round((px - x0) / d)), int(round((py - x0) / d))
                if not (R < i < n - R - 1 and R < j < n - R - 1):
                    continue
                sl = np.s_[j - R:j + R + 1, i - R:i + R + 1]
                oy, ox = np.mgrid[j - R:j + R + 1, i - R:i + R + 1]
                q = (np.hypot(ox * d + x0 - px, oy * d + x0 - py) / w).astype(F)
                on = q < near[sl]
                near[sl] = np.where(on, q, near[sl])
                lev[sl] = np.where(on, z, lev[sl])
                bed[sl] = np.where(on, deep, bed[sl])
        dug = np.where(near < 1, lev - bed * (1 - near ** 2), lev + 0.16 * (near - 1))
        # Banks come down to the water; where the ground is lower, it is built up more gently
        mix = np.where(g > lev, step(2.0, 1.0, near), step(3.1, 1.25, near)) * (near < 8)
        # Under the lake its own bed is deep enough
        mix = np.where((lev <= SEA + 0.02) & (g < SEA - 0.3), 0, mix)
        np.save(OUT / f'{grid}.npy', (g * (1 - mix) + dug * mix).astype(F))
        np.save(OUT / f'wade_{grid}.npy', near)
    np.savez(OUT / 'ways.npz', **ways)
    (OUT / 'places.json').write_text(json.dumps(info))


def cards(P, across, up, wide, high, *more):
    """Upright cards centred at P. more: pairs of numbers each card's four corners share."""
    k = len(P)
    cu, cv_ = np.array([0, 1, 1, 0.0]), np.array([0, 0, 1, 1.0])
    pts = P[:, None] + across[:, None] * ((cu - 0.5)[None, :, None] * wide[:, None, None]) + up * ((cv_ - 0.5)[None, :, None] * high[:, None, None])
    uv = [np.tile(np.stack([cu, cv_], 1), (k, 1))] + [np.repeat(np.stack(np.broadcast_arrays(*m), -1).reshape(k, 2), 4, 0) for m in more]
    i = np.arange(k)[:, None] * 4
    return pts.reshape(-1, 3), uv, np.concatenate([i + [0, 1, 2], i + [0, 2, 3]])


def water(mesh):
    """The falls, the mist they raise, and the streams that carry them to the lake."""
    rng = np.random.default_rng(78)
    info, ways = json.loads((OUT / 'places.json').read_text()), np.load(OUT / 'ways.npz')
    walls = json.loads((OUT / 'cliffs.json').read_text())
    h, d = np.load(OUT / 'near.npy'), GRIDS['near'][1]
    up, placed = np.array([0, 0, 1.0]), {}
    for f in info['found']:
        name, wide, lip, top = f['name'], f['wide'] * 1.5, np.array(f['top'][:2]), f['top'][2]
        out, land, level = np.array(f['out']), f['land'], f['foot'][2]
        side, high = np.array([-out[1], out[0]]), top - level
        mid = lip + out * land * 0.5
        # How far the rock stands out below the lip, at each metre of the way down
        far = np.arange(0, land + 14, 0.5)
        line = lip + out * far[:, None]
        wall = np.minimum.accumulate(sample(h, line[:, 0], line[:, 1], d))
        down = np.arange(0, high + 1, 1.0)
        rock = np.array([far[max(np.searchsorted(-wall, -(top - q)) - 1, 0)] for q in down])
        for k, (mx, my, _) in walls.items():
            if '_near_' in k and max(abs(mx - mid[0]), abs(my - mid[1])) < 1100:
                p = glb.points(mesh / f'{k}.glb')
                q = p[:, :2] + [mx, my] - lip
                a, b, c = q @ out, q @ side, top - (p[:, 2] + droop(p[:, 0] + mx, p[:, 1] + my))
                on = (np.abs(b) < wide * 0.6) & (a > -3) & (a < land + 10) & (c > 1) & (c < high)
                np.maximum.at(rock, c[on].astype(int), a[on])
        rock = np.maximum.accumulate(rock)
        # It springs clear, strikes whatever stands in its way, and goes on from there
        away = np.minimum(np.maximum(leap(down), rock + 1.0), land + 6)
        away = np.maximum(away, cv2.GaussianBlur(away.astype(F)[:, None], (1, 0), 0, sigmaY=5)[:, 0])
        lead = lambda q: np.interp(q, down, away)
        spread = lambda q: wide * (0.75 + 0.95 * (q / high) ** 0.75)
        place = lambda q, u: np.stack([*(lip + out * lead(q)[..., None] + side * (u * spread(q) / 2)[..., None]).T], -1)
        parts = []
        # A sheet at the lip, which tears as it drops
        t = np.linspace(0, 1, int(high / 2.5) + 2)
        u = np.linspace(-1, 1, 13)
        for s in range(2):
            q = np.maximum(t * high * 0.9, 0)
            c = lip + out * (lead(q) + 0.5 + 0.8 * s)[:, None]
            P = c[:, None] + side * (u[None, :, None] * (spread(q) * (0.42 + 0.1 * s))[:, None, None]) + out * ((1 - u ** 2) * (0.7 + s))[None, :, None]
            Z = np.broadcast_to((top + 0.4 - q)[:, None], P.shape[:2]) - droop(P[..., 0], P[..., 1])
            i = (np.arange(len(t) - 1)[:, None] * 13 + np.arange(12)).ravel()
            tri = np.concatenate([np.stack([i, i + 1, i + 14], 1), np.stack([i, i + 14, i + 13], 1)])
            uv = np.stack(np.broadcast_arrays(u[None] * 0.5 + 0.5, q[:, None]), -1).reshape(-1, 2)
            uv2 = np.stack(np.broadcast_arrays(t[:, None], np.full((1, 13), s / 3 + 0.05)), -1).reshape(-1, 2)
            zero = np.zeros_like(uv)
            Q = np.concatenate([P, Z[..., None]], -1).reshape(-1, 3)
            parts.append(('fall', Q, np.tile([*out, 0.25], (len(Q), 1)), [uv, uv2, zero, zero], tri))
        # Comets of white water. Each card carries its water only as far as the next card's place, then takes up the one behind
        beat = 0.42
        times = np.arange(0, 60, beat)
        times = times[drop(times) < high + 4]
        deep = np.minimum(drop(times), high)
        for lane in range(int(wide * 2.4) + 14):
            u0, w0 = rng.uniform(-1, 1), rng.uniform(0, 6.28)
            # The lane's number is also its place across the fall, so neighbours can fall together
            seed = u0 * 0.5 + 0.5
            u = np.clip(u0 * 0.9 + 0.30 * np.sin(deep / 47 + u0 * 2) * (deep / high) + 0.12 * np.sin(deep / 23 + w0), -1.25, 1.25)
            p = place(deep, u) + out * (rng.normal(0.6, 1.3) * (0.25 + deep / high))[:, None]
            p = np.concatenate([p, (top + 0.2 - deep)[:, None] - droop(p[:, 0], p[:, 1])[:, None]], 1)
            v = np.diff(p, axis=0)
            p, k = p[:-1], len(p) - 1
            part = deep[:-1] / high
            yaw = rng.uniform(-0.7, 0.7)
            a = np.tile([*(side * np.cos(yaw) + out * np.sin(yaw)), 0], (k, 1))
            size = wide * (0.26 + 0.50 * part) * rng.uniform(0.7, 1.35)
            pts, uv, tri = cards(p, a, up, size, -v[:, 2] * 1.9 + size * 0.9 + 0.6, (np.full(k, seed), np.arange(k)), (v[:, 0], v[:, 1]), (v[:, 2], part))
            parts.append(('plume', pts, np.tile([*out, 0.35], (len(pts), 1)), uv, tri))
        # Mist: puffs that are born where the water strikes, swell, drift outward and thin away
        power = np.clip(high / 250, 0.5, 1.5)
        foot = lip + out * lead(np.array(high))
        k = 64
        born = np.stack([rng.normal(0, 1, k) * wide * 0.7, rng.uniform(-1, 1, k) * wide * 0.3 + 1, rng.uniform(0, 1, k) ** 2 * 26 * power], 1)
        aloft = rng.random(k) < 0.35
        born[:, 2] = np.where(aloft, rng.uniform(0.05, 0.5, k) * high, born[:, 2])
        p = foot + side * born[:, :1] + out * born[:, 1:2]
        p[aloft] = place(high - born[aloft, 2], rng.uniform(-1, 1, aloft.sum()))
        p = np.concatenate([p, (level + 0.8 + born[:, 2])[:, None] - droop(p[:, 0], p[:, 1])[:, None]], 1)
        a = rng.uniform(-1.1, 1.1, k)
        speed = rng.uniform(1.2, 4.2, k) * power * np.where(aloft, 0.5, 1)
        vel = out * (np.cos(a) * speed)[:, None] + side * (np.sin(a) * speed)[:, None]
        pts, uv, tri = cards(p, np.tile([1.0, 0, 0], (k, 1)), up, np.ones(k), np.ones(k), (rng.random(k), rng.uniform(7, 13, k)), (vel[:, 0], vel[:, 1]), (np.where(aloft, -1.5, rng.uniform(0.3, 1.8, k)), rng.uniform(13, 26, k) * power))
        parts.append(('mist', pts, np.tile([*out, 0.6], (len(pts), 1)), uv, tri))
        m = [*(lip + out * land * 0.5), 0]
        glb.write(mesh / f'Fall_{name}.glb', [(q[0], q[1] - m, *q[2:]) for q in join(parts)])
        placed[f'Fall_{name}'] = (float(m[0]), float(m[1]), 0.0)
        # The stream. Its second coordinate counts the seconds the water has been under way, so patterns ride along without tearing
        x, y, zs, w, _, _, s = ways[name].T
        t = np.gradient(np.stack([x, y], 1), axis=0)
        t /= np.linalg.norm(t, axis=1)[:, None]
        nrm = np.stack([-t[:, 1], t[:, 0]], 1)
        smooth = lambda v, k: cv2.GaussianBlur(v.astype(F)[:, None], (1, 0), 0, sigmaY=k)[:, 0]
        zs = np.minimum(smooth(zs, 0.7), zs + 0.10)
        fall = np.clip(-np.gradient(smooth(zs, 0.8)), 0, 2)
        R = f['pool'][2]
        churn = np.maximum(np.exp(-((s - R * 0.75) / (R * 0.65)) ** 2), np.clip(smooth(np.concatenate([[0], -np.diff(zs)]), 1.2) * 2.4 - 0.05, 0, 1))
        speed = 0.7 + 2.6 * np.sqrt(fall)
        u = np.linspace(-1, 1, 11)
        P = np.stack([x, y], 1)[:, None] + nrm[:, None] * (u[None, :, None] * (np.maximum(w, 0.4) * 1.32)[:, None, None])
        Z = np.broadcast_to(zs[:, None], P.shape[:2]) - droop(P[..., 0], P[..., 1])
        Q = np.concatenate([P, Z[..., None]], -1).reshape(-1, 3)
        i = (np.arange(len(s) - 1)[:, None] * 11 + np.arange(10)).ravel()
        tri = np.concatenate([np.stack([i, i + 12, i + 1], 1), np.stack([i, i + 11, i + 12], 1)])
        under = np.concatenate([[0], np.cumsum(1 / speed[1:])])
        pair = lambda a, b: np.stack(np.broadcast_arrays(a, b), -1).reshape(-1, 2)
        uv = [pair(u[None] * 0.5 + 0.5, under[:, None]), pair(fall[:, None], np.broadcast_to(churn[:, None], (len(s), 11))), pair((w[:, None] * 1.32), np.broadcast_to(speed[:, None], (len(s), 11)))]
        n = np.gradient(Z.astype(float), axis=0)
        N = np.stack([-t[:, None, 0] * n, -t[:, None, 1] * n, np.ones_like(n)], -1).reshape(-1, 3)
        N /= np.linalg.norm(N, axis=1)[:, None]
        glb.write(mesh / f'Brook_{name}.glb', [('brook', Q - m, N, uv, tri)])
        placed[f'Brook_{name}'] = (float(m[0]), float(m[1]), 0.0)
        say(f'{name}: {sum(len(q[4]) for q in parts)} triangles of falling water, {len(tri)} of stream')
    return placed


def join(parts):
    """Gathers pieces of one material into one."""
    out = []
    for m in dict.fromkeys(q[0] for q in parts):
        mine, at, tris = [q for q in parts if q[0] == m], 0, []
        for q in mine:
            tris.append(q[4] + at)
            at += len(q[1])
        out.append((m, np.concatenate([q[1] for q in mine]), np.concatenate([q[2] for q in mine]), [np.concatenate([q[3][k] for q in mine]) for k in range(len(mine[0][3]))], np.concatenate(tris)))
    return out


def cragginess(grid):
    """How upright the land is, and where the walls need a skin of their own."""
    h = np.load(OUT / f'{grid}.npy')
    n, d = GRIDS[grid]
    gy, gx = np.gradient(cv2.GaussianBlur(h, (0, 0), 0.8), d)
    steep = np.hypot(gx, gy)
    lean = (1 / np.sqrt(1 + steep ** 2)).astype(F)
    x, y = coords(grid)
    calm = np.zeros_like(h)
    for k, (sx, sy, z, r, blend) in SITES.items():
        calm = np.maximum(calm, step(r + 14, r + 4, np.hypot(x - sx, y - sy)))
    wide = cv2.GaussianBlur(step(1.05, 2.1, steep).astype(F), (0, 0), 1.6)
    amp = np.clip(wide * 1.25 - 0.10, 0, 1) * (1 - calm) * step(SEA - 1, SEA + 6, h)
    core = cv2.morphologyEx((amp > 0.02).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3)))
    # Small knobs are fine as they are
    count, label, stats, _ = cv2.connectedComponentsWithStats(core, connectivity=8)
    core = (stats[label, cv2.CC_STAT_AREA] * d * d > 900) & (label > 0)
    keep = cv2.dilate(core.astype(np.uint8), np.ones((7, 7)))
    amp = amp * cv2.GaussianBlur(cv2.dilate(core.astype(np.uint8), np.ones((3, 3))).astype(F), (0, 0), 1.0)
    return h, lean, amp.astype(F), keep, core


def cliffs():
    """Skins for the upright walls, with cracks, corners and ledges that a height map cannot hold."""
    dll, mesh = native(), OUT.parent / 'land'
    for f in mesh.glob('Cliff_*.glb'):
        f.unlink()
    placed, bare = {}, {}
    for grid, cell, block, tile in (('near', 1.7, 60, 768), ('mid', 5.0, 64, 3840)):
        n, d = GRIDS[grid]
        h, lean, amp, keep, core = cragginess(grid)
        bare[grid] = cv2.erode(keep, np.ones((3, 3)))
        around = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5) if grid == 'near' else (3, 3))
        top, bottom = (cv2.GaussianBlur(f(h, around), (0, 0), 0.7) for f in (cv2.dilate, cv2.erode))
        a = axis(grid)
        half = n * d / 2
        inner = GRIDS['near'][0] * GRIDS['near'][1] / 2 if grid == 'mid' else 0
        reach = half - 30 if grid == 'near' else 10500
        jobs = {}
        size = cell * block
        k = int(reach // size)
        # Only cut the land away where a skin takes its place
        bare[grid] *= np.maximum(*np.abs(np.meshgrid(a, a))) < k * size - 3 * d
        low, high = (f(h, np.ones((int(size / d) + 6,) * 2)) for f in (cv2.erode, cv2.dilate))
        some = cv2.dilate(keep, np.ones((int(size / d) + 4,) * 2))
        for j in range(-k, k):
            for i in range(-k, k):
                x, y = i * size, j * size
                if max(abs(x + size / 2), abs(y + size / 2)) + size / 2 < inner - 20:
                    continue
                u, v = int((x + size / 2) / d + n / 2), int((y + size / 2) / d + n / 2)
                if some[v, u]:
                    jobs.setdefault((int(np.floor(x / tile)), int(np.floor(y / tile))), []).append((x, y, float(low[v, u]) - 12, float(high[v, u]) + 12))

        def one(item):
            key, blocks = item
            P, N, T, at = [], [], [], 0
            room = 1_500_000
            p, q, t, m = np.empty((room, 3), F), np.empty((room, 3), F), np.empty((room * 2, 3), np.uint32), ctypes.c_int()
            skip = keep if not inner else keep * (np.maximum(*np.abs(np.meshgrid(a, a))) > inner - 6)
            kf = skip.astype(F)
            for x, y, z0, z1 in blocks:
                z0 = np.floor(z0 / cell) * cell
                c = dll.cliff(ptr(h), ptr(top), ptr(bottom), ptr(lean), ptr(amp), ptr(kf), n, cf(d), cf(x), cf(y), cf(z0), cf(cell), block, block, int((z1 - z0) / cell) + 1, ptr(p), ptr(q), t.ctypes.data_as(ctypes.c_void_p), room, room * 2, ctypes.byref(m))
                if m.value:
                    used, inv = np.unique(t[:m.value], return_inverse=True)
                    P.append(p[used].copy()), N.append(q[used].copy()), T.append(inv.reshape(-1, 3) + at)
                    at += len(used)
            if not T:
                return 0
            P, N, T = np.concatenate(P), np.concatenate(N), np.concatenate(T)
            mx, my = float(P[:, 0].mean()), float(P[:, 1].mean())
            z = P[:, 2] - droop(P[:, 0], P[:, 1])
            Q = np.stack([P[:, 0] - mx, P[:, 1] - my, z], 1)
            name = f'Cliff_{grid}_{key[0]}_{key[1]}'.replace('-', 'm')
            glb.write(mesh / f'{name}.glb', [('land', Q, N, Q[:, :2] / 10, T)])
            placed[name] = (mx, my, 0.0)
            return len(T)
        counts = list(ThreadPoolExecutor(6).map(one, jobs.items()))
        say(f'{grid}: {len(jobs)} tiles of cliff, {sum(counts) / 1e6:.1f} million triangles, largest {max(counts) / 1e6:.1f}')
    np.savez_compressed(OUT / 'bare.npz', **bare)
    (OUT / 'cliffs.json').write_text(json.dumps(placed))


def sample(a, x, y, d):
    """Reads a grid of cell size d at any number of places."""
    n = len(a)
    u, v = np.clip(x / d + n / 2 - 0.5, 0, n - 1.001), np.clip(y / d + n / 2 - 0.5, 0, n - 1.001)
    i, j = u.astype(np.int64), v.astype(np.int64)
    p, q = u - i, v - j
    return (a[j, i] * (1 - p) + a[j, i + 1] * p) * (1 - q) + (a[j + 1, i] * (1 - p) + a[j + 1, i + 1] * p) * q




def picture(grid):
    """The aerial photograph at a grid's cells, 0 to 1, with its baked shadows lifted."""
    n, d = GRIDS[grid]
    name = dict(home='near', near='near', mid='mid', far='far')[grid]
    X, Y = there(*coords(grid))
    total = None
    for k, side, m, reach in (('far', 26.0, 6000, None), ('mid', 3.75, 8000, 14900.0), ('near', 1.5, 8000, 5950.0)):
        q = None if reach is None else np.maximum(np.abs(X), np.abs(Y))
        if reach and q.min() > reach or (k == 'near' and grid not in ('near', 'home')) or (k == 'mid' and grid == 'far'):
            continue
        a = np.load(SRC / 'photo' / f'{k}.npy')
        blur = d / side
        if blur > 1.5:
            a = cv2.GaussianBlur(a, (0, 0), blur * 0.45)
        c = cv2.remap(a, (X / side + m / 2 - 0.5).astype(F), (Y / side + m / 2 - 0.5).astype(F), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(F)
        total = c if total is None else total + (c - total) * step(reach, reach * 0.95, q)[..., None]
    return total[..., ::-1] / 255


def growth(grid):
    """Reads the photograph: how thickly trees stand (dark and green), and where the ground is open and green."""
    c = picture(grid)
    d = GRIDS[grid][1]
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    light = r * 0.3 + g * 0.6 + b * 0.1
    green = (2 * g - r - b) / np.maximum(r + g + b, 0.05)
    tree = step(0.40, 0.27, light) * step(0.005, 0.045, green)
    soft = lambda a, m: cv2.GaussianBlur(a.astype(F), (0, 0), max(m / d, 0.5))
    return c, np.clip(soft(tree, 9) * 1.35, 0, 1), soft(step(-0.02, 0.05, green) * step(0.2, 0.34, light), 6)


def clearings(x, y, track):
    """Open ground round the sites and paths, and before the library's door, where the view is."""
    c = step(0.0, 0.35, track)
    for k, (sx, sy, z, r, blend) in SITES.items():
        if k != 'polymnia':
            c = np.maximum(c, step(r + 14, r + 4, np.hypot(x - sx, y - sy) + noise(x, y, 22, 205, 3) * 5))
    ahead, aside = x * 0.809 + y * 0.588, -x * 0.588 + y * 0.809
    wide = 24 + 0.36 * np.clip(ahead, 0, None) + 12 * noise(x, y, 60, 206, 3)
    return np.maximum(c, step(1.0, 0.8, np.abs(aside) / wide) * (ahead > -20) * step(470, 380, ahead + 60 * noise(x, y, 90, 209, 3)))


def masks():
    """What grows and lies where, as pictures the ground's material reads: wet, path, woods, meadow. The photograph's colours, and the height for the lake's shallows."""
    m = np.load(OUT / 'marks.npz')
    info = json.loads((OUT / 'places.json').read_text())
    tex = OUT.parent / 'tex'
    byte = lambda a: (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    for grid, side in (('far', 4096), ('mid', 8192), ('near', 4096), ('home', 2048)):
        if len(sys.argv) > 1 and 'closer' in sys.argv and grid in ('far', 'mid'):
            continue
        n, d = GRIDS[grid]
        h = np.load(OUT / f'{grid}.npy')
        x, y = coords(grid)
        gy, gx = np.gradient(cv2.GaussianBlur(h, (0, 0), 1.0), d)
        steep = np.hypot(gx, gy)
        c, w, green = growth(grid)
        track = dict(near=m['track'], home=m['track_home']).get(grid, np.zeros_like(h))
        w = w * step(1.7, 1.2, steep) * step(SEA + 0.8, SEA + 3.5, h)
        if grid in ('near', 'home'):
            # The land that used to be the river's edge is lake shore now; let the woods come down to it
            shore = np.exp(-((h - SEA - 5) / 4) ** 2) * step(0.35, 0.15, steep) * step(-0.15, 0.35, noise(x, y, 80, 204, 4))
            w = np.maximum(w, shore * 0.75 * step(SEA + 1.2, SEA + 3, h))
            q = np.hypot(x, y)
            w = np.where(q < 330, np.maximum(w, 0.9 * step(-0.45, 0.0, noise(x, y, 70, 207, 4)) * step(SEA + 1.2, SEA + 3, h) * step(330, 270, q)), w)
            glade = step(500, 380, q)
            w = w * (1 - glade * step(0.02, 0.40, noise(x, y, 85, 208, 3))) * (1 - clearings(x, y, track))
        wet = np.zeros_like(h)
        if grid in ('near', 'home'):
            wet = step(1.9, 1.2, np.load(OUT / f'wade_{grid}.npy'))
        meadow = step(0.75, 0.35, steep) * step(SEA + 0.7, SEA + 2.0, h) * (0.6 + 0.4 * step(-0.4, 0.4, noise(x, y, 60, 210, 4)))
        img = np.stack([byte(v) for v in (w, track, wet, meadow)], -1)
        # OpenCV writes blue first, so the game reads wet, path, woods, meadow; rows run north to south, as Unreal's Y does
        cv2.imwrite(str(tex / f'land_{grid}_M.png'), cv2.resize(img, (min(side, 4096),) * 2, interpolation=cv2.INTER_LINEAR)[::-1], [cv2.IMWRITE_PNG_COMPRESSION, 2])
        if grid != 'home':
            # Lift the shadows the photograph was taken with, so the game's own sun can cast them
            light = c @ np.array([0.3, 0.6, 0.1], F)
            around = cv2.GaussianBlur(light, (0, 0), 40 / d if grid != 'far' else 2.0)
            dark = step(0.26, 0.10, around) * step(0.10, -0.02, (2 * c[..., 1] - c[..., 0] - c[..., 2]) / np.maximum(c.sum(-1), 0.05))
            gain = 1 + dark * np.clip(0.42 / np.maximum(around, 0.06) - 1, 0, 3.2)
            warm = 1 + dark[..., None] * np.array([0.14, 0.02, -0.16], F)
            c = np.clip(c * gain[..., None] * warm, 0, 1)
            # The lake covers what the photograph shows of the old river and its bars
            cv2.imwrite(str(tex / f'land_{grid}_C.png'), cv2.resize(byte(c)[..., ::-1], (side, side), interpolation=cv2.INTER_LINEAR)[::-1], [cv2.IMWRITE_PNG_COMPRESSION, 2])
        if grid != 'far':
            deep = np.clip((h - SEA + 40) / 60, 0, 1)
            cv2.imwrite(str(tex / f'depth_{grid}_H.png'), (cv2.resize(deep, (2048, 2048), interpolation=cv2.INTER_AREA)[::-1] * 65535).astype(np.uint16))
        np.savez(OUT / f'grow_{grid}.npz', woods=w.astype(F), meadow=meadow.astype(F), green=green, steep=steep.astype(F))
        say(f'masks {grid}: woods over {float((w > 0.4).mean()) * 100:.0f}%')


def scatter():
    """Where every tree, bush, log, rock and bed of grass stands. Runs after lands.py, so that nothing grows through a house."""
    rng = np.random.default_rng(31)
    G = {k: dict(np.load(OUT / f'grow_{k}.npz')) | dict(h=np.load(OUT / f'{k}.npy')) for k in ('home', 'near', 'mid')}
    m = np.load(OUT / 'marks.npz')
    G['home']['track'], G['near']['track'] = m['track_home'], m['track']
    for g in G.values():
        g['gy'], g['gx'] = np.gradient(cv2.GaussianBlur(g['h'], (0, 0), 1.5))
    bare = np.load(OUT / 'bare.npz')['near'].astype(F)
    under = cv2.GaussianBlur(cv2.dilate(bare, np.ones((61, 61))), (0, 0), 14)
    info = json.loads((OUT / 'places.json').read_text())

    def read(what, x, y, grid=None):
        """From the finest grid that holds each place."""
        if grid:
            return sample(G[grid][what], x, y, GRIDS[grid][1])
        a = sample(G['near'][what], x, y, 2.0)
        i = np.maximum(np.abs(x), np.abs(y)) < 758
        if i.any():
            a = a.copy()
            a[i] = sample(G['home'][what], x[i], y[i], 0.75)
        return a

    # What has been built, and the room it needs
    room = dict(House0=7.5, House1=6.5, House2=7.5, Windmill=8, Arch=5, Doric=1.5, DoricBroken=1.5, ColumnDrum=1.2, Boat=0)
    built = [(i['at'][0], i['at'][1], room.get(i['mesh'], 1.5) * max(i['scale'][0], 0.8)) for i in json.loads((OUT.parent / 'lands.json').read_text()) if i['mesh'] in room] if (OUT.parent / 'lands.json').exists() else []
    taken, wade = np.zeros((2048, 2048), F), np.load(OUT / 'wade_near.npy')
    X, Y = coords('home')
    for bx, by, r in built:
        i, j, k = int(bx / 0.75 + 1024), int(by / 0.75 + 1024), int(r / 0.75) + 5
        if r and k < i < 2048 - k and k < j < 2048 - k:
            s = np.s_[j - k:j + k, i - k:i + k]
            taken[s] = np.maximum(taken[s], step(r + 1.5, r, np.hypot(X[s] - bx, Y[s] - by)))
    G['home']['taken'], G['near']['taken'] = taken, np.zeros((2, 2), F)
    clear = {k: clearings(*coords(k), G[k]['track']) for k in ('home', 'near')}
    G['home']['clear'], G['near']['clear'] = clear['home'], clear['near']

    def free(x, y):
        i = np.maximum(np.abs(x), np.abs(y)) < 758
        t = np.zeros(x.shape)
        t[i] = sample(taken, x[i], y[i], 0.75)
        return (1 - t) * step(1.15, 1.7, sample(wade, x, y, 2.0))

    def jitter(gap, reach, middle=(0, 0)):
        a = np.arange(-reach, reach, gap)
        x, y = (v.ravel() for v in np.meshgrid(a, a))
        return x + rng.uniform(-0.48, 0.48, x.size) * gap + middle[0], y + rng.uniform(-0.48, 0.48, y.size) * gap + middle[1]
    out = {}

    def keep(kind, x, y, scale, sink=0.0, lean=0.0, spin=None, grid=None):
        if not len(x):
            return
        d = lambda k: np.where(np.maximum(np.abs(x), np.abs(y)) < 758, 0.75, 2.0) if not grid else GRIDS[grid][1]
        z = read('h', x, y, grid) - sink * scale - droop(x, y)
        a, b = read('gx', x, y, grid) / d(0), read('gy', x, y, grid) / d(0)
        # On a slope a thing must stand deeper, or its lower side hangs in the air
        z = z - np.minimum(np.hypot(a, b), 1.2) * (1 - 0.7 * lean) * scale * (1.3 if kind.startswith('Boulder') else 0.35 if kind.startswith(('Mossy', 'Log', 'Roots', 'Stump')) else 0.22)
        a, b = a * lean, b * lean
        spin = rng.uniform(0, 360, x.size) if spin is None else spin
        row = np.stack([x, y, z, spin, scale, a, b], 1).astype(F)
        out[kind] = np.concatenate([out[kind], row]) if kind in out else row

    def share(kinds, x, y, sizes, **how):
        """Deals places out between the variants of a kind."""
        pick = rng.integers(0, len(kinds), x.size)
        for i, k in enumerate(kinds):
            me = pick == i
            keep(k, x[me], y[me], sizes[me] if hasattr(sizes, '__len__') else np.full(me.sum(), sizes), **how)

    away = np.array([v[:2] for k, v in SITES.items() if k in ('library', 'kleio', 'melpomene', 'erato', 'thaleia', 'terpsichore')])
    near_site = lambda x, y: np.min([np.hypot(x - a, y - b) for a, b in away], axis=0)

    # Trees. Fir and pine make the forest; broad leaves follow the water and the edges, and turn gold here and there;
    # olives, cypresses and umbrella pines keep to the temples
    def trees(x, y, w, big):
        z = read('h', x, y) - SEA
        holy = step(150, 60, near_site(x, y))
        shore = np.exp(-(z / 7) ** 2)
        edge = step(0.75, 0.3, w)
        n = x.size
        taste = np.stack([
            0.62 + 0.42 * noise(x, y, 210, 220, 3) + 0.25 * step(60, 260, z) - 0.9 * holy,
            0.56 + 0.42 * noise(x, y, 230, 221, 3) + 0.20 * edge - 0.55 * holy,
            0.66 + 0.35 * noise(x, y, 120, 222, 3) - 0.8 * holy,
            0.32 + 0.34 * noise(x, y, 130, 223, 3) + 0.25 * edge - 0.7 * holy,
            0.16 + 0.40 * noise(x, y, 160, 224, 3) + 0.50 * shore + 0.22 * edge + 0.35 * holy,
            0.10 + 0.36 * noise(x, y, 110, 225, 3) + 0.42 * shore + 0.30 * edge + 0.30 * holy,
            0.02 + 0.30 * noise(x, y, 140, 226, 3) + 0.2 * edge + 0.55 * holy,
            -0.6 + 0.30 * noise(x, y, 70, 227, 3) + 1.35 * holy,
            -0.9 + 0.30 * noise(x, y, 60, 228, 3) + 1.35 * holy,
            -1.0 + 0.30 * noise(x, y, 80, 229, 3) + 1.30 * holy]) + rng.gumbel(0, 0.15, (10, n))
        kind = taste.argmax(0)
        r = rng.random(n) ** 1.4
        gold = noise(x, y, 95, 230, 3) + rng.normal(0, 0.25, n) > 0.22
        for i, (names, a, b, sink) in enumerate(((('Fir0', 'Fir1', 'Fir2'), 1.0, 1.9, 0.0), (('Pine0', 'Pine1', 'Pine2'), 1.0, 1.9, 0.0), (('Spruce0', 'Spruce1', 'Spruce2'), 1.2, 3.1, 0.03), (('Larch0', 'Larch1', 'Larch2'), 1.2, 2.5, 0.03),
                                                 (('Broad0',), 0.55, 1.15, 0.0), (('Ash0',), 1.3, 2.6, 0.0), (('Holm0', 'Holm1'), 0.75, 1.35, 0.1), (('Olive0', 'Olive1', 'Olive2'), 1.1, 1.9, 0.0), (('Cypress0', 'Cypress1'), 0.55, 1.15, 0.1), (('Stone0', 'Stone1'), 0.9, 1.4, 0.1))):
            me = kind == i
            size = a + (b - a) * r[me] + (b - a) * 0.12 * big
            if i in (4, 5):
                for tone in (0, 1):
                    q = gold[me] == tone
                    share([k + ('~gold' if tone else '') for k in names], x[me][q], y[me][q], size[q], sink=sink)
            elif i == 2:
                # The scripted fir is already tall
                pick = rng.random(me.sum()) < 0.2
                keep('Balsam0', x[me][pick], y[me][pick], size[pick] * 0.55, sink=0.1)
                share(names, x[me][~pick], y[me][~pick], size[~pick], sink=sink)
            else:
                share(names, x[me], y[me], size, sink=sink)
    x, y = jitter(5.4, 1300)
    w = read('woods', x, y) * free(x, y)
    homes = step(150, 90, np.hypot(x - SITES['thaleia'][0], y - SITES['thaleia'][1]))
    lone = (0.035 + 0.09 * homes) * (read('meadow', x, y) > 0.4) * (1 - read('clear', x, y)) * free(x, y)
    on = (rng.random(x.size) < np.maximum(w ** 1.2 * 0.62, lone)) & (read('h', x, y) > SEA + 1.0)
    trees(x[on], y[on], w[on], 0)
    x, y = jitter(8.2, 3040)
    out_ = np.maximum(np.abs(x), np.abs(y)) > 1300
    x, y = x[out_], y[out_]
    w = read('woods', x, y, 'near')
    on = (rng.random(x.size) < w * 0.85 * free(x, y)) & (read('h', x, y, 'near') > SEA + 1.0)
    trees(x[on], y[on], w[on], 1)
    # An avenue of cypress from the terrace toward the temples, and round pairs at the door
    row = []
    for k, stop in (('erato', 110), ('thaleia', 60)):
        p = np.array(info['paths'][k])
        t = np.gradient(p, axis=0)
        t /= np.linalg.norm(t, axis=1)[:, None]
        for i in range(12, min(len(p) - 14, stop), 5):
            row += [(p[i, 0] - t[i, 1] * s * 4.4, p[i, 1] + t[i, 0] * s * 4.4) for s in (-1, 1)]
    row = np.array(row)
    row = row[(read('track', row[:, 0], row[:, 1]) < 0.35) & (free(row[:, 0], row[:, 1]) > 0.5)]
    share(('Cypress0', 'Cypress1'), row[:, 0], row[:, 1], rng.uniform(0.62, 0.80, len(row)), sink=0.1)

    # Young trees, bushes and ferns fill the wood; laurel and myrtle its edges
    x, y = jitter(3.0, 760)
    w, c, z, s = read('woods', x, y), read('clear', x, y), read('h', x, y) - SEA, read('steep', x, y)
    ok = free(x, y) * step(1.0, 1.8, z) * step(1.2, 0.8, s) * (1 - read('track', x, y))
    thick = step(-0.25, 0.45, noise(x, y, 38, 240, 4))
    dim = step(620, 360, np.hypot(x, y)) * 0.65 + 0.35
    edge = np.exp(-((w - 0.35) / 0.25) ** 2)
    on = rng.random(x.size) < ok * dim * ((0.10 + 0.26 * thick) * np.maximum(w, edge * 0.9) * (1 - c * 0.9) + 0.02 * (1 - c))
    x, y, w = x[on], y[on], w[on]
    which = rng.random(x.size) + 0.35 * noise(x, y, 45, 241, 3)
    for names, a, b, lo, hi in ((('FirChild0', 'FirChild1', 'PineChild0', 'PineChild1'), -9, 0.30, 0.8, 2.0), (('Laurel0', 'Laurel1'), 0.30, 0.48, 0.6, 1.1), (('Myrtle0', 'Myrtle1', 'Myrtle2'), 0.48, 0.74, 0.8, 1.5), (('Briar0', 'Briar1'), 0.74, 9, 0.7, 1.2)):
        me = (which >= a) & (which < b)
        share(names, x[me], y[me], rng.uniform(lo, hi, me.sum()), sink=0.03, lean=0.4)
    x, y = jitter(1.9, 470)
    w = read('woods', x, y)
    on = rng.random(x.size) < free(x, y) * w * (1 - read('clear', x, y)) * (0.06 + 0.55 * step(0.0, 0.5, noise(x, y, 26, 242, 3))) * step(1.0, 2.0, read('h', x, y) - SEA)
    x, y = x[on], y[on]
    share(('Fern0', 'Fern1', 'Fern2'), x, y, rng.uniform(1.0, 2.3, x.size), sink=0.02, lean=0.8)
    # What the forest has let fall
    x, y = jitter(11.0, 760)
    on = rng.random(x.size) < free(x, y) * read('woods', x, y) * (1 - read('clear', x, y)) * 0.55
    x, y = x[on], y[on]
    share(('Log0', 'Log1', 'Log1', 'Stump0', 'Stump1', 'Roots0'), x, y, rng.uniform(1.0, 2.1, x.size), sink=0.05, lean=1.0)

    # Rocks: great blocks under the walls they fell from, moss-covered ones in the wood, stones along the shore
    x, y = jitter(6.0, 3000)
    s, z = read('steep', x, y), read('h', x, y) - SEA
    foot = sample(under, x, y, 2.0) * step(1.1, 0.8, s)
    close = step(1500, 700, np.hypot(x, y))
    on = rng.random(x.size) < free(x, y) * (1 - read('clear', x, y)) * (0.006 + 0.10 * foot + 0.05 * step(0.35, 0.6, s) * step(1.2, 0.9, s) + close * 0.16 * np.exp(-((z - 0.2) / 1.0) ** 2) * step(-0.1, 0.4, noise(x, y, 45, 250, 3))) * (z > -2.5) * (0.35 + 0.65 * close)
    x, y, foot = x[on], y[on], foot[on]
    size = (0.6 + rng.pareto(2.2, x.size).clip(0, 6) * (0.5 + 1.1 * foot)) * np.where(np.hypot(x, y) > 1000, 1.5, 1)
    small = size < 1.15
    share([f'Mossy{i}' for i in range(8)], x[small], y[small], size[small] * 0.95, sink=0.08, lean=0.8)
    share(('Boulder0', 'Boulder1', 'Boulder2'), x[~small], y[~small], size[~small], sink=0.18, lean=0.5)

    # Stones in and beside the streams, thickest where they tumble, and blocks about the pools
    for way in np.load(OUT / 'ways.npz').values():
        px, py, zs, w, _, steep, s = way.T
        many = rng.poisson(0.55 + 1.1 * steep, len(way)) * (zs > SEA + 0.3)
        i = np.repeat(np.arange(len(way)), many)
        a = rng.uniform(0, 2 * np.pi, i.size)
        r = w[i] * rng.choice([1, 1, 1, 0.55], i.size) * rng.uniform(0.85, 1.7, i.size)
        x, y, size = px[i] + np.cos(a) * r, py[i] + np.sin(a) * r, 0.35 + rng.pareto(2.4, i.size).clip(0, 3) * 0.8
        big = size > 1.25
        share([f'Mossy{k}' for k in range(8)], x[~big], y[~big], size[~big], sink=0.10, lean=0.8)
        share(('Boulder0', 'Boulder1', 'Boulder2'), x[big], y[big], size[big] * 0.62, sink=0.30, lean=0.3)

    # Stepping stones where a path meets a stream
    for p in info['paths'].values():
        p = np.array(p)
        t = np.arange(0, 2 * len(p) - 2, 0.8) / 2
        p = np.stack([np.interp(t, np.arange(len(p)), p[:, k]) for k in (0, 1)], 1)
        for way in np.load(OUT / 'ways.npz').values():
            q = np.hypot(p[:, None, 0] - way[None, :, 0], p[:, None, 1] - way[None, :, 1])
            i, on = q.argmin(1), q.min(1)
            m = (on < way[i, 3] * 1.05) & (way[i, 2] > SEA + 0.2)
            if m.any():
                keep('Mossy4', p[m, 0], p[m, 1], np.full(m.sum(), 0.85))
                # Level tops, a hand above the water
                out['Mossy4'][-m.sum():, 2] = way[i[m], 2] - 0.34 - droop(p[m, 0], p[m, 1])
                out['Mossy4'][-m.sum():, 5:] = 0

    # Beds of grass, flowers and forest floor, edge to edge where people walk
    x, y = jitter(2.15, 640)
    w, c, z, t = read('woods', x, y), read('clear', x, y), read('h', x, y) - SEA, read('track', x, y)
    walk = np.full(x.size, 1e9)
    for a, b in np.concatenate([np.array(p)[::10] for p in info['paths'].values()] + [away]):
        np.minimum(walk, np.hypot(x - a, y - b), out=walk)
    ok = free(x, y) * step(0.35, 0.8, z) * step(1.0, 0.7, read('steep', x, y)) * (1 - step(0.10, 0.45, t)) * (np.hypot(x, y) > 14.5)
    for sx, sy, r in ((33 * 1.06, 24 * 1.06, 19.3), (*SITES['terpsichore'][:2], 26.5), (*SITES['melpomene'][:2], 30), (*SITES['kleio'][:2], 13), (*SITES['kalliope'][:2], 26), (*SITES['euterpe'][:2], 13)):
        ok = ok * (np.hypot(x - sx, y - sy) > r)
    q = np.hypot(x - SITES['erato'][0], y - SITES['erato'][1])
    ok = ok * ((q > 36) | (np.abs(q - 19) < 2.6))
    dense = np.where(walk < 90, 1.0, np.where(walk < 200, 0.7, 0.35))
    on = rng.random(x.size) < ok * dense * (1 - 0.25 * w)
    x, y, w, walk, z = x[on], y[on], w[on], walk[on], z[on]
    wood = w + rng.normal(0, 0.12, x.size) > 0.42
    bloom = noise(x, y, 34, 260, 4) + rng.normal(0, 0.14, x.size)
    tall = noise(x, y, 48, 261, 4) + rng.normal(0, 0.16, x.size) + 0.25 * np.exp(-((z - 1.2) / 1.0) ** 2)
    # Shorter grass along the paths
    tall = tall - 0.5 * step(9, 3, walk)
    grass = ~wood
    for name, me in (('Flowers0', grass & (bloom > 0.50)), ('Poppies', grass & (bloom <= 0.50) & (bloom > 0.38)), ('Tall0', grass & (bloom <= 0.38) & (tall > 0.34)), ('Tall1', grass & (bloom <= 0.38) & (tall <= 0.34) & (tall > 0.12)),
                     ('Turf1', grass & (bloom <= 0.38) & (tall <= 0.12) & (tall > -0.16)), ('Turf0', grass & (bloom <= 0.38) & (tall <= -0.16)),
                     ('Floor0', wood & (bloom > 0.10)), ('Floor1', wood & (bloom <= 0.10) & (bloom > -0.16)), ('Litter0', wood & (bloom <= -0.16))):
        keep(name, x[me], y[me], rng.uniform(0.85, 1.2, me.sum()), sink=0.01, lean=1.0)
    np.savez(OUT / 'scatter.npz', **out)
    count = {k: len(v) for k, v in out.items()}

    # The forest on the heights beyond
    out.clear()
    x, y = jitter(14.5, 9000)
    ring = (np.maximum(np.abs(x), np.abs(y)) > 3045) & (np.hypot(x, y) < 9000)
    x, y = x[ring], y[ring]
    w = read('woods', x, y, 'mid')
    on = (rng.random(x.size) < w * 0.9 * step(9000, 6500, np.hypot(x, y))) & (read('h', x, y, 'mid') > SEA + 1.5) & (read('steep', x, y, 'mid') < 1.1)
    x, y = x[on], y[on]
    r = rng.random(x.size)
    for names, a, b, lo, hi in ((('Spruce0', 'Spruce1', 'Spruce2'), 0, 0.52, 2.2, 3.8), (('Fir0', 'Fir1', 'Fir2'), 0.52, 0.80, 1.3, 2.2), (('Pine2', 'Pine1'), 0.80, 0.95, 1.3, 2.2), (('Broad0',), 0.95, 2, 0.8, 1.2)):
        me = (r >= a) & (r < b)
        share(names, x[me], y[me], rng.uniform(lo, hi, me.sum()), sink=0.1, grid='mid')
    np.savez(OUT / 'scatter_wide.npz', **out)
    say(f'{sum(count.values()):,} near: {count}')
    say(f'{sum(map(len, out.values())):,} wide')


def pack():
    """Writes the plants the way Unreal wants them: centimetres and rotators, square by square."""
    book = {}
    for file, step_ in (('scatter', 256), ('scatter_wide', 2048)):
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
    for what in [a for a in sys.argv[1:] if a != 'closer'] or ['shape', 'brooks', 'cliffs', 'tiles', 'masks', 'scatter', 'pack']:
        globals()[what]()
