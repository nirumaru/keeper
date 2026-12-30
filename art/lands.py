"""Builds what people made in the world: the library's outside, and a place for each of the nine Muses.

    blender -b --factory-startup --python lands.py

Metres, X east, Y north, Z up, and the library's floor at z = 0. Pieces used many times (a column, a
house, a boat) are modelled once at their own origin; out/lands.json lists where every copy stands.
"""
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
import library
from library import NAMES, OUT, TAU, TURNS, Piece, arc, place, text_shapes

WORLD = OUT / 'world'
INFO = json.loads((WORLD / 'places.json').read_text())
SITES, SEA = INFO['sites'], INFO['sea']
NEAR, HOME = np.load(WORLD / 'near.npy'), np.load(WORLD / 'home.npy')
EARTH = 6371000.0
LANDS = []
rnd = random.Random(77)
library.COLOURS |= dict(white=(.82, .80, .76), roof=(.55, .22, .12), flag=(.55, .50, .42), sail=(.8, .74, .62), ashlar=(.72, .62, .48), pave=(.5, .45, .38), wood=(.25, .15, .08), blue=(.05, .15, .35), fire=(1, .5, .1), glow=(1, .7, .3), pool=(.05, .1, .1))
DOOR = TURNS[0]


def ground(x, y):
    """The land's height, with the Earth's curve, as the visitor stands on it."""
    a, d = (HOME, 0.75) if max(abs(x), abs(y)) < 758 else (NEAR, 2.0)
    n = len(a)
    u, v = x / d + n / 2 - 0.5, y / d + n / 2 - 0.5
    i, j = int(u), int(v)
    p, q = u - i, v - j
    return float((a[j, i] * (1 - p) + a[j, i + 1] * p) * (1 - q) + (a[j + 1, i] * (1 - p) + a[j + 1, i + 1] * p) * q) - (x * x + y * y) / (2 * EARTH)


def stand(mesh, x, y, z=None, yaw=0.0, scale=1.0, pitch=0.0, roll=0.0, spin=None):
    """Puts a copy of a piece in the world. yaw turns it anticlockwise, in degrees."""
    s = list(scale) if hasattr(scale, '__len__') else [scale] * 3
    LANDS.append(dict(mesh=mesh, at=[x, y, ground(x, y) if z is None else z], yaw=yaw, pitch=pitch, roll=roll, scale=s) | (dict(spin=spin) if spin else {}))


def ring(p, r0, r1, z0, z1, mat, seg=128, m=None, a0=0.0, a1=TAU):
    """A flat-topped ring or, with r0 = 0, a drum."""
    p.revolve([(r1, z0), (r1, z1 - 0.02), (r1 - 0.02, z1), (max(r0, 0.001), z1)], a0, a1, seg, mat, m)
    if r0 > 0:
        p.revolve([(r0, z1), (r0, z0)], a0, a1, seg, mat, m)


def slab(p, w, d, h, x, y, z, mat, m=None, bevel=0.02):
    """A block standing on z."""
    p.box(w, d, h, x, y, z + h / 2, bevel, mat, m, seg=1)


