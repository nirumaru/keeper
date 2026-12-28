"""Models Mnemon, "the one who remembers": the title Greek cities gave to their keepers of records.

    blender -b --factory-startup --python mnemon.py

Hephaestus built bronze servants that could think; this one he gave the head of Athena's owl.
Like a real owl he cannot move his eyes, so he turns his whole head to look at you.

He is described with x to his left, y up and z forward, and turned to face +X as he is built.
Each moving part keeps its own pivot as its origin; out/mnemon.json says where the pivots go.
"""
import hashlib
import json
import math
import random
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
import library
from library import OUT, TAU, Piece, arc

library.COLOURS.update(cast=(.45, .27, .13), patina=(.12, .08, .05), plume=(.4, .24, .12), pale=(.75, .58, .32), horn=(.02, .015, .012), lens=(.02, .01, .005),
                       linencloth=(.7, .62, .48), wool=(.03, .07, .2), trim=(.5, .35, .1), wax=(.08, .04, .025))
V = lambda x, y, z: Vector((x, y, z))
deg = math.radians
# x left, y up, z forward  ->  X forward, Y left, Z up
FRAME = Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
# Turned shapes are drawn around their own upright axis
UPRIGHT = FRAME.inverted()
PARTS = {}


class Part(Piece):
    """A piece with its own pivot, given in the frame of the part that carries it."""

    def __init__(self, name, *materials, pivot=None, carrier=None):
        super().__init__('Mnemon' + name, *materials)
        q = FRAME @ (pivot or Matrix()) @ FRAME.inverted()
        at, turn, _ = q.decompose()
        PARTS[name] = {'on': carrier, 'at': list(at), 'quat': [turn.x, turn.y, turn.z, turn.w]}

    def raw(self, verts, faces, uvs, mat=None, matrix=None, uvs2=None):
        return super().raw(verts, faces, uvs, mat, FRAME @ matrix if matrix is not None else FRAME, uvs2)

    def sheet(self, nu, nv, point, uv, mat=None, matrix=None):
        """A surface from a function of u and v, each running from 0 to 1."""
        u, v = np.meshgrid(np.linspace(0, 1, nu + 1), np.linspace(0, 1, nv + 1))
        P = np.stack(np.broadcast_arrays(*point(u, v)), -1)
        return self.grid(P, np.stack(np.broadcast_arrays(*uv(u, v)), -1), mat, matrix)

    def hoop(self, at, axis, R, r, mat, matrix=None, seg=48, sides=10):
        turn = Vector((0, 0, 1)).rotation_difference(Vector(axis)).to_matrix().to_4x4()
        m = Matrix.Translation(at) @ turn
        return self.tube([(math.cos(t) * R, math.sin(t) * R, 0) for t in np.linspace(0, TAU, seg + 1)], r, sides, mat, matrix @ m if matrix else m, close=False)

    def feather(self, length, width, curl, mat, matrix):
        """One bronze feather: its root at the origin, lying along +Y, its face to +Z, with a face behind it too."""
        def point(u, t, back=0.0):
            s = u * 2 - 1
            w = width * 0.5 * np.sqrt(np.where(t < 0.62, 0.3 + 0.7 * t / 0.62, np.maximum(0.0, 1 - ((t - 0.62) / 0.38) ** 2)))
            return s * w, t * length, -s * s * w * 0.42 + curl * length * t * t + 0.0009 * np.exp(-(s / 0.10) ** 2) * (1 - t) - back * (1 - s * s) ** 0.5
        self.sheet(8, 12, lambda u, t: point(1 - u, t, 0.0007), lambda u, t: (1 - u, t), mat, matrix)
        return self.sheet(8, 12, point, lambda u, t: (u, t), mat, matrix)


def lay(at, along, out):
    """Places a feather at `at`, growing along `along`, facing `out`."""
    y = Vector(along).normalized()
    out = Vector(out)
    z = (out - y * out.dot(y)).normalized()
    x = y.cross(z)
    return Matrix(((x.x, y.x, z.x, at[0]), (x.y, y.y, z.y, at[1]), (x.z, y.z, z.z, at[2]), (0, 0, 0, 1)))


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


mix = lambda a, b, t: a + (b - a) * t


def curve(pts, n):
    """A smooth line through the points."""
    P = np.array([tuple(p) for p in pts], float)
    q = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
    t = np.linspace(0, len(P) - 1, n)
    i = np.minimum(t.astype(int), len(P) - 2)
    f = (t - i)[:, None]
    a, b, c, d = q[i], q[i + 1], q[i + 2], q[i + 3]
    return 0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f ** 2 + (3 * b - a - 3 * c + d) * f ** 3)


