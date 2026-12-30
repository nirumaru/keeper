"""Turns the scanned plants and stones of art/src into models and textures for the game.

    python scans.py [name ...]

Single trees, bushes, logs and rocks come over one by one. Grass, flowers and undergrowth are gathered
into beds a few metres wide, so a meadow needs thousands of copies, not millions.
Each point carries in its second texture coordinates how far the wind moves it, and a random number.
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

import glb

HERE = Path(__file__).parent
SRC, OUT, TEX = HERE / 'src' / 'models', HERE / 'out' / 'plants', HERE / 'out' / 'tex'
# glTF part names, shortened: (material, whether it is cut out of its picture)
unit = lambda a: a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-9)


@lru_cache
def read(model):
    """Every piece of a scan: {piece: [(material, points, normals, picture coordinates, triangles)]}, Z up, root at the origin."""
    base = SRC / model
    doc = json.loads((base / f'{model}.gltf').read_text(encoding='utf8'))
    raw = [np.fromfile(base / b['uri'], np.uint8) for b in doc['buffers']]

    def data(i):
        a = doc['accessors'][i]
        v = doc['bufferViews'][a['bufferView']]
        kind = {5120: 'i1', 5121: 'u1', 5122: 'i2', 5123: 'u2', 5125: 'u4', 5126: 'f4'}[a['componentType']]
        w = dict(SCALAR=1, VEC2=2, VEC3=3, VEC4=4)[a['type']]
        at, size = v.get('byteOffset', 0) + a.get('byteOffset', 0), np.dtype(kind).itemsize * w
        gap = v.get('byteStride', size)
        buf = raw[v['buffer']]
        if gap == size:
            return np.frombuffer(buf, kind, a['count'] * w, at).reshape(-1, w)
        return np.lib.stride_tricks.as_strided(np.frombuffer(buf, 'u1', offset=at)[:gap * (a['count'] - 1) + size], (a['count'], size), (gap, 1)).copy().view(kind).reshape(-1, w)
    out = {}
    for node in doc['nodes']:
        if 'mesh' not in node:
            continue
        s, q = np.array(node.get('scale', [1, 1, 1])), np.array(node.get('rotation', [0, 0, 0, 1]))
        x, y, z, w = q
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        up = lambda a: np.stack([a[:, 0], -a[:, 2], a[:, 1]], 1)
        parts = []
        for p in doc['meshes'][node['mesh']]['primitives']:
            A = p['attributes']
            name = doc['materials'][p['material']]['name']
            points = data(A['POSITION']).astype(float)
            flat = data(A['TEXCOORD_0']).astype(float) if 'TEXCOORD_0' in A else np.zeros((len(points), 2))
            parts.append((name, up(points * s @ turn.T), up(data(A['NORMAL']).astype(float) @ turn.T), flat, data(p['indices']).reshape(-1, 3).astype(np.int64)))
        out[node['name'].replace('_LOD0', '')] = parts
    return out


def pictures(model, only=None):
    """Colour with the cut-out in its fourth channel, normals the way Unreal reads them, and shade, roughness, metal."""
    doc = json.loads((SRC / model / f'{model}.gltf').read_text(encoding='utf8'))
    where = lambda t: SRC / model / doc['images'][doc['textures'][t['index']]['source']]['uri']
    for m in doc['materials']:
        if only and m['name'] not in only:
            continue
        p = m['pbrMetallicRoughness']
        c = where(p['baseColorTexture'])
        colour = cv2.imread(str(c))
        cut = next((f for f in (c.with_name(c.name.replace('_diff', k)) for k in ('_alpha', '_opacity')) if f.exists()), None)
        if cut is not None:
            a = cv2.resize(cv2.imread(str(cut), 0), colour.shape[1::-1])
            # Carry the leaf's colour out past its edge, so no dark rim shows from afar
            inside = a > 128
            fill, w = colour.astype(np.float32) * inside[..., None], inside.astype(np.float32)
            for k in (3, 9, 27, 81):
                b, bw = cv2.blur(fill, (k, k)), cv2.blur(w, (k, k))
                fill = np.where((w > 0)[..., None], fill, b / np.maximum(bw, 1e-6)[..., None] * (bw > 1e-6)[..., None])
                w = np.maximum(w, (bw > 1e-6).astype(np.float32))
            colour = np.dstack([np.clip(fill, 0, 255).astype(np.uint8), a])
        n = cv2.imread(str(where(m['normalTexture'])))
        n[..., 1] = 255 - n[..., 1]
        r = cv2.imread(str(where(p['metallicRoughnessTexture'])))
        side = min(2048, colour.shape[0])
        small = lambda a, k: a if a.shape[0] <= k else cv2.resize(a, (k, k), interpolation=cv2.INTER_AREA)
        name = short(m['name'])
        cv2.imwrite(str(TEX / f's_{name}_C.png'), small(colour, side), [cv2.IMWRITE_PNG_COMPRESSION, 2])
        cv2.imwrite(str(TEX / f's_{name}_N.png'), small(n, side), [cv2.IMWRITE_PNG_COMPRESSION, 2])
        cv2.imwrite(str(TEX / f's_{name}_R.png'), small(r, side // 2), [cv2.IMWRITE_PNG_COMPRESSION, 2])


def ground(name):
    """Pictures of earth, stone and litter that repeat across the land."""
    get = lambda k: cv2.imread(str(next(SRC.with_name('textures').glob(f'{name}_{k}.*'))))
    c, n, r = get('C'), get('N'), get('R')
    n[..., 1] = 255 - n[..., 1]
    small = lambda a, k: a if a.shape[0] <= k else cv2.resize(a, (k, k), interpolation=cv2.INTER_AREA)
    for k, a, side in (('C', c, 2048), ('N', n, 2048), ('R', r, 1024)):
        cv2.imwrite(str(TEX / f'g_{name}_{k}.png'), small(a, side), [cv2.IMWRITE_PNG_COMPRESSION, 2])
    lin = (c[::8, ::8, ::-1] / 255.0) ** 2.2
    return f'{name}: mean colour {np.round(lin.mean((0, 1)), 3).tolist()}'


def short(name):
    return {'drone_rock_02': 'namaqualand_cliff_02', 'boulder_02': 'namaqualand_boulder_02'}.get(name, name)


LEAFY = ('twig', 'leaves', 'fern', 'shrub', 'grass', 'celandine', 'dandelion', 'nettle', 'periwinkle', 'moss_01', 'weed', 'sorrel', 'searsia')
leafy = lambda m: any(k in m for k in LEAFY) and 'moss_set' not in m


def put(name, parts):
    """Writes one model. parts: (material, points, normals, picture coordinates, sway and random, triangles)"""
    OUT.mkdir(parents=True, exist_ok=True)
    by = {}
    for m, p, n, uv, w, t in parts:
        q = by.setdefault('s_' + short(m), [[], [], [], [], [], 0])
        for k, a in enumerate((p, n, uv, w, t + q[5])):
            q[k].append(a)
        q[5] += len(p)
    glb.write(OUT / f'{name}.glb', [(m, np.concatenate(q[0]), unit(np.concatenate(q[1])), [np.concatenate(q[2]), np.concatenate(q[3])], np.concatenate(q[4])) for m, q in by.items()])
    return f'{name}: {sum(len(t) for q in by.values() for t in q[4]):,} triangles'


def tree(name, model, piece, sink=0.0):
    parts = read(model)[piece]
    high = max(p[:, 2].max() for _, p, *_ in parts)
    foot = np.concatenate([p[p[:, 2] < 0.6, :2] for m, p, *_ in parts if not leafy(m)] or [np.zeros((1, 2))])
    mid = np.median(foot, axis=0) if len(foot) else np.zeros(2)
    rng, out = np.random.default_rng(len(name)), []
    for m, p, n, uv, t in parts:
        p = p - [mid[0], mid[1], sink]
        r = np.hypot(p[:, 0], p[:, 1])
        s = np.clip(p[:, 2] / high, 0, 1) ** 1.3 * 0.55 + (np.clip(r / 6, 0, 0.45) * np.clip(p[:, 2] / high, 0, 1) if high > 2 else 0.4 * np.clip(p[:, 2] / high, 0, 1))
        # Sprays of leaves share a number, by the place they grow
        k = np.floor(p / 0.7).astype(np.int64)
        lot = ((k[:, 0] * 73856093) ^ (k[:, 1] * 19349663) ^ (k[:, 2] * 83492791)) % 1009 / 1009
        out.append((m, p, n, uv, np.stack([s, lot], 1), t))
    return put(name, out)


def bed(name, seed, size, recipe):
    """A patch of ground cover. recipe: (scan, piece or part of its name, how many, smallest, largest, how high the wind takes it)"""
    rng, out = np.random.default_rng(seed), []
    tufts = rng.uniform(-size / 2, size / 2, (int(size * size * 1.6), 2))
    for model, piece, count, a, b, sway in recipe:
        kinds = [k for k in read(model) if piece in k]
        assert kinds, (model, piece, list(read(model)))
        for i in range(count):
            parts = read(model)[kinds[rng.integers(len(kinds))]]
            at = tufts[rng.integers(len(tufts))] + rng.normal(0, 0.22, 2) if rng.random() < 0.6 else rng.uniform(-size / 2, size / 2, 2)
            at = (at + size / 2) % size - size / 2
            q, s = rng.uniform(0, 2 * np.pi), rng.uniform(a, b)
            c, d = np.cos(q), np.sin(q)
            R = np.array([[c, -d, 0], [d, c, 0], [0, 0, 1]])
            lot = rng.random()
            for m, p, n, uv, t in parts:
                p0 = p - [*(p[:, :2].min(0) + p[:, :2].max(0)) / 2, 0]
                P = p0 @ R.T * s + [at[0], at[1], -0.02 * s]
                # Lit as one soft meadow, not as single cards
                N = unit(n @ R.T * 0.35 + np.array([0, 0, 1.0]))
                out.append((m, P, N, uv, np.stack([np.clip(P[:, 2] * sway, 0, 1), np.full(len(P), lot)], 1), t))
    return put(name, out)


TREES = {'Fir0': ('fir_tree_01', 'fir_tree_01_a', 0.3), 'Fir1': ('fir_tree_01', 'fir_tree_01_b', 0.3), 'Fir2': ('fir_tree_01', 'fir_tree_01_c', 0.3),
         'Pine0': ('pine_tree_01', 'pine_tree_01_a', 0.3), 'Pine1': ('pine_tree_01', 'pine_tree_01_b', 0.3), 'Pine2': ('pine_tree_01', 'pine_tree_01_c', 0.3),
         'Spruce0': ('fir_sapling_medium', 'fir_sapling_medium_a', 0), 'Spruce1': ('fir_sapling_medium', 'fir_sapling_medium_b', 0), 'Spruce2': ('fir_sapling_medium', 'fir_sapling_medium_c', 0),
         'Larch0': ('pine_sapling_medium', 'pine_sapling_medium_a', 0), 'Larch1': ('pine_sapling_medium', 'pine_sapling_medium_b', 0), 'Larch2': ('pine_sapling_medium', 'pine_sapling_medium_c', 0),
         'Olive0': ('island_tree_01', 'island_tree_01', 0.05), 'Olive1': ('island_tree_02', 'island_tree_02', 0.05), 'Olive2': ('island_tree_03', 'island_tree_03', 0.05),
         'Broad0': ('jacaranda_tree', 'jacaranda_tree', 0.15), 'Ash0': ('tree_small_02', 'tree_small_02', 0.05),
         'FirChild0': ('fir_sapling', 'fir_sapling_a', 0), 'FirChild1': ('fir_sapling', 'fir_sapling_b', 0), 'PineChild0': ('pine_sapling_small', 'pine_sapling_small_a', 0), 'PineChild1': ('pine_sapling_small', 'pine_sapling_small_c', 0)}
BUSHES = {'Laurel0': ('searsia_burchellii', 'searsia_burchellii_large', 0), 'Laurel1': ('searsia_burchellii', 'searsia_burchellii_medium', 0), 'Myrtle0': ('searsia_lucida', 'searsia_lucida_a', 0), 'Myrtle1': ('searsia_lucida', 'searsia_lucida_c', 0), 'Myrtle2': ('searsia_lucida', 'searsia_lucida_d', 0),
          'Briar0': ('shrub_02', 'shrub_02_a', 0), 'Briar1': ('shrub_02', 'shrub_02_c', 0), 'Fern0': ('fern_02', 'fern_02_b', 0), 'Fern1': ('fern_02', 'fern_02_c', 0), 'Fern2': ('fern_02', 'fern_02_a', 0)}
STONES = {'Log0': ('dead_tree_trunk', 'dead_tree_trunk', 0.05), 'Log1': ('dead_tree_trunk_02', 'dead_tree_trunk_02', 0.1), 'Stump0': ('tree_stump_01', 'tree_stump_01', 0.05), 'Stump1': ('tree_stump_02', 'tree_stump_02', 0.05), 'Roots0': ('root_cluster_01', 'root_cluster_01', 0.05),
          'Boulder0': ('boulder_01', 'boulder_01', 0.1), 'Boulder1': ('namaqualand_boulder_02', 'boulder_02', 0.1), 'Boulder2': ('namaqualand_boulder_05', 'namaqualand_boulder_05', 0.1), 'Crag0': ('mountainside', 'mountainside', 0.5), 'Crag1': ('rock_face_01', 'rock_face_01', 0.2), 'Crag2': ('rock_face_02', 'rock_face_02', 0.2),
          **{f'Mossy{i}': ('rock_moss_set_01', f'rock_moss_set_01_rock0{i + 1}', 0.05) for i in range(6)}, 'Mossy6': ('rock_moss_set_02', 'rock_moss_set_02_rock07', 0.05), 'Mossy7': ('rock_moss_set_02', 'rock_moss_set_02_rock08', 0.05)}
G1, G2, BERM = 'grass_medium_01', 'grass_medium_02', 'grass_bermuda_01'
BEDS = {
    'Turf0': (1, 2.6, [(BERM, 'medium', 170, 0.9, 1.7, 2.5), (G1, 'small', 130, 0.8, 1.4, 2), (G1, 'mid', 60, 0.6, 1.0, 1.6), ('dandelion_01', '01_c', 3, 0.8, 1.1, 2), ('celandine_01', '_c', 3, 0.8, 1.2, 2)]),
    'Turf1': (2, 2.6, [(G1, 'mid', 130, 0.8, 1.3, 1.6), (G1, 'large', 34, 0.7, 1.1, 1.4), (BERM, 'medium', 110, 0.9, 1.6, 2.5), (G1, 'tall', 40, 0.7, 1.1, 1.3)]),
    'Tall0': (3, 2.8, [(G2, '', 130, 0.8, 1.3, 1.0), (G1, 'large', 40, 0.9, 1.3, 1.3), (G1, 'mid', 60, 0.9, 1.3, 1.5), (G1, 'tall', 60, 0.9, 1.4, 1.1)]),
    'Tall1': (4, 2.8, [(G2, '', 90, 0.7, 1.1, 1.0), (G1, 'tall', 80, 0.9, 1.5, 1.1), (G1, 'mid', 90, 0.9, 1.3, 1.5), ('weed_plant_02', '', 5, 0.7, 1.0, 1)]),
    'Flowers0': (5, 2.6, [(G1, 'mid', 90, 0.8, 1.2, 1.6), (G1, 'small', 90, 0.8, 1.3, 2), ('celandine_01', '', 26, 0.9, 1.4, 2), ('dandelion_01', '', 12, 0.9, 1.3, 2)]),
    'Floor0': (6, 3.0, [('fern_02', '', 5, 0.8, 1.5, 1.0), ('moss_01', '', 60, 1.2, 2.2, 0), ('nettle_plant', '', 16, 1.3, 2.2, 1), ('shrub_sorrel_01', '', 24, 0.9, 1.5, 1.5), (G1, 'small', 24, 0.7, 1.1, 2)]),
    'Floor1': (7, 3.0, [('periwinkle_plant', '', 12, 0.9, 1.5, 1.0), ('shrub_03', '', 9, 0.9, 1.6, 1), ('shrub_04', '', 5, 0.8, 1.2, 1), ('moss_01', '', 50, 1.2, 2.0, 0), (G1, 'small', 40, 0.7, 1.2, 2), (G1, 'mid', 10, 0.7, 1.0, 1.6)]),
    'Litter0': (8, 3.0, [('dry_branches_medium_01', '', 4, 0.7, 1.2, 0), ('bark_debris_01', '', 2, 0.6, 1.0, 0), ('moss_01', '', 30, 1.2, 2.0, 0), ('shrub_sorrel_01', '', 14, 0.9, 1.4, 1.5), ('rock_07', '', 2, 0.7, 1.5, 0), ('rock_09', '', 3, 0.8, 1.8, 0)]),
}


def make(name):
    if name in BEDS:
        seed, size, recipe = BEDS[name]
        return bed(name, seed, size, recipe)
    return tree(name, *{**TREES, **BUSHES, **STONES}[name])


if __name__ == '__main__':
    every = [*TREES, *BUSHES, *STONES, *BEDS]
    names = [n for n in sys.argv[1:] if n not in ('pictures', 'models')] or every * (sys.argv[1:] != ['pictures'])
    if 'pictures' in sys.argv or not sys.argv[1:]:
        with ProcessPoolExecutor(6) as pool:
            list(pool.map(pictures, sorted(f.name for f in SRC.iterdir())))
            for line in pool.map(ground, sorted({f.stem[:-2] for f in SRC.with_name('textures').iterdir()})):
                print(line)
    with ProcessPoolExecutor(4) as pool:
        for line in pool.map(make, names):
            print(line, flush=True)
