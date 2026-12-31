"""Writes models straight from arrays, for shapes too big or too many to build in Blender."""
import json
import struct

import numpy as np


def write(path, parts):
    """parts: (material, points, normals, uvs, triangles), with Z up and metres. uvs may be one set or a list of sets."""
    blob, views, access, prims, mats = [], [], [], [], []
    size = 0

    def add(a, kind, target, bounds=False):
        nonlocal size
        raw = a.tobytes()
        raw += b'\0' * (-len(raw) % 4)
        views.append(dict(buffer=0, byteOffset=size, byteLength=len(raw), target=target))
        size += len(raw)
        blob.append(raw)
        x = dict(bufferView=len(views) - 1, componentType=5125 if target == 34963 else 5126, count=a.size if target == 34963 else len(a), type=kind)
        if bounds:
            x |= dict(min=a.min(0).tolist(), max=a.max(0).tolist())
        access.append(x)
        return len(access) - 1
    for mat, p, n, uv, tri in parts:
        turn = lambda a: np.stack([a[:, 0], a[:, 2], -a[:, 1]], 1).astype('<f4')
        at = dict(POSITION=add(turn(np.asarray(p)), 'VEC3', 34962, True), NORMAL=add(turn(np.asarray(n)), 'VEC3', 34962))
        for i, u in enumerate(uv if isinstance(uv, list) else [uv]):
            at[f'TEXCOORD_{i}'] = add(np.asarray(u).astype('<f4'), 'VEC2', 34962)
        if mat not in mats:
            mats.append(mat)
        prims.append(dict(attributes=at, indices=add(np.asarray(tri).astype('<u4').ravel(), 'SCALAR', 34963), material=mats.index(mat)))
    doc = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0, name=path.stem)], meshes=[dict(name=path.stem, primitives=prims)],
               materials=[dict(name=m) for m in mats], accessors=access, bufferViews=views, buffers=[dict(byteLength=size)])
    head = json.dumps(doc, separators=(',', ':')).encode()
    head += b' ' * (-len(head) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<4sII', b'glTF', 2, 28 + len(head) + size) + struct.pack('<I4s', len(head), b'JSON') + head + struct.pack('<I4s', size, b'BIN\0'))
        for raw in blob:
            f.write(raw)


def points(path):
    """Just the points of a model written here, Z up again."""
    raw = open(path, 'rb').read()
    n = struct.unpack('<I', raw[12:16])[0]
    doc = json.loads(raw[20:20 + n])
    a = doc['accessors'][doc['meshes'][0]['primitives'][0]['attributes']['POSITION']]
    p = np.frombuffer(raw, '<f4', a['count'] * 3, 28 + n + doc['bufferViews'][a['bufferView']]['byteOffset']).reshape(-1, 3)
    return np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1)