# ---------------------------------------------------------------- clothes

# Half-widths of the body under the cloth: height, side to side, front to back
BODY = np.array([(0, 0.335, 0.325), (0.25, 0.3, 0.28), (0.6, 0.25, 0.225), (0.9, 0.215, 0.18), (1.1, 0.188, 0.155), (1.25, 0.21, 0.165),
                 (1.38, 0.232, 0.16), (1.46, 0.228, 0.138), (1.52, 0.182, 0.112), (1.57, 0.105, 0.086), (1.62, 0.058, 0.058)])


def girth(y):
    y = np.asarray(y, float)
    i = np.clip(np.searchsorted(BODY[:, 0], y, side='left') - 1, 0, len(BODY) - 2)
    a, b = BODY[i], BODY[i + 1]
    t = np.clip((y - a[..., 0]) / (b[..., 0] - a[..., 0]), 0, 1)
    t = t * t * (3 - 2 * t) * 0.5 + t * 0.5
    return mix(a[..., 1], b[..., 1], t), mix(a[..., 2], b[..., 2], t)


# Rounded ridges with narrow valleys, the way hanging cloth stacks
pleat = lambda x: 1 - 1.7 * np.sqrt(np.sin(x) ** 2 + 0.0025) ** 0.8


def chiton(a, v):
    """Pleated linen tunic, girdled at the waist."""
    y = 0.012 + v * 1.6
    rx, rz = girth(y)
    skirt = 1 - smooth(y, 0.1, 1.1)
    blouse = smooth(y, 1.1, 1.17) * (1 - smooth(y, 1.2, 1.36))
    x = a * 13 + np.sin(a * 3 + 1) * 1.5 + np.sin(a * 5) * 0.8 + np.sin(y * 3 + a * 2) * 0.5
    vary = 0.72 + 0.28 * np.sin(a * 4 + 2) * np.cos(a * 7)
    cut = 1 - smooth(y, 1.42, 1.56)
    depth = (0.007 + skirt * 0.016 * vary + blouse * 0.007) * cut
    r = pleat(x) * depth + pleat(x * 2 + 0.7) * depth * 0.22 + blouse * 0.024
    return np.sin(a) * (rx + r), y, np.cos(a) * (rz + r)


def drape(P, held, solids, frames=36, around=True, stiff=0.25):
    """Lets a sheet of cloth fall and settle over solid shapes. `held` is how firmly each point is pinned."""
    key = hashlib.md5(b''.join(np.asarray(q, np.float32).round(5).tobytes() for q in (P, held, *solids, [frames, around, stiff]))).hexdigest()[:12]
    kept = OUT / 'drape' / f'{key}.npy'
    if kept.exists():
        return np.load(kept)
    n, k = P.shape[:2]
    cols = k - 1 if around else k
    v = P[:, :cols].reshape(-1, 3) @ np.array(FRAME)[:3, :3].T
    faces = [(i * cols + j, i * cols + (j + 1) % cols, (i + 1) * cols + (j + 1) % cols, (i + 1) * cols + j) for i in range(n - 1) for j in range(cols if around else cols - 1)]
    things = []

    def thing(name, verts, faces):
        me = bpy.data.meshes.new(name)
        me.from_pydata(np.asarray(verts).tolist(), [], faces)
        ob = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(ob)
        things.append(ob)
        return ob
    for q in solids:
        a, b = q.shape[:2]
        o = thing('solid', q.reshape(-1, 3) @ np.array(FRAME)[:3, :3].T, [(i * b + j, i * b + j + 1, (i + 1) * b + j + 1, (i + 1) * b + j) for i in range(a - 1) for j in range(b - 1)])
        o.modifiers.new('solid', 'COLLISION')
        o.collision.thickness_outer, o.collision.cloth_friction = 0.004, 8
    ob = thing('cloth', v, faces)
    g = ob.vertex_groups.new(name='held')
    for i, w in enumerate(np.asarray(held)[:, :cols].ravel()):
        if w > 0.01:
            g.add([i], float(w), 'REPLACE')
    c = ob.modifiers.new('cloth', 'CLOTH')
    st = c.settings
    st.quality, st.mass, st.air_damping = 7, 0.35, 2.0
    st.tension_stiffness = st.compression_stiffness = 25
    st.shear_stiffness, st.bending_stiffness = 6, stiff
    st.tension_damping = st.compression_damping = 12
    st.vertex_group_mass, st.pin_stiffness = 'held', 30
    c.collision_settings.collision_quality, c.collision_settings.distance_min = 3, 0.004
    c.point_cache.frame_start, c.point_cache.frame_end = 1, frames
    sc = bpy.context.scene
    for f in range(1, frames + 1):
        sc.frame_set(f)
    done = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    out = np.empty(len(v) * 3, np.float32)
    done.data.vertices.foreach_get('co', out)
    out = out.reshape(n, cols, 3).astype(float) @ np.array(FRAME)[:3, :3]
    sc.frame_set(1)
    for o in things:
        bpy.data.objects.remove(o)
    print(f'{library.time.time() - library.START:6.1f}s draped {len(v):,} points, moved up to {np.abs(out - P[:, :cols]).max() * 100:.1f} cm', flush=True)
    out = np.concatenate([out, out[:, :1]], 1) if around else out
    kept.parent.mkdir(parents=True, exist_ok=True)
    np.save(kept, out)
    return out


