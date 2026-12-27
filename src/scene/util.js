import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

/** Small seeded PRNG, so the library is the same on every visit. */
export function rng(seed) {
  let s = seed >>> 0;
  const next = () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  next.range = (a, b) => a + (b - a) * next();
  next.pick = (list) => list[Math.floor(next() * list.length)];
  return next;
}

export const TAU = Math.PI * 2;
export const deg = (d) => (d * Math.PI) / 180;

/** Matrix for something standing at polar (angle, radius), its +Z facing the room's centre. */
export function facing(angle, radius, y = 0) {
  return new THREE.Matrix4()
    .makeRotationY(angle + Math.PI)
    .setPosition(Math.sin(angle) * radius, y, Math.cos(angle) * radius);
}

/** UVs in metres, projected along each face's dominant axis. */
export function boxUV(geometry, offset = 0) {
  const g = geometry.index ? geometry.toNonIndexed() : geometry;
  const p = g.attributes.position;
  const n = g.attributes.normal;
  const uv = new Float32Array(p.count * 2);
  for (let i = 0; i < p.count; i++) {
    const f = i - (i % 3);
    const nx = Math.abs(n.getX(f) + n.getX(f + 1) + n.getX(f + 2));
    const ny = Math.abs(n.getY(f) + n.getY(f + 1) + n.getY(f + 2));
    const nz = Math.abs(n.getZ(f) + n.getZ(f + 1) + n.getZ(f + 2));
    let u, v;
    if (nx >= ny && nx >= nz) { u = p.getZ(i); v = p.getY(i); }
    else if (ny >= nz) { u = p.getZ(i); v = p.getX(i); }
    else { u = p.getX(i); v = p.getY(i); }
    uv[i * 2] = u + offset;
    uv[i * 2 + 1] = v + offset * 1.7;
  }
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  return g;
}

export function box(w, h, d, x = 0, y = 0, z = 0, offset = 0) {
  return boxUV(new THREE.BoxGeometry(w, h, d), offset).translate(x, y, z);
}

/** A horizontal board, with the grain running along its length. */
export function board(w, h, d, x = 0, y = 0, z = 0, offset = 0) {
  return boxUV(new THREE.BoxGeometry(h, w, d), offset).rotateZ(Math.PI / 2).translate(x, y, z);
}

/** Collects geometry and merges it into one. */
export class Bin {
  parts = [];
  add(geometry, matrix) {
    let g = geometry.index ? geometry.toNonIndexed() : geometry.clone();
    for (const name of Object.keys(g.attributes)) {
      if (!['position', 'normal', 'uv'].includes(name)) g.deleteAttribute(name);
    }
    g.clearGroups();
    if (matrix) g.applyMatrix4(matrix);
    this.parts.push(g);
    return this;
  }
  build() {
    const g = mergeGeometries(this.parts);
    this.parts.length = 0;
    return g;
  }
  mesh(material, { cast = true, receive = true } = {}) {
    const m = new THREE.Mesh(this.build(), material);
    m.castShadow = cast;
    m.receiveShadow = receive;
    return m;
  }
}

/**
 * Revolves a [radius, y] profile. Faces look to the right of the direction of travel:
 * bottom to top faces outward, top to bottom faces the room's axis. Corners sharper than
 * about 40 degrees stay crisp; gentler ones are smoothed. UVs are in metres.
 */
export function revolve(profile, segments = 96, a0 = 0, a1 = TAU) {
  const n = profile.length - 1;
  const normals = [];
  for (let i = 0; i < n; i++) {
    const dr = profile[i + 1][0] - profile[i][0];
    const dy = profile[i + 1][1] - profile[i][1];
    const l = Math.hypot(dr, dy) || 1;
    normals.push([dy / l, -dr / l]);
  }
  const soften = (i, j) => {
    const a = normals[i];
    const b = normals[j];
    if (!b || a[0] * b[0] + a[1] * b[1] < 0.77) return a;
    const l = Math.hypot(a[0] + b[0], a[1] + b[1]);
    return [(a[0] + b[0]) / l, (a[1] + b[1]) / l];
  };
  const pos = [], nor = [], uv = [], idx = [];
  let v = 0;
  for (let i = 0; i < n; i++) {
    const p = profile[i];
    const q = profile[i + 1];
    const len = Math.hypot(q[0] - p[0], q[1] - p[1]);
    const rMean = Math.max(p[0], q[0]);
    const base = pos.length / 3;
    for (const [pt, nn, vv] of [[p, soften(i, i - 1), v], [q, soften(i, i + 1), v + len]]) {
      for (let j = 0; j <= segments; j++) {
        const a = a0 + ((a1 - a0) * j) / segments;
        const s = Math.sin(a);
        const c = Math.cos(a);
        pos.push(pt[0] * s, pt[1], pt[0] * c);
        nor.push(nn[0] * s, nn[1], nn[0] * c);
        uv.push((a - a0) * rMean, vv);
      }
    }
    for (let j = 0; j < segments; j++) {
      const a = base + j, b = a + 1, c = a + segments + 1, d = c + 1;
      idx.push(a, b, d, a, d, c);
    }
    v += len;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  return g;
}

/** Points along a circular arc in profile space, for mouldings. Angles in degrees. */
export function arc(cx, cy, rx, ry, from, to, steps = 8) {
  return Array.from({ length: steps + 1 }, (_, i) => {
    const t = deg(from + ((to - from) * i) / steps);
    return [cx + Math.cos(t) * rx, cy + Math.sin(t) * ry];
  });
}

/** A tube through points with a radius at each one. `rough` displaces the surface. */
export function limb(points, radii, sides = 8, rough = 0, twist = 0) {
  const pos = [], uv = [], idx = [];
  const t = new THREE.Vector3(), nrm = new THREE.Vector3(1, 0, 0), bin = new THREE.Vector3();
  const p = new THREE.Vector3();
  let v = 0;
  points.forEach((pt, i) => {
    t.subVectors(points[Math.min(i + 1, points.length - 1)], points[Math.max(i - 1, 0)]).normalize();
    if (i === 0 && Math.abs(t.x) > 0.8) nrm.set(0, 0, 1);
    nrm.addScaledVector(t, -nrm.dot(t)).normalize();
    bin.crossVectors(t, nrm);
    if (i) v += pt.distanceTo(points[i - 1]);
    for (let j = 0; j <= sides; j++) {
      const a = (j / sides) * TAU;
      const w = a + twist * v;
      const bulge = 1 + rough * (Math.sin(w * 3) * 0.5 + Math.sin(w * 5 + 1.3) * 0.32 + Math.sin(w * 2 + v * 5) * 0.4);
      const r = radii[i] * bulge;
      p.copy(pt).addScaledVector(nrm, Math.cos(a) * r).addScaledVector(bin, Math.sin(a) * r);
      pos.push(p.x, p.y, p.z);
      uv.push((j / sides) * Math.max(0.12, TAU * radii[0]), v);
    }
  });
  const row = sides + 1;
  for (let i = 0; i < points.length - 1; i++) {
    for (let j = 0; j < sides; j++) {
      const a = i * row + j;
      idx.push(a, a + 1, a + row + 1, a, a + row + 1, a + row);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

export function canvas(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  draw(c.getContext('2d', { willReadFrequently: true }), w, h);
  return c;
}

export function canvasTexture(c, { srgb = true, repeat = false, anisotropy = 8 } = {}) {
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = anisotropy;
  return t;
}
