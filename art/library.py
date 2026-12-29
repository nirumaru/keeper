"""Models the library: ten bays around a pool, under a dome.

    blender -b --factory-startup --python library.py

The room's axis is the origin and Z is up. Units are metres. Each piece is modelled in the bay
that faces the centre from +X and keeps the room's axis as its origin, so turning copies of it
fills the room. out/layout.json lists the turns, and the place of every book and scroll.
"""
import json
import math
import random
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

OUT = Path(__file__).parent / 'out'
TAU = math.tau
BAYS = 10
BAY = TAU / BAYS
HALF = BAY / 2
CASE_R = 11.3
WALL_R = 11.9
GALLERY = 7.3
DOME_Z, DOME_R, OCULUS_R = 12.1, 11.3, 2.2
POOL_R = 2.38
CASE_W = 2 * CASE_R * math.tan(BAY / 6)
# The way out: half its width, and its height
WAY_W, WAY_H = 1.14, 4.74
# The door belongs to Mnemosyne, Memory herself. Her nine daughters follow in Hesiod's order,
# from left to right as you stand in the room.
NAMES = ['ΜΝΗΜΟΣΥΝΗ', 'ΚΛΕΙΩ', 'ΕΥΤΕΡΠΗ', 'ΘΑΛΕΙΑ', 'ΜΕΛΠΟΜΕΝΗ', 'ΤΕΡΨΙΧΟΡΗ', 'ΕΡΑΤΩ', 'ΠΟΛΥΜΝΙΑ', 'ΟΥΡΑΝΙΑ', 'ΚΑΛΛΙΟΠΗ']
TURNS = [-(i - 1) * BAY for i in range(BAYS)]
rnd = random.Random(1901)
START = time.time()


# ---------------------------------------------------------------- building blocks

def place(angle, radius, z=0.0):
    """Local X to the visitor's right, Y into the wall, Z up."""
    c, s = math.cos(angle), math.sin(angle)
    return Matrix(((s, c, 0, radius * c), (-c, s, 0, radius * s), (0, 0, 1, z), (0, 0, 0, 1)))


def arc(cx, cz, rx, rz, a, b, n=10):
    return [(cx + math.cos(math.radians(a + (b - a) * i / n)) * rx,
             cz + math.sin(math.radians(a + (b - a) * i / n)) * rz) for i in range(n + 1)]


class Piece:
    """Collects surfaces, then becomes one Blender mesh."""
    made = {}

    def __init__(self, name, *materials):
        self.name, self.materials = name, materials
        self.v, self.f, self.uv, self.uv2, self.m, self.count = [], [], [], [], [], 0

    def _slot(self, material):
        return self.materials.index(material) if material else 0

    def raw(self, verts, faces, uvs, mat=None, matrix=None, uvs2=None):
        verts = np.asarray(verts, float).reshape(-1, 3)
        if matrix is not None:
            m = np.array(matrix)
            verts = verts @ m[:3, :3].T + m[:3, 3]
        self.v.append(verts)
        slot = self._slot(mat)
        for f in faces:
            self.f.append([i + self.count for i in f])
            self.m.append(slot)
        self.uv.extend(uvs)
        self.uv2.extend(uvs2 if uvs2 is not None else [(-1.0, -1.0)] * len(uvs))
        self.count += len(verts)
        return self

    def grid(self, P, UV, mat=None, matrix=None, UV2=None, flip=False):
        """A sheet of quads. Its front is dP/dj x dP/di."""
        P, UV = np.asarray(P, float), np.asarray(UV, float)
        n, k = P.shape[:2]
        faces, uvs, uvs2 = [], [], []
        flat, flat2 = UV.reshape(-1, 2).tolist(), None if UV2 is None else np.asarray(UV2, float).reshape(-1, 2).tolist()
        for i in range(n - 1):
            for j in range(k - 1):
                a = i * k + j
                q = [a, a + 1, a + k + 1, a + k]
                if flip:
                    q.reverse()
                faces.append(q)
                uvs += [flat[x] for x in q]
                if flat2:
                    uvs2 += [flat2[x] for x in q]
        return self.raw(P.reshape(-1, 3), faces, uvs, mat, matrix, uvs2 if flat2 else None)

    def revolve(self, profile, a0=0.0, a1=TAU, seg=96, mat=None, matrix=None, caps=False, vscale=1.0):
        """Turns a (radius, z) outline. Going up it faces outward, going down it faces the axis.
        `caps` closes the cut ends of an outline that goes down."""
        pr = np.array(profile, float)
        a = np.linspace(a0, a1, seg + 1)
        P = np.stack([pr[:, 0:1] * np.cos(a), pr[:, 0:1] * np.sin(a), np.repeat(pr[:, 1:2], seg + 1, 1)], -1)
        run = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(pr, axis=0).T))])
        UV = np.stack([np.repeat(a[None] * pr[:, 0].max(), len(pr), 0), np.repeat(run[:, None] * vscale, seg + 1, 1)], -1)
        self.grid(P, UV, mat, matrix)
        if caps:
            for k, ang in ((0, a0), (seg, a1)):
                idx = list(range(len(pr)))
                if k:
                    idx.reverse()
                self.raw(P[:, k], [idx], [(pr[i, 0], pr[i, 1]) for i in idx], mat, matrix)
        return self

    def tube(self, pts, radii, sides=10, mat=None, matrix=None, close=True):
        pts = [Vector(p) for p in pts]
        n = Vector((1, 0, 0))
        rows, uv, v = [], [], 0.0
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            if i == 0 and abs(t.x) > 0.8:
                n = Vector((0, 0, 1))
            n = (n - t * n.dot(t)).normalized()
            b = t.cross(n)
            if i:
                v += (p - pts[i - 1]).length
            r = radii[i] if hasattr(radii, '__len__') else radii
            ring = [p + n * (math.cos(TAU * j / sides) * r) + b * (math.sin(TAU * j / sides) * r) for j in range(sides + 1)]
            rows.append([tuple(q) for q in ring])
            uv.append([(j / sides * max(0.05, TAU * r), v) for j in range(sides + 1)])
        self.grid(rows, uv, mat, matrix)
        if close:
            for row, rev in ((rows[0], True), (rows[-1], False)):
                idx = list(range(sides))
                if rev:
                    idx.reverse()
                self.raw(row[:sides], [idx], [(row[i][0], row[i][2]) for i in idx], mat, matrix)
        return self

    def ball(self, centre, size, mat=None, matrix=None, seg=16, rings=10):
        """An ellipsoid."""
        t = np.linspace(-math.pi / 2, math.pi / 2, rings + 1)
        a = np.linspace(0, TAU, seg + 1)
        P = np.stack([np.outer(np.cos(t), np.cos(a)) * size[0] + centre[0], np.outer(np.cos(t), np.sin(a)) * size[1] + centre[1],
                      np.outer(np.sin(t), np.ones_like(a)) * size[2] + centre[2]], -1)
        UV = np.stack([np.repeat(a[None] * size[0], rings + 1, 0), np.repeat(t[:, None] * size[2], seg + 1, 1)], -1)
        return self.grid(P, UV, mat, matrix)

    def box(self, w, d, h, x=0.0, y=0.0, z=0.0, bevel=0.004, mat=None, matrix=None, grain=None, seg=2):
        """A block centred on x, y, z with softened edges. `grain` (x, y or z) turns the wood."""
        verts, faces = soft_box(round(w, 5), round(d, 5), round(h, 5), round(min(bevel, w * 0.45, d * 0.45, h * 0.45), 5), seg)
        ou, ov = (rnd.uniform(0, 7), rnd.uniform(0, 7)) if grain else (0, 0)
        g = 'xyz'.index(grain) if grain else None
        uvs = []
        for f in faces:
            n = face_normal(verts, f)
            ax = max(range(3), key=lambda k: abs(n[k]))
            u, v = [(1, 2), (0, 2), (0, 1)][ax]
            if g is not None:
                if g != ax:
                    u, v = 3 - g - ax, g
                else:
                    u, v = (g + 1) % 3, (g + 2) % 3
            uvs += [(verts[i][u] + ou, verts[i][v] + ov) for i in f]
        return self.raw(np.array(verts) + (x, y, z), faces, uvs, mat, matrix)

    def build(self, sharp=34, export=True):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(np.concatenate(self.v).tolist(), [], self.f)
        for k, data in (('UVMap', self.uv), ('Spine', self.uv2)):
            if k == 'Spine' and all(p[0] < 0 for p in data[::50]):
                continue
            layer = me.uv_layers.new(name=k)
            layer.data.foreach_set('uv', np.asarray(data, np.float32).ravel())
        for name in self.materials:
            me.materials.append(material(name))
        me.polygons.foreach_set('material_index', self.m)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-5)
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=1e-6)
        limit = math.radians(sharp)
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0) < limit
        for f in bm.faces:
            f.smooth = True
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        Piece.made[self.name] = ob
        ob['export'] = export
        print(f'{time.time() - START:6.1f}s {self.name}: {sum(len(p.vertices) - 2 for p in me.polygons):,} triangles', flush=True)
        return ob


def face_normal(verts, f):
    a, b, c = (Vector(verts[i]) for i in f[:3])
    return (b - a).cross(c - a)


BOXES = {}


def soft_box(w, d, h, bevel, seg):
    key = (w, d, h, bevel, seg)
    if key not in BOXES:
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        bmesh.ops.scale(bm, vec=(w, d, h), verts=bm.verts)
        if bevel > 0:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=seg, profile=0.5, affect='EDGES')
        bm.verts.index_update()
        BOXES[key] = ([tuple(v.co) for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces])
        bm.free()
    return BOXES[key]


