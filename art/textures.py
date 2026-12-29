"""Computes every surface texture for the library. Usage: python textures.py [name ...]

Noise is shaped in the frequency domain, so every texture tiles without a seam.
Each surface gives <name>_C (colour), <name>_N (normal, DirectX) and <name>_R
(red: crevices, green: roughness, blue: height).
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / 'out' / 'tex'
N = 4096


def spectrum(seed, slope=2.0, lo=1.0, hi=None, ax=1.0, ay=1.0, n=N):
    """Tiling noise, mean 0 and deviation 1. Features are `ax`, `ay` times finer along x and y."""
    rng = np.random.default_rng(seed)
    f = np.fft.rfft2(rng.standard_normal((n, n), dtype=np.float32))
    fx = np.fft.rfftfreq(n, 1 / n).astype(np.float32)[None, :] / ax
    fy = np.fft.fftfreq(n, 1 / n).astype(np.float32)[:, None] / ay
    q = np.sqrt(fx * fx + fy * fy)
    g = np.maximum(q, 1e-3) ** (-slope / 2)
    g *= 1 - np.exp(-((q / lo) ** 4))
    if hi:
        g *= np.exp(-((q / hi) ** 2))
    g[0, 0] = 0
    out = np.fft.irfft2(f * g, s=(n, n)).astype(np.float32)
    return out / out.std()


def warp(img, dx, dy):
    """Moves an image by dx, dy pixels, wrapping at the edges."""
    n = img.shape[0]
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    return cv2.remap(img, np.mod(x + dx, n), np.mod(y + dy, n), cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def rgb(*c):
    return np.array(c, np.float32) / 255


def mix(a, b, t):
    return a + (b - a) * t[..., None]


def blur(img, s):
    k = int(s * 4) | 1
    p = k
    big = cv2.copyMakeBorder(img, p, p, p, p, cv2.BORDER_WRAP)
    return cv2.GaussianBlur(big, (k, k), s)[p:-p, p:-p]


def cells(seed, count, n=N):
    """Distance to the nearest seed point, distance to the cell edge, and a random id. Tiles."""
    rng = np.random.default_rng(seed)
    g = int(np.sqrt(count))
    s = n / g
    gy, gx = np.mgrid[0:g, 0:g]
    pts = np.stack([(gx + rng.random((g, g)) * 0.95) * s, (gy + rng.random((g, g)) * 0.95) * s], -1).astype(np.float32)
    ids = rng.random((g, g)).astype(np.float32)
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    cx, cy = (x // s).astype(np.int32), (y // s).astype(np.int32)
    d1 = np.full((n, n), 1e9, np.float32)
    d2 = d1.copy()
    who = np.zeros((n, n), np.float32)
    for oy in range(-1, 2):
        for ox in range(-1, 2):
            jx, jy = (cx + ox) % g, (cy + oy) % g
            p = pts[jy, jx]
            dx = p[..., 0] + ((cx + ox) - jx) * s - x
            dy = p[..., 1] + ((cy + oy) - jy) * s - y
            d = np.sqrt(dx * dx + dy * dy)
            near = d < d1
            d2 = np.where(near, d1, np.minimum(d2, d))
            who = np.where(near, ids[jy, jx], who)
            d1 = np.minimum(d1, d)
    return d1 / s, (d2 - d1) / s, who


def save(name, colour, height, rough, metres, relief):
    """`relief` is how many millimetres one unit of height stands for."""
    n = height.shape[0]
    px = metres * 1000 / n
    h = height * relief
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * px)
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * px)
    nz = 1 / np.sqrt(dx * dx + dy * dy + 1)
    normal = np.stack([-dx * nz, -dy * nz, nz], -1) * 0.5 + 0.5
    hollow = blur(h, 14) - h
    ao = np.clip(1 - np.maximum(hollow, 0) / (hollow.std() * 5 + 1e-6), 0.25, 1)
    hh = (h - h.min()) / (np.ptp(h) + 1e-6)
    to8 = lambda a: (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
    for suffix, img in (('C', colour), ('N', normal), ('R', np.stack([ao, rough, hh], -1))):
        cv2.imwrite(str(OUT / f'{name}_{suffix}.png'), to8(img)[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 3])


def vein(seed, lo, width, bend=120.0):
    """Thin branching lines, where warped noise crosses zero."""
    a = spectrum(seed, 5.4, lo)
    a = warp(a, spectrum(seed + 1, 3.6, 2) * bend, spectrum(seed + 2, 3.6, 2) * bend)
    gx, gy = np.gradient(a)
    slope = blur(np.sqrt(gx * gx + gy * gy), 6) + 1e-4
    return np.exp(-np.abs(a) / slope / width)


def marble():
    cloud = spectrum(11, 3.2, 1.5)
    fine = spectrum(12, 1.4, 30)
    crystal = spectrum(13, 0.4, 300, 1300)
    gate = smooth(-0.6, 1.4, spectrum(14, 3.4, 1.5))
    fray = spectrum(17, 1.8, 20)
    v = np.clip((vein(20, 2, 7, 260) * gate + vein(30, 5, 3.5, 160) * 0.6 * smooth(-0.3, 1.2, cloud) + vein(40, 11, 2.2) * 0.35 * gate) * (0.8 + fray * 0.25), 0, 1)
    halo = blur(v, 22) * 1.2
    c = mix(rgb(234, 228, 217), rgb(219, 211, 198), smooth(-1.4, 1.8, cloud))
    c = mix(c, rgb(205, 180, 142), np.clip(halo * 0.55, 0, 0.5))
    c = mix(c, rgb(126, 117, 110), v * 0.62)
    c *= (1 + fine * 0.012 + crystal * 0.012)[..., None]
    rough = 0.3 + 0.06 * spectrum(15, 2.4, 3) + 0.025 * fine + v * 0.08
    save('marble', c, -v * 0.6 + spectrum(16, 2.6, 6) * 0.4 + crystal * 0.03, rough, 2.4, 0.12)


def limestone():
    bed = warp(spectrum(51, 2.8, 2, ax=0.18, ay=1.6), spectrum(52, 3.6, 2) * 40, spectrum(53, 3.6, 2) * 70)
    mott = spectrum(54, 2.4, 3)
    fine = spectrum(55, 1.2, 60, 1500)
    hole = warp(spectrum(56, 1.9, 26, 700, ax=0.42, ay=1.3), mott * 12, bed * 14) + bed * 0.55
    pit = smooth(1.75, 2.35, hole)
    shallow = smooth(1.2, 2.2, hole)
    c = mix(rgb(222, 208, 184), rgb(193, 171, 140), smooth(-1.5, 1.7, bed))
    c = mix(c, rgb(204, 194, 178), smooth(0, 2.2, mott) * 0.6)
    c = mix(c, rgb(158, 128, 92), shallow * 0.35)
    c *= (1 + fine * 0.025 + mott * 0.02)[..., None] * (1 - pit * 0.45)[..., None]
    h = bed * 0.10 + mott * 0.16 + fine * 0.05 - blur(pit, 1.6) * 2.6 - shallow * 0.35
    save('limestone', c, h, 0.72 + mott * 0.035 + fine * 0.02 + pit * 0.15, 2.6, 0.42)


def walnut():
    """Eight boards side by side, the grain running up the image."""
    boards = 8
    w = N // boards
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    k = (x // w).astype(np.int32)
    rng = np.random.default_rng(60)
    t = (x % w) / w - 0.5
    drift = spectrum(61, 3.4, 1.2, ax=0.5, ay=0.35)
    wob = spectrum(62, 3.0, 5, ax=2.0, ay=0.35)
    heart = rng.uniform(-0.55, 0.55, boards)[k].astype(np.float32)
    deep = rng.uniform(0.15, 0.5, boards)[k].astype(np.float32)
    phase = rng.uniform(0, 9, boards)[k].astype(np.float32)
    swell = np.stack([np.sin(y[:, 0] / N * 2 * np.pi * rng.integers(1, 3) + rng.uniform(0, 6)) for _ in range(boards)], 1)
    depth = deep + 0.22 * swell[y.astype(np.int32), k].astype(np.float32) + drift * 0.05
    r = np.sqrt((t - heart) ** 2 + depth ** 2) + wob * 0.006
    ring = np.mod(r * 17 + phase + drift * 0.25, 1)
    late = ring ** 2.6 * (1 - smooth(0.93, 1.0, ring))
    fibre = spectrum(63, 1.2, 40, 1700, ax=1.0, ay=0.022)
    figure = spectrum(64, 2.6, 4, 90, ax=0.5, ay=2.2)
    pore = smooth(1.55, 2.5, spectrum(65, 0.6, 200, 1300, ax=1.0, ay=0.045) + late * 0.7)
    tone = rng.uniform(0.86, 1.12, boards)[k].astype(np.float32)
    c = mix(rgb(128, 84, 54), rgb(74, 45, 29), np.clip(late * 0.85 + fibre * 0.10 + 0.12, 0, 1))
    c = mix(c, rgb(98, 66, 52), smooth(0, 2.4, drift) * 0.4)
    c *= (tone * (1 + figure * 0.035 + fibre * 0.03))[..., None] * (1 - pore * 0.5)[..., None]
    h = -pore * 0.9 - late * 0.18 + fibre * 0.07
    save('walnut', c, h, 0.40 + pore * 0.25 - late * 0.05 + spectrum(66, 2.6, 3) * 0.03, 1.2, 0.09)


def bronze():
    """Cast, chased and handled: warm metal, darker in the hollows, a breath of green."""
    big = spectrum(71, 2.8, 2)
    mid = spectrum(72, 2.0, 10)
    fine = spectrum(73, 1.0, 120, 1500)
    green = smooth(0.9, 2.2, big * 0.6 + mid * 0.7)
    brown = smooth(-0.8, 1.6, mid + big * 0.4)
    c = mix(rgb(196, 146, 88), rgb(132, 90, 52), brown)
    c = mix(c, rgb(98, 118, 98), green * 0.35)
    c *= (1 + fine * 0.02)[..., None]
    scratch = smooth(2.2, 3.2, warp(spectrum(74, 0.7, 60, 900, ax=1.0, ay=0.05), big * 90, mid * 10))
    save('bronze', c, mid * 0.25 + fine * 0.05 - scratch * 0.3, 0.33 + brown * 0.1 + green * 0.22 + mid * 0.03 + scratch * 0.08, 1.0, 0.07)


def leather():
    d, edge, who = cells(81, 200 * 200)
    d2, edge2, _ = cells(82, 78 * 78)
    big = spectrum(83, 2.6, 3)
    fine = spectrum(84, 1.2, 100, 1500)
    crease = np.minimum(smooth(0, 0.35, edge), 0.45 + 0.55 * smooth(0, 0.16, edge2))
    crease = blur(crease, 1.4)
    scuff = smooth(1.0, 2.4, spectrum(85, 1.8, 6) + big * 0.4)
    v = 0.62 + big * 0.05 + (crease - 0.8) * 0.35 + fine * 0.02 + scuff * 0.12 + (who - 0.5) * 0.04
    c = np.repeat(v[..., None], 3, 2) * np.array([1.0, 0.985, 0.97], np.float32)
    save('leather', c, crease * 1.0 + big * 0.08 + fine * 0.05, 0.50 - crease * 0.08 + scuff * 0.16 + big * 0.03, 0.3, 0.16)


def paper():
    """The edge of a block of pages: thousands of thin lines running up the image."""
    sheet = spectrum(91, 0.5, 250, 1900, ax=1.0, ay=0.01)
    bundle = spectrum(92, 1.6, 18, 160, ax=1.0, ay=0.012)
    stain = spectrum(93, 2.8, 2)
    c = mix(rgb(224, 204, 166), rgb(172, 140, 96), np.clip(0.38 + sheet * 0.14 + bundle * 0.14 + stain * 0.12, 0, 1))
    save('paper', c, sheet * 0.35 + bundle * 0.6, 0.88 + stain * 0.02, 0.12, 0.05)


def papyrus():
    over = spectrum(101, 1.0, 60, 1200, ax=0.02, ay=1.0)
    up = spectrum(102, 1.0, 60, 1200, ax=1.0, ay=0.02)
    stain = spectrum(103, 2.6, 2)
    t = np.clip(0.42 + over * 0.13 + up * 0.10 + stain * 0.12, 0, 1)
    c = mix(rgb(214, 184, 134), rgb(150, 112, 66), t)
    save('papyrus', c, over * 0.5 + up * 0.4, 0.86 + stain * 0.03, 0.4, 0.05)


def verde():
    """Verde antico: a breccia of dark and pale green with white clasts."""
    bend = spectrum(111, 3.0, 4)
    bend2 = spectrum(112, 3.0, 4)
    d, e, who = cells(113, 30 * 30)
    d2, e2, who2 = cells(114, 75 * 75)
    e, who, e2, who2 = (warp(a, bend * 26, bend2 * 26) for a in (e, who, e2, who2))
    cloud = spectrum(115, 2.2, 8)
    c = mix(rgb(30, 60, 47), rgb(64, 98, 76), np.clip(who * 0.9 + cloud * 0.12, 0, 1))
    c = mix(c, rgb(16, 28, 24), smooth(0.80, 0.86, who2) * smooth(0.02, 0.14, e2) * 0.85)
    c = mix(c, rgb(196, 206, 190), smooth(0.93, 0.95, who2) * smooth(0.03, 0.2, e2) * 0.85)
    c = mix(c, rgb(120, 150, 124), (1 - smooth(0, 0.07, e)) * 0.5 * smooth(-0.6, 1, cloud))
    v = vein(116, 5, 2.6, 150) * smooth(-0.4, 1.0, bend)
    c = mix(c, rgb(206, 214, 200), v * 0.7)
    save('verde', c, cloud * 0.3, 0.20 + spectrum(117, 2.4, 3) * 0.04, 2.0, 0.06)


def porphyry():
    """Imperial porphyry: small pale crystals of uneven size in a purple ground."""
    bend, bend2 = spectrum(125, 2.0, 60), spectrum(126, 2.0, 60)
    _, e, who = (warp(a, bend * 2.5, bend2 * 2.5) for a in cells(121, 330 * 330))
    _, e2, who2 = (warp(a, bend * 2.5, bend2 * 2.5) for a in cells(122, 190 * 190))
    cloud = spectrum(123, 2.4, 3)
    fine = spectrum(127, 1.0, 150)
    c = mix(rgb(96, 42, 48), rgb(72, 31, 39), smooth(-1.5, 1.5, cloud)) * (1 + fine * 0.05)[..., None]
    c = mix(c, rgb(190, 142, 136), smooth(0.80, 0.84, who) * smooth(0.10, 0.28, e) * (0.35 + 2.6 * np.clip(who - 0.8, 0, 0.2)))
    c = mix(c, rgb(214, 176, 168), smooth(0.93, 0.95, who2) * smooth(0.2, 0.42, e2) * 0.75)
    c = mix(c, rgb(36, 17, 23), smooth(0.0, 0.05, 0.12 - who) * smooth(0.1, 0.3, e) * 0.6)
    save('porphyry', c, cloud * 0.3, 0.19 + spectrum(124, 2.4, 3) * 0.04, 1.6, 0.06)


def giallo():
    cloud = spectrum(131, 2.8, 2)
    v = np.clip(vein(132, 3, 6, 200) * smooth(-0.5, 1, cloud) + vein(136, 8, 3) * 0.5, 0, 1)
    c = mix(rgb(222, 178, 106), rgb(190, 132, 66), smooth(-1.4, 1.6, cloud))
    c = mix(c, rgb(118, 58, 40), v * 0.75)
    save('giallo', c, cloud * 0.3 - v * 0.3, 0.22 + spectrum(139, 2.4, 3) * 0.04, 1.8, 0.06)


def spines():
    """Sixteen spine toolings side by side. Red: gilding. Green: title label. Blue: wear."""
    titles = ['ΘΕΟΓΟΝΙΑ', 'ΙΛΙΑΣ', 'ΟΔΥΣΣΕΙΑ', 'ΤΙΜΑΙΟΣ', 'ΦΑΙΔΡΟΣ', 'ΑΝΤΙΓΟΝΗ', 'ΒΑΚΧΑΙ', 'ΝΕΦΕΛΑΙ',
              'ΙΣΤΟΡΙΑΙ', 'ΥΜΝΟΙ', 'ΜΕΛΗ', 'ΟΡΝΙΘΕΣ', 'ΜΗΔΕΙΑ', 'ΦΥΣΙΚΑ', 'ΠΟΙΗΤΙΚΗ', 'ΣΥΜΠΟΣΙΟΝ']
    W, H, cw = 4096, 2048, 256
    gilt = Image.new('L', (W, H), 0)
    label = Image.new('L', (W, H), 0)
    g, l = ImageDraw.Draw(gilt), ImageDraw.Draw(label)
    font = lambda s: ImageFont.truetype('C:/Windows/Fonts/palab.ttf', s)
    # Band heights match the raised cords modelled in Blender (0 is the foot, 1 the head).
    cords = [0.16, 0.34, 0.52, 0.70, 0.86]
    Y = lambda v: int((1 - v) * H)

    def flower(cx, cy, r, petals):
        for p in range(petals):
            a = p / petals * 2 * np.pi
            x, y = cx + np.cos(a) * r, cy + np.sin(a) * r
            s = r * 0.42
            g.ellipse([x - s, y - s, x + s, y + s], fill=255)
        g.ellipse([cx - r * .3, cy - r * .3, cx + r * .3, cy + r * .3], fill=255)

    for i, title in enumerate(titles):
        x0, cx = i * cw, i * cw + cw // 2
        a, b = Y(cords[4]) + 26, Y(cords[3]) - 26
        if i % 5 != 4:
            l.rectangle([x0, a, x0 + cw, b], fill=255)
            for y in (a + 8, a + 16, b - 10, b - 18):
                g.rectangle([x0, y, x0 + cw, y + (5 if y in (a + 8, b - 10) else 2)], fill=255)
        rows = [title] if len(title) < 6 else [title[:(len(title) + 1) // 2], title[(len(title) + 1) // 2:]]
        size = 58
        while max(g.textlength(t, font=font(size)) for t in rows) > cw * 0.70:
            size -= 2
        for k, t in enumerate(rows):
            g.text((cx, (a + b) / 2 + (k - (len(rows) - 1) / 2) * size * 1.12), t, font=font(size), fill=255, anchor='mm')
        for c in cords:
            for off in (30, -30):
                if i % 4 != 3:
                    g.rectangle([x0, Y(c) + off - 2, x0 + cw, Y(c) + off + 2], fill=255)
            if i % 2 == 0:
                for x in range(x0 + 6, x0 + cw, 14):
                    g.line([x, Y(c) + 10, x + 8, Y(c) - 10], fill=255, width=3)
        for lo, hi in ((0.16, 0.34), (0.34, 0.52), (0.52, 0.70)):
            cy, style = (Y(lo) + Y(hi)) // 2, i % 4
            if style == 0:
                flower(cx, cy, 34, 6)
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        flower(cx + sx * 74, cy + sy * 112, 12, 4)
            elif style == 1:
                g.polygon([(cx, cy - 96), (cx + 62, cy), (cx, cy + 96), (cx - 62, cy)], outline=255, width=4)
                flower(cx, cy, 22, 8)
            elif style == 2:
                for r in (58, 46):
                    g.ellipse([cx - r, cy - r, cx + r, cy + r], outline=255, width=4)
                for q in range(8):
                    t = q / 8 * 2 * np.pi
                    g.line([cx + np.cos(t) * 12, cy + np.sin(t) * 12, cx + np.cos(t) * 40, cy + np.sin(t) * 40], fill=255, width=5)
        for v, t in ((0.012, 6), (0.03, 2), (0.985, 6), (0.968, 2)):
            g.rectangle([x0, Y(v) - t // 2, x0 + cw, Y(v) + t // 2], fill=255)
    G = np.asarray(gilt, np.float32) / 255
    a = spectrum(141, 1.6, 10, n=4096)[:H]
    b = spectrum(142, 1.0, 80, n=4096)[:H]
    rub = smooth(0.7, 2.2, a + b * 0.45)
    wear = np.clip(0.5 + a * 0.13 + b * 0.06, 0, 1)
    out = np.stack([cv2.GaussianBlur(G, (0, 0), 0.7) * (1 - rub * 0.75), np.asarray(label, np.float32) / 255, wear], -1)
    cv2.imwrite(str(OUT / 'spines_M.png'), (out * 255).astype(np.uint8)[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 3])


def bark():
    """Old olive bark: deep furrows that run up the trunk, split and rejoin."""
    bend, bend2 = spectrum(151, 3.0, 3), spectrum(152, 2.4, 6)
    ridge = np.abs(warp(spectrum(153, 3.0, 13, 160, ax=1.0, ay=0.11), bend * 45 + bend2 * 12, bend2 * 40))
    small = warp(spectrum(154, 1.6, 50, 900, ax=1.0, ay=0.12), bend * 45 + bend2 * 12, bend2 * 30)
    fine = spectrum(155, 1.0, 120)
    lichen = smooth(1.0, 1.8, spectrum(156, 2.0, 7) + fine * 0.2)
    crest = smooth(0.0, 1.1, ridge + small * 0.10)
    c = mix(rgb(52, 42, 34), rgb(142, 126, 106), np.clip(crest * 0.85 + small * 0.05, 0, 1))
    c = mix(c, rgb(150, 152, 128), lichen * crest * 0.45) * (1 + fine * 0.05)[..., None]
    save('bark', c, crest * 1.0 + small * 0.14 + fine * 0.03, 0.88 - crest * 0.06, 0.9, 5.0)


def vase():
    """The paint of a black-figure amphora, wrapped once around it; the foot is at the bottom."""
    W, H = 4096, 2048
    img = Image.new('L', (W * 2, H * 2), 0)  # white is glaze, drawn double size and shrunk
    d = ImageDraw.Draw(img)
    X, Y = (lambda u: u * W * 2), (lambda v: (1 - v) * H * 2)

    def band(a, b, ink=255):
        d.rectangle([0, Y(b), W * 2, Y(a)], fill=ink)

    def spot(x, y, a, b, turn=0.0, ink=255):
        t = np.linspace(0, 2 * np.pi, 40)
        px, py = np.cos(t) * a, np.sin(t) * b
        c, s = np.cos(turn), np.sin(turn)
        d.polygon([(x + u * c - v * s, y + u * s + v * c) for u, v in zip(px, py)], fill=ink)
    for a, b in ((0, .13), (.19, .2), (.32, .335), (.345, .35), (.425, .43), (.435, .445), (.63, .635), (.645, .655), (.86, 1)):
        band(a, b)
    for i in range(28):
        x = X((i + .5) / 28)
        d.polygon([(x - 104, Y(.2)), (x + 104, Y(.2)), (x, Y(.315))], fill=255)
    for i in range(48):
        spot(X((i + .5) / 48), Y(.70), 48, 150)
    for i in range(32):
        x, b, t = X(i / 32), Y(.362), Y(.416)
        d.line([(x, b), (x, t), (x + 184, t), (x + 184, b - 52), (x + 88, b - 52), (x + 88, t + 64)], fill=255, width=26, joint='curve')
        d.line([(x, b), (x + 256, b)], fill=255, width=26)
    # An olive branch around the belly, between two of Athena's owls
    wave = lambda u: Y(.54) + np.sin(u * 2 * np.pi * 8) * 84
    d.line([(X(u), wave(u)) for u in np.linspace(0, 1, 800)], fill=255, width=24)
    for i in range(80):
        u, up = (i + .5) / 80, 1 if i % 2 else -1
        if min(abs(u - 0.25), abs(u - 0.75)) < 0.066:
            continue
        spot(X(u) + 60, wave(u) - 88 * up, 122, 32, -0.9 * up)
        if i % 5 == 0:
            spot(X(u) + 30, wave(u) + 84 * up, 30, 38)
    for u in (0.25, 0.75):
        x, y = X(u), Y(.54)
        d.ellipse([x - 440, y - 270, x + 440, y + 270], fill=0)
        spot(x, y + 30, 120, 205)
        spot(x, y - 135, 128, 108)
        for s in (-1, 1):
            d.polygon([(x + s * 120, y - 235), (x + s * 40, y - 215), (x + s * 118, y - 150)], fill=255)
            spot(x + s * 54, y - 140, 44, 44, ink=0)
            spot(x + s * 54, y - 140, 20, 20)
            d.line([(x + s * 45, y + 225), (x + s * 45, y + 258)], fill=255, width=22)
        d.polygon([(x - 16, y - 118), (x + 16, y - 118), (x, y - 70)], fill=0)
        for k in range(4):
            for j in range(-2, 3):
                spot(x + j * 38 + (k % 2) * 19, y - 5 + k * 44, 9, 13, ink=0)
        d.line([(x - 330, y + 262), (x + 330, y + 262)], fill=255, width=18)
    g = np.asarray(img.resize((W, H), Image.LANCZOS), np.float32) / 255
    tone, fine = spectrum(161, 2.4, 3)[:H], spectrum(162, 1.2, 60)[:H]
    wheel = spectrum(163, 1.4, 20, 400, ax=0.01, ay=1.0)[:H]
    chip = smooth(2.1, 2.5, spectrum(164, 1.5, 20)[:H] + fine * 0.25)
    g = g * (1 - chip)
    c = mix(rgb(186, 92, 46), rgb(158, 74, 36), smooth(-1.5, 1.5, tone + wheel * 0.5)) * (1 + fine * 0.03)[..., None]
    c = mix(c, mix(rgb(24, 19, 17), rgb(46, 31, 24), smooth(0.2, 2.4, tone)), g)
    cv2.imwrite(str(OUT / 'vase_C.png'), (np.clip(c, 0, 1) * 255).astype(np.uint8)[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 3])
    rough = np.clip(0.62 - g * 0.36 + fine * 0.02, 0, 1)
    cv2.imwrite(str(OUT / 'vase_R.png'), (np.stack([rough * 0 + 1, rough, g], -1) * 255).astype(np.uint8)[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 3])


def weave():
    """Hand-spun cloth: 96 threads each way, no two of the same thickness."""
    t = 96
    rng = np.random.default_rng(171)
    y, x = np.mgrid[0:N, 0:N].astype(np.float32)
    bend, bend2 = spectrum(172, 2.4, 4) * 5, spectrum(173, 2.4, 4) * 5
    u, v = (x + bend) / N * t, (y + bend2) / N * t
    i, j = np.floor(u).astype(np.int32) % t, np.floor(v).astype(np.int32) % t
    slub = spectrum(174, 1.6, 6, 120, ax=1.0, ay=0.05), spectrum(175, 1.6, 6, 120, ax=0.05, ay=1.0)
    thick = rng.uniform(0.92, 1.05, t).astype(np.float32), rng.uniform(0.92, 1.05, t).astype(np.float32)
    up = np.abs(np.sin(u * np.pi)) ** 0.7 * (thick[0][i] + slub[0] * 0.07)
    across = np.abs(np.sin(v * np.pi)) ** 0.7 * (thick[1][j] + slub[1] * 0.07)
    over = (np.sin(u * np.pi) * np.sin(v * np.pi)) * 0.5 + 0.5
    h = np.maximum(up * (0.62 + 0.38 * over), across * (1.0 - 0.38 * over))
    fibre = spectrum(176, 0.8, 300, 1900)
    tone = np.where(up * (0.62 + 0.38 * over) > across * (1.0 - 0.38 * over), thick[0][i] + slub[0] * 0.05, thick[1][j] + slub[1] * 0.05)
    c = np.repeat(((0.58 + 0.34 * h) * (0.55 + 0.45 * tone) * (1 + fibre * 0.035))[..., None], 3, 2)
    save('weave', c, h + fibre * 0.05, 0.90 - h * 0.08, 0.10, 0.22)


def key():
    """One repeat of the cloak's border: a Greek key in gold thread on blue. Blue channel of _R: gold."""
    n = 2048
    rows = ['11111111', '10000001', '10111101', '10100101', '10110101', '10000101', '11111101']
    img = np.zeros((9, 8), np.float32)
    for i, r in enumerate(rows):
        img[i + 1] = [int(k) for k in r]
    img[0] = img[8] = 0
    gold = cv2.GaussianBlur(cv2.resize(img, (n, n), interpolation=cv2.INTER_NEAREST), (0, 0), 5)
    gold = np.maximum(gold, 0)
    y = np.mgrid[0:n, 0:n][0].astype(np.float32) / n
    gold = np.maximum(gold, smooth(0.012, 0.02, y) * (1 - smooth(0.05, 0.058, y)) + smooth(0.942, 0.95, y) * (1 - smooth(0.98, 0.988, y)))
    y, x = np.mgrid[0:n, 0:n].astype(np.float32) / n
    satin = np.abs(np.sin((x * 64 + y * 32) * np.pi)) ** 0.8
    ground = np.abs(np.sin(x * 48 * np.pi)) * np.abs(np.sin(y * 48 * np.pi))
    fine = spectrum(181, 1.0, 100, n=n)
    gold = smooth(0.4, 0.6, gold + fine * 0.03)
    c = mix(rgb(24, 42, 82) * (0.7 + 0.4 * ground)[..., None], rgb(226, 172, 78) * (0.62 + 0.42 * satin + fine * 0.05)[..., None], gold)
    save('key', c, gold * (0.7 + 0.5 * satin) + (1 - gold) * ground * 0.4, 0.85 - gold * 0.42, 0.04, 0.35)
    r = cv2.imread(str(OUT / 'key_R.png'))
    r[..., 0] = (gold * 255).astype(np.uint8)
    cv2.imwrite(str(OUT / 'key_R.png'), r)


