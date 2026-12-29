"""Grows the plants and rocks of the world around the library, leaf by leaf.

    python plants.py [name ...]

Each leaf carries, in its first texture coordinates, a random number and how far the wind moves it;
in its second, the way along the leaf and how deep in the crown it sits.
"""
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import glb

OUT = Path(__file__).parent / 'out' / 'plants'
UP = np.array([0, 0, 1.0])
unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


class Plant:
    def __init__(self, name, seed):
        self.name, self.parts, self.rng = name, {}, np.random.default_rng(seed)

    def add(self, mat, p, n, uv, uv2, tri):
        q = self.parts.setdefault(mat, [[], [], [], [], [], 0])
        q[4].append(np.asarray(tri) + q[5])
        for k, a in enumerate((p, n, uv, uv2)):
            q[k].append(np.asarray(a, float))
        q[5] += len(p)

    def limb(self, pts, radii, sides=8, mat='bark', sway=(0, 0)):
        """A tapering branch through the points."""
        pts, radii = np.asarray(pts, float), np.asarray(radii, float)
        t = unit(np.gradient(pts, axis=0))
        ref = np.where(np.abs(t @ UP)[:, None] > 0.9, [1.0, 0, 0], UP)
        a = unit(np.cross(t, ref))
        b = np.cross(t, a)
        ang = np.linspace(0, 2 * np.pi, sides + 1)
        ring = a[:, None] * np.cos(ang)[None, :, None] + b[:, None] * np.sin(ang)[None, :, None]
        P = pts[:, None] + ring * radii[:, None, None]
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
        U, V = np.meshgrid(ang / (2 * np.pi) * max(0.3, 2 * np.pi * radii[0]), run)
        w = np.linspace(*sway, len(pts))
        i = (np.arange(len(pts) - 1)[:, None] * (sides + 1) + np.arange(sides)).ravel()
        k = sides + 1
        tri = np.concatenate([np.stack([i, i + 1, i + k + 1], 1), np.stack([i, i + k + 1, i + k], 1)])
        self.add(mat, P.reshape(-1, 3), ring.reshape(-1, 3), np.stack([U, V], -1).reshape(-1, 2), np.repeat(w, k)[:, None] * [1, 0] + [0, 1], tri)

    def leaves(self, mat, at, way, long, wide, face=None, sway=1.0, deep=1.0, round_=None, soft=0.55, bend=0.12, tip=False, mark=None):
        """One leaf at each point: a folded diamond, or with `tip` a narrow blade."""
        n = len(at)
        way = unit(way)
        face = unit(self.rng.normal(size=(n, 3))) if face is None else face
        side = unit(np.cross(way, face))
        nor = np.cross(side, way)
        L, W = (np.broadcast_to(np.asarray(v, float), n)[:, None] for v in (long, wide))
        mid = at + way * L * (0.35 if tip else 0.45)
        P = np.stack([at, mid + side * W / 2 + nor * L * bend * 0.6, at + way * L - nor * L * bend, mid - side * W / 2 + nor * L * bend * 0.6], 1)
        shade = unit(nor * (1 - soft) + (round_ if round_ is not None else nor) * soft)
        r = self.rng.random(n) if mark is None else mark
        s = np.broadcast_to(np.asarray(sway, float), n)
        d = np.broadcast_to(np.asarray(deep, float), n)
        uv = np.stack([np.repeat(r, 4), np.repeat(s, 4)], 1)
        uv2 = np.stack([np.tile([0, 0.45, 1, 0.45], n), np.repeat(d, 4)], 1)
        i = np.arange(n)[:, None] * 4
        self.add(mat, P.reshape(-1, 3), np.repeat(shade, 4, 0), uv, uv2, np.concatenate([i + [0, 1, 2], i + [0, 2, 3]]))

    def save(self):
        OUT.mkdir(parents=True, exist_ok=True)
        parts = [(m, np.concatenate(q[0]), unit(np.concatenate(q[1])), [np.concatenate(q[2]), np.concatenate(q[3])], np.concatenate(q[4])) for m, q in self.parts.items()]
        glb.write(OUT / f'{self.name}.glb', parts)
        return f'{self.name}: {sum(len(p[4]) for p in parts):,} triangles'

    def boughs(self, start, way, long, thick, levels, splits, spread, up=0.0, wander=0.25, first=0.35, height=10.0):
        """Branches that branch again. Returns the twig ends as points and directions."""
        rng, ends = self.rng, []

        def grow(p, d, l, r, level):
            k = 6 if level else 9
            pts, dirs = [p], [d]
            for i in range(k):
                d = unit(d + rng.normal(0, wander, 3) * 0.5 + UP * up / k)
                p = p + d * l / k
                pts.append(p)
                dirs.append(d)
            rad = r * np.linspace(1, 0.45 if level < levels else 0.25, k + 1)
            z = np.clip(np.array([pts[0][2], pts[-1][2]]) / height, 0, 1) * 0.35 * (level > 0)
            self.limb(pts, rad, 10 if level == 0 else 6 if level < 2 else 4, sway=z)
            if level == levels:
                ends.extend(zip(pts[1:], dirs[1:]))
                return
            for j in range(splits[level]):
                f = first + (1 - first) * (j + rng.random() * 0.8) / splits[level] if j else 1.0
                i = min(int(f * k), k)
                a = rng.uniform(0, 2 * np.pi)
                s = unit(np.cross(dirs[i], rng.normal(size=3)))
                s = s * math.cos(a) + np.cross(dirs[i], s) * math.sin(a)
                q = unit(dirs[i] + s * spread[level] * rng.uniform(0.7, 1.25))
                # Boughs reach for the light, not the ground
                q = unit(q * [1, 1, 0] + UP * max(q[2], 0.22 - 0.12 * level))
                grow(pts[i], q, l * rng.uniform(0.55, 0.8), rad[i] * 0.68, level + 1)
        grow(np.asarray(start, float), unit(np.asarray(way, float)), long, thick, 0)
        return np.array([e[0] for e in ends]), np.array([e[1] for e in ends])


