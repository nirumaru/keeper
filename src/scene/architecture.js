import * as THREE from 'three';
import { Bin, arc, box, canvas, canvasTexture, deg, facing, limb, revolve, TAU } from './util.js';

export const BAYS = 10;
export const BAY = TAU / BAYS;
export const CASE_R = 11.3; // distance to the flat fronts of the bookcases
export const GALLERY_Y = 7.3;
const WALL_R = 11.9;
const DOME_Y = 12.1;
const DOME_R = 11.3;
const OCULUS_R = 2.2;
export const OCULUS = new THREE.Vector3(0, DOME_Y + Math.sqrt(DOME_R ** 2 - OCULUS_R ** 2), 0);
export const OCULUS_RADIUS = OCULUS_R;

/* Bay 0 holds the door and is given to Mnemosyne, Memory herself. Her nine daughters follow
   in Hesiod's order, read from left to right as you stand in the room. */
export const NAMES = ['ΜΝΗΜΟΣΥΝΗ', 'ΚΛΕΙΩ', 'ΕΥΤΕΡΠΗ', 'ΘΑΛΕΙΑ', 'ΜΕΛΠΟΜΕΝΗ', 'ΤΕΡΨΙΧΟΡΗ', 'ΕΡΑΤΩ', 'ΠΟΛΥΜΝΙΑ', 'ΟΥΡΑΝΙΑ', 'ΚΑΛΛΙΟΠΗ'];
export const bayAngle = (i) => -i * BAY;

function instanced(geometry, material, matrices) {
  const m = new THREE.InstancedMesh(geometry, material, matrices.length);
  matrices.forEach((x, i) => m.setMatrixAt(i, x));
  m.castShadow = m.receiveShadow = true;
  m.computeBoundingSphere();
  return m;
}