def lay_flat(p, mat):
    """Lays a material's pattern straight across the ground, instead of round the ring it was turned in."""
    slot, points, k = p.materials.index(mat), np.concatenate(p.v), 0
    for face, m in zip(p.f, p.m):
        if m == slot:
            a, b, c = (Vector(points[i]) for i in face[:3])
            if abs((b - a).cross(c - a).normalized().z) > 0.7:
                p.uv[k:k + len(face)] = [(points[i][0] - points[face[0]][0] // 44 * 44, points[i][1] - points[face[0]][1] // 44 * 44) for i in face]
        k += len(face)


# ---------------------------------------------------------------- pieces used many times

def column(name, high, broken=None, flutes=20):
    """A Doric column, one metre thick at the foot. `broken` leaves it snapped off part of the way up."""
    p = Piece(name, 'marble')
    n, per = flutes * 8, 8
    a = np.linspace(0, TAU, n + 1)
    dip = np.abs(np.sin(a * flutes / 2)) ** 0.6 * 0.036
    top = broken or high - 0.42
    zs = np.linspace(0, top, 14)
    rows, uv = [], []
    rough = np.random.default_rng(3).normal(0, 0.10, n + 1)
    rough[-1] = rough[0]
    for i, z in enumerate(zs):
        f = z / (high - 0.42)
        r = 0.5 * (1 - 0.20 * f - 0.05 * f * f + 0.03 * math.sin(math.pi * f)) - dip
        zz = np.full(n + 1, z)
        if broken and i == len(zs) - 1:
            zz = zz + 0.35 * np.sin(a + 1) + 0.12 * np.sin(a * 3) + rough * 0.5
        rows.append(np.stack([np.cos(a) * r, np.sin(a) * r, zz], -1))
        uv.append(np.stack([a * 0.5, zz], -1))
    P, UV = np.array(rows), np.array(uv)
    p.grid(P, UV)
    if broken:
        c = P[-1].mean(0) - [0, 0, 0.12]
        idx = list(range(n))
        p.raw(np.concatenate([P[-1][:n], [c]]), [[i, (i + 1) % n, n] for i in idx], [q for i in idx for q in ((P[-1][i, 0], P[-1][i, 1]), (P[-1][(i + 1) % n, 0], P[-1][(i + 1) % n, 1]), (0, 0))])
    else:
        r = 0.375
        p.revolve([(r - 0.01, top - 0.02), (r + 0.012, top), (r, top + 0.012), (r + 0.012, top + 0.024), (r, top + 0.036), (r + 0.01, top + 0.05), *[(r + 0.01 + 0.19 * math.sin(t), top + 0.05 + 0.17 * t / 1.5) for t in np.linspace(0, 1.5, 10)], (0.52, top + 0.235), (0.1, top + 0.235)], seg=64)
        slab(p, 1.12, 1.12, 0.18, 0, 0, top + 0.235, None, bevel=0.012)
    p.build(sharp=40)


def rubble():
    p = Piece('ColumnDrum', 'marble')
    n = 160
    a = np.linspace(0, TAU, n + 1)
    r = 0.46 - np.abs(np.sin(a * 10)) ** 0.6 * 0.034
    m = Matrix.Translation((0, 0, 0.42)) @ Matrix.Rotation(math.pi / 2, 4, 'X')
    rows = [np.stack([np.cos(a) * r * k, np.sin(a) * r * k, np.full(n + 1, z)], -1) for z, k in ((-0.45, 0.02), (-0.45, 0.95), (-0.40, 1), (0.40, 0.99), (0.45, 0.94), (0.45, 0.02))]
    p.grid(rows, np.stack([np.repeat(a[None] * 0.5, 6, 0), np.repeat(np.array([-0.9, -0.45, -0.4, 0.4, 0.45, 0.9])[:, None], n + 1, 1)], -1), None, m)
    p.build(sharp=40)


def tiles(p, w, run, m, mat='roof'):
    """A pitch of clay tiles: w wide along X, `run` long down the slope along -Y from its top edge."""
    n = max(4, int(w / 0.22))
    x = np.linspace(-w / 2, w / 2, n * 6 + 1)
    wave = 0.045 * np.abs(np.sin(x / 0.22 * math.pi)) ** 0.8
    k = max(2, int(run / 0.42))
    rows, uv = [], []
    for i in range(k):
        for f, lift in ((0.0, 0.0), (1.0, 0.035)):
            y = -(i + f) * run / k
            rows.append(np.stack([x, np.full_like(x, y), wave + lift], -1))
            uv.append(np.stack([x, np.full_like(x, y)], -1))
    rows.append(np.stack([x, np.full_like(x, -run), wave * 0 - 0.03], -1))
    uv.append(np.stack([x, np.full_like(x, -run - 0.1)], -1))
    p.grid(rows, uv, mat, m, flip=True)


def gable(p, w, d, z, rise, mat_wall, m=None, over=0.35, mat='roof'):
    """A pitched roof with its ridge along Y, over walls w wide and d deep that end at z."""
    m = m or Matrix.Identity(4)
    half = w / 2 + over
    slope = math.atan2(rise, w / 2)
    run = half / math.cos(slope)
    top = z + rise
    for s in (0, 1):
        # Each side is laid down the slope from the ridge
        q = m @ Matrix.Rotation(s * math.pi, 4, 'Z') @ Matrix.Translation((0, 0, top + 0.05)) @ Matrix.Rotation(slope, 4, 'Y') @ Matrix.Rotation(math.pi / 2, 4, 'Z')
        tiles(p, d + 2 * over, run, q, mat)
    for s in (-1, 1):
        v = [(-w / 2, s * d / 2, z), (w / 2, s * d / 2, z), (0, s * d / 2, top)]
        p.raw(v, [[0, 1, 2] if s < 0 else [1, 0, 2]], [(a, c) for a, b, c in (v if s < 0 else (v[1], v[0], v[2]))], mat_wall, m)
        # Underside, so the eaves are not hollow
    v = [(-half, -d / 2 - over, z - over * rise / (w / 2)), (0, -d / 2 - over, top), (0, d / 2 + over, top), (-half, d / 2 + over, z - over * rise / (w / 2))]
    for s in (1, -1):
        f = [(a * s, b, c) for a, b, c in v]
        p.raw(f, [[0, 1, 2, 3][::-1 if s > 0 else 1]], [(b, c) for a, b, c in f], mat_wall, m)
    p.tube([(0, -d / 2 - over, top + 0.06), (0, d / 2 + over, top + 0.06)], 0.11, 10, mat, m)


def window(p, x, y, z, w, h, out, m, shutters='blue'):
    """A shuttered opening on a wall facing -Y (out = -1) or +Y."""
    p.box(w, 0.06, h, x, y - out * 0.0, z, 0.01, 'wood', m, seg=1)
    for s in (-1, 1):
        p.box(w * 0.5, 0.05, h + 0.06, x + s * w * 0.78, y + out * 0.03, z, 0.01, shutters, m, seg=1)
    p.box(w + 0.24, 0.14, 0.08, x, y + out * 0.05, z - h / 2 - 0.04, 0.015, 'white', m, seg=1)


def house(name, w, d, h, rise, wing):
    p = Piece(name, 'white', 'roof', 'wood', 'blue', 'flag')
    slab(p, w, d, h + 3, 0, 0, -3, 'white', bevel=0.05)
    slab(p, w + 0.3, d + 0.3, 3.35, 0, 0, -3, 'flag', bevel=0.05)
    gable(p, w, d, h, rise, 'white')
    p.box(1.05, 0.10, 2.2, -w * 0.18, -d / 2 - 0.02, 1.45, 0.02, 'wood', seg=1)
    p.box(1.35, 0.16, 0.16, -w * 0.18, -d / 2 - 0.04, 2.64, 0.02, 'flag', seg=1)
    for k in range(3):
        slab(p, 1.7, 0.34 * (3 - k), 0.14, -w * 0.18, -d / 2 - 0.17 * (3 - k), 0.35 - 0.13 * (2 - k) - 0.13, 'flag')
    ident = Matrix.Identity(4)
    window(p, w * 0.25, -d / 2 - 0.02, 1.9, 0.75, 1.05, -1, ident)
    if h > 4.5:
        for x in (-w * 0.25, w * 0.25):
            window(p, x, -d / 2 - 0.02, 4.4, 0.75, 1.05, -1, ident)
            window(p, x, d / 2 + 0.02, 4.4, 0.75, 1.05, 1, ident)
    side = Matrix.Rotation(math.pi / 2, 4, 'Z')
    for y in (-d * 0.22, d * 0.24):
        for s in (-1, 1):
            window(p, y, s * (w / 2 + 0.02), 1.9 if h < 4.5 or s < 0 else 4.4, 0.7, 1.0, s, side)
    if wing:
        m = Matrix.Translation((w / 2 + 1.7, 0.5, 0))
        slab(p, 3.6, d * 0.62, h * 0.55 + 3, 0, 0, -3, 'white', m, 0.05)
        gable(p, 3.6, d * 0.62, h * 0.55, 0.9, 'white', m)
    slab(p, 0.7, 0.7, rise + 1.0, w * 0.22, d * 0.2, h, 'white')
    slab(p, 0.86, 0.86, 0.14, w * 0.22, d * 0.2, h + rise + 1.0, 'roof')
    p.build()


def windmill():
    p = Piece('Windmill', 'white', 'roof', 'wood', 'flag')
    p.revolve([(3.5, -2.5), (3.45, 0.3), (3.0, 0.34), (2.45, 7.4), (2.65, 7.5), (2.65, 7.7), (2.4, 7.72)], seg=64, mat='white')
    p.revolve([(2.95, 7.6), (0.05, 10.2)], seg=64, mat='roof')
    p.box(1.0, 0.3, 2.1, 0, -2.95, 1.4, 0.03, 'wood', seg=1)
    for a in (0.8, 2.6, 4.4):
        m = Matrix.Rotation(a, 4, 'Z')
        p.box(0.6, 0.3, 0.8, 0, -2.62, 5.0, 0.03, 'wood', m, seg=1)
    p.tube([(0, -1.5, 8.2), (0, -3.7, 8.2)], 0.14, 10, 'wood')
    p.build()
    s = Piece('Sails', 'wood', 'sail')
    for k in range(8):
        m = Matrix.Rotation(TAU * k / 8, 4, 'Y')
        s.tube([(0, 0, 0), (0, 0, 5.4)], (0.065, 0.035), 6, 'wood', m)
        s.raw([(0.06, 0, 1.2), (0.06, 0.02, 5.2), (1.75, 0.28, 3.4)], [[0, 1, 2], [2, 1, 0]], [(0, 0), (0, 4), (1.7, 2)] * 2, 'sail', m)
    pts = [(math.cos(t) * 5.3, 0, math.sin(t) * 5.3) for t in np.linspace(0, TAU, 9)]
    s.tube(pts, 0.012, 4, 'wood', close=False)
    s.ball((0, 0, 0), (0.22, 0.3, 0.22), 'wood')
    s.build()


def boat():
    p = Piece('Boat', 'wood', 'sail', 'blue', 'bronze')
    L, n = 9.0, 40
    x = np.linspace(-1, 1, n + 1)
    beam = 1.45 * (1 - np.abs(x) ** 2.6)
    keel, rim = -0.75 + 0.75 * np.abs(x) ** 3.5, 0.55 + 0.75 * np.abs(x) ** 2.4 + 0.25 * np.clip(x, 0, 1) ** 4
    t = np.linspace(-1, 1, 17)
    for inner in (0, 1):
        P = np.stack([np.repeat((x * L / 2)[:, None], 17, 1), np.sign(t) * np.abs(t) ** 0.7 * (beam[:, None] - 0.06 * inner), keel[:, None] + (rim - keel)[:, None] * np.abs(t) ** 2.4 + 0.07 * inner], -1)
        p.grid(P, np.stack([P[..., 0], P[..., 1] + P[..., 2]], -1), 'blue' if not inner else 'wood', flip=not inner)
    for s in (-1, 1):
        p.tube([(x[i] * L / 2, s * beam[i], rim[i]) for i in range(n + 1)], 0.055, 6, 'wood')
    for k in (-2.6, -0.9, 0.9, 2.4):
        p.box(0.26, 2.5 * (1 - abs(k / 4.5) ** 2.6), 0.05, k, 0, 0.32, 0.01, 'wood', seg=1)
    p.tube([(0.3, 0, -0.4), (0.3, 0, 7.4)], (0.085, 0.05), 8, 'wood')
    p.tube([(0.42, -2.9, 6.6), (0.42, 2.9, 6.6)], 0.05, 6, 'wood')
    u, v = np.meshgrid(np.linspace(-1, 1, 17), np.linspace(0, 1, 13))
    belly = 1.05 * (1 - u ** 2) * np.sin(math.pi * (0.12 + 0.88 * v) ** 1.2)
    P = np.stack([0.48 + belly, u * (2.7 - 0.25 * v), 6.5 - 4.9 * v + 0.25 * u ** 2 * v], -1)
    for flip in (False, True):
        p.grid(P, np.stack([u * 2.7, v * 4.9], -1), 'sail', flip=flip)
    for s in (-1, 1):
        p.tube([(0.5, s * 2.45, 1.75), (-2.4, s * 1.1, 0.8)], 0.012, 4, 'wood')
    p.build()


def arch():
    """One bay of the aqueduct, 14 metres long and running deep into the ground."""
    p = Piece('Arch', 'ashlar', 'flag')
    W, D, top, deep, r = 14.0, 3.0, 0.0, -46.0, 5.2
    spring = -9.0
    out = [(-W / 2, top)] + [(-W / 2, deep), (-r, deep), (-r, spring)] + [(math.cos(t) * r, spring + math.sin(t) * r) for t in np.linspace(math.pi, 0, 25)[1:-1]] + [(r, spring), (r, deep), (W / 2, deep), (W / 2, top)]
    k = len(out)
    for s in (-1, 1):
        low = np.array([(a, s * D / 2, b) for a, b in out])
        # Each face is a fan of quads from the outline up to the straight top edge
        for i in range(k - 1):
            a, b = out[i], out[i + 1]
            if abs(a[0] - b[0]) < 1e-6:
                continue
            q = [(a[0], s * D / 2, a[1]), (b[0], s * D / 2, b[1]), (b[0], s * D / 2, top), (a[0], s * D / 2, top)]
            if s > 0:
                q.reverse()
            p.raw(q, [[0, 1, 2, 3]], [(v[0], v[2]) for v in q], 'ashlar')
    for i in range(2, k - 3):
        a, b = out[i], out[i + 1]
        q = [(a[0], -D / 2, a[1]), (a[0], D / 2, a[1]), (b[0], D / 2, b[1]), (b[0], -D / 2, b[1])]
        run = i * 0.7
        p.raw(q, [[0, 1, 2, 3]], [(v[1], run + v[2]) for v in q], 'ashlar')
    slab(p, W, D + 0.7, 0.5, 0, 0, -0.2, 'flag')
    slab(p, W, D + 0.1, 1.5, 0, 0, 0.3, 'ashlar')
    slab(p, W, D + 0.6, 0.3, 0, 0, 1.8, 'flag')
    for s in (-1, 1):
        slab(p, 2 * (W / 2 - r) * 0.52, D + 0.6, 0.45, s * W * 0.44, 0, spring - 0.3, 'flag')
    p.build()


# ---------------------------------------------------------------- the library from outside

def entablature(p, w, d, z, m, high=1.7):
    """A beam with triglyphs along the front, `w` wide and `d` deep, centred."""
    a, f, c = high * 0.40, high * 0.38, high * 0.22
    slab(p, w, d, a, 0, 0, z, 'marble', m)
    slab(p, w + 0.10, d + 0.10, 0.10, 0, 0, z + a - 0.05, 'marble', m)
    slab(p, w - 0.04, d - 0.04, f, 0, 0, z + a, 'marble', m)
    for along, across, turn in ((w, d, 0), (d, w, math.pi / 2)):
        n = max(2, round(along / (high * 0.95)))
        for i in range(n + 1):
            x = -along / 2 + along * i / n
            x = min(max(x, -along / 2 + high * 0.12), along / 2 - high * 0.12)
            for s in (-1, 1):
                q = m @ Matrix.Rotation(turn, 4, 'Z')
                for e in (-1, 0, 1):
                    p.box(high * 0.062, 0.09, f, x + e * high * 0.078, s * across / 2, z + a + f / 2, 0.012, 'marble', q, seg=1)
    slab(p, w + 0.9, d + 0.9, c * 0.55, 0, 0, z + a + f, 'marble', m, 0.03)
    slab(p, w + 1.1, d + 1.1, c * 0.45, 0, 0, z + a + f + c * 0.55, 'marble', m, 0.03)
    return z + high


def rotunda():
    """The drum, its golden dome, and the porch before the doors."""
    R, G = 14.0, -0.62
    p = Piece('Rotunda', 'marble', 'ashlar', 'gilt', 'bronze', 'flag', 'roof')
    gap = math.asin((library.WAY_W) / R)
    # Courses of stone, each with a drafted joint
    line, z, i = [], -1.6, 0
    while z < 13.0:
        h = 0.62
        line += [(R - 0.03, z), (R, z + 0.03), (R, z + h - 0.03), (R - 0.03, z + h)]
        z += h
    low = [q for q in line if q[1] <= library.WAY_H] + [(R - 0.03, library.WAY_H)]
    p.revolve(low, DOOR + gap, DOOR + TAU - gap, 240, 'ashlar')
    p.revolve([(R - 0.03, library.WAY_H)] + [q for q in line if q[1] > library.WAY_H], seg=240, mat='ashlar')
    p.revolve([(R + 0.34, -1.6), (R + 0.34, 0.25), (R + 0.24, 0.32), (R + 0.22, 0.75), (R + 0.10, 0.82), (R - 0.02, 0.86)], DOOR + 0.27, DOOR + TAU - 0.27, 240, 'marble')
    # Cornice, then the steps that hold the dome's foot in
    z = 13.0
    p.revolve([(R - 0.02, z - 0.75), (R + 0.10, z - 0.72), (R + 0.10, z - 0.15), (R + 0.30, z - 0.05), (R + 0.32, z + 0.18), (R + 0.75, z + 0.28), (R + 0.80, z + 0.62), (R + 0.92, z + 0.74), (R + 0.92, z + 0.82), (R - 0.4, z + 0.95)], seg=240, mat='marble')
    for i in range(96):
        a = TAU * i / 96
        p.box(0.34, 0.40, 0.20, 0, 0, z + 0.13, 0.02, 'marble', place(a, R + 0.42), seg=1)
    r, z = R - 0.35, z + 0.9
    dome_z = library.DOME_Z
    for i in range(6):
        p.revolve([(r, z), (r, z + 0.50), (r - 0.05, z + 0.55), (r - 0.66, z + 0.57)], seg=200, mat='marble')
        z += 0.55
        r -= 0.62 - i * 0.05
    # A skin of gilded bronze tiles in ribs and rows
    ro = 12.62
    f0, f1 = math.asin((z - 0.9 - dome_z) / ro), math.acos(2.36 / ro)
    rows = np.linspace(f0, f1, 27)
    n = 180
    a = np.linspace(0, TAU, n * 6 + 1)
    rib = np.abs(np.cos(a * n / 4)) ** 14 * 0.045
    P, UV = [], []
    for i in range(26):
        for f, lift in ((rows[i], 0.05), (rows[i + 1], 0.0)):
            rr = ro + lift + rib
            P.append(np.stack([np.cos(f) * np.cos(a) * rr, np.cos(f) * np.sin(a) * rr, dome_z + np.sin(f) * rr], -1))
            UV.append(np.stack([a * 6, np.full_like(a, f * ro)], -1))
    p.grid(np.array(P), np.array(UV), 'gilt')
    zo = dome_z + math.sin(f1) * ro
    p.revolve([(2.75, zo - 0.25), (2.75, zo + 0.18), (2.62, zo + 0.26), (2.24, zo + 0.26), (2.20, zo + 0.18), (2.20, zo - 0.6)], seg=96, mat='bronze')
    # The passage through the wall, just wider than the open doors
    m = place(DOOR, 0)
    H = library.WAY_H
    for s in (-1, 1):
        v = [(s * 1.14, 11.58, 0), (s * 1.14, 14.3, 0), (s * 1.14, 14.3, H), (s * 1.14, 11.58, H)]
        if s > 0:
            v.reverse()
        p.raw(v, [[0, 1, 2, 3]], [(b, c) for a_, b, c in v], 'marble', m)
        for w, d, x in ((0.42, 0.34, 1.35), (0.16, 0.44, 1.58)):
            slab(p, w, d, H + 0.45, s * x, 14.05 + d / 2 - 0.1, 0, 'marble', m)
        slab(p, 0.34, 0.30, 0.8, s * 1.72, 14.25, H + 0.2, 'marble', m)
    v = [(-1.14, 11.58, H), (-1.14, 14.3, H), (1.14, 14.3, H), (1.14, 11.58, H)]
    p.raw(v, [[0, 1, 2, 3]], [(a_, b) for a_, b, c in v], 'marble', m)
    slab(p, 2.28, 2.9, 0.4, 0, 12.95, -0.4, 'marble', m, 0.002)
    slab(p, 3.3, 0.34, 0.5, 0, 14.12, H + 0.02, 'marble', m)
    slab(p, 3.9, 0.75, 0.26, 0, 14.25, H + 0.55, 'marble', m)
    # The porch floor, and steps down on three sides
    W, y0, y1 = 19.6, 12.9, 23.6
    for i, up in enumerate((0.0, -0.155, -0.31, -0.465)):
        grow = 0.38 * i
        slab(p, W + 2 * grow, y1 - 14.2 + grow, 0.9, 0, (y1 + grow + 14.2) / 2, up - 0.9, 'marble', m, 0.015)
    # Columns: six before the doors, two more on each side behind
    base = 9.6
    for x, y in [(k * 3.42, 22.4) for k in (-2.5, -1.5, -0.5, 0.5, 1.5, 2.5)] + [(s * 2.5 * 3.42, 18.6) for s in (-1, 1)] + [(s * 1.5 * 3.42, 18.6) for s in (-1, 1)]:
        q = m @ Vector((x, y, 0))
        stand('Doric', q.x, q.y, 0.0, scale=(1.42, 1.42, base / 6.4))
    top = entablature(p, 18.8, 1.5, base, m @ Matrix.Translation((0, 22.4, 0)), 1.7)
    for s in (-1, 1):
        slab(p, 1.5, 8.4, 1.36, s * 8.65, 17.6, base, 'marble', m)
        slab(p, 2.5, 8.4, 0.34, s * 8.9, 17.6, base + 1.36, 'marble', m)
        # Pilasters where the porch meets the drum
        slab(p, 1.5, 1.7, base, s * 8.55, 13.0, 0, 'marble', m)
        slab(p, 1.3, 1.0, base, s * 5.13, 13.75, 0, 'marble', m)
    # Coffered ceiling
    slab(p, 18.0, 9.6, 0.3, 0, 17.6, base + 1.25, 'ashlar', m)
    for i in range(12):
        slab(p, 0.28, 8.6, 0.3, -8.25 + 1.5 * i, 17.6, base + 0.95, 'ashlar', m)
    for j in range(6):
        slab(p, 17.0, 0.28, 0.24, 0, 14.4 + 1.45 * j, base + 1.0, 'ashlar', m)
    gable(p, 18.8, 13.2, top, 3.9, 'marble', m @ Matrix.Translation((0, 16.5, 0)), 0.55)
    # A raking cornice, and Memory's name in gold on the beam
    slope = math.atan2(3.9, 9.4)
    for s in (-1, 1):
        q = m @ Matrix.Translation((s * 4.98, 23.35, top + 1.87)) @ Matrix.Rotation(s * slope, 4, 'Y')
        p.box(10.9, 0.62, 0.42, 0, 0, 0.12, 0.03, 'marble', q, seg=1)
    letters = text_shapes('ΜΝΗΜΟΣΥΝΗ', 0.74, 0.03, 0.006)
    widths = [max(v[0] for v in L[0]) - min(v[0] for v in L[0]) for L in letters]
    x = -(sum(widths) + 0.34 * (len(widths) - 1)) / 2
    for (v, f), w in zip(letters, widths):
        left = min(q[0] for q in v)
        # Seen from outside, right and left change places
        pts = [(-(x + q[0] - left), 23.2 + q[2], base + 0.08 + q[1]) for q in v]
        p.raw(pts, f, [(pts[i][0], pts[i][2]) for g in f for i in g], 'gilt', m)
        x += w + 0.34
    sun = m @ Matrix.Translation((0, 23.14, top + 1.45))
    for i in range(24):
        q = sun @ Matrix.Rotation(TAU * i / 24, 4, 'Y')
        L = 1.05 if i % 2 else 0.80
        p.raw([(-0.09, 0, 0.42), (0.09, 0, 0.42), (0, 0, L), (0, 0.10, 0.5)], [[1, 0, 3], [0, 2, 3], [2, 1, 3]], [(0, 0), (0.1, 0), (0.05, 0.1)] * 3, 'gilt', q)
    p.ball((0, 0.02, 0), (0.42, 0.14, 0.42), 'gilt', sun, 32, 16)
    p.build()


def terrace():
    """A round lookout before the porch. Nine gold rays in its floor point to the nine lands."""
    cx, cy, G = 33 * 1.06, 24 * 1.06, -0.62
    p = Piece('Terrace', 'pave', 'marble', 'gilt', 'limestone', 'porphyry')
    at = Matrix.Translation((cx, cy, G))
    R = 18.0
    p.revolve([(R + 0.9, -2.6), (R + 0.9, 0.02), (R + 0.86, 0.06), (0.001, 0.06)], seg=160, mat='pave', matrix=at)
    for r, w, mat in ((R + 0.3, 0.55, 'marble'), (9.6, 0.35, 'marble'), (7.6, 0.20, 'porphyry'), (2.9, 0.30, 'marble')):
        p.revolve([(r + w / 2, 0.05), (r + w / 2, 0.075), (r - w / 2, 0.075), (r - w / 2, 0.05)], seg=160, mat=mat, matrix=at)
    p.revolve([(1.4, 0.05), (1.4, 0.085), (0.001, 0.085)], seg=64, mat='porphyry', matrix=at)
    taken = []
    for k, name in zip(('kleio', 'euterpe', 'thaleia', 'melpomene', 'terpsichore', 'erato', 'polymnia', 'ourania', 'kalliope'), NAMES[1:]):
        x, y = SITES[k][:2]
        a = math.atan2(y - cy, x - cx)
        q = at @ Matrix.Rotation(a, 4, 'Z')
        letters = text_shapes(name, 0.62, 0.012, 0.0)
        widths = [max(v[0] for v in L[0]) - min(v[0] for v in L[0]) for L in letters]
        total = sum(widths) + 0.12 * (len(widths) - 1)
        # Lands in the same direction write their names one behind the other
        out = next(q for q in (8.35, 10.3, 11.35, 12.4, 13.45) if all(abs(q - o) > 0.5 or abs((a - e + math.pi) % TAU - math.pi) * q > (total + t) / 2 + 0.4 for o, e, t in taken))
        taken.append((out, a, total))
        p.raw([(1.6, -0.11, 0.092), (6.9, -0.05, 0.092), (7.35, 0, 0.092), (6.9, 0.05, 0.092), (1.6, 0.11, 0.092)], [[0, 1, 2, 3, 4]], [(1.6, 0), (6.9, 0), (7.3, 0.05), (6.9, 0.1), (1.6, 0.2)], 'gilt', q)
        s = -total / 2
        for (v, f), w in zip(letters, widths):
            left = min(c[0] for c in v)
            # Read from the middle, looking out along the ray
            pts = [(out + c[1], -(s + c[0] - left), 0.085 + c[2]) for c in v]
            p.raw(pts, f, [(pts[i][0], pts[i][1]) for g in f for i in g], 'gilt', q)
            s += w + 0.12
    # A balustrade round the seaward side, open toward the paths and the porch
    face = DOOR
    ways = [face - 1.02, face + 1.02]
    n = 132
    for i in range(n):
        a = face - 2.05 + 4.1 * i / (n - 1)
        if min(abs(a - w) for w in ways) < 0.13:
            continue
        m = at @ place(a, R + 0.3)
        p.revolve([(0.085, 0.16), (0.085, 0.21), (0.05, 0.25), (0.095, 0.40), (0.10, 0.46), (0.045, 0.70), (0.045, 0.76), (0.08, 0.80), (0.08, 0.86)], seg=14, mat='marble', matrix=m)
    for a0, a1 in ((face - 2.06, ways[0] - 0.13), (ways[0] + 0.13, ways[1] - 0.13), (ways[1] + 0.13, face + 2.06)):
        for z0, z1, w in ((0.05, 0.17, 0.21), (0.86, 1.02, 0.23)):
            p.revolve([(R + 0.3 + w, z0), (R + 0.3 + w, z1 - 0.03), (R + 0.27 + w, z1), (R + 0.33 - w, z1), (R + 0.3 - w, z1 - 0.03), (R + 0.3 - w, z0)], a0, a1, 80, 'marble', at, caps=True)
        for a in (a0, a1):
            m = at @ place(a, R + 0.3)
            slab(p, 0.62, 0.62, 1.22, 0, 0, 0.04, 'marble', m, 0.03)
            slab(p, 0.74, 0.74, 0.12, 0, 0, 1.24, 'marble', m, 0.02)
            p.ball((0, 0, 1.62), (0.25, 0.25, 0.27), 'marble', m, 28, 18)
    lay_flat(p, 'pave')
    p.build()


# ---------------------------------------------------------------- the nine lands

def kleio():
    """History: a great temple, half fallen."""
    x0, y0, z = SITES['kleio'][:3]
    z = ground(x0, y0)
    yaw = math.radians(64)
    p = Piece('Kleio', 'marble', 'ashlar', 'flag')
    m = Matrix.Translation((x0, y0, z)) @ Matrix.Rotation(yaw, 4, 'Z')
    W, L = 17.0, 38.0
    for i in range(3):
        slab(p, L + 1.0 * (3 - i), W + 1.0 * (3 - i), 0.45 + (2 if i == 0 else 0), 0, 0, 0.45 * i - (2 if i == 0 else 0), 'marble', m, 0.03)
    top = 1.35
    nx, ny = 13, 6
    whole = set()
    for i in range(nx):
        for j in range(ny):
            if 0 < i < nx - 1 and 0 < j < ny - 1:
                continue
            x, y = -L / 2 + 1.3 + (L - 2.6) * i / (nx - 1), -W / 2 + 1.3 + (W - 2.6) * j / (ny - 1)
            q = m @ Vector((x, y, top))
            stands = i <= 4 or (j == ny - 1 and i < 9)
            if stands:
                whole.add((i, j))
                stand('Doric', q.x, q.y, q.z, yaw=rnd.uniform(0, 360), scale=(1.5, 1.5, 8.4 / 6.4))
            elif rnd.random() < 0.72:
                stand('DoricBroken', q.x, q.y, q.z, yaw=rnd.uniform(0, 360), scale=(1.5, 1.5, rnd.uniform(0.45, 1.35)))
    beam = lambda xa, ya, xb, yb: slab(p, abs(xb - xa) + 1.5, abs(yb - ya) + 1.5, 1.15, (xa + xb) / 2, (ya + yb) / 2, top + 8.4, 'marble', m, 0.04)
    cx = lambda i: -L / 2 + 1.3 + (L - 2.6) * i / (nx - 1)
    cy = lambda j: -W / 2 + 1.3 + (W - 2.6) * j / (ny - 1)
    beam(cx(0), cy(0), cx(0), cy(5))
    beam(cx(0), cy(0), cx(4), cy(0))
    beam(cx(0), cy(5), cx(8), cy(5))
    for i in range(0, 17):
        slab(p, 0.7, 0.5, 1.0, cx(0) + i * 1.45, cy(5) + 0.2, top + 9.55, 'marble', m)
    slab(p, 24.6, 2.0, 0.55, cx(4), cy(5), top + 10.55, 'marble', m, 0.04)
    slab(p, 2.0, W, 1.0, cx(0), 0, top + 9.55, 'marble', m, 0.04)
    slab(p, 2.6, W + 1.2, 0.5, cx(0), 0, top + 10.55, 'marble', m, 0.04)
    # What is left of the gable
    v = [(cx(0) - 0.7, -W / 2, top + 11.05), (cx(0) - 0.7, W / 2, top + 11.05), (cx(0) - 0.7, 1.6, top + 13.9), (cx(0) - 0.7, -0.4, top + 14.3), (cx(0) - 0.7, -1.2, top + 13.7)]
    b = [(a + 1.2, c, d) for a, c, d in v]
    p.raw(v, [[4, 3, 2, 1, 0]], [(c, d) for a, c, d in v[::-1]], 'marble', m)
    p.raw(b, [[0, 1, 2, 3, 4]], [(c, d) for a, c, d in b], 'marble', m)
    for i in range(5):
        j = (i + 1) % 5
        q = [v[i], v[j], b[j], b[i]]
        p.raw(q, [[0, 1, 2, 3]], [(a, c) for a, c, d in q], 'marble', m)
    # Broken walls of the inner room
    for i in range(9):
        h = 3.6 * (1 - i / 9) + rnd.uniform(0.4, 1.4)
        for s in (-1, 1):
            slab(p, 2.0, 0.9, h * (1 if s > 0 else 0.6), -11 + i * 2.0, s * 4.2, top, 'ashlar', m, 0.05)
    for i in range(34):
        a, r = rnd.uniform(0, TAU), rnd.uniform(0.5, 1.15)
        x, y = math.cos(a) * L * 0.72 * r, math.sin(a) * W * 1.15 * r
        inside = abs(x) < L / 2 and abs(y) < W / 2
        q = m @ Vector((x, y, 0))
        zz = z + top if inside else ground(q.x, q.y)
        if i % 3:
            stand('ColumnDrum', q.x, q.y, zz - 0.05, yaw=rnd.uniform(0, 360), scale=rnd.uniform(1.2, 1.5))
        else:
            slab(p, rnd.uniform(1.0, 2.4), rnd.uniform(0.7, 1.2), 0.8, 0, 0, -0.2, 'marble', Matrix.Translation((q.x, q.y, zz)) @ Matrix.Rotation(rnd.uniform(0, 6), 4, 'Z') @ Matrix.Rotation(rnd.uniform(-0.25, 0.25), 4, 'X'), 0.06)
    p.build()


def euterpe():
    """Music: a bronze lyre as tall as a tower, which the sea wind plays."""
    x, y, _ = SITES['euterpe'][:3]
    z = ground(x, y)
    p = Piece('Euterpe', 'marble', 'gilt', 'bronze')
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.atan2(24 - y, 33 - x) + math.pi / 2, 4, 'Z')
    for i in range(5):
        p.revolve([(13 - i * 1.6, -2), (13 - i * 1.6, 0.36 * (i + 1) - 0.03), (12.97 - i * 1.6, 0.36 * (i + 1)), (0.001, 0.36 * (i + 1))], seg=120, mat='marble', matrix=m)
    slab(p, 9.0, 5.0, 1.8, 0, 0, 1.8, 'marble', m, 0.08)
    b = 3.6
    # The sounding bowl, like a tortoise shell
    p.ball((0, 0, b + 4.0), (4.6, 1.7, 4.2), 'gilt', m, 72, 40)
    p.revolve([(0.0, 0.22), (1.1, 0.22), (1.3, 0.10), (1.35, 0)][::-1], seg=48, mat='bronze', matrix=m @ Matrix.Translation((0, -1.62, b + 4.4)) @ Matrix.Rotation(math.pi / 2, 4, 'X'))
    for s in (-1, 1):
        t = np.linspace(0, 1, 40)
        xs = 3.2 + 3.1 * np.sin(t * math.pi * 0.92) - 0.9 * t + 1.7 * np.clip(t - 0.8, 0, 1) * 5 * np.clip(t - 0.8, 0, 1) * 5
        p.tube([(s * a, 0, b + 5.0 + 20.0 * k) for a, k in zip(xs, t)], 0.75 - 0.42 * t, 20, 'gilt', m)
        a = np.linspace(0, TAU * 1.35, 40)
        tip = (s * xs[-1], 0, b + 25.0)
        p.tube([(tip[0] + s * (1.15 - 1.15 * math.cos(k) * (1 - k / 12)), 0, tip[2] + 1.15 * math.sin(k) * (1 - k / 12)) for k in a], 0.33 - 0.02 * a, 14, 'gilt', m)
    p.tube([(-5.6, 0, b + 22.2), (5.6, 0, b + 22.2)], 0.42, 20, 'bronze', m)
    p.tube([(-2.1, -1.85, b + 2.0), (2.1, -1.85, b + 2.0)], 0.22, 12, 'bronze', m)
    for i in range(9):
        k = (i - 4) / 4
        p.tube([(k * 1.8, -1.95, b + 2.0), (k * 2.7, -0.42, b + 22.2)], 0.045, 8, 'gilt', m)
        p.tube([(k * 2.7, -0.7, b + 22.2), (k * 2.7, 0.7, b + 22.2)], 0.14, 10, 'gilt', m)
    p.build()


def thaleia():
    """Comedy and the fields: a white village above its harbour."""
    cx, cy = SITES['thaleia'][:2]
    spots = []
    tries = 0
    path = np.array(INFO['paths']['thaleia'] + INFO['paths']['kalliope'])
    # The water lies downhill: find the way to it, and lay the harbour there
    best = None
    for k in range(72):
        a = TAU * k / 72
        for r in range(40, 700, 6):
            x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
            if ground(x, y) < SEA + 0.2:
                if best is None or r < best[0]:
                    best = (r, a, x, y)
                break
    r, a, hx, hy = best
    print('harbour', best)
    while len(spots) < 46 and tries < 9000:
        tries += 1
        t, q = rnd.uniform(0, TAU), 14 + 104 * math.sqrt(rnd.random())
        x, y = cx + math.cos(t) * q, cy + math.sin(t) * q
        z = ground(x, y)
        gx, gy = (ground(x + 3, y) - ground(x - 3, y)) / 6, (ground(x, y + 3) - ground(x, y - 3)) / 6
        if z < SEA + 1.6 or math.hypot(gx, gy) > 0.55 or math.hypot(x, y) < 165 or min(math.hypot(x - a, y - b) - c for a, b, _, c in INFO['pillars']) < 34:
            continue
        if min((math.hypot(x - u, y - v) for u, v in spots), default=99) < 10.8 or np.hypot(path[:, 0] - x, path[:, 1] - y).min() < 7.5:
            continue
        spots.append((x, y))
        # Doors look down to the water
        yaw = math.degrees(math.atan2(hy - y, hx - x)) + 90 + rnd.choice((-90, 0, 0, 0, 90)) + rnd.uniform(-12, 12)
        stand(f'House{rnd.randrange(3)}', x, y, z - 0.15 + abs(gx) + abs(gy), yaw=yaw, scale=rnd.uniform(0.92, 1.1))
    high = sorted(((ground(cx + math.cos(t) * q, cy + math.sin(t) * q), t, q) for t in np.linspace(0, TAU, 60) for q in (112, 130)), reverse=True)
    put = []
    for z, t, q in high:
        x, y = cx + math.cos(t) * q, cy + math.sin(t) * q
        if min((math.hypot(x - u, y - v) for u, v in put), default=99) > 40 and len(put) < 2 and math.hypot(x, y) > 190 and z < SEA + 48 and min(math.hypot(x - a, y - b) - c for a, b, _, c in INFO['pillars']) > 45:
            put.append((x, y))
            yaw = math.degrees(math.atan2(hy - y, hx - x)) + 90
            stand('Windmill', x, y, z, yaw=yaw)
            k = math.radians(yaw)
            stand('Sails', x + math.sin(k) * 3.7, y - math.cos(k) * 3.7, z + 8.2, yaw=yaw, spin=[0, 14 + len(put), 0])
    p = Piece('Harbour', 'pave', 'ashlar', 'wood', 'bronze')
    m = Matrix.Translation((hx, hy, SEA)) @ Matrix.Rotation(a, 4, 'Z')
    slab(p, 70, 5.0, 9.0, 25, 0, -7.9, 'ashlar', m, 0.08)
    slab(p, 70.4, 5.5, 0.25, 25, 0, 1.1, 'pave', m, 0.04)
    q = m @ Matrix.Translation((58, 0, 0)) @ Matrix.Rotation(math.radians(68), 4, 'Z')
    slab(p, 44, 5.0, 9.0, 20, 0, -7.9, 'ashlar', q, 0.08)
    slab(p, 44.4, 5.5, 0.25, 20, 0, 1.1, 'pave', q, 0.04)
    for i in range(11):
        p.revolve([(0.22, 0), (0.17, 0.12), (0.15, 0.5), (0.24, 0.62), (0.001, 0.68)], seg=16, mat='bronze', matrix=m @ Matrix.Translation((4 + i * 4.9, 2.2, 1.35)))
    p.build()
    for i in range(7):
        w = m @ Vector((12 + i * 6.6, 5.9 + rnd.uniform(0, 1.2), 0))
        stand('Boat', w.x, w.y, SEA - 0.05, yaw=math.degrees(a) + 90 + rnd.uniform(-10, 10), scale=rnd.uniform(0.8, 1.1), roll=rnd.uniform(-3, 3))
    # Sails out on the lake
    sail, tries = 0, 0
    while sail < 9 and tries < 4000:
        tries += 1
        x, y = rnd.uniform(-900, 700), rnd.uniform(60, 1500)
        if max(ground(x + u, y + v) for u in (-40, 0, 40) for v in (-40, 0, 40)) < SEA - 2:
            stand('Boat', x, y, SEA - 0.06 - (x * x + y * y) / (2 * EARTH), yaw=rnd.uniform(0, 360), scale=rnd.uniform(1.2, 2.0))
            sail += 1
    return hx, hy, a


def melpomene():
    """Tragedy: a theatre that opens toward the sea."""
    x, y = SITES['melpomene'][:2]
    z = ground(x, y)
    p = Piece('Melpomene', 'marble', 'ashlar', 'pave', 'porphyry', 'wood')
    # The seats look past the library to the lake and the great wall
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(68), 4, 'Z')
    a0, a1 = math.radians(88), math.radians(272)
    line, r, h = [], 11.4, 0.5
    line += [(r, -0.3), (r, h)]
    for i in range(24):
        line += [(r + 0.02, h), (r + 0.78, h), (r + 0.78, h + 0.42)]
        if i == 12:
            line += [(r + 2.2, h + 0.42)]
            r += 1.42
        r, h = r + 0.78, h + 0.42
    # Outlines that climb outward face away from the axis, so walk this one from the top
    p.revolve(line[::-1], a0, a1, 180, 'marble', m)
    p.revolve([(r + 2.2, -4), (r + 2.2, h + 0.95), (r + 1.7, h + 1.0), (r + 1.7, h), (r, h)], a0, a1, 180, 'ashlar', m)
    out = r + 2.2
    # End walls
    for a, s in ((a0, 1), (a1, -1)):
        v = [(math.cos(a) * q, math.sin(a) * q, k) for q, k in line] + [(math.cos(a) * out, math.sin(a) * out, h), (math.cos(a) * out, math.sin(a) * out, -4), (math.cos(a) * 11.4, math.sin(a) * 11.4, -4)]
        for i in range(len(line) - 1):
            (q0, k0), (q1, k1) = line[i], line[i + 1]
            if q1 - q0 < 1e-4:
                continue
            f = [(math.cos(a) * q, math.sin(a) * q, k) for q, k in ((q0, -4), (q1, -4), (q1, k1), (q0, k0))]
            if s < 0:
                f.reverse()
            p.raw(f, [[0, 1, 2, 3]], [(math.hypot(c[0], c[1]), c[2]) for c in f], 'ashlar', m)
    # Stairs between the wedges
    for w in range(9):
        a = a0 + (a1 - a0) * w / 8
        a = min(max(a, a0 + 0.045), a1 - 0.045)
        r, h = 11.4, 0.5
        for i in range(24):
            for half in (0, 1):
                p.box(0.85, 0.40, 0.42, 0, 0, h - 0.21 + 0.21 * (half + 1) - 0.0, 0.01, 'ashlar', m @ place(a, r + 0.20 + 0.39 * half), seg=1)
            if i == 12:
                r += 1.42
            r, h = r + 0.78, h + 0.42
    p.revolve([(10.9, -0.5), (10.9, 0.04), (0.001, 0.04)], seg=120, mat='pave', matrix=m)
    p.revolve([(10.2, 0.03), (10.2, 0.06), (9.9, 0.06)], seg=120, mat='porphyry', matrix=m)
    p.revolve([(0.7, 0), (0.7, 0.45), (0.8, 0.5), (0.8, 0.6), (0.001, 0.6)], seg=48, mat='marble', matrix=m)
    # The stage and its painted house
    slab(p, 5.0, 26, 1.9, 16.5, 0, -0.5, 'ashlar', m, 0.04)
    slab(p, 5.3, 26.4, 0.2, 16.5, 0, 1.4, 'wood', m, 0.03)
    slab(p, 4.0, 27, 6.4, 21.2, 0, 0, 'ashlar', m, 0.05)
    for i in range(3):
        slab(p, 0.3, 2.2 if i == 1 else 1.6, 3.4 if i == 1 else 2.8, 19.15, (i - 1) * 7.6, 1.6, 'wood', m, 0.03)
    slab(p, 5.0, 28, 0.6, 21.0, 0, 6.4, 'marble', m, 0.05)
    slab(p, 2.0, 26.4, 0.7, 17.7, 0, 5.55, 'marble', m, 0.05)
    for i in range(10):
        q = m @ Vector((17.7, -12.4 + 24.8 * i / 9, 1.6))
        stand('Doric', q.x, q.y, q.z, scale=(0.55, 0.55, 3.95 / 6.4))
    lay_flat(p, 'pave')
    p.build()


