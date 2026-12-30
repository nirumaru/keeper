"""Fetches what the world is made from: a real valley and scanned plants, stones and ground.

    python fetch.py [land] [photos] [models] [textures]

The land is Yosemite Valley and the mountains round it, measured by the US Geological Survey (public
domain). The scans are from Poly Haven (CC0). Everything lands in art/src, which git leaves out.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

SRC = Path(__file__).parent / 'src'
AGENT = {'User-Agent': 'asset-fetch/1.0'}
# The middle of the fetched squares: Tunnel View, in metres of UTM zone 11 north
CENTRE = (263980.0, 4177900.0)
# name: (cells across, metres per cell, pieces per side)
SQUARES = {'far': (2048, 75.0, 1), 'mid': (6000, 5.0, 6), 'near': (8000, 1.5, 8)}
# name: (cells across, metres per cell, zoom of the web's map tiles)
PHOTOS = {'near': (8000, 1.5, 16), 'mid': (8000, 3.75, 15), 'far': (6000, 26.0, 12)}

MODELS = {'fir_tree_01': '2k', 'fir_sapling_medium': '2k', 'fir_sapling': '2k', 'pine_tree_01': '2k', 'pine_sapling_medium': '2k', 'pine_sapling_small': '2k', 'island_tree_01': '2k', 'island_tree_02': '2k', 'island_tree_03': '2k',
          'jacaranda_tree': '2k', 'tree_small_02': '2k', 'dead_tree_trunk': '2k', 'dead_tree_trunk_02': '2k', 'tree_stump_01': '2k', 'tree_stump_02': '2k', 'pine_roots': '1k', 'root_cluster_01': '1k', 'fern_02': '2k',
          'grass_medium_01': '2k', 'grass_medium_02': '4k', 'grass_bermuda_01': '2k', 'celandine_01': '2k', 'dandelion_01': '2k', 'nettle_plant': '2k', 'periwinkle_plant': '2k', 'moss_01': '2k', 'shrub_01': '2k', 'shrub_02': '2k',
          'shrub_03': '2k', 'shrub_04': '2k', 'shrub_sorrel_01': '2k', 'weed_plant_02': '2k', 'boulder_01': '4k', 'rock_moss_set_01': '4k', 'rock_moss_set_02': '4k', 'rock_07': '2k', 'rock_09': '2k', 'bark_debris_01': '1k',
          'dry_branches_medium_01': '2k', 'searsia_burchellii': '2k', 'searsia_lucida': '2k', 'mountainside': '4k', 'namaqualand_boulder_02': '2k', 'namaqualand_boulder_05': '2k', 'namaqualand_cliff_02': '2k', 'rock_face_01': '2k', 'rock_face_02': '2k'}
TEXTURES = {'forrest_ground_01': '4k', 'leaves_forest_ground': '2k', 'forest_ground_04': '2k', 'aerial_grass_rock': '2k', 'rocky_terrain_02': '2k', 'cliff_side': '4k', 'rock_face_03': '4k', 'coast_sand_rocks_02': '2k', 'ganges_river_pebbles': '2k',
            'rocky_trail': '2k', 'snow_02': '2k', 'bark_brown_02': '2k', 'pine_bark': '2k', 'grass_path_2': '2k', 'mossy_rock': '2k'}


def get(url, tries=5):
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=90).read()
        except Exception as e:
            why = e
            time.sleep(2 + 4 * i)
    raise RuntimeError(f'{url[:120]}: {why}')


def square(service, grid, spec, extra):
    n, d, k = spec
    out, size = SRC / service[1] / f'{grid}.npy', n // k
    if out.exists():
        return f'{grid} is here'
    out.parent.mkdir(parents=True, exist_ok=True)

    def piece(ij):
        i, j = ij
        x0, y1 = CENTRE[0] - n * d / 2 + i * size * d, CENTRE[1] + n * d / 2 - j * size * d
        q = dict(bbox=f'{x0},{y1 - size * d},{x0 + size * d},{y1}', bboxSR=26911, imageSR=26911, size=f'{size},{size}', format='tiff', interpolation='RSP_BilinearInterpolation', f='image', **extra)
        a = cv2.imdecode(np.frombuffer(get(service[0] + '/exportImage?' + urllib.parse.urlencode(q)), np.uint8), cv2.IMREAD_UNCHANGED)
        assert a is not None and a.shape[:2] == (size, size), f'{grid} {ij}: not a picture'
        return i, j, a
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(piece, [(i, j) for i in range(k) for j in range(k)]))
    whole = np.zeros((n, n) + got[0][2].shape[2:], got[0][2].dtype)
    for i, j, a in got:
        whole[j * size:(j + 1) * size, i * size:(i + 1) * size] = a
    # South first, as the grids of terrain.py run
    np.save(out, whole[::-1])
    return f'{service[1]} {grid}: {whole.shape} {whole.dtype}, {whole.min():.0f} to {whole.max():.0f}'


def land():
    with ThreadPoolExecutor(3) as pool:
        for line in pool.map(lambda g: square(('https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer', 'land'), g, SQUARES[g], dict(pixelType='F32')), SQUARES):
            print(line, flush=True)


def degrees(e, n):
    """UTM zone 11 north, back to longitude and latitude."""
    a, f, k = 6378137.0, 1 / 298.257222101, 0.9996
    e2 = f * (2 - f)
    ep, e1 = e2 / (1 - e2), (1 - np.sqrt(1 - e2)) / (1 + np.sqrt(1 - e2))
    m = n / k / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    p = m + (1.5 * e1 - 27 * e1 ** 3 / 32) * np.sin(2 * m) + (21 * e1 ** 2 / 16) * np.sin(4 * m) + (151 * e1 ** 3 / 96) * np.sin(6 * m)
    c, t = ep * np.cos(p) ** 2, np.tan(p) ** 2
    w = 1 - e2 * np.sin(p) ** 2
    N, R = a / np.sqrt(w), a * (1 - e2) / w ** 1.5
    d = (e - 500000) / (N * k)
    lat = p - N * np.tan(p) / R * (d ** 2 / 2 - (5 + 3 * t + 10 * c - 4 * c ** 2 - 9 * ep) * d ** 4 / 24)
    lon = (d - (1 + 2 * t + c) * d ** 3 / 6 + (5 - 2 * c + 28 * t) * d ** 5 / 120) / np.cos(p)
    return np.degrees(lon) - 117, np.degrees(lat)


def photos():
    """Aerial photographs of the same squares, from the survey's picture tiles."""
    base = 'https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile'
    for grid, (n, d, zoom) in PHOTOS.items():
        out = SRC / 'photo' / f'{grid}.npy'
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        # Where each point falls on the web's map; smooth enough to work out on a coarse mesh
        k = 65
        t = (np.linspace(0, n, k) - n / 2) * d
        lon, lat = degrees(CENTRE[0] + t[None], CENTRE[1] + t[:, None])
        s = 256 * 2 ** zoom
        u = np.broadcast_to((lon + 180) / 360 * s, (k, k))
        v = (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * s
        x0, y0, x1, y1 = int(u.min() // 256), int(v.min() // 256), int(u.max() // 256), int(v.max() // 256)
        whole = np.zeros(((y1 - y0 + 1) * 256, (x1 - x0 + 1) * 256, 3), np.uint8)

        def tile(ij):
            i, j = ij
            a = cv2.imdecode(np.frombuffer(get(f'{base}/{zoom}/{j}/{i}'), np.uint8), cv2.IMREAD_COLOR)
            whole[(j - y0) * 256:(j - y0 + 1) * 256, (i - x0) * 256:(i - x0 + 1) * 256] = a
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(tile, [(i, j) for i in range(x0, x1 + 1) for j in range(y0, y1 + 1)]))
        q = np.arange(n) + 0.5
        fine = lambda a: cv2.remap(a.astype(np.float32), *[m.astype(np.float32) for m in np.meshgrid(q / n * (k - 1), q / n * (k - 1))], cv2.INTER_LINEAR)
        picture = cv2.remap(whole, fine(u - x0 * 256) - 0.5, fine(v - y0 * 256) - 0.5, cv2.INTER_LINEAR)
        np.save(out, picture)
        print(f'photo {grid}: {(x1 - x0 + 1) * (y1 - y0 + 1)} tiles', flush=True)


def fetch(url, to, size):
    if not (to.exists() and to.stat().st_size == size):
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(get(url))
        assert to.stat().st_size == size, f'{to} came broken'
    return size


def scans(names, pick):
    jobs = []
    for name in names:
        info = json.loads(get(f'https://api.polyhaven.com/files/{name}'))
        jobs += pick(name, info, names[name])
    print(f'{len(jobs)} files, {sum(j[2] for j in jobs) / 1e6:.0f} MB', flush=True)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda j: fetch(*j), jobs))
    print('all here', flush=True)


def models():
    def pick(name, info, res):
        g = info['gltf'][res]['gltf']
        cuts = [info[k][res]['jpg'] for k in info if k.lower().endswith(('alpha', 'opacity', 'dry_diff'))]
        return [(f['url'], SRC / 'models' / name / 'textures' / Path(f['url']).name, f['size']) for f in cuts] + [(g['url'], SRC / 'models' / name / f'{name}.gltf', g['size'])] + [(v['url'], SRC / 'models' / name / k, v['size']) for k, v in g['include'].items()]
    scans(MODELS, pick)


def textures():
    def pick(name, info, res):
        out = []
        for key, short in (('Diffuse', 'C'), ('nor_gl', 'N'), ('arm', 'R'), ('Displacement', 'D')):
            if key in info:
                f = info[key][res]
                f = f.get('jpg') or f['png']
                out.append((f['url'], SRC / 'textures' / f'{name}_{short}{Path(f["url"]).suffix}', f['size']))
        return out
    scans(TEXTURES, pick)


if __name__ == '__main__':
    for what in sys.argv[1:] or ['land', 'photos', 'models', 'textures']:
        globals()[what]()