def crown(p, ends, dirs, count, mat, long, wide, spread, height, droop=0.0, soft=0.55, flat=0.0):
    """Leaves clustered round the twigs, lit as one soft shape."""
    rng = p.rng
    pick = rng.integers(0, len(ends), count)
    at = ends[pick] + rng.normal(0, spread, (count, 3))
    mid = ends.mean(0) - [0, 0, (ends[:, 2].max() - ends[:, 2].min()) * 0.25]
    out = unit(at - mid)
    size = np.linalg.norm(at - mid, axis=1)
    deep = np.clip(size / np.percentile(size, 96), 0, 1) ** 1.5 * np.clip(0.55 + 0.6 * out[:, 2], 0.35, 1)
    way = unit(dirs[pick] * 0.5 + out * 0.6 + rng.normal(0, 0.55, (count, 3)) + UP * (0.25 - droop))
    face = unit(rng.normal(size=(count, 3)) * (1 - flat) + UP * (0.8 + flat))
    p.leaves(mat, at, way, long * rng.uniform(0.7, 1.25, count), wide * rng.uniform(0.75, 1.2, count), face, 0.35 + 0.65 * np.clip(at[:, 2] / height, 0, 1), deep, out, soft)


def cypress(name, seed):
    p = Plant(name, seed)
    rng, H = p.rng, 14.0 if seed % 2 else 12.0
    R = 1.25 if seed % 2 else 1.5
    p.limb([(0, 0, -0.5), (0, 0, 0.6), (0.03, 0, 3), (0, 0.02, H * 0.9)], [0.27, 0.20, 0.16, 0.02], 10)
    shape = lambda f: R * np.sin(np.pi * np.clip(f, 0, 1) ** 0.62) ** 0.75 * (1 - 0.35 * f)
    # Upright flames of foliage, pressed together
    n = 150
    f = np.sort(rng.random(n)) * 0.9
    a = np.arange(n) * 2.39996
    count = 46000
    k = rng.integers(0, n, count)
    u = rng.random(count)
    zf = np.clip(f[k] + u * 0.20, 0, 1)
    r = shape(zf) * (0.80 + 0.32 * np.sin(np.pi * u) * rng.uniform(0.6, 1.1, count))
    ang = a[k] + rng.normal(0, 0.15, count) + 0.05 * np.sin(zf * 30 + seed)
    z = 0.45 + zf * (H - 0.5)
    at = np.stack([np.cos(ang) * r, np.sin(ang) * r, z], 1)
    out = unit(np.stack([np.cos(ang), np.sin(ang), np.full(count, 0.18)], 1))
    way = unit(out * 0.42 + UP + rng.normal(0, 0.25, (count, 3)))
    p.leaves('cypress', at, way, rng.uniform(0.14, 0.30, count), rng.uniform(0.035, 0.065, count), unit(out + rng.normal(0, 0.5, (count, 3))), zf ** 1.5, np.clip(0.35 + 0.9 * np.sin(np.pi * u) * rng.uniform(0.5, 1, count), 0, 1), out, 0.65)
    # A dark heart, so the sky never shows through
    t, b = np.meshgrid(np.linspace(0, 1, 28), np.linspace(0, 2 * np.pi, 21), indexing='ij')
    rr = shape(t) * 0.80
    P = np.stack([np.cos(b) * rr, np.sin(b) * rr, 0.45 + t * (H - 0.8)], -1).reshape(-1, 3)
    i = (np.arange(27)[:, None] * 21 + np.arange(20)).ravel()
    N = np.stack([np.cos(b), np.sin(b), b * 0 + 0.15], -1).reshape(-1, 3)
    p.add('cypress', P, N, np.stack([np.full(len(P), 0.1), t.ravel() ** 1.5], 1), np.tile([0.5, 0.12], (len(P), 1)), np.concatenate([np.stack([i, i + 1, i + 22], 1), np.stack([i, i + 22, i + 21], 1)]))
    return p.save()