def finer(P, a, b, around=True):
    """Fits a smooth surface through a sheet and samples it `a` by `b` times as densely."""
    def along(Q, times, loop):
        n = len(Q)
        t = np.linspace(0, n - 1, (n - 1) * times + 1)
        i = np.minimum(t.astype(int), n - 2)
        f = (t - i).reshape(-1, *[1] * (Q.ndim - 1))
        at = (lambda j: Q[j % (n - 1)]) if loop else (lambda j: Q[np.clip(j, 0, n - 1)])
        q, r, s, u = at(i - 1), at(i), at(i + 1), at(i + 2)
        return 0.5 * (2 * r + (s - q) * f + (2 * q - 5 * r + 4 * s - u) * f ** 2 + (3 * r - q - 3 * s + u) * f ** 3)
    return along(along(P, a, False).swapaxes(0, 1), b, around).swapaxes(0, 1)


def shape(lift, y0=0.0, y1=1.6, n=70, k=97):
    """The body as a solid, `lift` outside its true size."""
    a, y = np.meshgrid(np.linspace(0, TAU, k), np.linspace(y0, y1, n))
    rx, rz = girth(y)
    return np.stack([np.sin(a) * (rx + lift), y, np.cos(a) * (rz + lift)], -1)


LEFT = deg(97)


def edges(a):
    """How low and how high the cloak reaches, all the way round."""
    return 0.27 - 0.09 * np.cos(a - LEFT - 0.5), 1.08 + 0.475 * smooth(np.cos(a - LEFT), -0.35, 0.93)


def cloak(a, v, deep=1.0):
    left = np.cos(a - LEFT)
    y = mix(*edges(a), v)
    rx, rz = girth(y)
    side = smooth(left, 0.1, 0.95)
    # Room for the arm that is wrapped inside it
    arm = side * smooth(y, 0.72, 1.12) * (1 - smooth(y, 1.24, 1.54))
    swag = a * 5 - y * 9.5 * (0.4 + 0.6 * (1 - side)) + np.sin(y * 4 + a) * 0.5
    fall = a * 9 + np.sin(a * 2) * 1.3 + y * 1.5
    low = 1 - smooth(y, 0.25, 0.95)
    edge = 1 - smooth(v, 0.94, 1) * 0.7
    r = (0.046 + low * 0.03 + arm * 0.115 + pleat(swag) * 0.0115 * deep * (1 - low * 0.55) * edge + pleat(swag * 2 + 0.4) * 0.0035 * edge + pleat(fall) * 0.02 * deep * low
         + 0.0012 * np.sin(swag * 6 + a * 4) * edge)
    return np.sin(a) * (rx + r), y, np.cos(a) * (rz + r * (1 - arm * 0.3))


ARM = [(0.185, 1.445, 0), (0.275, 1.31, 0.008), (0.335, 1.14, 0.03), (0.22, 1.12, 0.18), (0.13, 1.108, 0.29)]