COLOURS = dict(limestone=(.72, .62, .48), marble=(.82, .78, .72), verde=(.03, .1, .06), porphyry=(.16, .04, .05), giallo=(.7, .42, .15),
               walnut=(.14, .06, .03), bronze=(.5, .3, .13), gold=(.8, .5, .16), gilt=(.8, .5, .16), lapis=(.02, .05, .2), leather=(.25, .07, .04),
               paper=(.7, .55, .33), papyrus=(.6, .42, .2), linen=(.6, .5, .35), flame=(1, .5, .1), grout=(.12, .1, .08), plain=(.72, .62, .48), bark=(.2, .15, .1), soil=(.08, .05, .03), leaf=(.13, .17, .07),
               water=(.05, .1, .1), clay=(.4, .15, .06), glaze=(.02, .015, .012))


def material(name):
    m = bpy.data.materials.get(name)
    if not m:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
        b.inputs['Base Color'].default_value = (*COLOURS[name], 1)
        b.inputs['Metallic'].default_value = 1.0 if name in ('bronze', 'gold') else 0.0
        b.inputs['Roughness'].default_value = 0.35
    return m


def text_shapes(text, size, depth, bevel):
    """Letters as solid shapes, each with its left edge, width and mesh."""
    font = bpy.data.fonts.load('C:/Windows/Fonts/palab.ttf', check_existing=True)
    out = []
    for ch in text:
        cu = bpy.data.curves.new('letter', 'FONT')
        cu.body, cu.font, cu.size = ch, font, size
        cu.extrude, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u = depth, bevel, 2, 10
        ob = bpy.data.objects.new('letter', cu)
        bpy.context.scene.collection.objects.link(ob)
        bpy.context.view_layer.update()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        v = [tuple(p.co) for p in me.vertices]
        out.append((v, [list(p.vertices) for p in me.polygons]))
        bpy.data.objects.remove(ob)
    return out


# ---------------------------------------------------------------- carved ornament

def eggs(piece, mat, radius, z, pitch, h, a0, a1, turn=place):
    """Egg and dart along a curved moulding."""
    n = max(1, round((a1 - a0) * radius / pitch))
    for i in range(n):
        m = turn(a0 + (i + 0.5) * (a1 - a0) / n, radius, z)
        w = (a1 - a0) * radius / n
        piece.ball((0, 0, -h * 0.02), (w * 0.27, h * 0.30, h * 0.46), mat, m, 14, 10)
        rim = [(math.sin(t) * w * 0.38, -h * 0.05 - 0.10 * h * math.cos(t), h * 0.42 - (1 + math.cos(t)) * h * 0.48) for t in np.linspace(-2.5, 2.5, 15)]
        piece.tube(rim, [h * 0.05] * 15, 6, mat, m)
        piece.tube([(w / 2, -h * 0.02, h * 0.45), (w / 2, -h * 0.10, h * 0.05), (w / 2, -h * 0.02, -h * 0.55)], [h * 0.03, h * 0.085, h * 0.008], 6, mat, m)


def beads(piece, mat, radius, z, r, a0, a1, turn=place):
    """Bead and reel."""
    n = max(1, round((a1 - a0) * radius / (r * 4.6)))
    for i in range(n):
        m = turn(a0 + (i + 0.5) * (a1 - a0) / n, radius, z)
        w = (a1 - a0) * radius / n
        piece.ball((-w * 0.13, 0, 0), (w * 0.31, r, r), mat, m, 10, 8)
        for x in (0.27, 0.38):
            piece.tube([(w * (x - 0.03), 0, 0), (w * x, 0, 0), (w * (x + 0.03), 0, 0)], [r * 0.75, r, r * 0.75], 10, mat, m)


# ---------------------------------------------------------------- architecture

def entablature():
    end = HALF
    body = Piece('Entablature', 'limestone', 'verde')
    lower = [(9.97, 6.38), (9.91, 6.37), (9.91, 6.325), (9.935, 6.31), (9.935, 6.19), (9.96, 6.175), (9.96, 6.085), (9.985, 6.07), (9.985, 6.0), (10.7, 6.0), (WALL_R, 6.0)]
    upper = [(WALL_R, GALLERY), (9.50, GALLERY), *arc(9.50, 7.285, 0.015, 0.015, 90, 180, 3), (9.485, 7.26), *arc(9.56, 7.17, 0.075, 0.08, 180, 250, 8),
             (9.545, 7.085), (9.56, 7.08), (9.56, 6.985), (9.575, 6.975), (9.80, 6.975), (9.80, 6.965), *arc(9.86, 6.965, 0.055, 0.05, 180, 270, 6), (9.90, 6.913), (9.90, 6.835), (9.95, 6.825), (9.95, 6.82)]
    body.revolve(upper, -end, end, 72, 'limestone')
    body.revolve([(9.95, 6.82), (9.95, 6.38)], -end, end, 72, 'verde')
    body.revolve(lower, -end, end, 72, 'limestone')
    eggs(body, 'limestone', 9.835, 6.945, 0.105, 0.062, -end, end)
    n = 64
    for i in range(n):
        a = -end + (i + 0.5) * 2 * end / n
        body.box(0.075, 0.13, 0.072, 0, 0, 0, 0.004, 'limestone', place(a, 9.86, 6.874))
    beads(body, 'limestone', 9.925, 6.315, 0.011, -end, end)
    beads(body, 'limestone', 9.95, 6.18, 0.009, -end, end)
    body.build()


def names():
    """The Muse of each bay, in gilded bronze."""
    for i, name in enumerate(NAMES):
        p = Piece(f'Name{i}', 'gilt')
        letters = text_shapes(name, 0.43, 0.010, 0.006)
        widths = [max(q[0] for q in v) - min(q[0] for q in v) for v, _ in letters]
        gap = min(0.24, (4.7 - sum(widths)) / (len(letters) - 1))
        x = -(sum(widths) + gap * (len(letters) - 1)) / 2
        for (v, f), w in zip(letters, widths):
            left = min(q[0] for q in v)
            m = place(-(x + w / 2) / 9.95, 9.95, 6.452)
            pts = [(q[0] - left - w / 2, -q[2] - 0.004, q[1]) for q in v]
            p.raw(pts, f, [(pts[k][0], pts[k][2]) for face in f for k in face], 'gilt', m)
            x += w + gap
        p.build()


def column():
    p = Piece('Column', 'marble')
    p.box(0.94, 0.94, 0.13, 0, 0, 0.065, 0.007)
    p.revolve([(0.36, 0.13), *arc(0.4, 0.185, 0.058, 0.055, -90, 90, 14), (0.385, 0.24), (0.385, 0.252), *arc(0.405, 0.291, 0.045, 0.036, 250, 110, 12), (0.378, 0.33), (0.378, 0.337),
               *arc(0.375, 0.365, 0.034, 0.028, -90, 90, 12), (0.362, 0.393), (0.362, 0.402), (0.345, 0.41), (0.28, 0.412)], seg=96)
    flutes, per = 24, 14
    rows = np.unique(np.concatenate([np.linspace(0, 0.03, 12), np.linspace(0.03, 0.97, 40), np.linspace(0.97, 1, 12)]))
    a = np.linspace(0, TAU, flutes * per + 1)
    f = np.mod(np.arange(flutes * per + 1), per) / per
    k = np.where(f < 0.15, 0, np.sqrt(np.clip(1 - ((f - 0.575) / 0.425) ** 2, 0, 1)))
    P, UV = [], []
    for t in rows:
        r = 0.325 - 0.053 * t ** 1.75
        # Each flute ends in a round niche
        end = min(t, 1 - t) * 5.14 - 0.035
        x = np.clip((0.036 - end) / 0.036, 0, 1)
        kk = np.sqrt(np.clip(k ** 2 - x ** 2, 0, 1)) if end > 0 else k * 0
        rr = r - 0.030 * (r / 0.325) * kk
        P.append(np.stack([np.cos(a) * rr, np.sin(a) * rr, np.full_like(a, 0.41 + t * 5.12)], -1))
        UV.append(np.stack([a * 0.31, np.full_like(a, t * 5.12)], -1))
    p.grid(P, UV)
    p.revolve([(0.268, 5.525), *arc(0.275, 5.548, 0.020, 0.016, -90, 90, 10), (0.273, 5.57), (0.276, 5.585), *arc(0.262, 5.70, 0.105, 0.105, -70, 0, 10), (0.37, 5.74)], seg=96)
    ring = lambda ang, rad, z: Matrix.Rotation(ang, 4, 'Z') @ Matrix.Translation((rad, 0, z)) @ Matrix.Rotation(math.pi / 2, 4, 'Z')
    eggs(p, None, 0.352, 5.665, 0.108, 0.10, 0, TAU, ring)
    beads(p, None, 0.294, 5.578, 0.009, 0, TAU, ring)
    # Volutes: the cushion between them, then a rolled scroll on each face
    for s in (-1, 1):
        turned = Matrix.Translation((s * 0.31, 0, 5.665)) @ Matrix.Rotation(-math.pi / 2, 4, 'X')
        outline = [(0, -0.292), (0.18, -0.292), (0.186, -0.285), (0.186, -0.268), *arc(0.200, 0, 0.055, 0.235, 262, 98, 18), (0.186, 0.268), (0.186, 0.285), (0.18, 0.292), (0, 0.292)]
        p.revolve(outline, seg=56, matrix=turned)
        for z in (-0.03, 0.03):
            p.revolve([(0.143, z - 0.012), *arc(0.146, z, 0.014, 0.011, -80, 80, 8), (0.143, z + 0.012)], seg=48, matrix=turned)
        for front in (-1, 1):
            pts, rad = [], []
            for i in range(150):
                t = i / 149
                r = 0.182 * (1 - t) ** 1.12 + 0.034
                b = math.pi / 2 - s * t * TAU * 2.75
                pts.append((s * 0.31 + math.cos(b) * r, front * (0.296 + 0.012 * t), 5.665 + math.sin(b) * r))
                rad.append(0.0155 - 0.0065 * t)
            p.tube(pts, rad, 10)
            p.ball((s * 0.31, front * 0.302, 5.665), (0.037, 0.020, 0.037), seg=20, rings=12)
    p.box(0.60, 0.52, 0.17, 0, 0, 5.790, 0.004)
    for front in (-1, 1):
        p.box(0.62, 0.05, 0.030, 0, front * 0.285, 5.851, 0.006)
        p.box(0.62, 0.05, 0.150, 0, front * 0.262, 5.775, 0.004)
        p.box(0.62, 0.026, 0.014, 0, front * 0.290, 5.735, 0.006)
    for w, d, h, z in ((0.80, 0.70, 0.030, 5.885), (0.835, 0.735, 0.020, 5.905), (0.87, 0.77, 0.022, 5.925), (0.90, 0.80, 0.066, 5.967)):
        p.box(w, d, h, 0, 0, z, 0.007, seg=3)
    ob = p.build()
    two = Piece('Columns', 'marble')
    me = ob.data
    me.calc_loop_triangles()
    v = [tuple(q.co) for q in me.vertices]
    f = [list(q.vertices) for q in me.polygons]
    uv = [tuple(l.uv) for l in me.uv_layers[0].data]
    two.raw(v, f, uv, None, place(-HALF, 10.3))
    bpy.data.objects.remove(ob)
    del Piece.made['Column']
    two.build()