def terpsichore():
    """Dance: a ring of stone dancers, turning round a pool."""
    x, y = SITES['terpsichore'][:2]
    z = ground(x, y)
    p = Piece('Terpsichore', 'marble', 'limestone', 'pave')
    m = Matrix.Translation((x, y, z))
    p.revolve([(26, -3), (26, 0.10), (25.9, 0.15), (9.0, 0.15), (9.0, 0.45), (8.4, 0.45), (8.4, -0.6), (0.001, -0.6)], seg=160, mat='pave', matrix=m)
    N = 13
    for i in range(N):
        a = TAU * i / N
        q = m @ place(a, 19.0, 0.15)
        p.revolve([(1.7, 0), (1.7, 0.4), (1.55, 0.5), (0.001, 0.5)], seg=40, mat='limestone', matrix=q)
        # A robe that swirls as the dancer turns: folds wound round a leaning body
        phase, rows, uv = a * 3, [], []
        t = np.linspace(0, 1, 90)
        ang = np.linspace(0, TAU, 145)
        for k in t:
            zz = 0.5 + 8.2 * k
            body = 1.35 * (1 - k) ** 1.6 + 0.42 + 0.16 * math.sin(math.pi * min(k * 1.25, 1)) ** 2 - 0.20 * math.exp(-((k - 0.62) / 0.07) ** 2)
            if k > 0.80:
                body = 0.17 + 0.24 * math.sqrt(max(0, 1 - ((k - 0.90) / 0.10) ** 2))
            fold = 0.16 * (1 - min(k / 0.78, 1)) ** 0.6
            wind = ang + k * 3.4 + phase
            rr = body * (1 + fold * np.sin(wind * 9) + fold * 0.5 * np.sin(wind * 17 + 1))
            sx, sy = 0.55 * math.sin(k * 2.6 + phase) * k, 0.45 * math.cos(k * 2.9 + phase) * k
            rows.append(np.stack([np.cos(ang) * rr + sx, np.sin(ang) * rr * 0.85 + sy, np.full_like(ang, zz)], -1))
            uv.append(np.stack([ang * 0.8, np.full_like(ang, zz)], -1))
        p.grid(np.array(rows), np.array(uv), 'marble', q)
        top = np.array(rows[int(0.74 * 89)]).mean(0)
        for s in (-1, 1):
            # Arms flung wide, nearly touching the next dancer's
            c, lift = s * (1.0 + 0.0 * i), 0.9 + 0.7 * math.sin(phase + s)
            pts = [(top[0] + s * 0.25, top[1], top[2]), (top[0] + s * 1.2, top[1] - 0.2, top[2] + lift * 0.25), (top[0] + s * 2.2, top[1] - 0.1, top[2] + lift), (top[0] + s * 3.0, top[1] + 0.1, top[2] + lift * 1.9)]
            fine = []
            for u in np.linspace(0, 3, 22):
                j = min(int(u), 2)
                f = u - j
                P = [np.array(pts[max(j - 1, 0)]), np.array(pts[j]), np.array(pts[j + 1]), np.array(pts[min(j + 2, 3)])]
                fine.append(tuple(0.5 * (2 * P[1] + (P[2] - P[0]) * f + (2 * P[0] - 5 * P[1] + 4 * P[2] - P[3]) * f ** 2 + (3 * P[1] - P[0] - 3 * P[2] + P[3]) * f ** 3)))
            p.tube(fine, np.linspace(0.23, 0.07, 22), 14, 'marble', q)
    lay_flat(p, 'pave')
    p.build(sharp=60)
    w = Piece('DancePool', 'pool')
    w.revolve([(8.42, 0.28), (0.001, 0.28)], seg=96, matrix=m)
    w.build()