def feather():
    """A chased bronze feather: quill up the middle, barbs sweeping out and up."""
    n = 1024
    v, u = np.mgrid[0:n, 0:n].astype(np.float32) / n
    v = 1 - v
    s = np.abs(u * 2 - 1)
    fine = spectrum(191, 1.4, 20, n=n)
    slit = spectrum(192, 1.2, 6, 60, ax=0.4, ay=1.0, n=n)
    barb = np.abs(np.sin((v * 34 - s * 9 + fine * 0.05) * np.pi)) ** 0.6
    split = smooth(1.5, 2.2, warp(slit, s * 0, s * 160)) * smooth(0.35, 0.8, s)
    quill = np.exp(-(s / 0.055) ** 2)
    edge = smooth(0.90, 1.0, s)
    h = barb * 0.45 * (1 - quill) + quill * 1.3 - split * 0.7 - edge * 0.4
    dark = np.clip((1 - barb) * 0.35 + split * 0.5 + (1 - smooth(0.0, 0.35, v)) * 0.45, 0, 1) * (1 - quill * 0.7)
    c = mix(rgb(214, 160, 100), rgb(96, 62, 38), dark) * (1 + fine * 0.03)[..., None]
    save('feather', c, h + fine * 0.03, 0.30 + dark * 0.22 + fine * 0.02, 0.05, 0.28)