def piers():
    """Stone behind the columns, and the pilasters of the gallery."""
    p = Piece('Piers', 'limestone', 'marble')
    for a in (-HALF,):
        m = place(a, 11.3)
        p.box(1.18, 0.62, 6.0, 0, 0.27, 3.0, 0.012, 'limestone', m)
        p.box(1.24, 0.66, 0.30, 0, 0.25, 0.15, 0.012, 'limestone', m)
        g = place(a, 11.24, GALLERY)
        p.box(1.18, 0.62, 4.0, 0, 0.36, 2.0, 0.010, 'limestone', g)
        p.box(0.46, 0.14, 3.42, 0, 0, 1.95, 0.006, 'marble', g)
        for x in (-0.15, -0.05, 0.05, 0.15):
            p.box(0.055, 0.03, 3.2, x, -0.072, 1.95, 0.013, 'marble', g, seg=4)
        for w, d, h, z in ((0.62, 0.30, 0.14, 0.07), (0.57, 0.26, 0.06, 0.17), (0.53, 0.22, 0.04, 0.22), (0.52, 0.20, 0.04, 3.66), (0.56, 0.24, 0.05, 3.71), (0.60, 0.28, 0.06, 3.77), (0.66, 0.32, 0.17, 3.90)):
            p.box(w, d, h, 0, 0, z, 0.012, 'marble', g, seg=3)
    p.build()


def upper_cornice():
    end = HALF
    p = Piece('Cornice', 'limestone')
    pr = [(WALL_R, DOME_Z), (10.80, DOME_Z), (10.79, 12.09), (10.79, 11.98), *arc(10.88, 11.87, 0.09, 0.10, 175, 260, 8), (10.87, 11.76), (10.87, 11.70), (10.99, 11.69), (10.99, 11.67),
          (11.09, 11.66), (11.09, 11.52), (11.13, 11.51), (11.13, 11.42), (11.10, 11.41), (11.10, 11.36), (11.13, 11.35), (11.13, 11.3), (WALL_R, 11.3)]
    p.revolve(pr, -end, end, 72)
    n = 48
    for i in range(n):
        p.box(0.09, 0.13, 0.11, 0, 0, 0, 0.005, None, place(-end + (i + 0.5) * 2 * end / n, 11.05, 11.59))
    eggs(p, None, 10.98, 11.675, 0.12, 0.05, -end, end)
    p.build()


def around(p, r, z, inward=False):
    """The foot of a round wall, open where the door is."""
    gap = math.asin(WAY_W / r)
    line = [(r, z), (r, WAY_H)]
    p.revolve(line[::-1] if inward else line, TURNS[0] + gap, TURNS[0] + TAU - gap, 200)


def dome():
    """Three columns of coffers, each a night sky with one gold star."""
    p = Piece('Coffers', 'limestone', 'lapis', 'gold')

    def pt(a, f, d):
        r = DOME_R + d
        return np.stack([np.cos(f) * np.cos(a) * r, np.cos(f) * np.sin(a) * r, DOME_Z + np.sin(f) * r], -1)

    def patch(c, mat, n=6):
        """A curved quad between four (angle, latitude, depth) corners, facing the room."""
        c = np.array(c, float)
        s, t = np.meshgrid(np.linspace(0, 1, n + 1), np.linspace(0, 1, 3))
        q = (c[0] * (1 - s[..., None]) + c[1] * s[..., None]) * (1 - t[..., None]) + (c[3] * (1 - s[..., None]) + c[2] * s[..., None]) * t[..., None]
        P = pt(q[..., 0], q[..., 1], q[..., 2])
        p.grid(P, np.stack([q[..., 0] * DOME_R * 0.8 + q[..., 2], q[..., 1] * DOME_R + q[..., 2]], -1), mat, flip=True)

    da = BAY / 3
    f0 = math.radians(5)
    start = f0
    for row in range(5):
        f1 = f0 + da * math.cos(f0) * 0.97
        for col in range(3):
            a0 = -HALF + col * da
            a1 = a0 + da

            def rect(k, d):
                u, v = da * k, (f1 - f0) * k
                return [(a0 + u, f0 + v, d), (a1 - u, f0 + v, d), (a1 - u, f1 - v, d), (a0 + u, f1 - v, d)]

            steps = [(0, 0), (0.082, 0), (0.086, 0.02), (0.094, 0.026), (0.098, 0.14), (0.150, 0.14), (0.154, 0.16), (0.166, 0.166), (0.170, 0.26), (0.218, 0.26), (0.224, 0.275), (0.232, 0.28), (0.236, 0.36)]
            for (k0, d0), (k1, d1) in zip(steps, steps[1:]):
                o, i = rect(k0, d0), rect(k1, d1)
                for s in range(4):
                    patch([o[s], o[(s + 1) % 4], i[(s + 1) % 4], i[s]], 'limestone')
            patch(rect(0.236, 0.36), 'lapis')
            # Star with a raised rib along each ray
            c = Vector(pt((a0 + a1) / 2, (f0 + f1) / 2, 0.335))
            out = (c - Vector((0, 0, DOME_Z))).normalized()
            side = Vector((0, 0, 1)).cross(out).normalized()
            up = out.cross(side)
            size = (f1 - f0) * DOME_R * 0.21
            ring = [c + (side * math.cos(TAU * i / 16) + up * math.sin(TAU * i / 16)) * size * (0.40 if i % 2 else 1.0) + out * 0.03 for i in range(16)]
            tip = c - out * 0.045
            for i in range(16):
                a, b = ring[i], ring[(i + 1) % 16]
                p.raw([tuple(tip), tuple(b), tuple(a)], [[0, 1, 2]], [(0, 0), (0.1, 0), (0, 0.1)], 'gold')
        f0 = f1
    band = lambda u, v, n: [(math.cos(u + (v - u) * i / n) * DOME_R, DOME_Z + math.sin(u + (v - u) * i / n) * DOME_R) for i in range(n + 1)]
    top = math.acos(OCULUS_R / DOME_R)
    p.revolve([*band(start, 0, 4), (DOME_R, DOME_Z - 0.05)], -HALF, HALF, 24, 'limestone')
    p.revolve(band(top, f0, 20), -HALF, HALF, 24, 'limestone')
    p.build(sharp=25)

    zo = DOME_Z + math.sqrt(DOME_R ** 2 - OCULUS_R ** 2)
    r = Piece('Oculus', 'bronze')
    r.revolve([(OCULUS_R - 0.02, zo + 0.9), *arc(OCULUS_R + 0.02, zo, 0.12, 0.12, 180, 300, 12), (OCULUS_R + 0.34, zo - 0.16), (OCULUS_R + 0.36, zo + 0.1)], seg=128)
    r.build()
    # The outer shell, so no daylight leaks through
    s = Piece('Shell', 'plain')
    ro = DOME_R + 0.75
    around(s, ro + 0.4, -0.4)
    s.revolve([(ro + 0.4, WAY_H), (ro + 0.4, DOME_Z), *[(math.cos(f) * ro, DOME_Z + math.sin(f) * ro) for f in np.linspace(0.02, math.acos((OCULUS_R + 0.1) / ro), 40)], (OCULUS_R + 0.02, zo + 0.95), (OCULUS_R + 0.02, zo)], seg=128)
    s.build()


def wall():
    p = Piece('Wall', 'plain')
    p.revolve([(WALL_R - 0.02, DOME_Z), (WALL_R - 0.02, WAY_H)], seg=200)
    around(p, WALL_R - 0.02, 0, inward=True)
    p.build()


def balustrade():
    p = Piece('Balustrade', 'bronze')
    r, z = 9.78, GALLERY
    a = np.linspace(-HALF, HALF, 61)
    pt = lambda t, h, dr=0.0: ((r + dr) * math.cos(t), (r + dr) * math.sin(t), z + h)
    p.tube([pt(t, 1.02) for t in a], 0.030, 16)
    p.tube([pt(t, 0.965) for t in a], 0.011, 10)
    p.tube([pt(t, 0.115) for t in a], 0.016, 10)
    n = 6
    w = BAY * r / n
    for i in range(n):
        m = place(-HALF + i * BAY / n, r, z)
        p.revolve([(0.0, 0), (0.045, 0), (0.045, 0.02), (0.030, 0.035), (0.018, 0.06), (0.016, 0.11), *arc(0.016, 0.115, 0.012, 0.02, -80, 80, 6), (0.014, 0.15), (0.013, 0.5),
                   *arc(0.013, 0.54, 0.013, 0.03, -80, 80, 8), (0.013, 0.60), (0.014, 0.93), (0.022, 0.96), (0.026, 1.0)], seg=20, matrix=m)
        p.ball((0, 0, 1.075), (0.032, 0.032, 0.038), None, m, 20, 14)
    for i in range(n):
        m = place(-HALF + (i + 0.5) * BAY / n, r, z)
        x, lo, hi = w / 2 - 0.02, 0.13, 0.955
        mid = (lo + hi) / 2
        for s in (-1, 1):
            p.tube([(-x, s * 0.004, mid - s * (hi - mid)), (0, s * 0.006, mid), (x, s * 0.004, mid + s * (hi - mid))], 0.0095, 8, matrix=m)
        for q in (0.17, 0.115):
            p.tube([(math.cos(t) * q, 0, mid + math.sin(t) * q) for t in np.linspace(0, TAU, 41)], 0.0085, 8, matrix=m, close=False)
        for k in range(8):
            t = TAU * k / 8
            p.ball((math.cos(t) * 0.062, 0, mid + math.sin(t) * 0.062), (0.022, 0.012, 0.022), None, m, 10, 8)
        p.ball((0, 0, mid), (0.034, 0.022, 0.034), None, m, 16, 10)
    p.build()