def clothes(p):
    """A linen tunic, and over it one long blue cloak, wound under the right arm and thrown over the left shoulder."""
    flat = lambda n, k: np.meshgrid(np.linspace(0, 1, k), np.linspace(0, 1, n))
    pack = lambda q: np.stack(np.broadcast_arrays(*q), -1)

    def lay_cloth(Q, wide, tall, mat):
        u, v = flat(*Q.shape[:2])
        p.grid(Q, np.stack([u * wide, v * tall], -1), mat)

    def strip(Q, v0, v1, rows, repeat, mat, lift=0.0022, v_uv=1.0):
        """A woven band lying on the cloth."""
        n = np.cross(np.gradient(Q, axis=1), np.gradient(Q, axis=0))
        n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-9
        t = np.linspace(v0, v1, rows + 1) * (len(Q) - 1)
        i = np.minimum(t.astype(int), len(Q) - 2)
        f = (t - i)[:, None, None]
        u, v = flat(rows + 1, Q.shape[1])
        p.grid((Q[i] * (1 - f) + Q[i + 1] * f) + (n[i] * (1 - f) + n[i + 1] * f) * lift, np.stack([u * repeat, v * v_uv], -1), mat)

    u, v = flat(100, 421)
    a = (u - 0.5) * TAU + math.pi
    P = pack(chiton(a, v))
    ground = np.stack([*np.meshgrid([-1, 1], [1, -1])], -1)
    ground = np.stack([ground[..., 0], np.full((2, 2), 0.003), ground[..., 1]], -1)
    Q = under = drape(P, smooth(P[..., 1], 0.92, 1.08), [shape(0.003), ground], 16, stiff=12)
    # Under the cloak the tunic is drawn in a little, so it never shows through
    a, y = np.arctan2(Q[..., 0], Q[..., 2]), Q[..., 1]
    bottom, top = edges(a)
    tuck = 1 - 0.04 * smooth(y, bottom + 0.02, bottom + 0.09) * (1 - smooth(y, top - 0.12, top - 0.05))
    lay_cloth(finer(np.stack([Q[..., 0] * tuck, y, Q[..., 2] * tuck], -1), 3, 3), 2, 1.6, 'linencloth')

    u, v = flat(96, 321)
    P = pack(cloak((u - 0.5) * TAU + math.pi, v, 1.6))
    line = curve(ARM, 24)
    limb = np.stack([line + np.outer(np.ones(24), (0, 0, 0)) + r for r in [0.052 * (math.cos(t) * np.array([1, 0, 0.1]) + math.sin(t) * np.array([0, 0.5, 0.86])) for t in np.linspace(TAU, 0, 17)]], 1)
    Q = finer(drape(P, smooth(v, 0.90, 0.985), [under[::2, ::3], limb], 20, stiff=60), 3, 3)
    lay_cloth(Q, 1.9, 1.1, 'wool')
    # Bands woven with a key pattern, 58 keys around
    strip(Q, 0.012, 0.050, 8, 58, 'trim')
    strip(Q, 0.056, 0.061, 2, 58, 'trim', v_uv=0.08)
    rim = Q[-1, ::3]
    p.tube(rim, [0.0165 + 0.003 * math.sin(i * 0.27) + 0.0012 * math.sin(i * 1.1) for i in range(len(rim))], 18, 'wool')

    # The loose end, falling from the left forearm in zigzag folds
    a, b, out = V(0.365, 1.135, 0.0), V(0.175, 1.115, 0.262), V(0.8, 0, 0.6)

    def end(u, v):
        drop = mix(0.66, 0.5, u) + 0.05 * np.abs(np.sin(u * 9))
        over = np.minimum(1, v / 0.1)
        fold = pleat(u * 9.5 + v * 0.6) * (0.014 + 0.040 * smooth(v, 0.05, 0.8))
        o = 0.058 * np.sin(over * math.pi / 2) + fold * over
        return mix(a.x, b.x, u) + out.x * o, mix(a.y, b.y, u) + 0.056 * np.cos(over * math.pi / 2) - np.maximum(0, v - 0.05) * drop, mix(a.z, b.z, u) + out.z * o
    u, v = flat(70, 141)
    Q = finer(drape(pack(end(u, v)), 1 - smooth(v, 0.08, 0.2), [shape(0.05)], 18, around=False, stiff=40), 3, 3, False)
    lay_cloth(Q, 0.5, 0.7, 'wool')
    strip(Q, 0.915, 0.970, 6, 17, 'trim')


# ---------------------------------------------------------------- bronze

