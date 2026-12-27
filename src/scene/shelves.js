import * as THREE from 'three';
import { BAY, BAYS, CASE_R, GALLERY_Y, bayAngle } from './architecture.js';
import { Bin, board, box, canvas, canvasTexture, facing, rng, TAU } from './util.js';

const CELLS = 16;
const TITLES = ['ΘΕΟΓΟΝΙΑ', 'ΙΛΙΑΣ', 'ΟΔΥΣΣΕΙΑ', 'ΤΙΜΑΙΟΣ', 'ΦΑΙΔΡΟΣ', 'ΑΝΤΙΓΟΝΗ', 'ΒΑΚΧΑΙ', 'ΝΕΦΕΛΑΙ', 'ΙΣΤΟΡΙΑΙ', 'ΥΜΝΟΙ', 'ΜΕΛΗ', 'ΟΡΝΙΘΕΣ', 'ΜΗΔΕΙΑ', 'ΦΥΣΙΚΑ', 'ΠΟΙΗΤΙΚΗ', 'ΣΥΜΠΟΣΙΟΝ'];

/* One strip of 16 spine designs. Red = leather shade, green = gilding, blue = title label.
   A second canvas holds height, for the raised bands. */
function spineAtlas() {
  const W = 2048, H = 1024, cw = W / CELLS;
  const r = rng(71);
  const height = canvas(W, H, (c) => { c.fillStyle = 'rgb(110,110,110)'; c.fillRect(0, 0, W, H); });
  const hc = height.getContext('2d', { willReadFrequently: true });
  const color = canvas(W, H, (c) => {
    for (let i = 0; i < CELLS; i++) {
      const x = i * cw;
      c.save();
      c.beginPath();
      c.rect(x, 0, cw, H);
      c.clip();
      hc.save();
      hc.beginPath();
      hc.rect(x, 0, cw, H);
      hc.clip();
      c.fillStyle = 'rgb(205,0,0)';
      c.fillRect(x, 0, cw, H);
      const bands = i % 4 === 3 ? 0 : 3 + (i % 3);
      const label = Math.floor(H * (0.14 + 0.1 * r()));
      const gild = (y, h) => { c.fillStyle = 'rgb(210,255,0)'; c.fillRect(x, y, cw, h); };
      if (i % 5 !== 4) {
        c.fillStyle = 'rgb(200,0,255)';
        c.fillRect(x, label, cw, 150);
        gild(label - 8, 5);
        gild(label + 153, 5);
      }
      c.fillStyle = 'rgb(210,255,0)';
      c.font = '700 26px "GFS Neohellenic"';
      c.textAlign = 'center';
      c.textBaseline = 'middle';
      const title = TITLES[i];
      const half = Math.ceil(title.length / 2);
      if (title.length > 6) {
        c.fillText(title.slice(0, half), x + cw / 2, label + 58);
        c.fillText(title.slice(half), x + cw / 2, label + 92);
      } else c.fillText(title, x + cw / 2, label + 75);
      for (let b = 0; b < bands; b++) {
        const y = H * (0.42 + (0.5 * b) / bands);
        const grad = c.createLinearGradient(0, y - 14, 0, y + 22);
        grad.addColorStop(0, 'rgba(255,0,0,0)');
        grad.addColorStop(0.35, 'rgba(255,0,0,.8)');
        grad.addColorStop(0.7, 'rgba(90,0,0,.75)');
        grad.addColorStop(1, 'rgba(90,0,0,0)');
        c.fillStyle = grad;
        c.fillRect(x, y - 14, cw, 36);
        const hg = hc.createLinearGradient(0, y - 13, 0, y + 13);
        hg.addColorStop(0, 'rgba(255,255,255,0)');
        hg.addColorStop(0.5, 'rgba(255,255,255,1)');
        hg.addColorStop(1, 'rgba(255,255,255,0)');
        hc.fillStyle = hg;
        hc.fillRect(x, y - 13, cw, 26);
        if (i % 2) { gild(y - 24, 3); gild(y + 24, 3); }
        if (i % 3 === 0) {
          // A small gilt flower between the bands
          const fy = y + (H * 0.25) / bands;
          for (let p = 0; p < 6; p++) {
            c.fillStyle = 'rgb(210,255,0)';
            c.beginPath();
            c.ellipse(x + cw / 2 + Math.cos((p / 6) * TAU) * 13, fy + Math.sin((p / 6) * TAU) * 13, 8, 4, (p / 6) * TAU, 0, TAU);
            c.fill();
          }
        }
      }
      gild(26, 4);
      gild(H - 34, 4);
      // Handling wear: scuffs, and rubbed head and foot
      for (let k = 0; k < 260; k++) {
        const v = r() < 0.5 ? 255 : 70;
        c.fillStyle = `rgba(${v},0,0,${0.03 + r() * 0.1})`;
        c.fillRect(x + r() * cw, r() * H, 1 + r() * 5, 3 + r() * 70);
      }
      for (const [y0, y1] of [[0, 60], [H, H - 60]]) {
        const g = c.createLinearGradient(0, y0, 0, y1);
        g.addColorStop(0, 'rgba(255,0,0,.55)');
        g.addColorStop(1, 'rgba(255,0,0,0)');
        c.fillStyle = g;
        c.fillRect(x, Math.min(y0, y1), cw, 60);
      }
      for (let k = 0; k < 1500; k++) {
        hc.fillStyle = `rgba(${r() < 0.5 ? 255 : 0},0,0,.16)`;
        hc.fillRect(x + r() * cw, r() * H, 2, 2);
      }
      c.restore();
      hc.restore();
    }
  });
  const src = hc.getImageData(0, 0, W, H).data;
  const normal = canvas(W, H, (c) => {
    const img = c.createImageData(W, H);
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const o = (y * W + x) * 4;
        const dx = src[(y * W + Math.min(W - 1, x + 1)) * 4] - src[(y * W + Math.max(0, x - 1)) * 4];
        const dy = src[(Math.min(H - 1, y + 1) * W + x) * 4] - src[(Math.max(0, y - 1) * W + x) * 4];
        img.data[o] = 128 - dx * 1.6;
        img.data[o + 1] = 128 + dy * 1.6;
        img.data[o + 2] = 255;
        img.data[o + 3] = 255;
      }
    }
    c.putImageData(img, 0, 0);
  });
  return {
    map: canvasTexture(color, { srgb: false, anisotropy: 16 }),
    normalMap: canvasTexture(normal, { srgb: false, anisotropy: 8 }),
  };
}