def lamp():
    p, fl = Piece('Lamp', 'bronze'), Piece('Flames', 'flame')
    m = place(0, 10.2, 3.75)
    p.revolve([(0, -0.10), (0.012, -0.098), (0.030, -0.094), (0.045, -0.072), (0.030, -0.05), (0.034, -0.043), (0.10, -0.02), (0.15, 0.008), (0.177, 0.045), (0.186, 0.072), (0.198, 0.078), (0.198, 0.086), (0.18, 0.088), (0.155, 0.052), (0, 0.045)], seg=64, matrix=m)
    beads(p, None, 0.183, 0.058, 0.006, 0, TAU, lambda a, r, z: m @ Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((r, 0, z)) @ Matrix.Rotation(math.pi / 2, 4, 'Z'))
    for i in range(3):
        a = TAU * i / 3 + math.pi / 6
        at = lambda q, z: (math.cos(a) * q, math.sin(a) * q, z)
        p.tube([at(0.14, 0.03), at(0.19, 0.036), at(0.24, 0.052), at(0.285, 0.085)], [0.040, 0.033, 0.028, 0.030], 16, matrix=m)
        p.tube([at(0.280, 0.080), at(0.284, 0.100)], 0.006, 8, matrix=m)
        fl.revolve([(0, 0), (0.008, 0.006), (0.0125, 0.020), (0.0115, 0.036), (0.0075, 0.056), (0.003, 0.076), (0, 0.088)], seg=16, matrix=m @ Matrix.Translation(at(0.284, 0.098)))
        b = a + TAU / 6
        # Hanging chains, link by link
        lo, hi = Vector((math.cos(b) * 0.188, math.sin(b) * 0.188, 0.085)), Vector((0, 0, 0.78))
        links = 26
        d = (hi - lo) / links
        u = d.normalized()
        e1 = u.orthogonal().normalized()
        for k in range(links):
            c, e = lo + d * (k + 0.5), (e1 if k % 2 else u.cross(e1))
            p.tube([c + u * (math.cos(t) * d.length * 0.64) + e * (math.sin(t) * 0.0085) for t in np.linspace(0, TAU, 13)], 0.0022, 6, matrix=m, close=False)
    p.tube([(math.cos(t) * 0.03, 0, 0.80 + math.sin(t) * 0.03) for t in np.linspace(0, TAU, 25)], 0.005, 8, matrix=m, close=False)
    links = 46
    for k in range(links):
        c = Vector((0, 0, 0.83 + (k + 0.5) * 1.42 / links))
        e = Vector((1, 0, 0)) if k % 2 else Vector((0, 1, 0))
        p.tube([c + Vector((0, 0, math.cos(t) * 0.020)) + e * (math.sin(t) * 0.0095) for t in np.linspace(0, TAU, 13)], 0.0028, 6, matrix=m, close=False)
    p.build()
    fl.build()


# ---------------------------------------------------------------- floor

def floor():
    p = Piece('Floor', 'marble', 'verde', 'porphyry', 'giallo', 'grout')
    kinds = {'pale': 'marble', 'green': 'verde', 'red': 'porphyry', 'gold': 'giallo'}

    def slab(outline, kind, joint=0.0011, lift=0.0004):
        """One cut stone: chamfered edge, its own piece of the quarry, set a hair out of level."""
        pts = [Vector((r * math.cos(a), r * math.sin(a))) for r, a in outline]
        area = sum(pts[i].cross(pts[(i + 1) % len(pts)]) for i in range(len(pts)))
        if area < 0:
            pts.reverse()
        n = len(pts)

        def inset(d):
            out = []
            for i in range(n):
                a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
                e0, e1 = (b - a).normalized(), (c - b).normalized()
                n0, n1 = Vector((-e0.y, e0.x)), Vector((-e1.y, e1.x))
                bis = n0 + n1
                bis = bis / max(bis.length_squared / 2, 0.35)
                out.append(b + bis * d)
            return out
        c = sum(pts, Vector((0, 0))) / n
        tx, ty, h = rnd.gauss(0, 0.0007), rnd.gauss(0, 0.0007), rnd.gauss(0, lift * 0.4)
        z = lambda q: h + (q - c).dot(Vector((tx, ty)))
        top, edge = inset(joint + 0.0012), inset(joint)
        v = [(*q, z(q)) for q in top] + [(*q, z(q) - 0.0012) for q in edge] + [(*q, -0.006) for q in edge]
        t, ox, oy = rnd.uniform(0, TAU), rnd.uniform(0, 9), rnd.uniform(0, 9)
        ct, st = math.cos(t), math.sin(t)
        faces = [list(range(n))] + [[i, n + i, n + (i + 1) % n, (i + 1) % n][::1] for i in range(n)] + [[n + i, 2 * n + i, 2 * n + (i + 1) % n, n + (i + 1) % n] for i in range(n)]
        uv = [(v[i][0] * ct - v[i][1] * st + ox, v[i][0] * st + v[i][1] * ct + oy) for f in faces for i in f]
        p.raw(v, faces, uv, kinds[kind])

    def ring_piece(r0, r1, a0, a1, kind, **k):
        n = max(1, round((a1 - a0) / math.radians(1.2)))
        slab([(r0, a0 + (a1 - a0) * i / n) for i in range(n + 1)] + [(r1, a1 - (a1 - a0) * i / n) for i in range(n + 1)], kind, **k)

    def band(r0, r1, count, kind):
        for i in range(count):
            ring_piece(r0, r1, -HALF + BAY * i / count, -HALF + BAY * (i + 1) / count, kind)

    key = ['########', '.......#', '.#####.#', '.#...#.#', '.#.###.#', '.#.....#', '.#######']

    def meander(r0, r1, repeat, ground, line):
        rows = ['.' * 8] + key + ['.' * 8]
        h = (r1 - r0) / len(rows)
        cols = 8 * repeat
        da = BAY / cols
        for i, row in enumerate(rows):
            full, k = row * repeat, 0
            while k < cols:
                e = k
                while e < cols and full[e] == full[k] and e - k < 12:
                    e += 1
                ring_piece(r0 + h * i, r0 + h * (i + 1), -HALF + da * k, -HALF + da * e, line if full[k] == '#' else ground, joint=0.0005)
                k = e

    band(2.70, 2.90, 2, 'gold')
    meander(2.90, 3.44, 4, 'pale', 'red')
    band(3.44, 3.56, 2, 'gold')
    band(3.56, 3.885, 3, 'pale')
    # The fan of triangles, growing outward as in the Baths of Caracalla
    N, r0 = 40, 3.885
    grow = math.exp(TAU / N)
    per = N // BAYS
    for row in range(5):
        a_, b_ = r0 * grow ** row, r0 * grow ** (row + 1)
        for i in range(per):
            u0 = -HALF + BAY * i / per
            u1 = u0 + BAY / per
            mid = (u0 + u1) / 2
            sub = 6
            inner = [(a_, u0 + (u1 - u0) * k / sub) for k in range(sub + 1)]
            side = lambda x0, x1: [(a_ + (b_ - a_) * k / sub, x0 + (x1 - x0) * k / sub) for k in range(1, sub)]
            slab(inner + side(u1, mid) + [(b_, mid)] + side(u0, mid)[::-1], 'green' if row % 2 == 0 else 'red')
            half = sub // 2
            slab([(a_, u0)] + side(u0, mid) + [(b_, mid)] + [(b_, mid + (u0 - mid) * k / half) for k in range(1, half + 1)], 'pale')
            slab([(a_, u1), (b_, u1)] + [(b_, u1 + (mid - u1) * k / half) for k in range(1, half + 1)] + side(u1, mid)[::-1], 'pale')
    outer = r0 * grow ** 5
    band(outer, 8.62, 4, 'gold')
    meander(8.62, 9.16, 10, 'pale', 'green')
    band(9.16, 9.28, 4, 'gold')
    for k, (a, b) in enumerate(((9.28, 10.1), (10.1, 10.95), (10.95, 11.9))):
        off = BAY / 10 if k % 2 else 0
        if off:
            ring_piece(a, b, -HALF, -HALF + off, 'pale')
        for i in range(5):
            s = -HALF + off + BAY * i / 5
            ring_piece(a, b, s, min(HALF, s + BAY / 5), 'pale')
    p.revolve([(11.95, -0.004), (2.70, -0.004)], -HALF, HALF, 40, 'grout')
    p.build(sharp=20)


# ---------------------------------------------------------------- the middle of the room

def pool():
    p = Piece('Pool', 'marble')
    p.revolve([(2.72, -0.01), (2.72, 0.05), *arc(2.695, 0.06, 0.025, 0.025, 0, 90, 5), (2.43, 0.085), *arc(2.43, 0.06, 0.05, 0.025, 90, 180, 5), (POOL_R, -0.55)], seg=192, mat='marble')
    p.revolve([(POOL_R, -0.55), (0.9, -0.55)], seg=96, mat='marble')
    p.build()
    w = Piece('Water', 'water')
    w.revolve([(POOL_R + 0.004, -0.03), (0.9, -0.03)], seg=96)
    w.build()