def erato():
    """Love: a round temple in a garden of roses and lavender."""
    x, y = SITES['erato'][:2]
    z = ground(x, y)
    p = Piece('Erato', 'marble', 'pave', 'gilt', 'limestone')
    m = Matrix.Translation((x, y, z))
    for i in range(4):
        r = 8.2 - 0.6 * i
        p.revolve([(r, -1.5), (r, 0.2 * (i + 1) - 0.02), (r - 0.02, 0.2 * (i + 1)), (0.001, 0.2 * (i + 1))], seg=120, mat='marble', matrix=m)
    for i in range(10):
        q = m @ place(TAU * i / 10, 5.5)
        stand('Doric', q.translation.x, q.translation.y, z + 0.8, scale=(0.66, 0.66, 6.2 / 6.4))
    p.revolve([(4.9, 7.0), (6.05, 7.0), (6.05, 7.5), (6.15, 7.52), (6.15, 8.0), (6.55, 8.12), (6.65, 8.4), (5.9, 8.5)], seg=120, mat='marble', matrix=m)
    p.revolve([(5.0, 8.4), (5.0, 7.0)], seg=120, mat='marble', matrix=m)
    p.revolve([(math.cos(t) * 5.95, 8.45 + math.sin(t) * 4.3) for t in np.linspace(0, 1.565, 30)], seg=120, mat='gilt', matrix=m)
    p.revolve([(math.cos(t) * 5.0, 8.3 + math.sin(t) * 3.7) for t in np.linspace(1.565, 0, 30)], seg=120, mat='limestone', matrix=m)
    p.ball((0, 0, 13.2), (0.55, 0.55, 0.8), 'gilt', m, 32, 20)
    # Two hearts of gilt, leaning together on a pedestal
    slab(p, 1.6, 1.6, 1.3, 0, 0, 0.8, 'marble', m, 0.05)
    for s in (-1, 1):
        t = np.linspace(0, TAU, 73)
        pts = [(s * 0.35 + 0.055 * 16 * math.sin(k) ** 3 * 0.9, s * 0.16, 3.15 + 0.055 * (13 * math.cos(k) - 5 * math.cos(2 * k) - 2 * math.cos(3 * k) - math.cos(4 * k))) for k in t]
        p.tube(pts, 0.10, 14, 'gilt', m, close=False)
    for r in (14.5, 23.0, 31.5):
        p.revolve([(r + 1.1, -0.6), (r + 1.1, 0.06), (r - 1.1, 0.06), (r - 1.1, -0.6)], seg=120, mat='pave', matrix=m)
    for k in range(6):
        slab(p, 24, 2.0, 0.6, 20.4, 0, -0.55, 'pave', m @ Matrix.Rotation(TAU * k / 6, 4, 'Z'))
    lay_flat(p, 'pave')
    p.build()
    # Beds between the rings
    for r, step, kind, size in ((11.0, 0.75, 'Lavender', 1.0), (12.4, 0.75, 'Lavender', 1.0), (17.4, 1.15, 'Rose', 0.8), (19.9, 1.25, 'Rose', 0.85), (25.6, 0.8, 'Lavender', 1.1), (27.2, 0.8, 'Lavender', 1.1), (28.9, 1.2, 'Rose', 0.9), (34.4, 1.5, 'Myrtle2', 0.8)):
        n = int(TAU * r / step)
        for i in range(n):
            a = TAU * i / n
            if min(abs((a - TAU * k / 6 + math.pi) % TAU - math.pi) for k in range(6)) * r < 1.5:
                continue
            q = r + rnd.uniform(-0.12, 0.12)
            stand(kind, x + math.cos(a) * q, y + math.sin(a) * q, yaw=rnd.uniform(0, 360), scale=size * rnd.uniform(0.85, 1.15))
    for k in range(6):
        for r in (15.9, 30.2):
            for s in (-1, 1):
                a = TAU * k / 6 + s * 2.6 / r
                stand('Cypress1', x + math.cos(a) * r, y + math.sin(a) * r, yaw=rnd.uniform(0, 360), scale=0.55)


