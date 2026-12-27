import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { BAY, CASE_R, bayAngle } from './architecture.js';
import { Bin, arc, box, boxUV, canvas, canvasTexture, deg, facing, limb, revolve, rng, TAU } from './util.js';

const v3 = (x, y, z) => new THREE.Vector3(x, y, z);

function bench() {
  const bin = new Bin();
  bin.add(boxUV(new RoundedBoxGeometry(1.9, 0.09, 0.5, 3, 0.02)).translate(0, 0.45, 0));
  bin.add(boxUV(new RoundedBoxGeometry(1.8, 0.05, 0.42, 2, 0.02)).translate(0, 0.385, 0));
  for (const x of [-0.62, 0.62]) {
    const prof = revolve([[0, -0.09], [0.13, -0.09], [0.13, 0.09], [0, 0.09]], 24).rotateX(Math.PI / 2);
    bin.add(boxUV(new RoundedBoxGeometry(0.16, 0.06, 0.44, 2, 0.015)).translate(x, 0.03, 0));
    bin.add(box(0.12, 0.32, 0.26, x, 0.21, 0));
    for (const z of [-0.14, 0.14]) bin.add(prof.clone().rotateY(Math.PI / 2).scale(0.75, 0.75, 0.75).translate(x, 0.27, z));
  }
  return bin.build();
}

/** Black-figure amphora. */
function amphora(scale) {
  const clay = '#a9552a', black = '#17120f';
  const tex = canvasTexture(canvas(2048, 1024, (c, w, h) => {
    const y = (t) => h - t * h;
    c.fillStyle = clay;
    c.fillRect(0, 0, w, h);
    const band = (a, b) => { c.fillStyle = black; c.fillRect(0, y(b), w, (b - a) * h); };
    band(0, 0.13);
    band(0.19, 0.2); band(0.32, 0.335); band(0.345, 0.35);
    band(0.63, 0.635); band(0.645, 0.655); band(0.86, 1);
    // Rays rising from the foot, tongues on the shoulder
    c.fillStyle = black;
    for (let i = 0; i < 28; i++) {
      const x = ((i + 0.5) / 28) * w;
      c.beginPath(); c.moveTo(x - 26, y(0.2)); c.lineTo(x + 26, y(0.2)); c.lineTo(x, y(0.315)); c.fill();
    }
    for (let i = 0; i < 48; i++) {
      const x = ((i + 0.5) / 48) * w;
      c.beginPath(); c.ellipse(x, y(0.7), 13, 40, 0, 0, TAU); c.fill();
    }
    // Key pattern
    c.strokeStyle = black; c.lineWidth = 7;
    for (let i = 0; i < 32; i++) {
      const x = (i / 32) * w, s = 64, b = y(0.36), t = y(0.41);
      c.beginPath();
      c.moveTo(x, b); c.lineTo(x, t); c.lineTo(x + s * 0.72, t); c.lineTo(x + s * 0.72, b - 14); c.lineTo(x + s * 0.34, b - 14); c.lineTo(x + s * 0.34, t + 18);
      c.moveTo(x, b); c.lineTo(x + s, b);
      c.stroke();
    }
    // An olive branch around the belly
    c.lineWidth = 8;
    c.beginPath();
    for (let x = 0; x <= w; x += 8) c.lineTo(x, y(0.53) + Math.sin((x / w) * TAU * 6) * 26);
    c.stroke();
    for (let i = 0; i < 72; i++) {
      const x = ((i + 0.5) / 72) * w, up = i % 2 ? 1 : -1, yy = y(0.53) + Math.sin((x / w) * TAU * 6) * 26;
      c.save(); c.translate(x, yy); c.rotate(-0.9 * up);
      c.beginPath(); c.ellipse(34, 0, 32, 9, 0, 0, TAU); c.fill(); c.restore();
      if (i % 6 === 0) { c.beginPath(); c.arc(x + 14, yy + 22 * up, 9, 0, TAU); c.fill(); }
    }
    const r = rng(8);
    for (let k = 0; k < 2600; k++) {
      c.fillStyle = `rgba(${r() < 0.5 ? '205,140,95' : '30,18,12'},${r() * 0.14})`;
      c.fillRect(r() * w, r() * h, 2 + r() * 14, 1 + r() * 3);
    }
  }));
  const prof = [[0.0, 0], [0.13, 0], [0.135, 0.03], [0.1, 0.05], [0.09, 0.07], [0.13, 0.16], [0.2, 0.3], [0.25, 0.44], [0.265, 0.56], [0.25, 0.66], [0.2, 0.75], [0.13, 0.81], [0.1, 0.86], [0.095, 0.97], [0.13, 1.0], [0.145, 1.02], [0.145, 1.05], [0.115, 1.055], [0.1, 1.0], [0.08, 0.9]];
  const curve = new THREE.CatmullRomCurve3(prof.map(([a, b]) => v3(a, b, 0)), false, 'centripetal');
  const g = revolve(curve.getPoints(90).map((p) => [Math.max(0, p.x), p.y]), 64);
  const pos = g.attributes.position, uv = g.attributes.uv;
  for (let i = 0; i < pos.count; i++) uv.setXY(i, (i % 65) / 64, Math.min(1, pos.getY(i) / 1.055));
  const body = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ map: tex, roughness: 0.42, side: THREE.DoubleSide }));
  const handles = new Bin();
  for (const s of [-1, 1]) {
    const path = new THREE.CatmullRomCurve3([v3(s * 0.1, 0.96, 0), v3(s * 0.19, 0.98, 0), v3(s * 0.235, 0.89, 0), v3(s * 0.21, 0.74, 0)]).getPoints(20);
    handles.add(limb(path, path.map(() => 0.017), 10));
  }
  const group = new THREE.Group();
  group.add(body, handles.mesh(new THREE.MeshStandardMaterial({ color: 0x17120f, roughness: 0.38 })));
  body.castShadow = body.receiveShadow = true;
  group.scale.setScalar(scale);
  return group;
}

