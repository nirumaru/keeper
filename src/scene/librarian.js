import * as THREE from 'three';
import { Bin, arc, box, canvas, canvasTexture, deg, limb, revolve, rng, TAU } from './util.js';

/* Mnemon, "the one who remembers": the title Greek cities gave to their keepers of records.
   Hephaestus built bronze servants that could think; this one he gave the head of Athena's owl.
   Like a real owl he cannot move his eyes, so he turns his whole head to look at you.

   He is modelled facing +Z, standing on y = 0. His left is +X. */

const { smoothstep, lerp, clamp } = THREE.MathUtils;
const V = (x, y, z) => new THREE.Vector3(x, y, z);

/** A surface from a function of (u, v) in 0..1 that writes a point; uv is in metres unless given. */
function sheet(nu, nv, point, uvAt) {
  const pos = [], uv = [], idx = [];
  const p = V(0, 0, 0);
  for (let j = 0; j <= nv; j++) {
    for (let i = 0; i <= nu; i++) {
      point(i / nu, j / nv, p);
      pos.push(p.x, p.y, p.z);
      uv.push(...uvAt(i / nu, j / nv, p));
    }
  }
  const row = nu + 1;
  for (let j = 0; j < nv; j++) {
    for (let i = 0; i < nu; i++) {
      const a = j * row + i;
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

function normalMapFrom(source, strength) {
  const { width: w, height: h } = source;
  const src = source.getContext('2d').getImageData(0, 0, w, h).data;
  const at = (x, y) => src[(((y + h) % h) * w + ((x + w) % w)) * 4];
  return canvasTexture(canvas(w, h, (c) => {
    const img = c.createImageData(w, h);
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const o = (y * w + x) * 4;
        img.data[o] = 128 - (at(x + 1, y) - at(x - 1, y)) * strength;
        img.data[o + 1] = 128 + (at(x, y + 1) - at(x, y - 1)) * strength;
        img.data[o + 2] = img.data[o + 3] = 255;
      }
    }
    c.putImageData(img, 0, 0);
  }), { srgb: false, repeat: true });
}

function createCloth() {
  // Plain weave, 32 threads across a tile
  const weave = normalMapFrom(canvas(256, 256, (c) => {
    const img = c.createImageData(256, 256);
    const r = rng(3);
    const slub = Array.from({ length: 64 }, () => r.range(0.75, 1.1));
    for (let y = 0; y < 256; y++) {
      for (let x = 0; x < 256; x++) {
        const i = x >> 3, j = y >> 3;
        const over = (i + j) % 2;
        const a = Math.sin((((x % 8) + 0.5) / 8) * Math.PI) * slub[i];
        const b = Math.sin((((y % 8) + 0.5) / 8) * Math.PI) * slub[32 + j];
        const o = (y * 256 + x) * 4;
        img.data[o] = img.data[o + 1] = img.data[o + 2] = 40 + (over ? a : b) * 150 + r() * 24;
        img.data[o + 3] = 255;
      }
    }
    c.putImageData(img, 0, 0);
  }), 0.7);
  weave.repeat.setScalar(1 / 0.055);

  const wool = (color, sheen) => new THREE.MeshPhysicalMaterial({
    color, normalMap: weave, roughness: 0.92, sheen: 0.5, sheenRoughness: 0.55, sheenColor: sheen, side: THREE.DoubleSide,
  });
  return { linen: wool(0xd9cdb4, 0xfff2d8), lapis: wool(0x233d6b, 0x6a88c2), trim: wool(0xb98a36, 0xffdf9a) };
}

/* Half-widths of the body under the cloth: [height, side to side, front to back] */
const BODY = [
  [0, 0.335, 0.325], [0.25, 0.3, 0.28], [0.6, 0.25, 0.225], [0.9, 0.215, 0.18], [1.1, 0.188, 0.155], [1.25, 0.21, 0.165],
  [1.38, 0.232, 0.16], [1.46, 0.228, 0.138], [1.52, 0.182, 0.112], [1.57, 0.105, 0.086], [1.62, 0.058, 0.058],
];
function girth(y) {
  let i = 0;
  while (i < BODY.length - 2 && y > BODY[i + 1][0]) i++;
  const [y0, a0, b0] = BODY[i], [y1, a1, b1] = BODY[i + 1];
  const t = smoothstep(y, y0, y1) * 0.5 + clamp((y - y0) / (y1 - y0), 0, 1) * 0.5;
  return [lerp(a0, a1, t), lerp(b0, b1, t)];
}

/** Rounded ridges with narrow valleys, the way hanging cloth stacks. */
const pleat = (x) => 1 - 1.7 * Math.abs(Math.sin(x)) ** 0.8;

/** Pleated linen tunic, girdled at the waist. */
function chiton() {
  return sheet(480, 150, (u, v, p) => {
    const a = (u - 0.5) * TAU + Math.PI; // seam at the back
    const y = 0.012 + v * 1.6;
    const [rx, rz] = girth(y);
    const skirt = 1 - smoothstep(y, 0.1, 1.1);
    const blouse = smoothstep(y, 1.1, 1.17) * (1 - smoothstep(y, 1.2, 1.36));
    const x = a * 13 + Math.sin(a * 3 + 1) * 1.5 + Math.sin(a * 5) * 0.8 + Math.sin(y * 3 + a * 2) * 0.5;
    const vary = 0.72 + 0.28 * Math.sin(a * 4 + 2) * Math.cos(a * 7);
    const cut = 1 - smoothstep(y, 1.42, 1.56);
    const depth = (0.006 + skirt * 0.013 * vary + blouse * 0.006) * cut;
    const r = pleat(x) * depth + pleat(x * 2.02 + 0.7) * depth * 0.22 + blouse * 0.022;
    p.set(Math.sin(a) * (rx + r), y, Math.cos(a) * (rz + r));
  }, (u, v) => [u * 2, v * 1.6]);
}

/* The himation: one long blue cloak, wound under the right arm and thrown over the left shoulder. */
const LEFT = deg(97);
function himationPoint(a, v, p) {
  const left = Math.cos(a - LEFT);
  const top = 1.08 + 0.475 * smoothstep(left, -0.35, 0.93);
  const bottom = 0.27 - 0.09 * Math.cos(a - LEFT - 0.5);
  const y = lerp(bottom, top, v);
  const [rx, rz] = girth(y);
  const side = smoothstep(left, 0.1, 0.95);
  // Room for the arm that is wrapped inside it
  const arm = side * smoothstep(y, 0.72, 1.12) * (1 - smoothstep(y, 1.38, 1.56));
  const swag = a * 5 - y * 9.5 * (0.4 + 0.6 * (1 - side)) + Math.sin(y * 4 + a) * 0.5;
  const fall = a * 9 + Math.sin(a * 2.3) * 1.3 + y * 1.5;
  const low = 1 - smoothstep(y, 0.25, 0.95);
  const edge = 1 - smoothstep(v, 0.94, 1) * 0.7;
  const r = 0.03 + low * 0.03 + arm * 0.125
    + pleat(swag) * 0.0115 * (1 - low * 0.55) * edge
    + pleat(swag * 2.1 + 0.4) * 0.0035 * edge
    + pleat(fall) * 0.02 * low;
  p.set(Math.sin(a) * (rx + r), y, Math.cos(a) * (rz + r * (1 - arm * 0.3)));
}

function himation(cloth) {
  const group = new THREE.Group();
  const angle = (u) => (u - 0.5) * TAU + Math.PI;
  const body = new THREE.Mesh(sheet(420, 150, (u, v, p) => himationPoint(angle(u), v, p), (u, v) => [u * 1.9, v * 1.1]), cloth.lapis);
  group.add(body);

  // Woven gold bands along both edges, and the rolled upper hem
  const band = (v0, v1) => sheet(420, 4, (u, v, p) => {
    himationPoint(angle(u), lerp(v0, v1, v), p);
    const l = Math.hypot(p.x, p.z);
    p.x += (p.x / l) * 0.0022; p.z += (p.z / l) * 0.0022;
  }, (u, v) => [u * 1.9, v * 0.05]);
  group.add(new THREE.Mesh(band(0.012, 0.042), cloth.trim), new THREE.Mesh(band(0.052, 0.059), cloth.trim));
  const rim = Array.from({ length: 241 }, (_, i) => {
    const p = V(0, 0, 0);
    himationPoint(angle(i / 240), 1, p);
    return p;
  });
  group.add(new THREE.Mesh(limb(rim, rim.map((_, i) => 0.0165 + 0.003 * Math.sin(i * 0.4)), 14, 0.16, 26), cloth.lapis));

  // The loose end, falling from the left forearm in zigzag folds
  const from = V(0.355, 1.135, 0.0), to = V(0.165, 1.115, 0.262);
  const out = V(0.8, 0, 0.6);
  const end = (u, v, p) => {
    p.lerpVectors(from, to, u);
    const drop = lerp(0.66, 0.5, u) + 0.05 * Math.abs(Math.sin(u * 9));
    const over = Math.min(1, v / 0.1);
    const open = 0.012 + 0.034 * smoothstep(v, 0.05, 0.8);
    const fold = pleat(u * 9.5 + v * 0.6) * open;
    p.addScaledVector(out, 0.052 * Math.sin((over * Math.PI) / 2) + fold * over);
    p.y += 0.052 * Math.cos((over * Math.PI) / 2) - Math.max(0, v - 0.05) * drop;
  };
  group.add(new THREE.Mesh(sheet(160, 70, end, (u, v) => [u * 0.5, v * 0.7]), cloth.lapis));
  group.add(new THREE.Mesh(sheet(160, 3, (u, v, p) => { end(u, 0.925 + v * 0.045, p); p.addScaledVector(out, 0.002); }, (u, v) => [u * 0.5, v * 0.04]), cloth.trim));
  return group;
}

/** One bronze feather: root at the origin, lying along +Y, its back to +Z. */
function feather(length, width, curl = 0.1) {
  return sheet(6, 9, (u, t, p) => {
    const s = u * 2 - 1;
    const w = width * 0.5 * Math.sqrt(t < 0.62 ? 0.3 + (0.7 * t) / 0.62 : Math.max(0.0, 1 - ((t - 0.62) / 0.38) ** 2));
    p.set(s * w, t * length, -s * s * w * 0.42 + curl * length * t * t);
  }, (u, t) => [u, t]);
}

/** Places a feather at `at`, growing along `along`, facing `out`. */
function lay(at, along, out) {
  const y = along.clone().normalize();
  const z = out.clone().addScaledVector(y, -out.dot(y)).normalize();
  return new THREE.Matrix4().makeBasis(V(0, 0, 0).crossVectors(y, z), y, z).setPosition(at);
}

function createMetals(mats) {
  const vane = normalMapFrom(canvas(128, 256, (c, w, h) => {
    c.fillStyle = '#777';
    c.fillRect(0, 0, w, h);
    c.lineWidth = 2;
    for (let y = -90; y < h + 90; y += 7) {
      c.strokeStyle = 'rgba(0,0,0,.6)';
      c.beginPath(); c.moveTo(0, y - 62); c.lineTo(w / 2, y); c.lineTo(w, y - 62); c.stroke();
    }
    c.fillStyle = '#fff';
    c.fillRect(w / 2 - 4, 0, 8, h);
  }), 0.6);
  const metal = (color, roughness, extra) => new THREE.MeshStandardMaterial({ color, roughness, metalness: 1, ...extra });
  return {
    body: metal(0xb27a45, 0.33, { normalMap: mats.bronze.normalMap }),
    dark: metal(0x5b3f2a, 0.42, { normalMap: mats.bronze.normalMap }),
    plume: metal(0xa06f42, 0.36, { normalMap: vane, side: THREE.DoubleSide }),
    pale: metal(0xe3c489, 0.34, { side: THREE.DoubleSide }),
    gold: metal(0xe0a840, 0.24, { side: THREE.DoubleSide }),
    horn: new THREE.MeshPhysicalMaterial({ color: 0x1b1512, roughness: 0.28, clearcoat: 0.6 }),
  };
}

const EYE_R = 0.0375;

function createHead(metal) {
  const head = new THREE.Group();
  const plumes = new Bin(), dark = new Bin(), pale = new Bin(), gold = new Bin();
  const C = V(0, 0.15, 0);
  const R = V(0.15, 0.148, 0.128);
  dark.add(new THREE.SphereGeometry(1, 48, 32).scale(R.x * 0.97, R.y * 0.97, R.z * 0.97).translate(C.x, C.y, C.z));

  // Rows of feathers from the crown down and back, leaving the face clear
  const n = V(0, 0, 0), at = V(0, 0, 0), down = V(0, 0, 0);
  for (let row = 0; row < 11; row++) {
    const th = 0.1 + row * 0.235;
    const count = Math.max(5, Math.round(Math.sin(th) * 27));
    for (let i = 0; i < count; i++) {
      const ph = ((i + (row % 2) * 0.5) / count) * TAU;
      n.set(Math.sin(th) * Math.sin(ph), Math.cos(th), Math.sin(th) * Math.cos(ph));
      if (n.z > 0.5 && n.y < 0.62 && n.y > -0.62) continue;
      at.copy(n).multiply(R).add(C);
      down.set(Math.cos(th) * Math.sin(ph), -Math.sin(th), Math.cos(th) * Math.cos(ph));
      const out = n.clone().divide(R).normalize();
      down.addScaledVector(out, 0.13);
      const s = 0.8 + 0.35 * Math.sin(th);
      plumes.add(feather(0.066 * s, 0.043 * s, -0.12), lay(at, down, out));
    }
  }

  // The face: two shallow dishes that gather sound and light, ruffed with feathers
  const lids = [];
  const uPupil = { value: 0.42 };
  const eyeMaterial = new THREE.MeshPhysicalMaterial({ color: 0x080503, roughness: 0.12, clearcoat: 1, clearcoatRoughness: 0.03 });
  eyeMaterial.onBeforeCompile = (s) => {
    s.uniforms.uPupil = uPupil;
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec2 vIris;')
      .replace('#include <begin_vertex>', `#include <begin_vertex>\nvIris = position.xy / ${EYE_R};`);
    s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec2 vIris; uniform float uPupil;')
      .replace('#include <emissivemap_fragment>', /* glsl */ `
        float ir = length(vIris), ia = atan(vIris.y, vIris.x);
        float ray = .5 + .5 * sin(ia * 47. + sin(ia * 13.) * 2.);
        ray = mix(ray, .5 + .5 * sin(ia * 90. + ir * 14.), .4);
        float open = smoothstep(uPupil, uPupil + .05, ir) * (1. - smoothstep(.9, .99, ir));
        vec3 amber = mix(vec3(1., .36, .025), vec3(.42, .085, .004), smoothstep(uPupil, .95, ir)) * (.35 + .8 * ray);
        totalEmissiveRadiance += amber * open * .8;`);
  };
  for (const s of [-1, 1]) {
    const m = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(deg(-3), s * deg(15), 0)).setPosition(s * 0.0655, 0.155, 0.112);
    pale.add(sheet(216, 14, (u, v, p) => {
      const a = u * TAU, q = lerp(0.04, 0.088, v);
      const ridge = 0.0011 * Math.cos(a * 36) * Math.min(1, v * 3);
      p.set(Math.cos(a) * q, Math.sin(a) * q * 1.08, 0.004 + 0.024 * v ** 1.6 + ridge);
    }, (u, v) => [u, v]), m);
    gold.add(new THREE.TorusGeometry(0.0425, 0.0042, 12, 64).translate(0, 0, 0.009), m);
    for (let i = 0; i < 34; i++) {
      const a = (i / 34) * TAU;
      const inner = -Math.cos(a) * s; // 1 where the dishes meet
      if (inner > 0.72) continue;
      const dir = V(Math.cos(a), Math.sin(a) * 1.05, -0.42);
      for (const [q, z, len, w] of [[0.083, 0.012, 0.042, 0.021], [0.086, 0.02, 0.026, 0.017]]) {
        (len < 0.03 ? pale : plumes).add(feather(len, w, -0.25), m.clone().multiply(lay(V(Math.cos(a) * q, Math.sin(a) * q * 1.08, z), dir, V(0, 0, 1))));
      }
    }
    const eye = new THREE.Mesh(new THREE.SphereGeometry(EYE_R, 40, 28), eyeMaterial);
    eye.applyMatrix4(m.clone().multiply(new THREE.Matrix4().makeRotationY(-s * deg(9)).setPosition(0, 0, -0.012)));
    const lid = new THREE.Mesh(new THREE.SphereGeometry(EYE_R * 1.045, 32, 14, 0, TAU, 0, Math.PI / 2), metal.body);
    lid.material.side = THREE.DoubleSide;
    const socket = new THREE.Group();
    socket.applyMatrix4(m.clone().multiply(new THREE.Matrix4().makeTranslation(0, 0, -0.012)));
    socket.add(lid);
    lids.push(lid);
    head.add(eye, socket);
  }

  // Brows: long feathers sweeping up from the beak
  const brows = [];
  for (const s of [-1, 1]) {
    const bin = new Bin();
    for (let i = 0; i < 9; i++) {
      const t = i / 8;
      bin.add(feather(0.072 + 0.018 * t, 0.024, 0.16), lay(
        V(s * (0.004 + t * 0.085), 0.0 + t * 0.043 + Math.sin(t * Math.PI) * 0.006, 0.012 - t * 0.022),
        V(s * (0.75 + t * 0.3), 0.72 - t * 0.12, -0.1 - t * 0.32), V(s * 0.1, 0.35, 1)));
    }
    const brow = new THREE.Mesh(bin.build(), metal.plume);
    brow.position.set(0, 0.182, 0.146);
    brows.push(brow);
    head.add(brow);
  }

  // Beak
  const beak = [V(0, 0.158, 0.118), V(0, 0.15, 0.148), V(0, 0.132, 0.167), V(0, 0.108, 0.172), V(0, 0.086, 0.162), V(0, 0.074, 0.153)];
  const spine = new THREE.CatmullRomCurve3(beak).getPoints(24);
  const hook = limb(spine, spine.map((_, i) => 0.0185 * Math.sqrt(1 - (i / 24) ** 1.7) + 0.0008), 18);
  head.add(new THREE.Mesh(hook, metal.horn));
  gold.add(new THREE.TorusGeometry(0.0185, 0.0024, 8, 32).rotateX(deg(38)).translate(0, 0.149, 0.146));

  // A wreath cut from Athena's tree
  const r = rng(19);
  for (const s of [-1, 1]) {
    const path = Array.from({ length: 26 }, (_, i) => {
      const a = lerp(Math.PI, 0.62, i / 25) * s;
      return V(Math.sin(a) * 0.162, 0.236 + 0.01 * Math.cos(a), Math.cos(a) * 0.142 - 0.004);
    });
    gold.add(limb(path, path.map((_, i) => 0.0032 - i * 0.00006), 7));
    for (let i = 1; i < 25; i++) {
      const p = path[i], along = path[i + 1].clone().sub(path[i - 1]).normalize();
      const out = V(p.x, 0, p.z).normalize();
      for (const lift of [0.75, -0.35]) {
        const d = along.clone().addScaledVector(out, r.range(0.3, 0.7)).add(V(0, lift * r.range(0.7, 1.2), 0));
        gold.add(feather(r.range(0.05, 0.07), 0.0155, r.range(-0.1, 0.15)), lay(p, d, out.clone().add(V(0, 0.5, 0))));
      }
      if (i % 5 === 2) dark.add(new THREE.SphereGeometry(0.0068, 12, 8).scale(1, 1.3, 1).translate(p.x * 1.09, p.y + 0.012, p.z * 1.09));
    }
  }

  head.add(plumes.mesh(metal.plume), dark.mesh(metal.dark), pale.mesh(metal.pale), gold.mesh(metal.gold));
  return { head, lids, brows, uPupil };
}