def pine(name, seed):
    """The umbrella pine: a bare leaning trunk under a wide flat cloud."""
    p = Plant(name, seed)
    rng = p.rng
    H = 9.0 + (seed % 2) * 1.6
    lean = rng.uniform(-0.8, 0.8, 2)
    t = np.linspace(0, 1, 12)
    trunk = np.stack([lean[0] * t ** 2 + 0.12 * np.sin(t * 5), lean[1] * t ** 2 + 0.10 * np.sin(t * 4 + 1), -0.5 + t * (H * 0.74 + 0.5)], 1)
    p.limb(trunk, 0.36 - 0.18 * t + 0.16 * np.exp(-t * 14), 12)
    ends, dirs = [], []
    for i in range(15):
        a = i * 2.4 + rng.uniform(-0.3, 0.3)
        k = rng.integers(8, 12)
        e, d = p.boughs(trunk[k], (math.cos(a), math.sin(a), rng.uniform(0.35, 1.1)), rng.uniform(1.9, 2.9), 0.10, 2, (4, 4), (0.75, 0.8), up=0.25, height=H)
        ends.append(e)
        dirs.append(d)
    ends, dirs = np.concatenate(ends), np.concatenate(dirs)
    mid = trunk[-1]
    # Press the crown into its umbrella
    ends[:, 2] = np.clip(ends[:, 2], H * 0.70, None) * 0.55 + 0.45 * (H * 0.97 - 0.055 * ((ends[:, :2] - mid[:2]) ** 2).sum(1))
    n = 6200
    pick = rng.integers(0, len(ends), n)
    c = ends[pick] + rng.normal(0, 0.28, (n, 3)) * [1, 1, 0.55]
    out = unit((c - (mid - [0, 0, 1.0])) * [0.5, 0.5, 1.2])
    k = 13
    at = np.repeat(c, k, 0)
    o = np.repeat(out, k, 0)
    deep = np.clip(0.30 + 0.75 * np.repeat(c[:, 2] - np.percentile(c[:, 2], 8), k) / 1.6, 0.2, 1)
    p.leaves('pine', at, unit(o * 0.6 + UP * 0.45 + rng.normal(0, 0.75, (n * k, 3))), rng.uniform(0.14, 0.26, n * k), 0.013, None, 0.8, deep, o, 0.72, 0.04)
    return p.save()