def tree():
    """An old olive, Athena's tree, on a small island in the pool."""
    r = random.Random(4242)
    p = Piece('Olive', 'bark')
    leaves = []
    up = Vector((0, 0, 1))
    wander = lambda s: Vector((r.uniform(-s, s), r.uniform(-s, s), r.uniform(-s, s)))

    def limb(pts, radii, sides, rough, twist, fine):
        """A branch through the points, swelling and twisting like old olive wood."""
        k = len(pts)
        t = np.linspace(0, k - 1, (k - 1) * fine + 1)
        P = np.array([tuple(q) for q in pts])
        q = np.concatenate([[2 * P[0] - P[1]], P, [2 * P[-1] - P[-2]]])
        i = np.minimum(t.astype(int), k - 2)
        f = (t - i)[:, None]
        a, b, c, d = q[i], q[i + 1], q[i + 2], q[i + 3]
        line = 0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f ** 2 + (3 * b - a - 3 * c + d) * f ** 3)
        rad = np.interp(t, np.arange(k), radii)
        n, v, rows, uv = Vector((1, 0, 0)), 0.0, [], []
        ang = np.linspace(0, TAU, sides + 1)
        for j in range(len(line)):
            tan = Vector(line[min(j + 1, len(line) - 1)] - line[max(j - 1, 0)]).normalized()
            if j == 0 and abs(tan.x) > 0.8:
                n = Vector((0, 1, 0))
            n = (n - tan * n.dot(tan)).normalized()
            e = tan.cross(n)
            if j:
                v += float(np.linalg.norm(line[j] - line[j - 1]))
            w = ang + twist * v
            bulge = 1 + rough * (np.sin(w * 3) * 0.5 + np.sin(w * 5 + 1.3 + v) * 0.32 + np.sin(w * 2 + v * 5) * 0.4 + np.sin(w * 9 + v * 3) * 0.16 + np.sin(w * 4 - v * 11) * 0.12)
            q = rad[j] * bulge
            rows.append(line[j] + np.outer(np.cos(ang) * q, tuple(n)) + np.outer(np.sin(ang) * q, tuple(e)))
            uv.append(np.stack([ang / TAU * max(0.12, TAU * radii[0]), np.full(sides + 1, v)], -1))
        p.grid(rows, uv)

    def leaf(at, along):
        out = (wander(1) + along * 0.75 + Vector((0, 0, 0.12))).normalized()
        side = out.cross(up).normalized()
        face = (side.cross(out) + side * r.uniform(-0.7, 0.7)).normalized()
        side = out.cross(face).normalized()
        leaves.append((at, out, side, face, r.uniform(0.055, 0.09), r.random()))

    def grow(start, way, length, radius, level):
        steps = 12 if level == 0 else 7 if level < 3 else 4
        pts, radii = [start], [radius]
        d = way.normalized()
        end = 0.62 if level == 0 else 0.5
        for i in range(1, steps + 1):
            d = (d + wander(0.16 if level == 0 else 0.2) + up * (0.07 if level < 2 else -0.05 if level > 3 else 0.02)).normalized()
            pts.append(pts[-1] + d * (length / steps))
            radii.append(radius * (1 - i / steps * (1 - end)))
        if level == 0:
            for i, k in enumerate((1.9, 1.38, 1.12)):
                radii[i] *= k
        limb(pts, radii, (112, 40, 28, 12, 7, 5)[level], (0.24, 0.16, 0.12, 0.06, 0, 0)[level], 2.1 if level == 0 else 0.8, (10, 6, 5, 3, 2, 1)[level])
        if level >= 4:
            for _ in range(38 if level == 5 else 16):
                t = r.random() * steps
                k = min(steps - 1, int(t))
                leaf(pts[k].lerp(pts[k + 1], t - k), d)
        if level == 5:
            return
        kids = 4 if level == 0 else 3 if level < 3 else 4
        phase = r.random() * TAU
        for i in range(kids):
            t = r.uniform(0.78, 1) if level == 0 else 1 if i == 0 else r.uniform(0.4, 1)
            k = min(steps, max(1, round(t * steps)))
            side = Vector((math.cos(phase + i / kids * TAU), math.sin(phase + i / kids * TAU), 0))
            side = (side - d * side.dot(d)).normalized()
            nd = d + side * (r.uniform(0.75, 1.15) if level == 0 else r.uniform(0.5, 1.05))
            grow(pts[k], nd, length * (0.74 if level == 0 else r.uniform(0.6, 0.76)), radii[k] * (0.82 if i == 0 else r.uniform(0.55, 0.72)), level + 1)

    grow(Vector((-0.04, -0.02, 0.06)), Vector((0.22, 0.1, 1)), 1.98, 0.21, 0)
    p.build(sharp=60)
    # Each leaf is folded along its midrib and curls at the tip
    q = Piece('Leaves', 'leaf')
    shape = np.array([(0, 0, 0), (0.10, 0.30, 0.03), (0, 0.32, 0), (-0.10, 0.30, 0.03), (0.105, 0.62, 0.02), (0, 0.65, -0.015), (-0.105, 0.62, 0.02), (0, 1, -0.07)])
    faces = [[0, 1, 2], [0, 2, 3], [1, 4, 5, 2], [2, 5, 6, 3], [4, 7, 5], [5, 7, 6]]
    for at, out, side, face, size, dye in leaves:
        v = np.array(at) + size * (shape[:, :1] * np.array(side) + shape[:, 1:2] * np.array(out) + shape[:, 2:] * np.array(face))
        q.raw(v, faces, [(dye, float(shape[i][1])) for f in faces for i in f])
    print(len(leaves), 'leaves')
    q.build(sharp=80)
    s = Piece('Island', 'marble', 'soil')
    s.revolve([(0.95, -0.56), (0.95, -0.02), *arc(0.95, 0.03, 0.05, 0.05, -90, 90, 10), (0.94, 0.095), (0.93, 0.20), (0.945, 0.215), *arc(0.955, 0.265, 0.045, 0.045, -70, 90, 10), (0.84, 0.31), (0.825, 0.30), (0.82, 0.20)], seg=128, mat='marble')
    beads(s, 'marble', 0.945, 0.222, 0.010, 0, TAU, lambda a, q, z: Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((q, 0, z)) @ Matrix.Rotation(math.pi / 2, 4, 'Z'))
    a, k = np.linspace(0, TAU, 129), np.linspace(0, 1, 25)
    q = 0.83 * (1 - k)[:, None] * np.ones_like(a)[None]
    bump = 0.012 * np.sin(a * 7 + k[:, None] * 9) + 0.010 * np.sin(a * 13 - k[:, None] * 17) + 0.008 * np.sin(a * 3 + k[:, None] * 31)
    z = 0.265 + 0.10 * k[:, None] ** 0.8 + bump * np.sin(k[:, None] * math.pi)
    X, Y = np.cos(a) * q, np.sin(a) * q
    s.grid(np.stack([X, Y, z], -1), np.stack([X, Y], -1), 'soil')
    s.build()


# ---------------------------------------------------------------- the door, and things to find

def door():
    """Mnemosyne's bay: bronze doors in a marble frame, between panels of coloured stone."""
    p = Piece('Door', 'limestone', 'marble', 'bronze', 'porphyry', 'verde')
    W = CASE_W
    for k in (-1, 1):
        m = place(k * BAY / 3, CASE_R)
        p.box(W + 0.02, 0.30, 6.0, 0, 0.15, 3.0, 0.004, 'limestone', m)
        p.box(W, 0.05, 0.86, 0, -0.02, 0.43, 0.006, 'marble', m)
        p.box(W, 0.09, 0.14, 0, -0.04, 0.07, 0.008, 'marble', m)
        for h, d, z in ((0.035, 0.09, 0.878), (0.025, 0.07, 0.850), (0.020, 0.11, 0.905)):
            p.box(W, d, h, 0, -d / 2 + 0.01, z, 0.008, 'marble', m, seg=3)
        p.box(1.36, 0.02, 3.86, 0, -0.004, 3.32, 0.002, 'porphyry', m)
        p.box(0.92, 0.02, 0.92, 0, -0.012, 3.32, 0.004, 'verde', m @ Matrix.Translation((0, 0, 3.32)) @ Matrix.Rotation(math.pi / 4, 4, 'Y') @ Matrix.Translation((0, 0, -3.32)))
        for w, d, off in ((0.11, 0.055, 0.0), (0.035, 0.085, 0.045), (0.025, 0.070, -0.05)):
            for s in (-1, 1):
                p.box(w, d, 3.96 + 2 * off + w, s * (0.735 + off), -d / 2 + 0.005, 3.32, 0.010, 'marble', m, seg=3)
                p.box(1.47 + 2 * off + w, d, w, 0, -d / 2 + 0.005, 3.32 + s * (1.98 + off), 0.010, 'marble', m, seg=3)
    m = place(0, CASE_R)
    p.box(W + 0.02, 0.30, 1.30, 0, 0.15, 5.35, 0.004, 'limestone', m)
    p.box(2.7, 0.62, 0.035, 0, 0.0, 0.0175, 0.010, 'marble', m, seg=3)
    # Frame in three steps, then a hood on two scrolls
    for w, d, x in ((0.27, 0.20, 1.055), (0.19, 0.24, 1.095), (0.05, 0.28, 1.165)):
        for s in (-1, 1):
            p.box(w, d, 4.70 + (x - 1.055), s * x, 0.10 - d / 2, (4.70 + (x - 1.055)) / 2, 0.008, 'marble', m, seg=3)
        p.box(2 * x + w, d, w, 0, 0.10 - d / 2, 4.60 + (x - 0.92), 0.008, 'marble', m, seg=3)
    p.box(2.42, 0.18, 0.22, 0, 0.02, 4.99, 0.004, 'verde', m)
    for w, d, h, z in ((2.46, 0.24, 0.03, 5.115), (2.54, 0.32, 0.05, 5.155), (2.70, 0.46, 0.055, 5.21), (2.76, 0.52, 0.03, 5.25), (2.82, 0.58, 0.03, 5.28)):
        p.box(w, d, h, 0, 0.10 - d / 2, z, 0.010, 'marble', m, seg=3)
    for i in range(30):
        p.box(0.045, 0.05, 0.045, -1.22 + 2.44 * i / 29, -0.17, 5.108, 0.003, 'marble', m)
    p.build()
    # The two leaves are their own pieces, each hung on its hinge, and carved on both faces
    for s, name in ((-1, 'LeafLeft'), (1, 'LeafRight')):
        p = Piece(name, 'bronze')
        x0 = -s * 0.458
        p.box(0.916, 0.07, 4.56, x0, 0, 2.315, 0.006, 'bronze')
        for m in (Matrix.Identity(4), Matrix.Translation((2 * x0, 0, 0)) @ Matrix.Rotation(math.pi, 4, 'Z')):
            leaf(p, m, x0)
        if s < 0:
            for y in (-0.045, 0.045):
                p.box(0.045, 0.03, 4.56, 0.92, y, 2.315, 0.010, 'bronze', seg=3)
        p.build()


