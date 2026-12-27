import * as THREE from 'three';
import { Bin, limb, revolve, rng, TAU } from './util.js';

/** An old olive, Athena's tree, on a small island in the pool. */
export function createTree(mats, low) {
  const r = rng(4242);
  const wood = new Bin();
  const leaves = [];
  const UP = new THREE.Vector3(0, 1, 0);
  const wander = (s) => new THREE.Vector3(r.range(-s, s), r.range(-s, s), r.range(-s, s));

  const leaf = (at, along) => {
    const out = wander(1).addScaledVector(along, 0.75).add(new THREE.Vector3(0, 0.12, 0)).normalize();
    const side = new THREE.Vector3().crossVectors(out, UP).normalize();
    const face = new THREE.Vector3().crossVectors(side, out).addScaledVector(side, r.range(-0.7, 0.7)).normalize();
    side.crossVectors(out, face).normalize();
    const s = r.range(0.07, 0.115);
    leaves.push(new THREE.Matrix4().makeBasis(side, out, face).scale(new THREE.Vector3(s, s, s)).setPosition(at));
  };

  const grow = (from, dir, length, radius, level) => {
    const steps = level === 0 ? 12 : level < 3 ? 7 : 4;
    const pts = [from.clone()], radii = [radius];
    const d = dir.clone().normalize();
    const end = level === 0 ? 0.62 : 0.5;
    for (let i = 1; i <= steps; i++) {
      d.add(wander(level === 0 ? 0.16 : 0.2)).addScaledVector(UP, level < 2 ? 0.07 : level > 3 ? -0.05 : 0.02).normalize();
      pts.push(pts[i - 1].clone().addScaledVector(d, length / steps));
      const t = i / steps;
      radii.push(radius * (1 - t * (1 - end)));
    }
    if (level === 0) { radii[0] *= 1.75; radii[1] *= 1.28; radii[2] *= 1.08; }
    wood.add(limb(pts, radii, level === 0 ? 40 : level < 3 ? 14 : level < 5 ? 6 : 4, level === 0 ? 0.24 : level < 3 ? 0.12 : 0, level === 0 ? 2.1 : 0.8));

    if (level >= 4) {
      const n = low ? 9 : level === 5 ? 20 : 9;
      for (let i = 0; i < n; i++) {
        const t = r() * steps;
        const k = Math.min(steps - 1, Math.floor(t));
        leaf(pts[k].clone().lerp(pts[k + 1], t - k), d);
      }
    }
    if (level === 5) return;
    const kids = level === 0 ? 4 : level < 3 ? 3 : 4;
    const phase = r() * TAU;
    for (let i = 0; i < kids; i++) {
      const t = level === 0 ? r.range(0.78, 1) : i === 0 ? 1 : r.range(0.4, 1);
      const k = Math.min(steps, Math.max(1, Math.round(t * steps)));
      const side = new THREE.Vector3(Math.cos(phase + (i / kids) * TAU), 0, Math.sin(phase + (i / kids) * TAU));
      side.addScaledVector(d, -side.dot(d)).normalize();
      const spread = level === 0 ? r.range(0.75, 1.15) : r.range(0.5, 1.05);
      const nd = d.clone().addScaledVector(side, spread);
      const shrink = level === 0 ? 0.74 : r.range(0.6, 0.76);
      grow(pts[k], nd, length * shrink, radii[k] * (i === 0 ? 0.82 : r.range(0.55, 0.72)), level + 1);
    }
  };
  grow(new THREE.Vector3(0, 0.3, 0), new THREE.Vector3(0.22, 1, 0.1), 1.75, 0.21, 0);

  const g = new THREE.BufferGeometry();
  // Two halves folded along the midrib
  const P = [[0, 0, 0], [0.12, 0.45, 0.035], [0, 1, 0], [0, 0, 0], [0, 1, 0], [-0.12, 0.45, 0.035]];
  g.setAttribute('position', new THREE.Float32BufferAttribute(P.flat(), 3));
  g.computeVertexNormals();
  const uTime = { value: 0 };
  const foliage = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.55, side: THREE.DoubleSide });
  foliage.onBeforeCompile = (s) => {
    s.uniforms.uTime = uTime;
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nuniform float uTime;')
      .replace('#include <begin_vertex>', `#include <begin_vertex>
        float ph = instanceMatrix[3].x * 3. + instanceMatrix[3].z * 4.;
        transformed.z += position.y * position.y * (sin(uTime * .9 + ph) + sin(uTime * 2.3 + ph * 2.7) * .4) * .09;`);
    // Olive leaves are grey-green above and silver beneath
    s.fragmentShader = s.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
        diffuseColor.rgb *= gl_FrontFacing ? vec3(.115, .155, .058) : vec3(.30, .33, .24);`);
  };
  const crown = new THREE.InstancedMesh(g, foliage, leaves.length);
  const tint = new THREE.Color();
  leaves.forEach((m, i) => {
    crown.setMatrixAt(i, m);
    crown.setColorAt(i, tint.setRGB(r.range(0.75, 1.3), r.range(0.8, 1.2), r.range(0.65, 1.1)));
  });
  crown.castShadow = crown.receiveShadow = true;
  crown.computeBoundingSphere();

  const group = new THREE.Group();
  const drum = new THREE.Mesh(revolve([[0.95, -0.6], [0.95, -0.02], [1.0, 0], [1.0, 0.06], [0.95, 0.08], [0.93, 0.2], [0.97, 0.23], [0.99, 0.27], [0.97, 0.31], [0.82, 0.31], [0.82, 0.2]], 96), mats.marble);
  const mound = new THREE.Mesh(revolve([[0.83, 0.27], [0.7, 0.31], [0.5, 0.34], [0.3, 0.37], [0.0, 0.4]], 48), mats.soil);
  drum.castShadow = drum.receiveShadow = mound.receiveShadow = true;
  group.add(wood.mesh(mats.bark), crown, drum, mound);
  return { group, uTime };
}