/** A turned bronze limb between two joints. */
function rod(bin, a, b, r0, r1) {
  const l = a.distanceTo(b);
  const g = revolve([[0, 0], ...arc(0, 0.02, r0 * 0.8, 0.02, -90, 0, 6), [r0, l * 0.22], [(r0 + r1) * 0.51, l * 0.5], [r1, l * 0.82], [r1 * 0.86, l * 0.93], [r1 * 0.7, l], [0, l]], 28);
  bin.add(g, new THREE.Matrix4().compose(a, new THREE.Quaternion().setFromUnitVectors(V(0, 1, 0), b.clone().sub(a).normalize()), V(1, 1, 1)));
}
function joint(bin, trim, p, r, axis) {
  bin.add(new THREE.SphereGeometry(r, 28, 18).translate(p.x, p.y, p.z));
  const q = new THREE.Quaternion().setFromUnitVectors(V(0, 0, 1), axis.clone().normalize());
  trim.add(new THREE.TorusGeometry(r * 0.98, r * 0.13, 8, 36).applyQuaternion(q).translate(p.x, p.y, p.z));
}
/** Three-jointed finger through the given points. */
function finger(bin, pts, r) {
  for (let i = 0; i < pts.length - 1; i++) {
    bin.add(limb([pts[i], pts[i].clone().lerp(pts[i + 1], 0.5), pts[i + 1]], [r, r * 0.86, r * 0.92], 10));
    bin.add(new THREE.SphereGeometry(r * 1.12, 12, 8).translate(pts[i].x, pts[i].y, pts[i].z));
    r *= 0.9;
  }
  const e = pts[pts.length - 1];
  bin.add(new THREE.SphereGeometry(r, 12, 8).translate(e.x, e.y, e.z));
}