def oak(name, seed):
    p = Plant(name, seed)
    H = 9.5
    ends, dirs = p.boughs((0, 0, -0.4), (0.06, 0.03, 1), 4.6, 0.36, 4, (8, 4, 3, 3), (0.95, 0.85, 0.8, 0.9), up=0.12, wander=0.35, first=0.45, height=H)
    crown(p, ends, dirs, 64000, 'oak', 0.17, 0.105, 0.26, H)
    return p.save()


def olive(name, seed):
    p = Plant(name, seed)
    rng, H = p.rng, 5.6
    ends, dirs = [], []
    # Old olives split into several twisted stems
    for i in range(3):
        a = i * 2.1 + rng.uniform(-0.4, 0.4)
        e, d = p.boughs((math.cos(a) * 0.14, math.sin(a) * 0.14, -0.35), (math.cos(a) * 0.45, math.sin(a) * 0.45, 1), 2.5, 0.21, 3, (5, 4, 4), (0.75, 0.75, 0.8), up=0.1, wander=0.55, first=0.5, height=H)
        ends.append(e)
        dirs.append(d)
    crown(p, np.concatenate(ends), np.concatenate(dirs), 56000, 'olive', 0.115, 0.026, 0.17, H, soft=0.45)
    return p.save()


def fir(name, seed):
    p = Plant(name, seed)
    rng, H = p.rng, 17.0 - (seed % 2) * 3
    p.limb([(0, 0, -0.5), (0, 0, 1), (0.05, 0, H * 0.5), (0, 0, H)], [0.34, 0.25, 0.14, 0.012], 10)
    for i in range(230):
        f = (i + rng.random()) / 230
        z = 0.9 + f * (H - 1.1)
        a = i * 2.39996
        L = (3.1 * (1 - f) ** 0.85 + 0.18) * rng.uniform(0.82, 1.12)
        d = np.array([math.cos(a), math.sin(a), 0])
        t = np.linspace(0, 1, 7)
        pts = np.array([0, 0, z]) + d * (t * L)[:, None] + UP * (L * (-0.30 * t + 0.20 * t ** 2))[:, None]
        p.limb(pts, np.linspace(0.035 * (1.2 - f), 0.005, 7), 4, sway=(0, f * 0.4))
        n = int(70 + 330 * (1 - f))
        u = rng.random(n) ** 0.75
        side = np.array([-d[1], d[0], 0])
        off = rng.uniform(-1, 1, n) * (0.44 * L * (1.05 - u) * 0.62 + 0.06)
        at = np.stack([np.interp(u, t, pts[:, k]) for k in range(3)], 1) + side * off[:, None] - UP * (np.abs(off) * 0.22 + rng.random(n) * 0.22)[:, None]
        way = unit(d * 0.75 + side * np.sign(off)[:, None] * 0.65 + rng.normal(0, 0.22, (n, 3)) - UP * 0.12)
        p.leaves('fir', at, way, rng.uniform(0.20, 0.40, n), rng.uniform(0.05, 0.085, n), unit(UP + rng.normal(0, 0.25, (n, 3))), 0.3 + 0.6 * f, np.clip(0.25 + u * 0.85, 0, 1), unit(d * 0.6 + UP * 0.8)[None].repeat(n, 0), 0.6)
    return p.save()