def polymnia():
    """Hymns: a monastery scattered over the tops of stone towers."""
    p = Piece('Polymnia', 'white', 'ashlar', 'roof', 'gilt', 'wood', 'flag', 'blue')
    tops = INFO['pillars']
    for i, (x, y, z, r) in enumerate(tops):
        z = min(ground(x + dx, y + dy) for dx in (-3, 0, 3) for dy in (-3, 0, 3)) if i else ground(x, y)
        m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(rnd.uniform(0, TAU), 4, 'Z')
        if i in (0, 1, 2, 4, 6):
            k = r / 30
            # A chapel with its golden dome
            slab(p, 9 * k + 3, 7 * k + 3, 7 * k + 8, 0, 0, -6, 'ashlar', m, 0.08)
            t = 7 * k + 2
            p.revolve([(3.3 * k + 1, t), (3.3 * k + 1, t + 2.6), (3.5 * k + 1.2, t + 2.8), (3.3 * k + 1, t + 3.0)], seg=48, mat='white', matrix=m)
            R = 3.4 * k + 1.1
            p.revolve([(math.cos(q) * R, t + 3.0 + math.sin(q) * R) for q in np.linspace(0, 1.56, 16)], seg=48, mat='gilt', matrix=m)
            p.tube([(0, 0, t + 3 + R), (0, 0, t + 5.4 + R)], (0.12, 0.04), 8, 'gilt', m)
            for j in range(5 if i else 8):
                a = TAU * j / (5 if i else 8) + 0.4
                q = m @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((r * 0.60, 0, 0)) @ Matrix.Rotation(math.pi / 2, 4, 'Z')
                w, d, h = rnd.uniform(5, 8) * (0.5 + 0.5 * k), rnd.uniform(5, 7) * (0.6 + 0.4 * k), rnd.uniform(4, 9)
                slab(p, w, d, h + 9, 0, 0, -9, 'white' if j % 2 else 'ashlar', q, 0.06)
                gable(p, w, d, h, 1.7, 'white', q)
                for u in (-0.25, 0.25):
                    window(p, w * u, -d / 2 - 0.02, h - 1.7, 0.7, 1.1, -1, q)
                # Balconies hang over the drop
                slab(p, w * 0.8, 1.6, 0.18, 0, -d / 2 - 0.8, h - 3.0, 'wood', q)
                for u in np.linspace(-0.38, 0.38, 7):
                    slab(p, 0.09, 0.09, 1.0, w * u, -d / 2 - 1.5, h - 2.85, 'wood', q)
                slab(p, w * 0.8, 0.1, 0.1, 0, -d / 2 - 1.5, h - 1.85, 'wood', q)
        else:
            slab(p, 5, 5, 9, 0, 0, -5, 'white', m, 0.06)
            gable(p, 5, 5, 4, 1.6, 'white', m)
    # Rope bridges from tower to tower
    for i, j in ((0, 1), (0, 2), (0, 4), (2, 6)):
        (x0, y0, _, r0), (x1, y1, _, r1) = tops[i], tops[j]
        d = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / d, (y1 - y0) / d
        a, b = r0 * 0.82, d - r1 * 0.82
        za, zb = ground(x0 + ux * a, y0 + uy * a) + 0.3, ground(x0 + ux * b, y0 + uy * b) + 0.3
        n = int((b - a) / 0.55)
        dip = (b - a) * 0.07
        at = lambda t: (x0 + ux * (a + (b - a) * t), y0 + uy * (a + (b - a) * t), za + (zb - za) * t - dip * 4 * t * (1 - t))
        yaw = Matrix.Rotation(math.atan2(uy, ux), 4, 'Z')
        for k in range(n + 1):
            p.box(0.42, 1.6, 0.07, 0, 0, 0, 0.01, 'wood', Matrix.Translation(at(k / n)) @ yaw, seg=1)
        for s in (-1, 1):
            side = [(-uy * s * 0.85, ux * s * 0.85)] * 41
            for lift, thick in ((0.0, 0.05), (1.05, 0.04)):
                p.tube([(q[0] + o[0], q[1] + o[1], q[2] + lift) for q, o in zip([at(t) for t in np.linspace(0, 1, 41)], side)], thick, 6, 'wood')
            for k in range(0, n + 1, 4):
                q = at(k / n)
                p.tube([(q[0] - uy * s * 0.85, q[1] + ux * s * 0.85, q[2]), (q[0] - uy * s * 0.85, q[1] + ux * s * 0.85, q[2] + 1.05)], 0.02, 4, 'wood')
    p.build()