/** Unit book: spine at z = 0 facing +Z, one wide, one tall, one deep. */
function bookGeometry() {
  const pos = [], nor = [], uv = [], page = [], idx = [];
  const arcSteps = 4;
  const outline = [[-0.5, -1]];
  for (let i = 0; i <= arcSteps; i++) {
    const t = i / arcSteps;
    outline.push([-0.5 + t, -0.07 + Math.sin(t * Math.PI) * 0.07]);
  }
  outline.push([0.5, -1]);
  const quad = (p, q, np, nq, u0, u1) => {
    const b = pos.length / 3;
    pos.push(p[0], 0, p[1], q[0], 0, q[1], q[0], 1, q[1], p[0], 1, p[1]);
    for (const n of [np, nq, nq, np]) nor.push(n[0], 0, n[1]);
    uv.push(u0, 0, u1, 0, u1, 1, u0, 1);
    page.push(0, 0, 0, 0);
    idx.push(b, b + 1, b + 2, b, b + 2, b + 3);
  };
  quad(outline[0], outline[1], [-1, 0], [-1, 0], 0.02, 0.05);
  for (let i = 0; i < arcSteps; i++) {
    const n = (t) => { const a = (t - 0.5) * 1.7; return [Math.sin(a), Math.cos(a)]; };
    quad(outline[i + 1], outline[i + 2], n(i / arcSteps), n((i + 1) / arcSteps), 0.04 + (0.92 * i) / arcSteps, 0.04 + (0.92 * (i + 1)) / arcSteps);
  }
  quad(outline[arcSteps + 1], outline[arcSteps + 2], [1, 0], [1, 0], 0.95, 0.98);
  // Top edge: the boards, then the paper block set just inside them
  const top = (x0, x1, z0, z1, y, isPage) => {
    const b = pos.length / 3;
    pos.push(x0, y, z0, x1, y, z0, x1, y, z1, x0, y, z1);
    for (let k = 0; k < 4; k++) { nor.push(0, 1, 0); page.push(isPage); }
    uv.push(0.5, 0.6, 0.5, 0.6, 0.5, 0.6, 0.5, 0.6);
    idx.push(b, b + 1, b + 2, b, b + 2, b + 3);
  };
  top(-0.5, 0.5, -0.01, -1, 0.998, 0);
  top(-0.4, 0.4, -0.1, -0.98, 1, 1);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(nor, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setAttribute('aPage', new THREE.Float32BufferAttribute(page, 1));
  g.setIndex(idx);
  return g;
}

function bookMaterial() {
  const m = new THREE.MeshStandardMaterial({ ...spineAtlas(), roughness: 0.62, normalScale: new THREE.Vector2(0.8, 0.8) });
  m.onBeforeCompile = (s) => {
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nattribute float aPage; attribute float aCell; varying float vPage; varying float vUp;')
      .replace('#include <uv_vertex>', `#include <uv_vertex>
        vPage = aPage; vUp = uv.y;
        vMapUv = vNormalMapUv = vec2((aCell + uv.x) / ${CELLS}., uv.y);`);
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying float vPage; varying float vUp;')
      .replace('#include <map_fragment>', 'vec4 spine = texture2D(map, vMapUv); float gilt = smoothstep(.35, .75, spine.g) * (1. - vPage);')
      .replace('#include <color_fragment>', `#include <color_fragment>
        diffuseColor.rgb *= .35 + spine.r * .95;
        diffuseColor.rgb = mix(diffuseColor.rgb, diffuseColor.rgb * .28 + vec3(.012, .006, .004), spine.b * (1. - gilt));
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.78, .5, .17), gilt);
        diffuseColor.rgb = mix(diffuseColor.rgb, vec3(.5, .4, .27), vPage);
        diffuseColor.rgb *= mix(.4, 1., smoothstep(0., .16, vUp)) * mix(1., .72, smoothstep(.7, 1., vUp));`)
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\nroughnessFactor = mix(roughnessFactor, .4, gilt);')
      .replace('#include <metalnessmap_fragment>', '#include <metalnessmap_fragment>\nmetalnessFactor = gilt * .85;');
  };
  return m;
}

/** Papyrus roll seen end-on: left half of the texture is the spiral, right half the sheet. */
function scrollParts() {
  const tex = canvasTexture(canvas(512, 256, (c) => {
    const r = rng(5);
    c.fillStyle = '#b99a68';
    c.fillRect(0, 0, 512, 256);
    c.strokeStyle = 'rgba(66,42,20,.75)';
    c.lineWidth = 3;
    c.beginPath();
    for (let a = 0; a < TAU * 11; a += 0.1) {
      const q = 14 + (a / (TAU * 11)) * 112;
      c.lineTo(128 + Math.cos(a) * q, 128 + Math.sin(a) * q);
    }
    c.stroke();
    c.fillStyle = '#3a2415';
    c.beginPath();
    c.arc(128, 128, 20, 0, TAU);
    c.fill();
    for (let k = 0; k < 900; k++) {
      c.fillStyle = `rgba(${r() < 0.5 ? '230,205,160' : '96,68,38'},${r() * 0.2})`;
      c.fillRect(258 + r() * 250, r() * 256, 1 + r() * 60, 1);
    }
  }));
  const bin = new Bin();
  const cap = new THREE.CircleGeometry(1, 20);
  const uv = cap.attributes.uv;
  for (let i = 0; i < uv.count; i++) uv.setX(i, uv.getX(i) * 0.5);
  bin.add(cap);
  const body = new THREE.CylinderGeometry(1, 1, 1, 20, 1, true).rotateX(Math.PI / 2).translate(0, 0, -0.5);
  const buv = body.attributes.uv;
  for (let i = 0; i < buv.count; i++) buv.setX(i, 0.52 + buv.getX(i) * 0.46);
  bin.add(body);
  return [bin.build(), new THREE.MeshStandardMaterial({ map: tex, roughness: 0.9 })];
}

/* Each Muse keeps a slightly different shelf: these lead the mix in her bay. */
const LEATHER = ['#6b2a1e', '#4a1f1a', '#7a4a26', '#39301f', '#8a6a3e', '#2c3a2c', '#24304a', '#5b3520', '#a58a5c', '#3d2230'];
const LEAD = [null, '#6e2b1e', '#7d5a2c', '#5f6236', '#431a22', '#8c5a2a', '#7a2230', '#a89164', '#22345a', '#27442f'];

export function createShelves(mats) {
  const group = new THREE.Group();
  const geometry = bookGeometry();
  const leather = bookMaterial();
  const [rollGeometry, rollMaterial] = scrollParts();
  const W = 2 * CASE_R * Math.tan(BAY / 6);
  const D = 0.36;
  const local = new THREE.Matrix4();
  const quat = new THREE.Quaternion();
  const Z = new THREE.Vector3(0, 0, 1);

  for (let bay = 0; bay < BAYS; bay++) {
    const r = rng(900 + bay * 17);
    const wood = new Bin(), gilt = new Bin();
    const books = [], rolls = [];

    const fill = (frame, y, height) => {
      const inner = W / 2 - 0.1;
      if (r() < 0.13) {
        // Rolls, stacked like honeycomb
        const rad = r.range(0.036, 0.045);
        const rows = Math.min(4, Math.floor((height - 0.06) / (rad * 1.75)));
        for (let k = 0; k < rows; k++) {
          for (let x = -inner + rad + (k % 2) * rad; x < inner - rad; x += rad * 2.02) {
            if (k === rows - 1 && r() < 0.4) continue;
            const s = rad * r.range(0.9, 1);
            local.compose(new THREE.Vector3(x, y + rad + k * rad * 1.74, r.range(-0.05, -0.01)), quat.setFromAxisAngle(Z, r() * TAU), new THREE.Vector3(s, s, D * 0.85));
            rolls.push({ m: new THREE.Matrix4().multiplyMatrices(frame, local), c: new THREE.Color().setHSL(0.09, 0.2, r.range(0.55, 0.95)) });
          }
        }
        return;
      }
      let x = -inner;
      while (x < inner - 0.03) {
        // Books come in runs: a set shares its binding, or everything is mixed
        const run = r() < 0.35 ? Math.floor(r.range(4, 12)) : 1;
        const base = new THREE.Color(r() < 0.42 && LEAD[bay] ? LEAD[bay] : r.pick(LEATHER));
        const cell = Math.floor(r() * CELLS);
        const h = height * r.range(0.66, 0.92);
        const w = r.range(0.024, 0.062);
        const d = r.range(0.2, 0.29);
        for (let k = 0; k < run && x < inner - 0.03; k++) {
          const ww = Math.min(run > 1 ? w : w * r.range(0.9, 1.1), inner - x);
          const c = base.clone();
          const hsl = c.getHSL({});
          c.setHSL(hsl.h + r.range(-0.012, 0.012), hsl.s * r.range(0.8, 1.1), hsl.l * r.range(0.75, 1.25));
          local.compose(new THREE.Vector3(x + ww / 2, y, r.range(-0.055, -0.025)), quat.identity(), new THREE.Vector3(ww * 0.97, h, d));
          books.push({ m: new THREE.Matrix4().multiplyMatrices(frame, local), c, cell });
          x += ww;
        }
        if (r() < 0.05 && x < inner - 0.35) {
          // A gap, with the next book leaning across it
          const lean = r.range(0.12, 0.3), lh = height * 0.8, lw = 0.035;
          local.compose(new THREE.Vector3(x + lh * Math.sin(lean) + (lw / 2) * Math.cos(lean), y - 0.001, -0.04), quat.setFromAxisAngle(Z, lean), new THREE.Vector3(lw, lh, 0.24));
          books.push({ m: new THREE.Matrix4().multiplyMatrices(frame, local), c: new THREE.Color(r.pick(LEATHER)), cell: Math.floor(r() * CELLS) });
          x += lh * Math.sin(lean) + lw + 0.012;
        }
      }
    };

    const bookcase = (angle, y0, total, plinth, count) => {
      const m = facing(angle, CASE_R, y0);
      const o = r() * 3;
      const zc = -D / 2;
      const add = (...a) => wood.add((a[0] > a[1] ? board : box)(...a, o), m);
      add(W, total, 0.03, 0, total / 2, -D);
      for (const s of [-1, 1]) {
        add(0.09, total, D, s * (W / 2 - 0.045), total / 2, zc);
        add(0.07, total - plinth - 0.2, 0.025, s * (W / 2 - 0.045), plinth + (total - plinth - 0.2) / 2, 0.012);
      }
      add(W, plinth, D + 0.05, 0, plinth / 2, zc + 0.025);
      add(W, 0.035, D + 0.09, 0, plinth, zc + 0.045);
      add(W, 0.07, D + 0.08, 0, 0.035, zc + 0.04);
      for (const s of [-1, 1]) add(W / 2 - 0.2, plinth - 0.2, 0.03, (s * W) / 4, plinth / 2 + 0.02, 0.055);
      add(W, 0.16, D + 0.02, 0, total - 0.08, zc + 0.01);
      add(W, 0.05, D + 0.1, 0, total - 0.02, zc + 0.05);
      add(W, 0.035, D + 0.15, 0, total + 0.02, zc + 0.075);
      gilt.add(box(W - 0.2, 0.012, 0.01, 0, total - 0.11, 0.022), m);
      const space = total - 0.16 - plinth;
      // Tall books low, small ones high
      const weights = Array.from({ length: count }, (_, i) => 1.22 - (0.44 * i) / (count - 1));
      const sum = weights.reduce((a, b) => a + b);
      let y = plinth + 0.018;
      weights.forEach((k, i) => {
        const h = (space * k) / sum;
        if (i) add(W - 0.16, 0.026, D - 0.02, 0, y - 0.013, zc - 0.005);
        fill(m, y, h - 0.03);
        y += h;
      });
    };

    for (const k of [-1, 0, 1]) {
      const a = bayAngle(bay) + k * (BAY / 3);
      if (bay) bookcase(a, 0, 5.72, 0.5, 13);
      bookcase(a, GALLERY_Y, 3.86, 0.24, 9);
    }

    const instances = (list, geo, mat) => {
      if (!list.length) return;
      const mesh = new THREE.InstancedMesh(geo, mat, list.length);
      list.forEach(({ m, c }, i) => { mesh.setMatrixAt(i, m); mesh.setColorAt(i, c); });
      mesh.receiveShadow = true;
      mesh.computeBoundingSphere();
      group.add(mesh);
    };
    const own = geometry.clone();
    own.setAttribute('aCell', new THREE.InstancedBufferAttribute(new Float32Array(books.map((b) => b.cell)), 1));
    instances(books, own, leather);
    instances(rolls, rollGeometry, rollMaterial);
    group.add(wood.mesh(mats.walnut), gilt.mesh(mats.gold, { cast: false }));
  }
  return group;
}