def rod(p, a, b, r0, r1, mat='cast'):
    """A turned limb between two joints."""
    a, b = Vector(a), Vector(b)
    l = (b - a).length
    m = Matrix.Translation(a) @ V(0, 0, 1).rotation_difference(b - a).to_matrix().to_4x4()
    mid = (r0 + r1) * 0.51
    p.revolve([(0, 0), *arc(0, 0.02, r0 * 0.8, 0.02, -90, 0, 8), (r0, l * 0.22), (mix(r0, mid, 0.55), l * 0.36), (mid, l * 0.5), (mix(mid, r1, 0.5), l * 0.67), (r1, l * 0.82), (r1 * 0.86, l * 0.93), (r1 * 0.7, l), (0, l)], seg=48, mat=mat, matrix=m)
    # Chased lines near either end
    for t, r in ((0.20, r0 * 0.99), (0.85, r1 * 0.98)):
        p.hoop(a.lerp(b, t), b - a, r, 0.0022, 'gold', sides=8)


def joint(p, at, r, axis):
    p.ball(at, (r, r, r), 'cast', seg=36, rings=24)
    p.hoop(at, axis, r * 0.98, r * 0.13, 'gold')


def finger(p, pts, r):
    for i in range(len(pts) - 1):
        a, b = Vector(pts[i]), Vector(pts[i + 1])
        p.tube([a, a.lerp(b, 0.5), b], [r, r * 0.86, r * 0.92], 14, 'cast')
        p.ball(a, (r * 1.12,) * 3, 'cast', seg=18, rings=12)
        r *= 0.9
    p.ball(pts[-1], (r,) * 3, 'cast', seg=18, rings=12)


def body():
    p = Part('Body', 'linencloth', 'wool', 'trim', 'cast', 'gold', 'plume')
    clothes(p)
    # Neck: a stack of turned rings
    for i in range(8):
        r = 0.052 + (i % 2) * 0.006
        p.revolve(arc(r - 0.012, 1.585 + i * 0.0155, 0.012, 0.009, -90, 90, 10), seg=64, mat='gold' if i % 2 else 'cast', matrix=UPRIGHT)
    # Gorget of feathers over the shoulders
    for row in range(6, -1, -1):
        count = 20 + row * 6
        for i in range(count):
            a = (i + (row % 2) / 2) / count * TAU

            def on(h, lift):
                rx, rz = girth(h)
                return V(math.sin(a) * (float(rx) + lift), h, math.cos(a) * (float(rz) + lift))
            y = 1.632 - row * 0.0185
            at = on(y, 0.007 + (6 - row) * 0.0011)
            p.feather(0.056, 0.033, 0, 'plume', lay(at, on(y - 0.035, 0.021) - at, (math.sin(a), 0.4, math.cos(a))))
    # Left arm, inside the cloak until the wrist; the hand carries the tablet
    elbow, wrist = V(0.335, 1.14, 0.03), V(0.1, 1.105, 0.33)
    rod(p, elbow, wrist, 0.043, 0.029)
    joint(p, wrist, 0.026, wrist - elbow)
    p.ball((0.06, 1.108, 0.365), (0.044, 0.017, 0.05), 'cast', seg=32, rings=20)
    for i in range(4):
        x = 0.085 - i * 0.024
        finger(p, [(x, 1.108, 0.4), (x - 0.006, 1.112, 0.438 - i * 0.002), (x - 0.01, 1.122, 0.466 - i * 0.003), (x - 0.012, 1.137, 0.482 - i * 0.003)], 0.0095)
    finger(p, [(0.09, 1.115, 0.345), (0.125, 1.116, 0.372), (0.147, 1.122, 0.398)], 0.0105)

    # Girdle
    def girdle(u, v):
        a = u * TAU
        rx, rz = girth(1.1)
        b = 0.016 + 0.006 * np.sin(v * math.pi)
        return np.sin(a) * (rx + b), 1.082 + v * 0.036, np.cos(a) * (rz + b)
    p.sheet(200, 10, girdle, lambda u, v: (u * 30, v), 'trim')
    p.build(sharp=50)