/** A hinged pair of waxed boards, the notebook of the ancient world. */
function createTablet(mats, metal) {
  const group = new THREE.Group();
  const wax = canvasTexture(canvas(512, 720, (c, w, h) => {
    const r = rng(12);
    c.fillStyle = '#2a1a12';
    c.fillRect(0, 0, w, h);
    for (let i = 0; i < 500; i++) {
      c.fillStyle = `rgba(${r() < 0.5 ? '96,58,36' : '10,6,4'},${r() * 0.07})`;
      c.beginPath(); c.arc(r() * w, r() * h, r() * 60, 0, TAU); c.fill();
    }
    c.font = '400 44px "GFS Neohellenic"';
    c.fillStyle = '#b98f62';
    ['ΜΝΗΜΟΣΥΝΗΣ', 'ΤΟΔΕ ΕΡΓΟΝ', 'ΕΝ ΦΡΑΣΙΝ', 'ΔΕΛΤΟΙΣΙ', 'ΓΡΑΦΕ ΜΟΙ', 'ΠΑΝΘ ΟΣΑ', 'ΜΕΜΝΗΣΑΙ'].forEach((line, i) => {
      let x = 56;
      for (const ch of line) { c.fillText(ch, x, 100 + i * 82 + r() * 6); x += 38 + r() * 5; }
    });
  }));
  const waxed = new THREE.MeshPhysicalMaterial({ map: wax, roughness: 0.42, clearcoat: 0.25, clearcoatRoughness: 0.5 });
  const W = 0.15, H = 0.21;
  for (const s of [-1, 1]) {
    const leaf = new THREE.Group();
    const wood = new Bin();
    wood.add(box(W, 0.008, H, (s * W) / 2, 0, 0));
    for (const z of [-1, 1]) wood.add(box(W, 0.007, 0.013, (s * W) / 2, 0.006, z * (H / 2 - 0.0065)));
    for (const x of [0.0065, W - 0.0065]) wood.add(box(0.013, 0.007, H, s * x, 0.006, 0));
    const face = new THREE.Mesh(new THREE.PlaneGeometry(W - 0.024, H - 0.024).rotateX(-Math.PI / 2).translate((s * W) / 2, 0.0052, 0), waxed);
    leaf.add(wood.mesh(mats.walnut), face);
    leaf.rotation.z = s * deg(9);
    group.add(leaf);
  }
  const rings = new Bin();
  for (const z of [-0.06, 0.06]) rings.add(new THREE.TorusGeometry(0.008, 0.0016, 8, 20).translate(0, 0.004, z));
  group.add(rings.mesh(metal.gold));
  return group;
}