def ourania():
    """The stars: an observatory on the peak above the library, under a turning sphere of gold."""
    x, y = SITES['ourania'][:2]
    z = ground(x, y)
    p = Piece('Ourania', 'marble', 'ashlar', 'bronze', 'gilt', 'pave', 'blue')
    m = Matrix.Translation((x, y, z))
    p.revolve([(33, -14), (32.6, 0.1), (32.5, 0.16), (0.001, 0.16)], seg=160, mat='pave', matrix=m)
    p.revolve([(19, 0), (18.7, 6.8), (19.3, 7.0), (19.3, 7.6), (12.5, 7.7)], seg=160, mat='ashlar', matrix=m)
    for i in range(24):
        q = m @ place(TAU * i / 24, 20.6)
        stand('Doric', q.translation.x, q.translation.y, z + 0.16, scale=(1.0, 1.0, 6.5 / 6.4))
    p.revolve([(19.0, 6.65), (21.5, 6.65), (21.5, 7.5), (21.9, 7.6), (21.9, 8.0), (18, 8.2)], seg=160, mat='marble', matrix=m)
    p.revolve([(12.4, 7.6), (12.2, 15.0), (12.8, 15.2), (12.8, 15.8), (11.5, 15.9)], seg=160, mat='marble', matrix=m)
    for i in range(12):
        slab(p, 1.5, 0.6, 4.4, 0, 0, 9.2, 'blue', m @ place(TAU * i / 12, 12.1))
    p.revolve([(math.cos(t) * 11.8, 15.8 + math.sin(t) * 8.6) for t in np.linspace(0, 1.18, 30)] + [(3.6, 24.3), (3.6, 25.2), (3.2, 25.4), (0.001, 25.4)], seg=160, mat='bronze', matrix=m)
    for i in range(24):
        a = TAU * i / 24
        p.tube([(math.cos(a) * math.cos(t) * 11.9, math.sin(a) * math.cos(t) * 11.9, 15.8 + math.sin(t) * 8.7) for t in np.linspace(0, 1.18, 20)], 0.13, 6, 'gilt', m)
    c = 25.4 + 12.6
    p.revolve([(2.4, 25.3), (1.0, 26.3), (0.7, 27.2), (0.9, 27.6), (0.001, 27.7)], seg=48, mat='gilt', matrix=m)
    lay_flat(p, 'pave')
    p.build()
    for name, R, turn, spin in (('RingOuter', 12.0, (0, 0), [0, 0, 5]), ('RingMiddle', 10.6, (23.4, 0), [0, 0, -8]), ('RingInner', 9.2, (66, 40), [0, 0, 13])):
        g = Piece(name, 'gilt')
        for tilt in ((0, 0), (90, 0)) if name == 'RingOuter' else ((90, 0),):
            q = Matrix.Rotation(math.radians(tilt[0]), 4, 'X')
            g.revolve([(R - 0.25, -0.42), (R + 0.25, -0.42), (R + 0.25, 0.42), (R - 0.25, 0.42), (R - 0.25, -0.42)], seg=160, matrix=q)
        if name == 'RingInner':
            g.ball((0, 0, 0), (2.4, 2.4, 2.4), None, None, 64, 40)
            for k in range(7):
                a = TAU * k / 7
                g.ball((math.cos(a) * (3.6 + 0.7 * k), math.sin(a) * (3.6 + 0.7 * k), 0), (0.32 + 0.05 * k,) * 3, None, None, 24, 16)
        g.build()
        stand(name, x, y, z + c, pitch=turn[0], roll=turn[1], spin=spin)