def leaf(p, m, x0):
    """One carved face of a door leaf, with its panels, rosettes and ring."""
    for row in range(4):
        z = 0.66 + row * 1.105
        for w, d, h, y in ((0.70, 0.030, 0.94, -0.040), (0.60, 0.050, 0.84, -0.042)):
            for e in (-1, 1):
                p.box(0.035, d, h, x0 + e * (w / 2), y, z, 0.010, 'bronze', m, seg=3)
                p.box(w + 0.035, d, 0.035, x0, y, z + e * (h / 2), 0.010, 'bronze', m, seg=3)
        p.box(0.46, 0.035, 0.70, x0, -0.039, z, 0.014, 'bronze', m, seg=4)
        if row != 1:
            # A rosette
            for q in range(12):
                t = TAU * q / 12
                p.ball((x0 + math.cos(t) * 0.085, -0.059, z + math.sin(t) * 0.085), (0.026, 0.012, 0.026), 'bronze', m, 12, 8)
            p.ball((x0, -0.059, z), (0.042, 0.026, 0.042), 'bronze', m, 20, 12)
            p.tube([(x0 + math.cos(t) * 0.135, -0.057, z + math.sin(t) * 0.135) for t in np.linspace(0, TAU, 49)], 0.008, 8, 'bronze', m, close=False)
        for e in (-1, 1):
            for dz in (-0.5525, 0.0):
                p.ball((x0 + e * 0.415, -0.037, z + dz), (0.024, 0.020, 0.024), 'bronze', m, 16, 10)
    # Ring pulls
    z = 0.66 + 1.105
    p.revolve([(0.0, 0), (0.095, 0), (0.092, 0.010), (0.070, 0.016), (0.062, 0.028), (0.040, 0.040), (0.0, 0.046)][::1], seg=40, mat='bronze', matrix=m @ Matrix.Translation((x0, -0.053, z + 0.10)) @ Matrix.Rotation(math.pi / 2, 4, 'X'))
    p.tube([(x0 + math.cos(t) * 0.115, -0.113 + 0.012 * math.sin(t), z + math.sin(t) * 0.115 - 0.005) for t in np.linspace(0, TAU, 49)], 0.0125, 12, 'bronze', m, close=False)
    p.tube([(x0 - 0.02, -0.113, z + 0.108), (x0, -0.115, z + 0.112), (x0 + 0.02, -0.113, z + 0.108)], 0.018, 12, 'bronze', m)


VASE = HALF - 0.092


def amphora():
    """A black-figure amphora beside a column."""
    p = Piece('Amphora', 'clay', 'glaze')
    m = place(0, 10.12) @ Matrix.Diagonal((1.15, 1.15, 1.15, 1))
    pr = np.array([(0.13, 0), (0.135, 0.03), (0.1, 0.05), (0.09, 0.07), (0.13, 0.16), (0.2, 0.3), (0.25, 0.44), (0.265, 0.56), (0.25, 0.66), (0.2, 0.75), (0.13, 0.81), (0.1, 0.86), (0.095, 0.97), (0.13, 1.0), (0.145, 1.02), (0.145, 1.05), (0.115, 1.055), (0.1, 1.0), (0.08, 0.9)])
    t = np.concatenate([[0], np.cumsum(np.sqrt(np.hypot(*np.diff(pr, axis=0).T)))])
    # A smooth curve through the outline
    line = []
    for i in range(len(pr) - 1):
        a, b, c, d = pr[max(i - 1, 0)], pr[i], pr[i + 1], pr[min(i + 2, len(pr) - 1)]
        ta, tb, tc, td = t[max(i - 1, 0)], t[i], t[i + 1], t[min(i + 2, len(pr) - 1)]
        mb = (c - a) / (tc - ta) * (tc - tb)
        mc = (d - b) / (td - tb) * (tc - tb)
        for f in np.linspace(0, 1, 9)[:-1]:
            line.append((2 * f ** 3 - 3 * f ** 2 + 1) * b + (f ** 3 - 2 * f ** 2 + f) * mb + (3 * f ** 2 - 2 * f ** 3) * c + (f ** 3 - f ** 2) * mc)
    line.append(pr[-1])
    line = np.array(line)
    a = np.linspace(0, TAU, 97)
    P = np.stack([np.outer(line[:, 0], np.cos(a)), np.outer(line[:, 0], np.sin(a)), np.repeat(line[:, 1:], 97, 1)], -1)
    UV = np.stack([np.repeat(a[None] / TAU, len(line), 0), np.repeat(np.clip(line[:, 1:] / 1.055, 0, 1), 97, 1)], -1)
    p.grid(P, UV, 'clay', m)
    p.revolve([(0.08, 0.9), (0.0, 0.89)], seg=48, mat='glaze', matrix=m)
    for s in (-1, 1):
        pts = [(s * (0.095 + 0.14 * math.sin(k * 1.75)), 0, 0.965 - 0.215 * k ** 1.7 + 0.02 * math.sin(k * math.pi)) for k in np.linspace(0, 1, 25)]
        p.tube(pts, 0.017, 14, 'glaze', m)
    p.build(sharp=45)


def armillary():
    """Urania's armillary sphere."""
    p = Piece('Armillary', 'bronze', 'gold')
    m = place(0, 8.9)
    p.revolve([(0.34, 0), (0.34, 0.04), (0.325, 0.055), (0.30, 0.07), (0.12, 0.12), (0.07, 0.2), (0.05, 0.32), *arc(0.05, 0.42, 0.05, 0.07, -80, 80, 12), (0.045, 0.52), (0.04, 0.72), *arc(0.045, 0.77, 0.035, 0.03, -80, 80, 8), (0.0, 0.81)], seg=72, mat='bronze', matrix=m)
    p.tube([(math.cos(t) * 0.62, 0, 1.42 + math.sin(t) * 0.62) for t in np.linspace(math.pi, TAU, 65)], 0.020, 14, 'bronze', m)
    for s in (-1, 1):
        p.ball((s * 0.62, 0, 1.44), (0.034, 0.034, 0.034), 'bronze', m, 20, 12)
    tilt = m @ Matrix.Translation((0, 0, 1.42)) @ Matrix.Rotation(math.radians(32), 4, 'Y')

    def hoop(R, t, w, turn=Matrix(), z=0.0, mat='bronze'):
        p.revolve([(R + t, z - w), (R + t, z + w), (R - t, z + w), (R - t, z - w), (R + t, z - w)], seg=128, mat=mat, matrix=tilt @ turn)
    X = lambda d: Matrix.Rotation(math.radians(d), 4, 'X')
    hoop(0.565, 0.009, 0.036, X(90))
    hoop(0.565, 0.009, 0.036, Matrix.Rotation(math.pi / 2, 4, 'Z') @ X(90))
    hoop(0.575, 0.009, 0.030)
    hoop(0.590, 0.007, 0.055, X(23.4), mat='gold')
    for s in (-1, 1):
        hoop(0.523, 0.008, 0.018, z=s * 0.228)
        hoop(0.235, 0.008, 0.018, z=s * 0.518)
    p.tube([(0, 0, -0.68), (0, 0, 0.68)], 0.009, 12, 'bronze', tilt)
    p.ball((0, 0, 0), (0.078, 0.078, 0.078), 'gold', tilt, 40, 24)
    for s in (-1, 1):
        p.ball((0, 0, s * 0.69), (0.022, 0.022, 0.022), 'gold', tilt, 16, 10)
    p.build()


# ---------------------------------------------------------------- bookcases

LAYOUT = {'books': [], 'scrolls': []}


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]


LEATHER = [srgb(h) for h in ('#7a3224', '#59251d', '#8f5a30', '#4a3d28', '#a37f4d', '#35473a', '#2c3b5a', '#6d4228', '#c0a878', '#4b2a3b', '#3a2a22', '#94713f')]
LEAD = srgb('#84352a')

# Real sizes: thickness, height, depth, roundness of the spine
BOOKS = [(0.026, 0.225, 0.160, .16), (0.033, 0.240, 0.170, .20), (0.040, 0.232, 0.165, .24), (0.030, 0.270, 0.190, .18), (0.042, 0.280, 0.195, .22), (0.055, 0.274, 0.200, .25),
         (0.036, 0.318, 0.220, .18), (0.048, 0.326, 0.225, .22), (0.062, 0.320, 0.230, .24), (0.044, 0.368, 0.250, .18), (0.058, 0.376, 0.255, .22), (0.074, 0.372, 0.260, .24)]
CORDS = (0.16, 0.34, 0.52, 0.70, 0.86)