def wax():
    """Two pages of black wax, with an Orphic charge to remember scratched into them."""
    n = 2048
    img = Image.new('L', (n, n), 0)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype('C:/Windows/Fonts/pala.ttf', 118)
    rng = np.random.default_rng(12)
    left = ['ΜΝΗΜΟΣΥΝΗΣ', 'ΤΟΔΕ ΕΡΓΟΝ', 'ΕΠΕΙ ΑΝ', 'ΜΕΛΛΗΙΣΙ', 'ΘΑΝΕΙΣΘΑΙ', 'ΕΙΣ ΑΙΔΑΟ', 'ΔΟΜΟΥΣ']
    right = ['ΓΡΑΦΕ ΜΟΙ', 'ΕΝ ΦΡΑΣΙΝ', 'ΔΕΛΤΟΙΣΙ', 'ΠΑΝΘ ΟΣΑ', 'ΜΕΜΝΗΣΑΙ']
    for x0, page in ((70, left), (1100, right)):
        for i, line in enumerate(page):
            x = x0
            for ch in line:
                d.text((x, 150 + i * 250 + rng.uniform(-9, 9)), ch, font=f, fill=255)
                x += f.getlength(ch) * 0.93 + rng.uniform(2, 12)
    cut = cv2.GaussianBlur(np.asarray(img, np.float32) / 255, (0, 0), 1.6)
    ridge = cv2.GaussianBlur(cut, (0, 0), 7) * (1 - cut)
    cloud, fine = spectrum(201, 2.6, 3, n=n), spectrum(202, 1.4, 40, n=n)
    scrape = spectrum(203, 1.4, 4, 200, ax=0.06, ay=1.0, n=n)
    c = mix(rgb(46, 30, 22), rgb(28, 18, 14), smooth(-1.5, 1.5, cloud + scrape * 0.4)) * (1 + fine * 0.05)[..., None]
    c = mix(c, rgb(196, 158, 112), cut * 0.85)
    save('wax', c, -cut * 1.6 + ridge * 1.1 + scrape * 0.12 + cloud * 0.10, 0.36 + scrape * 0.04 + cut * 0.3, 0.26, 0.5)