def tablet():
    """A hinged pair of waxed boards, the notebook of the ancient world."""
    turn = Matrix.Rotation(deg(-24), 4, 'X') @ Matrix.Rotation(deg(4), 4, 'Y') @ Matrix.Rotation(deg(-3), 4, 'Z')
    p = Part('Tablet', 'walnut', 'wax', 'gold', pivot=Matrix.Translation((0.045, 1.155, 0.405)) @ turn, carrier='Figure')
    W, H = 0.15, 0.21
    for s in (-1, 1):
        m = Matrix.Rotation(s * deg(9), 4, 'Z')
        p.box(W, 0.008, H, s * W / 2, 0, 0, 0.0015, 'walnut', m, 'z')
        for z in (-1, 1):
            p.box(W, 0.007, 0.013, s * W / 2, 0.006, z * (H / 2 - 0.0065), 0.0018, 'walnut', m, 'x', 3)
        for x in (0.0065, W - 0.0065):
            p.box(0.013, 0.007, H - 0.022, s * x, 0.006, 0, 0.0018, 'walnut', m, 'z', 3)
        w, h = W - 0.024, H - 0.024
        # The text runs across the page, its top away from him; each board shows half the picture
        p.sheet(2, 2, lambda u, v: (s * W / 2 + (0.5 - u) * w, 0.0052 + 0 * u, (v - 0.5) * h), lambda u, v: ((u + (s < 0)) / 2, v), 'wax', m)
    for z in (-0.06, 0.06):
        p.hoop((0, 0.004, z), (0, 0, 1), 0.008, 0.0016, 'gold', seg=28, sides=8)
    p.build()


def arm():
    """The right arm, bare, turning at the shoulder so that it can write."""
    p = Part('Arm', 'cast', 'gold', 'plume', pivot=Matrix.Translation((-0.232, 1.445, 0)), carrier='Figure')
    E, W = V(-0.105, -0.29, 0.035), V(0.075, -0.2, 0.3)
    p.ball((0, 0, 0), (0.072,) * 3, 'cast', seg=36, rings=24)
    rod(p, (0, 0, 0), E, 0.05, 0.037)
    joint(p, E, 0.043, (1, 0.2, 0.55))
    rod(p, E, W, 0.042, 0.027)
    joint(p, W, 0.026, W - E)
    for t in (0.60, 0.645, 0.69):
        p.hoop(E.lerp(W, t), W - E, 0.0355 - (t - 0.6) * 0.03, 0.0042 if t != 0.645 else 0.0065, 'gold')
    # Feathers spreading from the point of the shoulder down over the arm
    for row in range(5, -1, -1):
        count = (7, 11, 14, 15, 14, 13)[row]
        for i in range(count):
            a = (i + (row % 2) * 0.5) / count * TAU
            th = min(1.45, 0.16 + row * 0.36)
            out = V(math.sin(th) * math.cos(a), math.cos(th), math.sin(th) * math.sin(a))
            at = out * 0.074 + V(-0.005 * row, -0.024 * max(0, row - 3), 0)
            along = (V(0, -1, 0) + out * out.y).normalized() - out * 0.12 + V(-0.12, 0, 0)
            p.feather(0.064, 0.042, -0.06, 'plume', lay(at, along, out))
    P = V(0.105, -0.195, 0.345)
    q = Matrix.Translation(P) @ (Matrix.Rotation(0.15, 4, 'X') @ Matrix.Rotation(0.5, 4, 'Y') @ Matrix.Rotation(-0.7, 4, 'Z'))
    p.ball((0, 0, 0), (0.034, 0.019, 0.044), 'cast', q, 32, 20)
    for pts, r in (([P + V(0.012, 0.018, 0.034), (0.15, -0.182, 0.408), (0.172, -0.208, 0.412), (0.175, -0.232, 0.402)], 0.0092), ([P + V(0.022, 0, 0.03), (0.158, -0.202, 0.392), (0.176, -0.226, 0.394), (0.177, -0.24, 0.39)], 0.0092),
                   ([P + V(0.026, -0.014, 0.018), (0.156, -0.224, 0.37), (0.158, -0.243, 0.352)], 0.0088), ([P + V(0.02, -0.022, 0.004), (0.14, -0.235, 0.348), (0.136, -0.25, 0.332)], 0.008),
                   ([P + V(0.022, 0.014, -0.012), (0.15, -0.19, 0.345), (0.172, -0.222, 0.378)], 0.0102)):
        finger(p, pts, r)
    p.tube([(0.185, -0.258, 0.4), (0.172, -0.225, 0.392), (0.13, -0.118, 0.366), (0.121, -0.095, 0.36)], [0.0008, 0.0034, 0.0036, 0.0062], 14, 'gold')
    p.build(sharp=50)