def kalliope():
    """Epic song: the lighthouse that brings heroes home."""
    x, y = SITES['kalliope'][:2]
    z = ground(x, y)
    p = Piece('Kalliope', 'marble', 'ashlar', 'gilt', 'flag', 'bronze')
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(30), 4, 'Z')
    slab(p, 46, 46, 14, 0, 0, -9, 'ashlar', m, 0.15)
    slab(p, 47, 47, 0.8, 0, 0, 5, 'marble', m, 0.08)
    for i in range(20):
        slab(p, 6, 0.42, 14, 0, -23 - 0.42 * (20 - i) + 0.21, -14 + 0.29 * (i + 1), 'ashlar', m)

    def tier(n, r0, r1, z0, z1, courses):
        """A tapering tower of n sides."""
        a = np.linspace(0, TAU, n + 1) + math.pi / n
        rows, uv = [], []
        for i in range(courses):
            for f, inset in ((0.0, 0.10), (0.03, 0.0), (0.97, 0.0), (1.0, 0.10)):
                k = (i + f) / courses
                r = r0 + (r1 - r0) * k - inset
                rows.append(np.stack([np.cos(a) * r, np.sin(a) * r, np.full_like(a, z0 + (z1 - z0) * k)], -1))
                uv.append(np.stack([np.arange(n + 1) * 2 * r0 * math.sin(math.pi / n), np.full_like(a, z0 + (z1 - z0) * k)], -1))
        p.grid(np.array(rows), np.array(uv), 'ashlar', m)
        r = r1 / math.cos(math.pi / n) if n < 20 else r1
        for w, h0, h1 in ((0.5, 0.0, 0.9), (1.1, 0.9, 1.6), (1.4, 1.6, 2.1)):
            a2 = a
            ringrow = [np.stack([np.cos(a2) * q, np.sin(a2) * q, np.full_like(a2, z1 + h)], -1) for q, h in ((r1 + w - 0.4, h0), (r1 + w, h0), (r1 + w, h1), (0.01, h1))]
            p.grid(np.array(ringrow), np.array([np.stack([a2 * r1, np.full_like(a2, v)], -1) for v in (0, 0.5, 1.4, r1)]), 'marble', m)
    tier(4, 17.5, 14.5, 5.8, 50.0, 22)
    tier(8, 10.6, 9.2, 52.0, 78.0, 13)
    tier(24, 6.4, 5.9, 80.0, 90.0, 5)
    for k in range(4):
        q = m @ Matrix.Rotation(TAU * k / 4 + 0.0, 4, 'Z')
        for i in range(5):
            f = (i + 0.5) / 5
            reach = (17.5 - 3.0 * (0.05 + f * 0.9)) * math.cos(math.pi / 4)
            for u in (-4.2, 0, 4.2):
                slab(p, 1.1, 0.5, 2.6, u, -reach, 8 + f * 40 - 2, 'bronze', q)
        c = q @ Matrix.Rotation(math.pi / 4, 4, 'Z') @ Matrix.Translation((14.6, 0, 52.1))
        p.revolve([(0.9, 0), (0.7, 1.0), (0.5, 1.2), (0.6, 2.4), (0.35, 3.2), (0.001, 3.9)], seg=24, mat='gilt', matrix=c)
    for i in range(8):
        q = m @ place(TAU * i / 8, 4.8)
        stand('Doric', q.translation.x, q.translation.y, z + 92.1, scale=(0.95, 0.95, 7.0 / 6.4))
    p.revolve([(3.9, 99.1), (5.9, 99.1), (5.9, 100.0), (6.3, 100.2), (6.3, 100.6)] + [(math.cos(t) * 5.6, 100.6 + math.sin(t) * 5.0) for t in np.linspace(0, 1.55, 20)], seg=96, mat='gilt', matrix=m)
    p.revolve([(1.7, 92.1), (1.3, 92.6), (1.0, 93.6), (2.5, 94.8), (2.6, 95.1), (2.2, 95.1), (0.001, 94.7)], seg=48, mat='bronze', matrix=m)
    # A winged figure on top, holding her wreath up
    p.revolve([(0.9, 105.4), (0.75, 106.2), (0.95, 106.8), (0.62, 109.0), (0.42, 110.4), (0.5, 111.2), (0.16, 111.8), (0.30, 112.2), (0.28, 112.6), (0.001, 112.95)], seg=32, mat='gilt', matrix=m)
    for s in (-1, 1):
        for k in range(9):
            t = k / 8
            p.tube([(s * 0.3, 0.25, 111.0 - k * 0.12), (s * (1.4 + 0.9 * t), 0.5, 112.3 - 0.9 * t), (s * (2.6 - 0.5 * t), 0.75, 113.8 - 3.6 * t)], (0.13, 0.15, 0.03), 8, 'gilt', m)
    p.tube([(math.cos(t) * 0.55, -0.5, 114.2 + math.sin(t) * 0.55) for t in np.linspace(0, TAU, 33)], 0.09, 8, 'gilt', m, close=False)
    p.tube([(0.35, 0, 111.1), (0.5, -0.4, 112.4), (0.25, -0.5, 113.7)], (0.13, 0.10, 0.07), 8, 'gilt', m)
    p.build()
    f = Piece('Beacon', 'fire')
    q = m @ Matrix.Translation((0, 0, 94.9))
    f.revolve([(1.9, 0), (2.1, 0.5), (1.7, 1.4), (1.0, 2.4), (0.45, 3.2), (0.001, 3.9)], seg=40, matrix=q)
    f.build()