function flutedShaft(y0, height, r0, r1) {
  const flutes = 24, per = 8, rows = 26;
  const cols = flutes * per;
  const pos = [], uv = [], idx = [];
  for (let i = 0; i <= rows; i++) {
    const t = i / rows;
    // Entasis: the slight swelling that keeps a tall shaft from looking pinched.
    const r = r0 + (r1 - r0) * t ** 1.7;
    const y = y0 + t * height;
    const end = Math.min(t, 1 - t) * height;
    const cut = 0.026 * Math.sqrt(Math.min(1, Math.max(0, (end - 0.06) / 0.1)));
    for (let j = 0; j <= cols; j++) {
      const f = (j % per) / per;
      const k = f < 0.16 ? 0 : Math.sin(((f - 0.16) / 0.84) * Math.PI) ** 0.75;
      const a = (j / cols) * TAU;
      const rr = r - cut * k;
      pos.push(Math.sin(a) * rr, y, Math.cos(a) * rr);
      uv.push(a * r0, y);
    }
  }
  for (let i = 0; i < rows; i++) {
    for (let j = 0; j < cols; j++) {
      const a = i * (cols + 1) + j;
      idx.push(a, a + 1, a + cols + 2, a, a + cols + 2, a + cols + 1);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

function ionicColumn() {
  const bin = new Bin();
  // Attic base
  bin.add(box(0.94, 0.13, 0.94, 0, 0.065, 0));
  bin.add(revolve([
    [0.36, 0.13], ...arc(0.4, 0.185, 0.055, 0.055, -90, 90), [0.385, 0.25],
    ...arc(0.4, 0.29, 0.04, 0.035, 250, 110, 7), [0.375, 0.335],
    ...arc(0.375, 0.365, 0.032, 0.03, -90, 90), [0.345, 0.4],
  ], 64));
  bin.add(flutedShaft(0.4, 5.14, 0.325, 0.272).rotateY(Math.PI)); // seam towards the wall
  // Necking and echinus
  bin.add(revolve([
    [0.272, 5.52], ...arc(0.275, 5.555, 0.022, 0.018, -90, 90), [0.275, 5.59],
    ...arc(0.27, 5.7, 0.1, 0.1, -70, 0), [0.37, 5.74],
  ], 64));
  // Volutes: a bolster on each side with a spiral fillet winding into the eye
  for (const side of [-1, 1]) {
    const bolster = revolve([[0.0, -0.3], [0.185, -0.3], [0.185, -0.27], ...arc(0.2, 0, 0.05, 0.24, 260, 100, 10), [0.185, 0.27], [0.185, 0.3], [0, 0.3]], 40);
    bin.add(bolster.rotateX(Math.PI / 2).translate(side * 0.31, 5.67, 0));
    for (const front of [-1, 1]) {
      const pts = [], radii = [];
      for (let i = 0; i <= 90; i++) {
        const t = i / 90;
        const r = 0.18 * (1 - t) ** 1.15 + 0.032;
        const a = Math.PI / 2 - side * t * TAU * 2.6;
        pts.push(new THREE.Vector3(side * 0.31 + Math.cos(a) * r, 5.67 + Math.sin(a) * r, front * 0.3));
        radii.push(0.017 - 0.008 * t);
      }
      bin.add(limb(pts, radii, 6));
      bin.add(new THREE.SphereGeometry(0.036, 14, 10).scale(1, 1, 0.6).translate(side * 0.31, 5.67, front * 0.305));
    }
  }
  for (const front of [-1, 1]) {
    bin.add(box(0.62, 0.03, 0.05, 0, 5.852, front * 0.29));
    bin.add(box(0.62, 0.17, 0.03, 0, 5.765, front * 0.265));
  }
  // Abacus
  bin.add(box(0.8, 0.05, 0.72, 0, 5.895, 0)).add(box(0.88, 0.08, 0.8, 0, 5.96, 0));
  return bin.build();
}

function inscriptions(gold) {
  const group = new THREE.Group();
  const r = 9.93;
  NAMES.forEach((name, i) => {
    const tex = canvasTexture(
      canvas(2048, 128, (c, w, h) => {
        c.fillStyle = '#000';
        c.fillRect(0, 0, w, h);
        c.fillStyle = '#fff';
        c.font = `700 108px "GFS Neohellenic"`;
        c.letterSpacing = '34px';
        c.textAlign = 'center';
        c.textBaseline = 'middle';
        c.fillText(name, w / 2 + 17, h / 2 + 4);
      }),
      { srgb: false, anisotropy: 16 },
    );
    const half = BAY * 0.46;
    const g = revolve([[r, 6.79], [r, 6.41]], 40, bayAngle(i) - half, bayAngle(i) + half);
    const uv = g.attributes.uv;
    const across = half * 2 * r;
    for (let k = 0; k < uv.count; k++) uv.setXY(k, 1 - uv.getX(k) / across, 1 - uv.getY(k) / 0.38);
    const m = gold.clone();
    m.normalMap = null;
    m.roughness = 0.5;
    m.emissive.set(0x6b4212);
    m.alphaMap = tex;
    m.transparent = true;
    m.depthWrite = false;
    group.add(new THREE.Mesh(g, m));
  });
  return group;
}

function dome(mats) {
  const bin = new Bin();
  const painted = new Bin();
  const point = (a, f, d, v) => {
    const r = DOME_R + d;
    return v.set(Math.sin(a) * Math.cos(f) * r, DOME_Y + Math.sin(f) * r, Math.cos(a) * Math.cos(f) * r);
  };
  const V = () => new THREE.Vector3();

  /** Quads between two rectangles in (angle, latitude, depth); `to` null fills the first. */
  const patch = (target, corners, n = 1) => {
    const pos = [], uv = [];
    const v = V();
    const at = (s, t) => {
      const [p, q, r, w] = corners;
      const mix = (k) => (p[k] * (1 - s) + q[k] * s) * (1 - t) + (w[k] * (1 - s) + r[k] * s) * t;
      const a = mix(0), f = mix(1), d = mix(2);
      point(a, f, d, v);
      pos.push(v.x, v.y, v.z);
      uv.push(a * DOME_R * 0.8 + d, f * DOME_R + d);
    };
    for (let i = 0; i < n; i++) {
      const s0 = i / n, s1 = (i + 1) / n;
      at(s0, 0); at(s1, 1); at(s1, 0);
      at(s0, 0); at(s0, 1); at(s1, 1);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    g.computeVertexNormals();
    target.add(g);
  };
  const rect = (a0, a1, f0, f1, d) => [[a0, f0, d], [a1, f0, d], [a1, f1, d], [a0, f1, d]];
  const ring = (outer, inner, n) => {
    for (let k = 0; k < 4; k++) patch(bin, [outer[k], outer[(k + 1) % 4], inner[(k + 1) % 4], inner[k]], n);
  };

  const cols = BAYS * 3;
  const da = TAU / cols;
  const stars = [];
  let f0 = deg(5);
  const start = f0;
  for (let row = 0; row < 5; row++) {
    const f1 = f0 + da * Math.cos(f0) * 0.97;
    for (let c = 0; c < cols; c++) {
      const a0 = (c - 0.5) * da, a1 = a0 + da;
      const inset = (k, d) => rect(a0 + da * k, a1 - da * k, f0 + (f1 - f0) * k, f1 - (f1 - f0) * k, d);
      ring(inset(0, 0), inset(0.09, 0), 4);
      ring(inset(0.09, 0), inset(0.095, 0.13), 4);
      ring(inset(0.095, 0.13), inset(0.17, 0.13), 4);
      ring(inset(0.17, 0.13), inset(0.175, 0.25), 4);
      ring(inset(0.175, 0.25), inset(0.235, 0.25), 4);
      ring(inset(0.235, 0.25), inset(0.24, 0.34), 4);
      patch(painted, inset(0.24, 0.34), 4);
      const am = (a0 + a1) / 2, fm = (f0 + f1) / 2;
      const p = point(am, fm, 0.31, V());
      const m = new THREE.Matrix4().lookAt(new THREE.Vector3(0, DOME_Y, 0), p, new THREE.Vector3(0, 1, 0));
      const s = (f1 - f0) * DOME_R * 0.2;
      stars.push(m.scale(new THREE.Vector3(s, s, s)).setPosition(p));
    }
    f0 = f1;
  }
  const band = (from, to, n) =>
    Array.from({ length: n + 1 }, (_, i) => {
      const f = from + ((to - from) * i) / n;
      return [Math.cos(f) * DOME_R, DOME_Y + Math.sin(f) * DOME_R];
    });
  const top = Math.acos(OCULUS_R / DOME_R);
  bin.add(revolve([...band(start, 0, 3), [DOME_R, DOME_Y - 0.15]], 120));
  bin.add(revolve([[OCULUS_R, OCULUS.y + 1], ...band(top, f0, 14)], 120));

  const shape = new THREE.Shape();
  for (let i = 0; i < 16; i++) {
    const r = i % 2 ? 0.42 : 1;
    const a = (i / 16) * TAU + Math.PI / 2;
    shape[i ? 'lineTo' : 'moveTo'](Math.cos(a) * r, Math.sin(a) * r);
  }
  const star = new THREE.ExtrudeGeometry(shape, { depth: 0.05, bevelEnabled: true, bevelThickness: 0.16, bevelSize: 0.3, bevelOffset: -0.3, bevelSegments: 1 });

  const group = new THREE.Group();
  const shell = bin.mesh(mats.limestone);
  shell.material.shadowSide = THREE.DoubleSide;
  group.add(shell, painted.mesh(mats.lapis), instanced(star, mats.gold, stars));
  const rim = revolve([[OCULUS_R - 0.02, OCULUS.y + 0.4], ...arc(OCULUS_R + 0.02, OCULUS.y, 0.12, 0.12, 180, 300), [OCULUS_R + 0.34, OCULUS.y - 0.16], [OCULUS_R + 0.36, OCULUS.y + 0.1]], 96);
  const rimMesh = new THREE.Mesh(rim, mats.bronze);
  rimMesh.castShadow = true;
  group.add(rimMesh);
  return group;
}

function door(mats) {
  const stone = new Bin(), marble = new Bin(), bronze = new Bin();
  const W = 2 * CASE_R * Math.tan(BAY / 6);
  for (const k of [-1, 1]) {
    const m = facing(k * (BAY / 3), CASE_R);
    stone.add(box(W, 6, 0.3, 0, 3, -0.15, k), m);
    marble.add(box(W, 0.9, 0.05, 0, 0.45, 0.02), m).add(box(W, 0.08, 0.1, 0, 0.94, 0.03), m);
    // A shallow framed panel, so the wall is not blank
    for (const [w, h, x, y] of [[1.5, 0.09, 0, 5.2], [1.5, 0.09, 0, 1.5], [0.09, 3.79, -0.75, 3.35], [0.09, 3.79, 0.75, 3.35]]) {
      marble.add(box(w, h, 0.07, x, y, 0.02), m);
    }
  }
  const m = facing(0, CASE_R);
  stone.add(box(W, 1.2, 0.3, 0, 5.4, -0.15), m);
  marble.add(box(0.26, 4.6, 0.3, -1.05, 2.3, 0.02), m).add(box(0.26, 4.6, 0.3, 1.05, 2.3, 0.02), m);
  marble.add(box(2.36, 0.3, 0.3, 0, 4.72, 0.02), m).add(box(2.36, 0.1, 0.42, 0, 4.92, 0.05), m).add(box(2.36, 0.07, 0.52, 0, 5.0, 0.08), m);
  for (const s of [-1, 1]) {
    bronze.add(box(0.915, 4.57, 0.08, s * 0.46, 2.285, -0.1), m);
    for (let row = 0; row < 4; row++) {
      const y = 0.62 + row * 1.1;
      for (const [w, h, d, z] of [[0.6, 0.05, 0.07, 0.43], [0.6, 0.05, 0.07, -0.43], [0.05, 0.91, 0.07, 0.3], [0.05, 0.91, 0.07, -0.3]]) {
        const tall = h > w;
        bronze.add(box(w, h, d, s * 0.47 + (tall ? z : 0), y + (tall ? 0 : z), -0.04), m);
      }
      bronze.add(box(0.36, 0.62, 0.05, s * 0.47, y, -0.05), m).add(box(0.26, 0.52, 0.06, s * 0.47, y, -0.03), m);
      for (const x of [0.09, 0.85]) {
        bronze.add(new THREE.SphereGeometry(0.032, 12, 8).translate(s * x, y + 0.55, -0.055), m).add(new THREE.SphereGeometry(0.032, 12, 8).translate(s * x, y, -0.055), m);
      }
    }
    bronze.add(new THREE.TorusGeometry(0.12, 0.016, 10, 32).translate(s * 0.47, 2.06, 0.035), m);
    bronze.add(new THREE.SphereGeometry(0.045, 14, 10).translate(s * 0.47, 2.18, 0.02), m);
  }
  const group = new THREE.Group();
  group.add(stone.mesh(mats.limestone), marble.mesh(mats.marble), bronze.mesh(mats.bronze));
  return group;
}

function balustrade(mats) {
  const bin = new Bin();
  const r = 9.78, y = GALLERY_Y;
  bin.add(revolve([[r - 0.045, y + 1.04], [r - 0.045, y + 0.99], [r + 0.045, y + 0.99], [r + 0.045, y + 1.04], [r - 0.045, y + 1.04]].reverse(), 180));
  bin.add(revolve([[r - 0.02, y + 0.14], [r - 0.02, y + 0.1], [r + 0.02, y + 0.1], [r + 0.02, y + 0.14], [r - 0.02, y + 0.14]].reverse(), 180));
  const rails = bin.mesh(mats.bronze);

  // Crossed panels, the lattice Roman bronze-workers used for balustrades
  const panel = new Bin();
  const w = (TAU * r) / 60, h = 0.85, y0 = 0.14;
  const diagonal = Math.hypot(w, h), tilt = Math.atan2(h, w);
  for (const s of [-1, 1]) panel.add(new THREE.BoxGeometry(diagonal, 0.022, 0.016).rotateZ(s * tilt).translate(0, y0 + h / 2, 0));
  panel.add(new THREE.TorusGeometry(0.15, 0.012, 8, 32).translate(0, y0 + h / 2, 0));
  panel.add(new THREE.SphereGeometry(0.04, 14, 10).scale(1, 1, 0.6).translate(0, y0 + h / 2, 0));
  panel.add(new THREE.BoxGeometry(0.035, 1, 0.035).translate(w / 2, 0.5, 0));
  const panels = instanced(panel.build(), mats.bronze, Array.from({ length: 60 }, (_, i) => facing((i / 60) * TAU, r, y)));
  const group = new THREE.Group();
  group.add(rails, panels);
  return group;
}

export function createArchitecture(mats) {
  const group = new THREE.Group();
  const stone = new Bin();

  stone.add(revolve([[WALL_R, DOME_Y], [WALL_R, 0]], 120));
  // Lower entablature; its top is the gallery floor
  stone.add(revolve([
    [WALL_R, 7.3], [9.52, 7.3], [9.52, 7.24], ...arc(9.52, 7.12, 0.14, 0.12, 90, 0).map(([r, y]) => [r, y]).slice(1),
    [9.7, 7.1], [9.7, 6.99], [9.9, 6.98], [9.9, 6.83], [9.95, 6.82],
  ], 180));
  stone.add(revolve([[9.95, 6.38], [9.89, 6.37], [9.89, 6.32], [9.93, 6.31], [9.93, 6.19], [9.96, 6.18], [9.96, 6.09], [9.99, 6.08], [9.99, 6.0], [WALL_R, 6.0]], 180));
  // Upper cornice, where the dome springs
  stone.add(revolve([
    [WALL_R, DOME_Y], [10.82, DOME_Y], [10.82, 11.95], ...arc(10.82, 11.82, 0.14, 0.13, 90, 0).slice(1),
    [11.0, 11.8], [11.0, 11.68], [11.12, 11.67], [11.12, 11.4], [11.08, 11.39], [11.08, 11.3], [WALL_R, 11.3],
  ], 180));
  group.add(stone.mesh(mats.limestone));

  const frieze = new THREE.Mesh(revolve([[9.95, 6.82], [9.95, 6.38]], 180), mats.verde);
  group.add(frieze, inscriptions(mats.gold));

  const dentil = box(0.13, 0.12, 0.11);
  group.add(instanced(dentil, mats.limestone, Array.from({ length: 260 }, (_, i) => facing((i / 260) * TAU, 9.85, 6.905))));
  group.add(instanced(dentil.clone().scale(1.2, 1.2, 1.2), mats.limestone, Array.from({ length: 240 }, (_, i) => facing((i / 240) * TAU, 11.07, 11.59))));

  const between = Array.from({ length: BAYS }, (_, i) => (i + 0.5) * BAY);
  group.add(instanced(ionicColumn(), mats.marble, between.map((a) => facing(a, 10.3))));

  const pilaster = new Bin();
  pilaster.add(box(0.5, 3.4, 0.2, 0, 1.95, 0)).add(box(0.6, 0.14, 0.28, 0, 0.07, 0)).add(box(0.55, 0.1, 0.24, 0, 0.19, 0));
  pilaster.add(box(0.55, 0.08, 0.24, 0, 3.66, 0)).add(box(0.6, 0.1, 0.28, 0, 3.77, 0)).add(box(0.66, 0.18, 0.32, 0, 3.91, 0));
  group.add(instanced(pilaster.build(), mats.marble, between.map((a) => facing(a, 11.24, GALLERY_Y))));

  group.add(dome(mats), door(mats), balustrade(mats));
  return group;
}