def bush(name, seed):
    p = Plant(name, seed)
    rng = p.rng
    ends, dirs = [], []
    for i in range(9):
        a = i * 2.4
        s = rng.uniform(0.2, 0.9)
        e, d = p.boughs((math.cos(a) * 0.12, math.sin(a) * 0.12, -0.1), (math.cos(a) * s, math.sin(a) * s, 0.8), 0.75, 0.025, 2, (4, 4), (0.8, 0.9), height=1.6)
        ends.append(e)
        dirs.append(d)
    crown(p, np.concatenate(ends), np.concatenate(dirs), 9000, 'bush', 0.075, 0.042, 0.09, 1.6)
    return p.save()


def rose(name, seed):
    p = Plant(name, seed)
    rng = p.rng
    ends, dirs = [], []
    for i in range(7):
        a = i * 2.4
        e, d = p.boughs((math.cos(a) * 0.08, math.sin(a) * 0.08, -0.1), (math.cos(a) * 0.6, math.sin(a) * 0.6, 0.9), 0.62, 0.016, 2, (4, 3), (0.7, 0.8), height=1.3)
        ends.append(e)
        dirs.append(d)
    ends, dirs = np.concatenate(ends), np.concatenate(dirs)
    crown(p, ends, dirs, 5200, 'bush', 0.065, 0.042, 0.075, 1.3)
    mid = ends.mean(0) - [0, 0, 0.2]
    pick = rng.choice(len(ends), 58, False)
    at = ends[pick] + unit(ends[pick] - mid) * 0.10
    n, petals = len(at), 21
    k = np.repeat(np.arange(n), petals)
    turn = np.tile(np.arange(petals) * 2.39996, n)
    open_ = np.tile(np.linspace(0.15, 1.0, petals), n)
    out = unit(at - mid)[k]
    u = unit(np.cross(out, UP + 0.01))
    way = unit((u * np.cos(turn)[:, None] + np.cross(out, u) * np.sin(turn)[:, None]) * open_[:, None] + out * (1.15 - open_)[:, None])
    p.leaves('rose_flower', at[k], way, 0.022 + 0.022 * open_, 0.036, out, 1.0, 0.45 + 0.55 * open_, out, 0.35, 0.3, mark=np.repeat(rng.random(n), petals))
    return p.save()


def stems(p, mat, n, spread, high, wide, out=0.5, sway=1.0, base=0.0):
    """Thin stalks from one root. Returns their tips."""
    rng = p.rng
    a, r = rng.uniform(0, 2 * np.pi, n), spread * np.sqrt(rng.random(n))
    at = np.stack([np.cos(a) * r, np.sin(a) * r, np.full(n, base - 0.03)], 1)
    way = unit(np.stack([np.cos(a) * r, np.sin(a) * r, 0 * a], 1) / max(spread, 1e-3) * out + rng.normal(0, 0.16, (n, 3)) + UP)
    L = high * rng.uniform(0.7, 1.15, n)
    p.leaves(mat, at, way, L, wide, None, sway, 0.75, np.tile(UP, (n, 1)), 0.6, 0.02, tip=True)
    return at + way * L[:, None], way


def broom(name, seed):
    p = Plant(name, seed)
    tips, way = stems(p, 'bush', 420, 0.22, 1.25, 0.012, 0.85)
    rng, n = p.rng, 1900
    k = rng.integers(0, len(tips), n)
    at = tips[k] - way[k] * rng.uniform(0, 0.55, n)[:, None]
    p.leaves('gold_flower', at, unit(way[k] + rng.normal(0, 0.8, (n, 3))), 0.050, 0.036, None, 1.0, 0.9, unit(at - [0, 0, 0.4]), 0.6)
    return p.save()