function createBody(mats, metal, cloth) {
  const group = new THREE.Group();
  const bronze = new Bin(), trim = new Bin(), plumes = new Bin();

  // Neck: a stack of turned rings
  for (let i = 0; i < 7; i++) {
    const r = 0.052 + (i % 2) * 0.006;
    (i % 2 ? trim : bronze).add(revolve(arc(r - 0.012, 1.585 + i * 0.0155, 0.012, 0.009, -90, 90, 8), 48));
  }
  // Gorget of feathers over the shoulders
  for (let row = 5; row >= 0; row--) {
    const count = 18 + row * 5;
    for (let i = 0; i < count; i++) {
      const a = ((i + (row % 2) / 2) / count) * TAU;
      // Lie along the slope of the body, a finger's breadth above the linen
      const on = (h, lift) => {
        const [rx, rz] = girth(h);
        return V(Math.sin(a) * (rx + lift), h, Math.cos(a) * (rz + lift));
      };
      const y = 1.628 - row * 0.021;
      const at = on(y, 0.007 + (5 - row) * 0.0012);
      const along = on(y - 0.035, 0.021).sub(at);
      const out = V(Math.sin(a), 0, Math.cos(a)).addScaledVector(along.clone().normalize(), -Math.sin(a) * along.clone().normalize().x - Math.cos(a) * along.clone().normalize().z);
      plumes.add(feather(0.058, 0.036, 0), lay(at, along, out));
    }
  }

  // Left arm, inside the cloak until the wrist; the hand carries the tablet
  const L = { shoulder: V(0.235, 1.43, 0), elbow: V(0.335, 1.14, 0.03), wrist: V(0.1, 1.105, 0.33) };
  rod(bronze, L.elbow, L.wrist, 0.043, 0.029);
  joint(bronze, trim, L.wrist, 0.026, L.wrist.clone().sub(L.elbow));
  bronze.add(new THREE.SphereGeometry(1, 24, 16).scale(0.044, 0.017, 0.05).translate(0.06, 1.108, 0.365));
  for (let i = 0; i < 4; i++) {
    const x = 0.085 - i * 0.024;
    finger(bronze, [V(x, 1.108, 0.4), V(x - 0.006, 1.112, 0.438 - i * 0.002), V(x - 0.01, 1.122, 0.466 - i * 0.003), V(x - 0.012, 1.137, 0.482 - i * 0.003)], 0.0095);
  }
  finger(bronze, [V(0.09, 1.115, 0.345), V(0.125, 1.116, 0.372), V(0.147, 1.122, 0.398)], 0.0105);

  // Right arm, bare, on its own pivot so that it can write
  const right = new THREE.Group();
  const S = V(-0.232, 1.445, 0.0);
  right.position.copy(S);
  const rb = new Bin(), rt = new Bin(), rp = new Bin();
  const E = V(-0.105, -0.29, 0.035), Wr = V(0.075, -0.2, 0.3);
  const O = V(0, 0, 0);
  rb.add(new THREE.SphereGeometry(0.072, 28, 18));
  rod(rb, O, E, 0.05, 0.037);
  joint(rb, rt, E, 0.043, V(1, 0.2, 0.55));
  rod(rb, E, Wr, 0.042, 0.027);
  joint(rb, rt, Wr, 0.026, Wr.clone().sub(E));
  for (const t of [0.62, 0.7]) {
    const p = E.clone().lerp(Wr, t);
    rt.add(new THREE.TorusGeometry(0.036, 0.004, 8, 32).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(V(0, 0, 1), Wr.clone().sub(E).normalize())).translate(p.x, p.y, p.z));
  }
  // Pauldron: feathers spreading from the point of the shoulder down over the arm
  for (let row = 4; row >= 0; row--) {
    const count = [7, 11, 13, 13, 12][row];
    for (let i = 0; i < count; i++) {
      const a = ((i + (row % 2) * 0.5) / count) * TAU;
      const th = Math.min(1.45, 0.18 + row * 0.42);
      const out = V(Math.sin(th) * Math.cos(a), Math.cos(th), Math.sin(th) * Math.sin(a));
      const at = out.clone().multiplyScalar(0.074).add(V(-0.006 * row, -0.028 * Math.max(0, row - 2), 0));
      const along = V(0, -1, 0).addScaledVector(out, out.y).normalize().addScaledVector(out, -0.12).add(V(-0.12, 0, 0));
      rp.add(feather(0.066, 0.044, -0.06), lay(at, along, out));
    }
  }
  const P = V(0.105, -0.195, 0.345); // palm
  rb.add(new THREE.SphereGeometry(1, 24, 16).scale(0.034, 0.019, 0.044).applyQuaternion(new THREE.Quaternion().setFromEuler(new THREE.Euler(0.15, 0.5, -0.7))).translate(P.x, P.y, P.z));
  const tip = V(0.185, -0.258, 0.4);
  finger(rb, [P.clone().add(V(0.012, 0.018, 0.034)), V(0.15, -0.182, 0.408), V(0.172, -0.208, 0.412), V(0.175, -0.232, 0.402)], 0.0092);
  finger(rb, [P.clone().add(V(0.022, 0.0, 0.03)), V(0.158, -0.202, 0.392), V(0.176, -0.226, 0.394), V(0.177, -0.24, 0.39)], 0.0092);
  finger(rb, [P.clone().add(V(0.026, -0.014, 0.018)), V(0.156, -0.224, 0.37), V(0.158, -0.243, 0.352)], 0.0088);
  finger(rb, [P.clone().add(V(0.02, -0.022, 0.004)), V(0.14, -0.235, 0.348), V(0.136, -0.25, 0.332)], 0.008);
  finger(rb, [P.clone().add(V(0.022, 0.014, -0.012)), V(0.15, -0.19, 0.345), V(0.172, -0.222, 0.378)], 0.0102);
  const stylus = [tip, V(0.172, -0.225, 0.392), V(0.13, -0.118, 0.366), V(0.121, -0.095, 0.36)];
  rt.add(limb(stylus, [0.0008, 0.0034, 0.0036, 0.0062], 10));
  right.add(rb.mesh(metal.body), rt.mesh(metal.gold), rp.mesh(metal.plume));

  // Girdle, with the keys of the library
  trim.add(sheet(120, 6, (u, v, p) => {
    const a = u * TAU, [rx, rz] = girth(1.1);
    const b = 0.016 + 0.006 * Math.sin(v * Math.PI);
    p.set(Math.sin(a) * (rx + b), 1.085 + v * 0.03, Math.cos(a) * (rz + b));
  }, (u, v) => [u, v]));
  const keys = new THREE.Group();
  const kb = new Bin();
  kb.add(new THREE.TorusGeometry(0.03, 0.0032, 8, 36));
  for (const [tilt, l] of [[-0.24, 0.13], [0.02, 0.155], [0.27, 0.12]]) {
    const k = new Bin();
    k.add(new THREE.TorusGeometry(0.012, 0.0032, 8, 24).translate(0, -0.012, 0));
    k.add(new THREE.CylinderGeometry(0.0036, 0.0036, l, 10).translate(0, -0.024 - l / 2, 0));
    k.add(new THREE.BoxGeometry(0.03, 0.006, 0.005).translate(0.013, -0.022 - l, 0));
    for (const x of [0.01, 0.019, 0.027]) k.add(new THREE.BoxGeometry(0.004, 0.018, 0.005).translate(x, -0.013 - l, 0));
    kb.add(k.build(), new THREE.Matrix4().makeRotationZ(tilt).setPosition(Math.sin(tilt) * 0.03, -Math.cos(tilt) * 0.028, tilt * 0.012));
  }
  keys.add(kb.mesh(metal.gold));
  keys.position.set(-0.148, 1.05, 0.178);
  keys.rotation.set(-0.12, -0.62, 0);

  const tablet = createTablet(mats, metal);
  tablet.position.set(0.045, 1.155, 0.405);
  tablet.rotation.set(deg(-24), deg(4), deg(-3));

  group.add(new THREE.Mesh(chiton(), cloth.linen), himation(cloth), bronze.mesh(metal.body), trim.mesh(metal.gold), plumes.mesh(metal.plume), right, keys, tablet);
  return { group, right, keys };
}