def olympus():
    """At the valley's end the gods have a hall on the mountain, large enough to be seen from here."""
    far, d = np.load(WORLD / 'mid.npy'), 8.0
    n = len(far)
    X, Y = np.meshgrid((np.arange(n) - n / 2 + 0.5) * d, (np.arange(n) - n / 2 + 0.5) * d)
    away, turn = np.hypot(X, Y), np.degrees(np.arctan2(Y, X))
    # The summit that stands highest at the valley's end, as seen from the library
    rise = np.where((away > 6500) & (away < 10500) & (np.abs(turn + 24) < 9), (far - away ** 2 / (2 * EARTH)) / np.maximum(away, 1), -9)
    j, i = np.unravel_index(rise.argmax(), far.shape)
    x, y = (i - n / 2 + 0.5) * d, (j - n / 2 + 0.5) * d
    z = float(far[j, i]) - (x * x + y * y) / (2 * EARTH)
    print('Olympus', round(x), round(y), round(z))
    p = Piece('Olympus', 'white', 'gilt')
    m = Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.atan2(y, x) + math.pi, 4, 'Z')
    # Terraces climb the summit like a city, and the hall stands on the last
    G = 0.62
    line, r, top = [], 300 * G, 60 * G
    for k in range(8):
        line += [(r, top), (r, top - 62 * G)]
        top -= 62 * G
        r += 34 * G
        line += [(r, top)]
    p.revolve([(line[-1][0], line[-1][1] - 700)] + line[::-1] + [(0.01, 60 * G)], seg=96, mat='white', matrix=m)
    r, top = 300 * G, 60 * G
    for k in range(7):
        top -= 62 * G
        r += 34 * G
        n = 60 + 7 * k
        for i in range(n):
            # Arcades along the upper terraces
            q = m @ Matrix.Rotation(TAU * i / n, 4, 'Z') @ Matrix.Translation((r - 12 * G, 0, top))
            p.revolve([(3.2 * G, 0), (2.4 * G, 20 * G), (3.4 * G, 22 * G), (3.4 * G, 24 * G), (0.01, 24 * G)], seg=8, mat='white', matrix=q)
    b = 60 * G
    for k in range(22):
        a = TAU * k / 22
        p.revolve([(17 * G, 0), (15 * G, 6 * G), (12.5 * G, 170 * G), (18 * G, 180 * G), (18 * G, 190 * G)], seg=20, mat='white', matrix=m @ Matrix.Translation((math.cos(a) * 215 * G, math.sin(a) * 215 * G, b)))
    up = lambda pts: [(x * G, b + z * G) for x, z in pts]
    p.revolve(up([(190, 190), (240, 190), (240, 222), (252, 226), (252, 238), (225, 240)]), seg=96, mat='white', matrix=m)
    p.revolve(up([(math.cos(t) * 226, 240 + math.sin(t) * 190) for t in np.linspace(0, 1.565, 30)]), seg=96, mat='gilt', matrix=m)
    p.revolve(up([(120, 0), (120, 190)]), seg=64, mat='white', matrix=m)
    p.tube([(0, 0, b + 425 * G), (0, 0, b + 540 * G)], (12 * G, 1.5 * G), 12, 'gilt', m)
    p.build()


def aqueduct():
    """Water for the spring comes down from the mountains on tall arches."""
    a, b = np.array([-226.0, -378.0]), np.array([-24.0, -30.0])
    run = np.linalg.norm(b - a)
    n = int(run / 14)
    yaw = math.degrees(math.atan2(*(b - a)[::-1]))
    zs = [ground(*(a + (b - a) * (i + 0.5) / n)) for i in range(n)]
    # A straight, gentle fall, as high as the ground demands
    level = lambda i, h: h - 0.004 * 14 * i
    high = max(z + 5 + 0.004 * 14 * i for i, z in enumerate(zs))
    count = 0
    for i, z in enumerate(zs):
        top = level(i, high)
        if top - z > 75:
            continue
        x, y = a + (b - a) * (i + 0.5) / n
        stand('Arch', x, y, top, yaw=yaw)
        if top - z > 40:
            stand('Arch', x, y, top - 24, yaw=yaw, scale=(1, 1.12, 1))
        count += 1
    print('aqueduct', count, 'arches', round(high - min(zs)), 'm at the tallest')


def birds():
    """Gulls over the water and the towers."""
    for (x, y), up, turn in (((SITES['thaleia'][0] + 60, SITES['thaleia'][1] + 90), 34, 11), (SITES['kalliope'][:2], 74, 13), (SITES['polymnia'][:2], 60, 9), (SITES['terpsichore'][:2], 38, 12), (SITES['euterpe'][:2], 52, 10)):
        stand('Gulls', x, y, ground(x, y) + up, yaw=rnd.uniform(0, 360), spin=[0, 0, -turn])


def main():
    library.clear()
    column('Doric', 6.4)
    column('DoricBroken', 6.4, 3.4)
    rubble()
    house('House0', 7.5, 6.5, 3.6, 1.7, True)
    house('House1', 6.4, 7.2, 6.2, 1.5, False)
    house('House2', 8.6, 6.0, 5.8, 1.6, True)
    windmill()
    boat()
    arch()
    for f in (rotunda, terrace, kleio, euterpe, thaleia, melpomene, terpsichore, erato, polymnia, ourania, kalliope, olympus, aqueduct, birds):
        f()
    # The shared exporter writes to out/mesh; this script's pieces have a folder of their own
    library.OUT = OUT / 'lands'
    library.OUT.mkdir(exist_ok=True)
    kit = {i['mesh'] for i in LANDS}
    for name in Piece.made:
        if name not in kit:
            LANDS.append(dict(mesh=name, at=[0, 0, 0], yaw=0, pitch=0, roll=0, scale=[1, 1, 1]))
    (OUT / 'lands.json').write_text(json.dumps(LANDS))
    library.export(OUT / 'lands' / 'lands.blend')
    print(len(LANDS), 'copies')


if __name__ == '__main__':
    main()