def turf():
    """Open ground seen from above: short dry grass, clover and bare earth between."""
    n = 2048
    clump, fine = spectrum(301, 2.2, 6, n=n), spectrum(302, 0.9, 60, 700, n=n)
    a, b = spectrum(303, 1.0, 30, 600, ax=0.25, ay=2.0, n=n), spectrum(304, 1.0, 30, 600, ax=2.0, ay=0.25, n=n)
    blade = np.maximum(a, b) * 0.5 + fine * 0.5
    bare = smooth(0.7, 1.7, clump + blade * 0.35)
    c = mix(rgb(74, 86, 38), rgb(118, 122, 62), smooth(-1.2, 1.8, blade + spectrum(305, 2.4, 3, n=n) * 0.5))
    c = mix(c, rgb(164, 146, 98), smooth(0.7, 1.9, blade - clump * 0.3) * 0.55)
    c = mix(c, rgb(122, 98, 70), bare * 0.8)
    save('turf', c * (0.86 + 0.14 * smooth(-1.5, 0.8, blade))[..., None], blade * (1 - bare * 0.6) + clump * 0.4, 0.86 + 0.04 * fine, 2.2, 6.0)


def earth():
    """A trodden path: pale dust, small stones pressed in."""
    n = 2048
    cloud, fine = spectrum(311, 2.6, 2, n=n), spectrum(312, 1.2, 40, n=n)
    d, edge, who = cells(313, 5200, n)
    size = who * 0.30 + 0.04
    stone = smooth(size, size * 0.55, d) * (who > 0.45)
    c = mix(rgb(176, 152, 118), rgb(146, 122, 92), smooth(-1.4, 1.6, cloud + fine * 0.4))
    c = mix(c, mix(rgb(190, 180, 164), rgb(140, 130, 118), who), stone * 0.9)
    save('earth', c * (1 + fine * 0.04)[..., None], stone * 1.4 + cloud * 0.5 + fine * 0.22, 0.90 - stone * 0.12 + fine * 0.02, 1.8, 5.0)