/** Soft darkness where the robe meets the floor. */
function contactShadow() {
  const m = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    vertexShader: 'varying vec2 vP; void main() { vP = position.xz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
    fragmentShader: 'varying vec2 vP; void main() { float r = length(vP); gl_FragColor = vec4(0., 0., 0., .72 * pow(1. - smoothstep(.24, .85, r), 1.6)); }',
  });
  return new THREE.Mesh(new THREE.CircleGeometry(0.9, 48).rotateX(-Math.PI / 2).translate(0, 0.004, 0), m);
}

const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));

export function createLibrarian(mats, { x, z, face }) {
  const metal = createMetals(mats);
  const cloth = createCloth();
  const body = createBody(mats, metal, cloth);
  const { head, lids, brows, uPupil } = createHead(metal);
  const neck = new THREE.Group();
  neck.position.y = 1.665;
  neck.rotation.order = 'YXZ';
  neck.add(head);
  head.position.y = -0.03;

  const group = new THREE.Group();
  const figure = new THREE.Group();
  figure.add(body.group, neck);
  figure.traverse((o) => { if (o.isMesh) o.castShadow = o.receiveShadow = true; });
  // A little light of his own, so his face is never lost in the shade
  const glow = new THREE.PointLight(0xffdcae, 1.5, 3, 2);
  glow.position.set(-0.45, 2.15, 0.95);
  const shade = contactShadow();
  group.add(figure, shade, glow);
  group.position.set(x, 0, z);
  group.rotation.y = face;

  const r = rng(808);
  const look = { yaw: 0, pitch: 0, roll: 0 };
  const speed = { yaw: 0, pitch: 0, roll: 0 };
  const goal = { yaw: 0, pitch: 0, roll: 0 };
  let nextLook = 0, nextTilt = 5, nextBlink = 2, blink = 1, nextNote = 9, noteUntil = 0, turning = false, strained = 0, time = 0, write = 0;
  const eye = V(0, 0, 0);

  /** Follows the visitor. `calm` drops everything but slow turns of the head. */
  function update(dt, visitor, calm) {
    time += dt;
    eye.set(x, 1.82, z);
    const dx = visitor.x - eye.x, dz = visitor.z - eye.z;
    const near = Math.hypot(dx, dz);
    const toYaw = wrap(Math.atan2(dx, dz) - group.rotation.y);
    const toPitch = -Math.atan2(visitor.y - eye.y, near);

    // Between glances he goes back to his notes
    if (!calm && time > nextNote) {
      noteUntil = time + r.range(3, 5.5);
      nextNote = noteUntil + r.range(9, 18);
    }
    const noting = time < noteUntil && near > 1.6;

    // An owl holds its head still, then moves it all at once
    const off = Math.hypot(toYaw - goal.yaw, toPitch - goal.pitch);
    if (time > nextLook || off > 0.3 || noting) {
      goal.yaw = noting ? 0.02 : clamp(toYaw, -2.35, 2.35);
      goal.pitch = noting ? 0.62 : clamp(toPitch, -0.5, 0.6);
      nextLook = time + r.range(0.35, 1.1);
    }
    if (!calm && time > nextTilt) {
      goal.roll = goal.roll || noting ? 0 : r.pick([-1, 1]) * r.range(0.16, 0.4);
      nextTilt = time + (goal.roll ? r.range(1.6, 3.2) : r.range(5, 11));
    }
    for (const k of ['yaw', 'pitch', 'roll']) {
      const stiff = calm ? 14 : k === 'roll' ? 60 : 95;
      speed[k] += ((goal[k] - look[k]) * stiff - speed[k] * 2 * Math.sqrt(stiff) * 0.92) * dt;
      look[k] += speed[k] * dt;
    }
    neck.rotation.set(look.pitch, look.yaw, look.roll);

    // The head can go most of the way round; the body follows when it has gone too far
    strained = Math.abs(toYaw) > 1.15 ? strained + dt : 0;
    if (strained > 0.9) turning = true;
    if (Math.abs(toYaw) < 0.12) turning = false;
    if (turning) {
      const step = clamp(toYaw, -1, 1) * Math.min(1, dt * 1.7);
      group.rotation.y += step;
      look.yaw -= step;
      goal.yaw -= step;
    }

    if (time > nextBlink) {
      blink = 0;
      nextBlink = time + (r() < 0.2 ? 0.45 : r.range(2.5, 7));
    }
    blink = Math.min(1, blink + dt / 0.26);
    const shut = calm ? 0 : Math.sin(blink * Math.PI);
    const rest = noting ? -0.3 : -0.72;
    for (const lid of lids) lid.rotation.x = lerp(rest, Math.PI / 2, shut);

    // Pupils widen for someone close; brows lift with a tilted head
    const wide = near < 2.4 ? 0.56 : 0.42;
    uPupil.value += (wide - uPupil.value) * Math.min(1, dt * 3);
    brows.forEach((b, i) => { b.rotation.z = (i ? 1 : -1) * Math.abs(look.roll) * 0.28; });

    write += ((noting ? 1 : 0) - write) * Math.min(1, dt * 5);
    const t = calm ? 0 : time;
    body.right.rotation.set(
      0.012 * Math.sin(t * 0.7) + write * 0.012 * Math.sin(t * 13),
      write * (0.022 * Math.sin(t * 2.1) + 0.014 * Math.sin(t * 9.5)) - 0.03 * (1 - write),
      (1 - write) * -0.03,
    );
    figure.rotation.z = 0.0045 * Math.sin(t * 0.55);
    figure.rotation.x = 0.004 * Math.sin(t * 0.43 + 1);
    body.keys.rotation.z = 0.03 * Math.sin(t * 1.3);
  }

  return { group, shade, solid: [x, z, 0.5], update };
}