def lavender(name, seed):
    p = Plant(name, seed)
    rng = p.rng
    stems(p, 'sage', 520, 0.20, 0.30, 0.011, 1.2, 0.5)
    tips, way = stems(p, 'sage', 150, 0.18, 0.55, 0.005, 0.95)
    k = np.repeat(np.arange(len(tips)), 22)
    u = rng.random(len(k))
    at = tips[k] - way[k] * (u * 0.13)[:, None] + rng.normal(0, 0.006, (len(k), 3))
    p.leaves('violet_flower', at, unit(way[k] * 0.6 + rng.normal(0, 0.7, (len(k), 3))), 0.024, 0.016, None, 1.0, 0.9, unit(at - [0, 0, 0.1]), 0.5)
    return p.save()


def grass(name, seed):
    """Three metres of meadow. The blades bend, and their roots sit a little under the ground."""
    p = Plant(name, seed)
    rng = p.rng
    tall = dict(Grass0=0.26, Grass1=0.46, Poppies=0.30)[name]
    n = dict(Grass0=2600, Grass1=2000, Poppies=2100)[name]
    # Tufts, not an even lawn
    c = rng.uniform(-1.6, 1.6, (170, 2))
    k = rng.integers(0, len(c), n)
    xy = np.where(rng.random((n, 1)) < 0.72, c[k] + rng.normal(0, 0.085, (n, 2)), rng.uniform(-1.65, 1.65, (n, 2)))
    a = rng.uniform(0, 2 * np.pi, n)
    L = tall * rng.gamma(9, 1 / 9, n) * (0.8 + 0.4 * (k % 7) / 6)
    out = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
    side = np.stack([-np.sin(a), np.cos(a), 0 * a], 1)
    w = rng.uniform(0.0035, 0.0075, n) * (1.0 if name != 'Grass1' else 0.75)
    curl = rng.uniform(0.15, 0.95, n)
    rows = []
    for t, q in ((0.0, 1.0), (0.4, 0.92), (0.75, 0.6), (1.0, 0.0)):
        mid = np.concatenate([xy, np.full((n, 1), -0.05)], 1) + out * (L * curl * t ** 2 * 0.7)[:, None] + UP * (L * t * (1 - 0.25 * curl * t) + 0.05 * t)[:, None]
        rows.append((mid - side * (w * q)[:, None], mid + side * (w * q)[:, None], t))
    P = np.stack([rows[0][0], rows[0][1], rows[1][0], rows[1][1], rows[2][0], rows[2][1], rows[3][0]], 1)
    T = np.array([0, 0, 0.4, 0.4, 0.75, 0.75, 1.0])
    N = unit(UP * 1.4 + out * 0.35)[:, None].repeat(7, 1)
    r = rng.random(n)
    i = np.arange(n)[:, None] * 7
    tri = np.concatenate([i + q for q in ([0, 1, 3], [0, 3, 2], [2, 3, 5], [2, 5, 4], [4, 5, 6])])
    mat = 'hay' if name == 'Grass1' else 'grass'
    p.add(mat, P.reshape(-1, 3), N.reshape(-1, 3), np.stack([np.repeat(r, 7), np.tile(T, n)], 1), np.stack([np.tile(T, n), np.tile(0.35 + 0.65 * T, n)], 1), tri)
    if name == 'Grass1':
        # Seed heads
        m = rng.choice(n, 420, False)
        tip, k2 = P[m, 6], np.repeat(np.arange(420), 7)
        at = tip[k2] - UP * (rng.random(len(k2)) * 0.09)[:, None]
        p.leaves('hay', at, unit(UP + out[m][k2] * 0.5 + rng.normal(0, 0.35, (len(k2), 3))), 0.030, 0.007, None, 1.0, 1.0, np.tile(UP, (len(k2), 1)), 0.6, tip=True)
    flowers = dict(Grass0=[('white_flower', 34, 0.017, 9)], Grass1=[], Poppies=[('red_flower', 120, 0.034, 5), ('white_flower', 60, 0.016, 9), ('violet_flower', 45, 0.014, 6)])[name]
    for mat2, count, size, petals in flowers:
        a = rng.uniform(-1.6, 1.6, (count, 2))
        high = tall * rng.uniform(0.95, 1.5, count)
        top = np.concatenate([a, high[:, None]], 1) + np.concatenate([rng.normal(0, 0.03, (count, 2)), np.zeros((count, 1))], 1)
        root = np.concatenate([a, np.full((count, 1), -0.03)], 1)
        p.leaves('grass', root, top - root, np.linalg.norm(top - root, axis=1), 0.0045, None, 0.9, 0.6, np.tile(UP, (count, 1)), 0.8, 0.0, tip=True)
        k = np.repeat(np.arange(count), petals)
        b = np.tile(np.arange(petals) * 2 * np.pi / petals, count) + np.repeat(rng.uniform(0, 6, count), petals)
        d = np.stack([np.cos(b), np.sin(b), np.full(len(b), 0.45 if mat2 == 'red_flower' else 0.12)], 1)
        s = size * np.repeat(rng.uniform(0.75, 1.2, count), petals)
        p.leaves(mat2, top[k], d, s, s * (1.35 if petals == 5 else 0.55), np.tile(UP, (len(k), 1)), 1.0, 1.0, np.tile(UP, (len(k), 1)), 0.4, 0.25, mark=np.repeat(rng.random(count), petals))
        eye = 'soil_flower' if mat2 == 'red_flower' else 'gold_flower'
        p.leaves(eye, top[k] + UP * size * 0.12, d, size * 0.26, size * 0.2, np.tile(UP, (len(k), 1)), 1.0, 1.0, np.tile(UP, (len(k), 1)), 0.4, 0.0)
    return p.save()