def book(i, w, h, d, roundness):
    p = Piece(f'Book{i:02d}', 'leather', 'paper')
    back = w * roundness
    rows = np.unique(np.concatenate([np.linspace(0, 1, 15), [0.004 / h * k for k in range(4)], [1 - 0.004 / h * k for k in range(4)],
                                     *[c + np.linspace(-0.0095, 0.0095, 11) / h for c in CORDS]]))
    t = np.linspace(-1, 1, 15)
    smooth_cord = i % 4 != 3
    P, UV, UV2 = [], [], []
    for v in rows:
        z = v * h
        cord = sum(max(0.0, 1 - (abs(z - c * h) / 0.0062) ** 2) ** 0.6 if abs(z - c * h) < 0.0062 else 0 for c in CORDS) if smooth_cord else 0
        near = min(z, h - z)
        tuck = 0.0022 * max(0, 1 - near / 0.006) ** 2
        ys = back * t ** 2 - 0.0026 * cord * (1 - 0.35 * t ** 2) + tuck
        spine = np.stack([t * w / 2, ys, np.full_like(t, z)], -1)
        g = 0.0022
        right = [(w / 2 - g * 0.6, back + 0.0025), (w / 2 - g, back + 0.005), (w / 2 - g * 0.5, back + 0.0075), (w / 2, back + 0.0095), (w / 2, d - 0.002), (w / 2 - 0.001, d)]
        ring = [(-x, y, z) for x, y in right[::-1]] + spine.tolist() + [(x, y, z) for x, y in right]
        run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.array(ring), axis=0), axis=1))])
        P.append(ring)
        UV.append([(r + i * 0.37, z + i * 0.53) for r in run])
        k = len(right)
        UV2.append([(-1, v)] * k + [((x + 1) / 2, v) for x in t] + [(-1, v)] * k)
    # Seen from above, the ring runs from the left board round the spine to the right board
    p.grid(P, UV, 'leather', UV2=UV2)
    ring = np.array(P[-1])
    m = len(ring)
    board = 0.0032
    inner = ring.copy()
    inner[:, 0] = np.clip(ring[:, 0], -(w / 2 - board), w / 2 - board)
    inner[:, 1] = np.clip(ring[:, 1] + np.where(np.abs(ring[:, 0]) < w / 2 - board, 0.0035, 0.0), 0, d)
    for z, sign in ((h, 1), (0.0, -1)):
        a, b, c = ring.copy(), inner.copy(), inner.copy()
        a[:, 2] = b[:, 2] = z
        c[:, 2] = z - sign * 0.006
        uv = np.stack([ring[:, :2], inner[:, :2], inner[:, :2] + 0.006])
        p.grid(np.stack([a, b, c]), uv, 'leather', UV2=np.full((3, m, 2), -1.0), flip=sign < 0)
        # Pages, following the curve of the spine
        x = np.linspace(-(w / 2 - board), w / 2 - board, 13)
        y = np.linspace(0, 1, 5)
        front = back * (2 * x / w) ** 2 + 0.0035
        pages = np.stack([np.repeat(x[None], 5, 0), front[None] + (d - 0.006 - front[None]) * y[:, None], np.full((5, 13), z - sign * 0.0042)], -1)
        p.grid(pages, pages[..., :2], 'paper', flip=sign < 0)
    for s in (1,):
        x = np.linspace(-(w / 2 - board), w / 2 - board, 9)
        fore = np.array([[(a, d - 0.006 - 0.004 * math.cos(a / w * math.pi), z) for a in x] for z in (0.004, h - 0.004)])
        p.grid(fore, fore[..., [0, 2]], 'paper', flip=True)
    p.build(sharp=40)


def scroll(i, r, length, tag):
    p = Piece(f'Scroll{i}', 'papyrus', 'walnut', 'linen')
    turns = 5.5
    a = np.linspace(0, TAU * turns, int(turns * 28))
    q = 0.011 + (r - 0.011) * a / a[-1]
    q *= 1 + 0.012 * np.sin(a * 2.3 + i)
    ends = (0.0, length)
    P = [[(math.cos(t) * k, y + 0.0015 * math.sin(t * 0.7 + i), math.sin(t) * k) for t, k in zip(a, q)] for y in ends]
    run = np.concatenate([[0], np.cumsum(np.hypot(np.diff(np.cos(a) * q), np.diff(np.sin(a) * q)))])
    p.grid(P, [[(u, y + i * 0.3) for u in run] for y in ends], 'papyrus', flip=True)
    # The sheet has thickness: a thin wall just inside the first
    th = 0.0011
    P2 = [[(math.cos(t) * (k - th), y + 0.0015 * math.sin(t * 0.7 + i), math.sin(t) * (k - th)) for t, k in zip(a, q)] for y in ends]
    p.grid(P2, [[(u, y + 0.2) for u in run] for y in ends], 'papyrus')
    lip = np.stack([np.array(P2[0]), np.array(P[0])])
    p.grid(lip, [[(u, k * 0.002) for u in run] for k in (0, 1)], 'papyrus', flip=True)
    p.revolve([(0, -0.030), (0.006, -0.0295), (0.010, -0.024), (0.0085, -0.016), (0.0055, -0.012), (0.0055, length)], seg=18, mat='walnut', matrix=Matrix.Rotation(-math.pi / 2, 4, 'X'))
    if tag:
        # Sillybos: the strip that carried the title
        zt = -r * 0.2
        s = np.linspace(0, 1, 9)
        strip = [[(x, -0.004 - 0.010 * math.sin(k * 2.6), zt - 0.075 * k) for x in (-0.011, 0.011)] for k in s]
        p.grid(strip, [[(x, -0.08 * k) for x in (0, 0.022)] for k in s], 'linen', flip=True)
        p.grid(strip, [[(x, -0.08 * k) for x in (0, 0.022)] for k in s], 'linen')
    p.build(sharp=50)


SCROLLS = [(0.040, 0.290, False), (0.044, 0.300, True), (0.036, 0.280, False), (0.042, 0.305, True)]


def put(kind, name, frame, x, y, z, rot=0.0, scale=(1, 1, 1), tint=(1, 1, 1), cell=0):
    m = frame @ Matrix.Translation((x, y, z)) @ Matrix.Rotation(rot, 4, 'Y') @ Matrix.Diagonal((*scale, 1))
    loc, q, s = m.decompose()
    LAYOUT[kind].append({'mesh': name, 'at': [round(k, 5) for k in loc], 'quat': [round(k, 6) for k in (q.x, q.y, q.z, q.w)], 'scale': [round(k, 4) for k in s],
                         'tint': [round(max(0, k), 4) for k in tint], 'cell': cell, 'rand': round(rnd.random(), 4)})


def shade(c, a, b):
    k = rnd.uniform(a, b)
    return [x * k * rnd.uniform(0.93, 1.07) for x in c]


def fill(frame, z, height):
    """One shelf: a honeycomb of scrolls, or books in runs with gaps, leaners and stacks."""
    inner = CASE_W / 2 - 0.095
    if rnd.random() < 0.15 and height > 0.2:
        r = 0.0435
        rows = min(4, int((height - 0.05) / (r * 1.76)))
        for k in range(rows):
            x = -inner + r + (k % 2) * r
            while x < inner - r:
                if k < rows - 1 or rnd.random() > 0.45:
                    j = rnd.randrange(4)
                    if SCROLLS[j][2] and rnd.random() < 0.55:
                        j -= 1
                    s = r / SCROLLS[j][0] * rnd.uniform(0.93, 1.0)
                    turn = rnd.uniform(-0.35, 0.35) if SCROLLS[j][2] else rnd.uniform(0, TAU)
                    put('scrolls', f'Scroll{j}', frame, x, rnd.uniform(0.018, 0.050), z + r + k * r * 1.75, turn, (s, 1, s), [rnd.uniform(0.72, 1.05)] * 3)
                x += r * 2.02
        return
    x = -inner
    fits = lambda room: [i for i, b in enumerate(BOOKS) if height * 0.60 < b[1] < height - 0.012 and b[0] < room] or [i for i, b in enumerate(BOOKS) if b[1] < height - 0.012 and b[0] < room]
    while True:
        room = inner - x
        choice = fits(room)
        if room < 0.035 or not choice:
            break
        dice = rnd.random()
        if dice < 0.045 and room > 0.42:
            # A stack lying flat, spines to the room
            top, base = z, None
            for _ in range(rnd.randint(2, 4)):
                i = rnd.choice(choice)
                w, h, d, _r = BOOKS[i]
                if top + w > z + height - 0.03:
                    break
                base = base or h
                put('books', f'Book{i:02d}', frame, x + 0.012, rnd.uniform(0.012, 0.03), top + w / 2 + 0.0005, math.pi / 2, tint=shade(rnd.choice(LEATHER), 0.8, 1.2), cell=rnd.randrange(16))
                top += w + 0.0008
            x += 0.40
            continue
        if dice < 0.10 and room > 0.35:
            i = rnd.choice(choice)
            w, h, d, _r = BOOKS[i]
            lean = rnd.uniform(0.10, 0.24)
            # Leaning back on the books to its left
            put('books', f'Book{i:02d}', frame, x + h * math.sin(lean) + w / 2 * math.cos(lean), 0.03, z + w / 2 * math.sin(lean) + 0.0005, -lean, tint=shade(rnd.choice(LEATHER), 0.8, 1.2), cell=rnd.randrange(16))
            x += h * math.sin(lean) + w * math.cos(lean) + rnd.uniform(0.02, 0.10)
            continue
        run = rnd.randint(4, 11) if rnd.random() < 0.36 else 1
        i, cell = rnd.choice(choice), rnd.randrange(16)
        base = LEAD if rnd.random() < 0.36 else rnd.choice(LEATHER)
        y = rnd.uniform(0.018, 0.045)
        sz = rnd.uniform(0.95, 1.03)
        for _ in range(run):
            w = BOOKS[i][0] * sz
            if x + w > inner:
                break
            put('books', f'Book{i:02d}', frame, x + w / 2, y + rnd.uniform(-0.004, 0.004), z + 0.0005, 0, (sz, sz, min(sz, (height - 0.008) / BOOKS[i][1])), shade(base, 0.82, 1.18), cell)
            x += w + rnd.uniform(0.0002, 0.0012)