/** Urania's armillary sphere. */
function armillary(mats) {
  const group = new THREE.Group();
  const stand = new Bin();
  stand.add(revolve([[0, 0], [0.34, 0], [0.34, 0.04], [0.3, 0.07], [0.12, 0.12], [0.07, 0.2], [0.05, 0.32], ...arc(0.05, 0.42, 0.05, 0.07, -80, 80), [0.045, 0.52], [0.04, 0.72], [0.07, 0.77], [0.04, 0.8], [0, 0.8]], 40));
  stand.add(new THREE.TorusGeometry(0.62, 0.02, 10, 64, Math.PI).rotateZ(Math.PI).translate(0, 1.42, 0));
  const sphere = new Bin();
  const hoop = (R, tube, w) => new THREE.TorusGeometry(R, tube, 8, 96).scale(1, 1, w);
  sphere.add(hoop(0.56, 0.012, 2.6)).add(hoop(0.56, 0.012, 2.6).rotateY(Math.PI / 2));
  sphere.add(hoop(0.565, 0.013, 3).rotateX(Math.PI / 2));
  sphere.add(hoop(0.57, 0.013, 5).rotateX(Math.PI / 2 + deg(23.4)));
  for (const s of [-1, 1]) {
    sphere.add(hoop(0.515, 0.01, 2).rotateX(Math.PI / 2).translate(0, s * 0.225, 0));
    sphere.add(hoop(0.23, 0.01, 2).rotateX(Math.PI / 2).translate(0, s * 0.515, 0));
  }
  sphere.add(new THREE.CylinderGeometry(0.009, 0.009, 1.32, 10));
  sphere.add(new THREE.SphereGeometry(0.075, 32, 20));
  const tilt = sphere.mesh(mats.bronze);
  tilt.position.y = 1.42;
  tilt.rotation.z = deg(32);
  group.add(stand.mesh(mats.bronze), tilt);
  return group;
}

function ladder(mats) {
  const bin = new Bin();
  const h = 4.5;
  for (const x of [-0.24, 0.24]) bin.add(box(0.045, h, 0.08, x, h / 2, 0, x));
  for (let y = 0.3; y < h - 0.1; y += 0.3) bin.add(new THREE.CylinderGeometry(0.017, 0.017, 0.46, 10).rotateZ(Math.PI / 2).translate(0, y, 0));
  return bin.mesh(mats.walnut);
}