def keys():
    """The keys of the library, hanging from his girdle."""
    turn = Matrix.Rotation(-0.12, 4, 'X') @ Matrix.Rotation(-0.62, 4, 'Y')
    p = Part('Keys', 'gold', pivot=Matrix.Translation((-0.160, 1.05, 0.196)) @ turn, carrier='Figure')
    p.hoop((0, 0, 0), (0, 0, 1), 0.03, 0.0032, 'gold')
    for tilt, l in ((-0.24, 0.13), (0.02, 0.155), (0.27, 0.12)):
        m = Matrix.Translation((math.sin(tilt) * 0.03, -math.cos(tilt) * 0.028, tilt * 0.012)) @ Matrix.Rotation(tilt, 4, 'Z')
        p.hoop((0, -0.012, 0), (0, 0, 1), 0.012, 0.0032, 'gold', m, 32)
        p.tube([(0, -0.024, 0), (0, -0.030, 0), (0, -0.036, 0), (0, -0.024 - l, 0)], [0.0036, 0.0056, 0.0036, 0.0036], 14, 'gold', m)
        p.box(0.03, 0.006, 0.005, 0.013, -0.022 - l, 0, 0.001, 'gold', m)
        for x in (0.01, 0.019, 0.027):
            p.box(0.004, 0.018, 0.005, x, -0.013 - l, 0, 0.0008, 'gold', m)
    p.build()


# ---------------------------------------------------------------- the owl's head

EYE_R = 0.0375
HEAD = Matrix.Translation((0, -0.03, 0))
eye_frame = lambda s: Matrix.Translation((s * 0.0655, 0.155, 0.112)) @ Matrix.Rotation(deg(-3), 4, 'X') @ Matrix.Rotation(s * deg(15), 4, 'Y')