def bookcase(p, angle, z0, total, plinth, count):
    """Builds one bookcase and returns its shelves as (height, room above)."""
    shelves = []
    m = place(angle, CASE_R, z0)
    W, D = CASE_W, 0.36
    box = lambda w, d, h, x, y, z, bevel=0.003, grain='x', mat='walnut', seg=2: p.box(w, d, h, x, y, z, bevel, mat, m, grain, seg)
    planks = 8
    for i in range(planks):
        box(W / planks, 0.022, total - 0.1, -W / 2 + W * (i + 0.5) / planks, D - 0.012, total / 2, 0.003, 'z')
    for s in (-1, 1):
        x = s * (W / 2 - 0.046)
        box(0.090, D, total - 0.02, x, D / 2 + 0.002, total / 2, 0.004, 'z')
        lo, hi = plinth + 0.05, total - 0.22
        box(0.084, 0.022, hi - lo, x, -0.008, (lo + hi) / 2, 0.004, 'z')
        for dx in (-0.018, 0.0, 0.018):
            box(0.0115, 0.012, hi - lo - 0.10, x + dx, -0.020, (lo + hi) / 2, 0.0052, 'z', seg=4)
        box(0.090, 0.040, 0.06, x, -0.012, lo + 0.005, 0.006)
        box(0.090, 0.040, 0.05, x, -0.012, hi, 0.006)
    # Plinth with framed panels
    box(W, D, plinth - 0.03, 0, D / 2 - 0.012, plinth / 2, 0.004)
    box(W, 0.045, 0.085, 0, -0.018, 0.043, 0.006)
    box(W, 0.030, 0.022, 0, -0.022, 0.095, 0.010, seg=4)
    if plinth > 0.35:
        for s in (-1, 1):
            cx, w, zc, h = s * W / 4, W / 2 - 0.16, plinth / 2 + 0.035, plinth - 0.21
            for dz in (-1, 1):
                box(w + 0.03, 0.020, 0.020, cx, -0.015, zc + dz * h / 2, 0.008, seg=4)
            for dx in (-1, 1):
                box(0.020, 0.020, h + 0.03, cx + dx * w / 2, -0.015, zc, 0.008, 'z', seg=4)
            box(w - 0.07, 0.022, h - 0.07, cx, -0.013, zc, 0.010, seg=3)
    box(W, D + 0.045, 0.026, 0, D / 2 - 0.022, plinth, 0.009, seg=4)
    box(W, D + 0.020, 0.016, 0, D / 2 - 0.010, plinth - 0.021, 0.006, seg=3)
    # Cornice
    box(W, D + 0.01, 0.13, 0, D / 2 - 0.006, total - 0.125, 0.003)
    for d, h, z, b in ((0.030, 0.018, 0.180, 0.007), (0.022, 0.020, 0.066, 0.007), (0.055, 0.026, 0.045, 0.004), (0.078, 0.020, 0.022, 0.009), (0.094, 0.016, 0.006, 0.004)):
        box(W, D + d, h, 0, (D - d) / 2, total - z, b, seg=3)
    n = 46
    for i in range(n):
        box(0.028, 0.026, 0.026, -W / 2 + W * (i + 0.5) / n, -0.022, total - 0.090, 0.002, 'y')
    box(W - 0.20, 0.006, 0.007, 0, -0.012, total - 0.118, 0.002, None, 'gold')
    box(W - 0.20, 0.006, 0.004, 0, -0.012, total - 0.158, 0.0015, None, 'gold')
    space = total - 0.19 - plinth - 0.013
    weights = [1.2 - 0.40 * i / (count - 1) for i in range(count)]
    z = plinth + 0.013
    for i, k in enumerate(weights):
        h = space * k / sum(weights)
        if i:
            box(W - 0.17, D - 0.030, 0.024, 0, D / 2 - 0.004, z - 0.012, 0.002)
            box(W - 0.18, 0.010, 0.030, 0, 0.010, z - 0.013, 0.0045, seg=4)
        shelves.append((z, h - 0.027))
        # Numbered bronze plate on the shelf's edge
        if i:
            box(0.075, 0.003, 0.021, 0, 0.004, z - 0.013, 0.001, None, 'bronze')
        z += h
    return shelves


def cases():
    for name, z0, total, plinth, count, bays in (('CasesLower', 0, 5.98, 0.52, 13, TURNS[1:]), ('CasesUpper', GALLERY, 3.92, 0.26, 9, TURNS)):
        p = Piece(name, 'walnut', 'gold', 'bronze')
        shelves = [bookcase(p, k * BAY / 3, z0, total, plinth, count) for k in (-1, 0, 1)][0]
        p.build()
        for turn in bays:
            for k in (-1, 0, 1):
                for z, room in shelves:
                    fill(place(turn + k * BAY / 3, CASE_R, z0), z, room)


def ladder():
    p = Piece('Ladder', 'walnut', 'bronze')
    m = place(-BAY / 3 - 0.012, 10.42, 0) @ Matrix.Translation((0.30, 0, 0)) @ Matrix.Rotation(-math.radians(12.2), 4, 'X')
    H = 3.92
    for s in (-1, 1):
        p.box(0.034, 0.075, H, s * 0.225, 0, H / 2, 0.008, 'walnut', m, 'z', 3)
        p.box(0.040, 0.082, 0.05, s * 0.225, 0, 0.025, 0.004, 'bronze', m)
        p.tube([(s * 0.225, 0.02, H - 0.02), (s * 0.225, 0.06, H + 0.03), (s * 0.225, 0.13, H + 0.02), (s * 0.225, 0.16, H - 0.04)], 0.010, 10, 'bronze', m)
    for i in range(12):
        z = 0.30 + i * 0.30
        q = m @ Matrix.Translation((0, 0, z)) @ Matrix.Rotation(math.radians(12.2), 4, 'X')
        p.box(0.43, 0.095, 0.024, 0, 0, 0, 0.007, 'walnut', q, 'x', 3)
    p.build()


BENCH = 0.155
BENCHES = (1, 3, 5, 7, 9)


def bench():
    p = Piece('Bench', 'marble')
    m = place(BENCH, 7.55, 0)
    for s in (-1, 1):
        p.box(0.11, 0.40, 0.34, s * 0.52, 0, 0.21, 0.010, None, m, seg=3)
        p.box(0.15, 0.44, 0.045, s * 0.52, 0, 0.0225, 0.010, None, m, seg=3)
        p.box(0.15, 0.44, 0.030, s * 0.52, 0, 0.385, 0.012, None, m, seg=4)
        for f in (-1, 1):
            pts, rad = [], []
            for i in range(60):
                t = i / 59
                b = -math.pi / 2 + t * TAU * 2.2
                q = 0.062 * (1 - t) + 0.010
                pts.append((s * 0.52, f * 0.20 * 0.55 + math.cos(b) * q, 0.22 + math.sin(b) * q))
                rad.append(0.009 - 0.004 * t)
            for side in (-1, 1):
                p.tube([(a + side * 0.055, b_, c) for a, b_, c in pts], rad, 8, None, m)
    p.box(1.42, 0.46, 0.062, 0, 0, 0.431, 0.016, None, m, seg=5)
    p.build()
    top = 0.4625
    piles = {1: ((11, 0.06, 5), (8, -0.10, 0), (4, 0.16, 4)), 5: ((7, -0.12, 6), (3, 0.22, 2)), 7: ((10, 0.05, 9), (6, 0.3, 7), (1, -0.2, 8), (0, 0.1, 5))}
    for bay, pile in piles.items():
        m, z = place(BENCH + TURNS[bay], 7.55, 0), top
        for i, turn, dye in pile:
            w, h, d, _r = BOOKS[i]
            f = m @ Matrix.Translation((-0.30, 0, z + w / 2)) @ Matrix.Rotation(turn, 4, 'Z')
            put('books', f'Book{i:02d}', f, -h / 2, -d / 2, 0, math.pi / 2, tint=LEATHER[dye], cell=i % 4)
            z += w + 0.0008
    for bay, turn in ((1, 1.25), (3, 1.75), (9, 1.4)):
        put('scrolls', 'Scroll0', place(BENCH + TURNS[bay], 7.55, 0) @ Matrix.Rotation(turn, 4, 'Z'), 0.02, -0.40, top + 0.040, 0.6)


def clear():
    for block in (bpy.data.objects, bpy.data.meshes, bpy.data.materials):
        for x in list(block):
            block.remove(x)


def export(blend):
    """Writes each piece as its own file, and the whole as a Blender file."""
    (OUT / 'mesh').mkdir(parents=True, exist_ok=True)
    for name, ob in Piece.made.items():
        for o in bpy.context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.export_scene.gltf(filepath=str(OUT / 'mesh' / f'{name}.glb'), use_selection=True, export_materials='EXPORT', export_tangents=False, export_yup=True, export_animations=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
    print(f'{time.time() - START:.1f}s done')


def main():
    clear()
    for i, b in enumerate(BOOKS):
        book(i, *b)
    for i, s in enumerate(SCROLLS):
        scroll(i, *s)
    for f in (entablature, names, column, piers, upper_cornice, dome, wall, balustrade, lamp, floor, pool, tree, door, amphora, armillary, cases, ladder, bench):
        f()
    # Which way each piece is turned, in degrees; anything not listed stands once, as modelled
    turns = {name: TURNS for name in ('Entablature', 'Columns', 'Piers', 'Cornice', 'Coffers', 'Balustrade', 'Lamp', 'Flames', 'Floor', 'CasesUpper')}
    turns |= {f'Name{i}': [t] for i, t in enumerate(TURNS)}
    turns |= {'CasesLower': TURNS[1:], 'Door': TURNS[:1], 'Armillary': [TURNS[8]], 'Bench': [TURNS[i] for i in BENCHES], 'Ladder': [TURNS[i] for i in (1, 4, 7)],
              'Amphora': [TURNS[0] + VASE, TURNS[0] - VASE, TURNS[4] + VASE, TURNS[5] - VASE, TURNS[9] + VASE, TURNS[6] - VASE]}
    LAYOUT['turns'] = {k: [round(math.degrees(t), 4) for t in v] for k, v in turns.items()}
    (OUT / 'layout.json').write_text(json.dumps(LAYOUT))
    print({k: len(v) for k, v in LAYOUT.items()})
    for old in (OUT / 'mesh').glob('*.glb'):
        if not old.stem.startswith('Mnemon'):
            old.unlink()
    export(OUT / 'library.blend')


if __name__ == '__main__':
    main()