def cliff():
    """Weathered limestone in beds, cracked and streaked by rain."""
    n = 2048
    warpx, warpy = spectrum(321, 3.4, 2, n=n), spectrum(322, 3.4, 2, n=n)
    bed = warp(spectrum(323, 2.2, 3, ax=0.35, ay=1.6, n=n), warpx * 40, warpy * 50)
    crack = np.clip(1 - np.abs(warp(spectrum(324, 3.0, 4, ax=1.4, ay=0.6, n=n), warpx * 60, warpy * 30)) * 9, 0, 1) ** 1.5
    _, edge, who = cells(325, 90, n)
    edge, who = warp(edge.astype(np.float32), warpx * 34, warpy * 34), warp(who, warpx * 34, warpy * 34)
    joint = smooth(0.10, 0.0, edge)
    fine, streak = spectrum(326, 1.5, 16, n=n), spectrum(327, 1.8, 5, ax=2.6, ay=0.15, n=n)
    dark = np.clip(np.maximum(crack, joint), 0, 1)
    c = mix(rgb(200, 191, 175), rgb(152, 144, 132), smooth(-1.4, 1.6, bed + (who - 0.5) * 1.4))
    c = mix(c, rgb(172, 138, 100), smooth(0.5, 2.2, bed + fine * 0.3) * 0.45)
    c = mix(c, rgb(92, 90, 86), smooth(0.4, 2.0, streak + fine * 0.3) * 0.5)
    c = mix(c, rgb(104, 96, 86), dark * 0.45) * (1 + fine * 0.05)[..., None]
    save('cliff', c, bed * 0.7 + who * 1.6 + fine * 0.35 - dark * 1.1, 0.84 + fine * 0.03, 6.0, 38.0)