def gulls(name, seed):
    """A loose flock wheeling round its own centre. The wings beat in the material; the whole flock is turned in Unreal."""
    p = Plant(name, seed)
    rng = p.rng
    for i in range(11):
        a, R = i * 0.571 + rng.uniform(-0.2, 0.2), rng.uniform(16, 58)
        at = np.array([math.cos(a) * R, math.sin(a) * R, rng.uniform(-9, 9)])
        # Flying anticlockwise, banked into the turn
        f = np.array([-math.sin(a), math.cos(a), 0.0])
        s = np.array([math.cos(a), math.sin(a), 0.0]) * 0.94 - UP * 0.34 * -1
        up = np.cross(s, f) * 1.0
        r = rng.random()
        put = lambda q: at + f * q[0] + s * q[1] + up * q[2]
        body = [(0.30, 0, 0.0), (0.12, 0.055, 0.02), (0.12, -0.055, 0.02), (-0.24, 0.02, 0.0), (-0.24, -0.02, 0.0), (-0.36, 0.07, 0.0), (-0.36, -0.07, 0.0), (0.10, 0, -0.05)]
        tri = [(0, 1, 2), (1, 3, 4), (1, 4, 2), (3, 5, 6), (3, 6, 4), (0, 7, 1), (0, 2, 7), (7, 3, 1), (7, 2, 4), (7, 4, 3)]
        P, w = [put(q) for q in body], [0.0] * 8
        for side in (1, -1):
            k = len(P)
            for x, y, z, sway in ((0.14, 0.05, 0.02, 0.0), (-0.06, 0.05, 0.02, 0.0), (0.20, 0.36, 0.08, 0.35), (-0.02, 0.38, 0.08, 0.35), (0.02, 0.80, 0.04, 1.0), (-0.06, 0.66, 0.05, 0.8)):
                P.append(put((x, y * side, z)))
                w.append(sway)
            t = [(0, 2, 3), (0, 3, 1), (2, 4, 5), (2, 5, 3)]
            tri += [tuple(k + j for j in (q if side > 0 else q[::-1])) for q in t]
        P = np.array(P)
        p.add('gull', P, np.tile(up, (len(P), 1)), np.stack([np.full(len(P), r), w], 1), np.tile([0.5, 1.0], (len(P), 1)), np.array(tri))
    return p.save()