/** A lectern by the water, with the Theogony open at its first lines, which call on the Muses. */
function lectern(mats) {
  const TEXT = 'ΜΟΥΣΑΩΝΕΛΙΚΩΝΙΑΔΩΝΑΡΧΩΜΕΘΑΕΙΔΕΙΝΑΙΘΕΛΙΚΩΝΟΣΕΧΟΥΣΙΝΟΡΟΣΜΕΓΑΤΕΖΑΘΕΟΝΤΕΚΑΙΤΕΠΕΡΙΚΡΗΝΗΝΙΟΕΙΔΕΑΠΟΣΣΑΠΑΛΟΙΣΙΝΟΡΧΕΥΝΤΑΙΚΑΙΒΩΜΟΝΕΡΙΣΘΕΝΕΟΣΚΡΟΝΙΩΝΟΣ';
  const pages = canvasTexture(canvas(2048, 1360, (c, w, h) => {
    const r = rng(31);
    c.fillStyle = '#dcc9a2';
    c.fillRect(0, 0, w, h);
    for (let i = 0; i < 1400; i++) {
      c.fillStyle = `rgba(${r() < 0.5 ? '255,244,214' : '140,100,56'},${r() * 0.05})`;
      c.beginPath(); c.arc(r() * w, r() * h, r() * 46, 0, TAU); c.fill();
    }
    const gutter = c.createLinearGradient(w / 2 - 130, 0, w / 2 + 130, 0);
    gutter.addColorStop(0, 'rgba(70,44,20,0)'); gutter.addColorStop(0.5, 'rgba(50,30,14,.75)'); gutter.addColorStop(1, 'rgba(70,44,20,0)');
    c.fillStyle = gutter;
    c.fillRect(w / 2 - 130, 0, 260, h);
    let k = 0;
    for (const x0 of [150, w / 2 + 150]) {
      for (let line = 0; line < 19; line++) {
        c.fillStyle = line === 0 ? '#7c241a' : `rgba(38,24,14,${0.78 + r() * 0.2})`;
        c.font = `400 ${line === 0 ? 50 : 44}px "GFS Neohellenic"`;
        for (let i = 0; i < 20; i++) {
          c.fillText(TEXT[k++ % TEXT.length], x0 + i * 37 + r() * 3, 190 + line * 56 + r() * 3);
        }
      }
    }
  }), { anisotropy: 16 });

  const group = new THREE.Group();
  const stone = new Bin();
  stone.add(box(0.5, 0.08, 0.42, 0, 0.04, 0)).add(box(0.42, 0.06, 0.34, 0, 0.11, 0));
  stone.add(revolve([[0.15, 0.14], ...arc(0.15, 0.175, 0.03, 0.03, -90, 90), [0.12, 0.23], [0.11, 0.9], [0.13, 0.94], [0.17, 0.98], [0.17, 1.0]], 40).rotateY(Math.PI)); // seam away from the reader
  const top = new THREE.Group();
  top.position.set(0, 1.07, 0);
  top.rotation.x = deg(24);
  const slab = new THREE.Mesh(boxUV(new RoundedBoxGeometry(0.78, 0.05, 0.54, 3, 0.012)), mats.marble);
  const lip = new THREE.Mesh(box(0.7, 0.03, 0.025, 0, 0.035, 0.235), mats.marble);
  const cover = new THREE.Mesh(box(0.62, 0.012, 0.42, 0, 0.033, 0), new THREE.MeshStandardMaterial({ color: 0x4a1a14, roughness: 0.6 }));

  // Pages: each side swells out of the gutter and settles towards its edge
  const N = 24;
  const lift = (t) => 0.042 * (1 - t) ** 0.6 * Math.min(1, (t * 9) ** 0.7) + 0.012 * (1 - t) + 0.006;
  const pos = [], uv = [], idx = [];
  const strip = (x, y, z, u, w) => { pos.push(x, y, z); uv.push(u, w); };
  for (let i = -N; i <= N; i++) {
    const t = Math.abs(i) / N, x = (i / N) * 0.295, y = 0.039 + lift(t), u = 0.5 + i / N / 2;
    strip(x, y, -0.2, u, 1); strip(x, y, 0.2, u, 0); strip(x, 0.039, 0.2, u, 0.01);
  }
  for (let i = 0; i < 2 * N; i++) {
    const a = i * 3;
    idx.push(a, a + 1, a + 4, a, a + 4, a + 3, a + 1, a + 2, a + 5, a + 1, a + 5, a + 4);
  }
  let g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  g = g.toNonIndexed();
  g.computeVertexNormals();
  const book = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ map: pages, roughness: 0.88, side: THREE.DoubleSide }));
  const ribbon = new THREE.Mesh(box(0.014, 0.002, 0.3, 0.02, 0.075, 0.13).rotateX(0.0), new THREE.MeshStandardMaterial({ color: 0x7c1f18, roughness: 0.7 }));
  top.add(slab, lip, cover, book, ribbon);
  top.traverse((o) => { o.castShadow = o.receiveShadow = true; });
  group.add(stone.mesh(mats.marble), top);
  return group;
}

export function createProps(mats) {
  const group = new THREE.Group();
  /** Circles the visitor cannot walk through: [x, z, radius] */
  const solid = [];
  const put = (object, angle, radius, turn = 0, block = 0) => {
    object.applyMatrix4(facing(angle, radius));
    object.rotateY(turn);
    group.add(object);
    if (block) solid.push([Math.sin(angle) * radius, Math.cos(angle) * radius, block]);
  };

  const b = bench();
  for (const a of [58, 122, 226, 302]) {
    const mesh = new THREE.Mesh(b, mats.marble);
    mesh.castShadow = mesh.receiveShadow = true;
    put(mesh, deg(a), 4.75, 0, 1.1);
  }
  put(lectern(mats), deg(18), 4.3, Math.PI, 0.5);
  put(armillary(mats), bayAngle(8) + 0.02, 9.0, 0, 0.75);
  [[4.5, 1.15, 0.3], [5.5, 1.15, 1.2], [1.5, 1.05, 2], [8.5, 1.05, 0.7]].forEach(([k, s, t]) => {
    // Pairs either side of a column
    put(amphora(s), -k * BAY - 0.068, 10.05, t, 0.4);
  });
  for (const [bay, off] of [[3, 0.7], [6, -0.8]]) {
    const l = ladder(mats);
    const holder = new THREE.Group();
    l.rotation.x = -deg(11);
    l.position.z = 0.98;
    l.position.x = off;
    holder.add(l);
    holder.applyMatrix4(facing(bayAngle(bay), CASE_R - 0.1));
    group.add(holder);
  }
  return { group, solid };
}