def pebble():
    """A shore of rounded stones over sand."""
    n = 2048
    d, edge, who = cells(331, 2600, n)
    d2, _, who2 = cells(332, 14000, n)
    r = 0.30 + 0.25 * who
    big = np.sqrt(np.clip(1 - (d / r) ** 2, 0, 1)) * (who > 0.3)
    small = np.sqrt(np.clip(1 - (d2 / (0.25 + 0.25 * who2)) ** 2, 0, 1)) * (big <= 0)
    fine = spectrum(333, 1.0, 100, n=n)
    tone = lambda w: mix(mix(rgb(206, 198, 184), rgb(128, 124, 120), smooth(0.2, 0.9, w)), rgb(170, 128, 100), (np.mod(w * 13.7, 1) > 0.8) * 0.7)
    c = mix(mix(rgb(196, 178, 146), tone(who2), smooth(0, 0.25, small)), tone(who), smooth(0, 0.2, big))
    save('pebble', c * (1 + fine * 0.03)[..., None], big * 2.2 + small * 0.9 + fine * 0.05, 0.62 + fine * 0.03, 1.6, 9.0)


def ashlar():
    """A wall of squared stone, 4 metres of it: courses of long and short blocks with fine joints."""
    n = 2048
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    rng = np.random.default_rng(341)
    h = np.zeros((n, n), np.float32)
    tone, joint = h.copy(), np.full((n, n), 99, np.float32)
    top = 0
    for i, tall in enumerate((250, 210, 290, 220, 270, 240, 300, 268)):
        cuts = np.sort(rng.permutation(np.arange(0, n, 128))[:6] + rng.integers(-30, 30, 6)) % n
        cuts = np.sort(cuts)
        row = slice(top, top + tall)
        near = np.min([np.abs((x[row] - c + n / 2) % n - n / 2) for c in cuts], 0)
        up = np.minimum(y[row] - top, top + tall - y[row])
        joint[row] = np.minimum(near, up)
        tone[row] = rng.random(7)[np.searchsorted(cuts, x[row], side='right') % 6]
        top += tall
    fine, bed, cloud = spectrum(342, 1.4, 30, n=n), spectrum(343, 2.0, 6, ax=0.5, ay=1.6, n=n), spectrum(344, 2.8, 2, n=n)
    gap = smooth(7, 2, joint + fine * 0.9)
    round_ = smooth(0, 26, joint)
    c = mix(rgb(222, 210, 188), rgb(188, 172, 146), np.clip(tone * 0.8 + bed * 0.14, 0, 1))
    c = mix(c, rgb(150, 138, 118), smooth(0.4, 2.2, cloud + fine * 0.2) * 0.4)
    c = mix(c, rgb(96, 84, 68), gap * 0.75) * (1 + fine * 0.035)[..., None]
    save('ashlar', c, round_ * 1.0 + tone * 0.3 + bed * 0.10 + fine * 0.07 - gap * 1.2, 0.80 + fine * 0.03, 4.0, 8.0)