def rock(name, seed):
    """A boulder about a metre across: a ball cut by planes, then weathered."""
    rng = np.random.default_rng(seed)
    n = 72
    faces = []
    u, v = np.meshgrid(np.linspace(-1, 1, n + 1), np.linspace(-1, 1, n + 1))
    P, T, at = [], [], 0
    for ax in range(3):
        for s in (-1, 1):
            q = np.zeros((n + 1, n + 1, 3))
            q[..., ax], q[..., (ax + 1) % 3], q[..., (ax + 2) % 3] = s, np.tan(u * np.pi / 4), np.tan(v * np.pi / 4)
            P.append(unit(q).reshape(-1, 3))
            i = (np.arange(n)[:, None] * (n + 1) + np.arange(n)).ravel() + at
            t = np.concatenate([np.stack([i, i + 1, i + n + 2], 1), np.stack([i, i + n + 2, i + n + 1], 1)])
            T.append(t if s > 0 else t[:, ::-1])
            at += (n + 1) ** 2
    d, T = np.concatenate(P), np.concatenate(T)
    r = np.full(len(d), 1.0)
    cuts = unit(rng.normal(size=(17, 3)))
    off = rng.uniform(0.60, 0.92, 17)
    dots = d @ cuts.T
    hit = np.where(dots > 0.05, off / np.maximum(dots, 0.05), 9)
    k = 26.0
    r = -np.log(np.exp(-k * r) + np.exp(-k * hit).sum(1)) / k
    for o in range(6):
        f = 2.2 * 1.9 ** o
        w = unit(rng.normal(size=(9, 3))) * f
        r += 0.055 / 1.75 ** o * np.sin(d @ w.T + rng.uniform(0, 6.3, 9)).sum(1) / 3
    p = d * r[:, None] * [0.62, 0.52, 0.45]
    e = np.zeros_like(p)
    fn = np.cross(p[T[:, 1]] - p[T[:, 0]], p[T[:, 2]] - p[T[:, 0]])
    key = np.unique(np.round(d, 5), axis=0, return_inverse=True)[1].ravel()
    acc = np.zeros((key.max() + 1, 3))
    for c in range(3):
        np.add.at(acc, key[T[:, c]], fn)
    N = unit(acc[key])
    ax = np.abs(N).argmax(1)
    uv = np.where((ax == 0)[:, None], p[:, [1, 2]], np.where((ax == 1)[:, None], p[:, [0, 2]], p[:, [0, 1]]))
    OUT.mkdir(parents=True, exist_ok=True)
    glb.write(OUT / f'{name}.glb', [('rock', p + [0, 0, 0.18], N, uv, T)])
    return f'{name}: {len(T):,} triangles'


ALL = {'Cypress0': (cypress, 1), 'Cypress1': (cypress, 2), 'Pine0': (pine, 3), 'Pine1': (pine, 4), 'Oak0': (oak, 5), 'Oak1': (oak, 6), 'Olive0': (olive, 7), 'Olive1': (olive, 8), 'Fir0': (fir, 9), 'Fir1': (fir, 10),
       'Bush': (bush, 11), 'Broom': (broom, 12), 'Rose': (rose, 20), 'Gulls': (gulls, 21), 'Lavender': (lavender, 13), 'Grass0': (grass, 14), 'Grass1': (grass, 15), 'Poppies': (grass, 16), 'Rock0': (rock, 17), 'Rock1': (rock, 18), 'Rock2': (rock, 19)}


def one(name):
    f, seed = ALL[name]
    return f(name, seed)


if __name__ == '__main__':
    with ProcessPoolExecutor(8) as pool:
        for line in pool.map(one, sys.argv[1:] or ALL):
            print(line, flush=True)