def head():
    p = Part('Head', 'patina', 'plume', 'pale', 'gold', 'horn', pivot=HEAD, carrier='Neck')
    C, R = V(0, 0.15, 0), V(0.15, 0.148, 0.128)
    p.ball(C, tuple(R * 0.97), 'patina', seg=64, rings=40)
    # Rows of feathers from the crown down and back, leaving the face clear
    rows = 14
    for row in range(rows):
        th = 0.08 + row * 0.186
        count = max(5, round(math.sin(th) * 34))
        for i in range(count):
            ph = (i + (row % 2) * 0.5) / count * TAU
            n = V(math.sin(th) * math.sin(ph), math.cos(th), math.sin(th) * math.cos(ph))
            if n.z > 0.5 and -0.62 < n.y < 0.62:
                continue
            at = V(n.x * R.x, n.y * R.y, n.z * R.z) + C
            out = V(n.x / R.x, n.y / R.y, n.z / R.z).normalized()
            down = V(math.cos(th) * math.sin(ph), -math.sin(th), math.cos(th) * math.cos(ph)) + out * 0.13
            s = 0.72 + 0.32 * math.sin(th)
            p.feather(0.064 * s, 0.040 * s, -0.12, 'plume', lay(at, down, out))
    # The face: two shallow dishes that gather sound and light, ruffed with feathers
    for s in (-1, 1):
        m = eye_frame(s)

        def dish(u, v):
            a, q = (1 - u) * TAU, mix(0.04, 0.088, v)
            ridge = (0.0011 * np.cos(a * 40) + 0.0005 * np.cos(a * 120 + v * 5)) * np.minimum(1, v * 3) + 0.0007 * np.sin(v * 26) * v
            return np.cos(a) * q, np.sin(a) * q * 1.08, 0.004 + 0.024 * v ** 1.6 + ridge
        p.sheet(480, 30, dish, lambda u, v: (u * 0.4, v * 0.05), 'pale', m)
        p.sheet(120, 12, lambda u, v: np.add(dish(1 - u, v), np.array([0, 0, -0.0015])[:, None, None]), lambda u, v: (u * 0.4, v * 0.05), 'patina', m)
        p.hoop((0, 0, 0.009), (0, 0, 1), 0.0425, 0.0042, 'gold', m, 72, 14)
        p.hoop((0, 0, 0.0115), (0, 0, 1), 0.0475, 0.0014, 'gold', m, 72, 8)
        n = 40
        for i in range(n):
            a = i / n * TAU
            if -math.cos(a) * s > 0.72:
                continue
            way = V(math.cos(a), math.sin(a) * 1.05, -0.42)
            for q, z, l, w, mat in ((0.083, 0.012, 0.042, 0.019, 'plume'), (0.086, 0.02, 0.026, 0.015, 'pale')):
                p.feather(l, w, -0.25, mat, m @ lay((math.cos(a) * q, math.sin(a) * q * 1.08, z), way, (0, 0, 1)))
    # Beak
    line = curve([(0, 0.158, 0.118), (0, 0.15, 0.148), (0, 0.132, 0.167), (0, 0.108, 0.172), (0, 0.086, 0.162), (0, 0.074, 0.153)], 40)
    p.tube(line, [0.0185 * math.sqrt(1 - (i / 39.5) ** 1.7) + 0.0008 for i in range(40)], 28, 'horn')
    p.hoop((0, 0.149, 0.146), (0, math.sin(deg(-38)), math.cos(deg(38))), 0.0185, 0.0024, 'gold', None, 40)
    # A wreath cut from Athena's tree
    r = random.Random(19)
    for s in (-1, 1):
        path = []
        for i in range(26):
            a = mix(math.pi, 0.62, i / 25) * s
            path.append(V(math.sin(a) * 0.162, 0.236 + 0.01 * math.cos(a), math.cos(a) * 0.142 - 0.004))
        p.tube(path, [0.0032 - i * 0.00006 for i in range(26)], 10, 'gold')
        for i in range(1, 25):
            at, along = path[i], (path[i + 1] - path[i - 1]).normalized()
            out = V(at.x, 0, at.z).normalized()
            for lift in (0.75, -0.35):
                p.feather(r.uniform(0.05, 0.07), 0.0155, r.uniform(-0.1, 0.15), 'gold', lay(at, along + out * r.uniform(0.3, 0.7) + V(0, lift * r.uniform(0.7, 1.2), 0), out + V(0, 0.5, 0)))
            if i % 5 == 2:
                p.ball((at.x * 1.09, at.y + 0.012, at.z * 1.09), (0.0068, 0.0088, 0.0068), 'patina', seg=20, rings=14)
    p.build(sharp=50)

    e = Part('Eyes', 'lens', pivot=HEAD, carrier='Neck')
    for s in (-1, 1):
        m = eye_frame(s) @ Matrix.Translation((0, 0, -0.012)) @ Matrix.Rotation(-s * deg(9), 4, 'Y')
        t, a = np.linspace(0, math.pi * 0.6, 41), np.linspace(0, TAU, 73)
        x, y, z = np.outer(np.sin(t), np.cos(a)) * EYE_R, np.outer(np.sin(t), np.sin(a)) * EYE_R, np.outer(np.cos(t), np.ones_like(a)) * EYE_R
        # The iris is drawn from where each point lies in front of the eye
        e.grid(np.stack([x, y, z], -1), np.stack([x / EYE_R, y / EYE_R], -1), 'lens', m, flip=True)
    e.build(sharp=80)

    for s, side in ((1, 'Left'), (-1, 'Right')):
        q = Part('Lid' + side, 'cast', pivot=HEAD @ eye_frame(s) @ Matrix.Translation((0, 0, -0.012)), carrier='Neck')
        for k, flip in ((1.075, False), (1.045, True)):
            t, a = np.linspace(0, math.pi / 2, 25), np.linspace(0, TAU, 65)
            P = np.stack([np.outer(np.sin(t), np.sin(a)), np.outer(np.cos(t), np.ones_like(a)), np.outer(np.sin(t), np.cos(a))], -1) * EYE_R * k
            q.grid(P, np.stack([np.repeat(a[None] * EYE_R, 25, 0), np.repeat(t[:, None] * EYE_R, 65, 1)], -1), 'cast', flip=not flip)
        q.hoop((0, 0, 0), (0, 1, 0), EYE_R * 1.06, 0.0009, 'cast', None, 64, 8)
        q.build(sharp=60)
        # Brows: long feathers sweeping up from the beak
        b = Part('Brow' + side, 'plume', pivot=HEAD @ Matrix.Translation((0, 0.182, 0.146)), carrier='Neck')
        for i in range(11):
            t = i / 10
            b.feather(0.072 + 0.018 * t, 0.022, 0.16, 'plume', lay((s * (0.004 + t * 0.085), t * 0.043 + math.sin(t * math.pi) * 0.006, 0.012 - t * 0.022), (s * (0.75 + t * 0.3), 0.72 - t * 0.12, -0.1 - t * 0.32), (s * 0.1, 0.35, 1)))
        b.build(sharp=60)


def main():
    library.clear()
    PARTS['Figure'] = {'on': None, 'at': [0, 0, 0], 'quat': [0, 0, 0, 1]}
    PARTS['Neck'] = {'on': 'Figure', 'at': [0, 0, 1.665], 'quat': [0, 0, 0, 1]}
    for f in (body, tablet, arm, keys, head):
        f()
    PARTS['Body']['on'] = 'Figure'
    (OUT / 'mnemon.json').write_text(json.dumps(PARTS, indent=1))
    library.export(OUT / 'mnemon.blend')


if __name__ == '__main__':
    main()