def paving():
    """Flagstones of every shape, worn smooth, with grit in the joints."""
    n = 2048
    wx, wy = spectrum(351, 3.0, 3, n=n) * 9, spectrum(352, 3.0, 3, n=n) * 9
    _, edge, who = cells(353, 49, n)
    edge, who = warp(edge.astype(np.float32), wx, wy), warp(who, wx * 0, wy * 0)
    fine, cloud, bed = spectrum(354, 1.3, 40, n=n), spectrum(355, 2.6, 3, n=n), spectrum(356, 2.2, 5, n=n)
    gap = smooth(0.045, 0.018, edge + fine * 0.004)
    c = mix(rgb(208, 198, 180), rgb(158, 148, 134), np.clip(who * 0.9 + bed * 0.10, 0, 1))
    c = mix(c, rgb(178, 150, 122), (np.mod(who * 7.3, 1) > 0.7) * 0.45)
    c = mix(c, rgb(132, 122, 106), smooth(0.5, 2.4, cloud) * 0.35)
    c = mix(c, rgb(112, 98, 78), gap * 0.85) * (1 + fine * 0.03)[..., None]
    save('paving', c, smooth(0.0, 0.09, edge) * 1.2 + who * 0.3 + bed * 0.10 + fine * 0.05, 0.66 + gap * 0.25 + fine * 0.03, 4.4, 7.0)


ALL = [ashlar, paving, turf, earth, cliff, pebble, marble, limestone, walnut, bronze, leather, paper, papyrus, verde, porphyry, giallo, spines, bark, vase, weave, key, feather, wax]

if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(3)
    for f in ALL:
        if len(sys.argv) < 2 or f.__name__ in sys.argv[1:]:
            f()
            print(f.__name__, 'done', flush=True)
