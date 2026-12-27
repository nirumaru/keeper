import * as THREE from 'three';
import { BAYS, OCULUS, OCULUS_RADIUS, bayAngle } from './architecture.js';
import { Bin, arc, deg, facing, limb, revolve, rng, TAU } from './util.js';

const ELEVATION = deg(73);
const HEADING = new THREE.Vector2(-0.8, -0.6);
const dir = new THREE.Vector3(HEADING.x * Math.cos(ELEVATION), -Math.sin(ELEVATION), HEADING.y * Math.cos(ELEVATION)).normalize();
export const SUN = { dir, from: OCULUS, radius: OCULUS_RADIUS * 0.985 };
const patch = OCULUS.clone().addScaledVector(dir, OCULUS.y / -dir.y);

export function createSun() {
  const group = new THREE.Group();
  const far = 170;
  const sun = new THREE.SpotLight(0xffeacd, 8.5, 0, Math.atan((OCULUS_RADIUS + 0.35) / far), 0.05, 0);
  sun.position.copy(OCULUS).addScaledVector(dir, -far);
  sun.target.position.copy(patch);
  sun.castShadow = true;
  sun.shadow.mapSize.setScalar(2048);
  sun.shadow.camera.near = far - 6;
  sun.shadow.camera.far = far + 30;
  sun.shadow.bias = -0.0002;
  sun.shadow.normalBias = 0.015;
  sun.shadow.radius = 5;
  // Light thrown back up off the sunlit marble
  // (level with the floor, so it only reaches surfaces that face the patch)
  const bounce = new THREE.PointLight(0xffdcb0, 60, 0, 2);
  bounce.position.copy(patch).setY(-0.6);
  const sky = new THREE.HemisphereLight(0xc4dcff, 0x9a8468, 1.5);
  group.add(sun, sun.target, bounce, sky);
  return { group, sun, sky };
}

/** Sky above the oculus. */
export function createSky(uTime) {
  const m = new THREE.ShaderMaterial({
    uniforms: { uTime },
    side: THREE.DoubleSide,
    vertexShader: 'varying vec2 vP; void main() { vP = position.xz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
    fragmentShader: /* glsl */ `
      varying vec2 vP; uniform float uTime;
      float h(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
      float n(vec2 p) { vec2 i = floor(p), f = fract(p); f = f * f * (3. - 2. * f); return mix(mix(h(i), h(i + vec2(1, 0)), f.x), mix(h(i + vec2(0, 1)), h(i + 1.), f.x), f.y); }
      void main() {
        vec2 p = vP * .09 + uTime * .004; float s = 0., a = .5;
        for (int i = 0; i < 6; i++) { s += a * n(p); p = p * 2.03 + 7.1; a *= .5; }
        gl_FragColor = vec4(mix(vec3(.55, 1.15, 2.5), vec3(4.4, 4.3, 4.2), smoothstep(.5, .95, s)), 1.);
      }`,
  });
  return new THREE.Mesh(new THREE.CircleGeometry(60, 32).rotateX(Math.PI / 2).translate(0, OCULUS.y + 14, 0), m);
}

/** The shaft of light, and the dust that makes it visible. */
export function createBeam(uTime, low) {
  const group = new THREE.Group();
  const length = OCULUS.y / -dir.y;
  const g = new THREE.CylinderGeometry(OCULUS_RADIUS * 0.96, OCULUS_RADIUS * 1.02, length + 2, 64, 1, true).translate(0, -(length + 2) / 2 + 0.6, 0);
  g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, -1, 0), dir)).translate(OCULUS.x, OCULUS.y, OCULUS.z);
  const shaft = new THREE.Mesh(g, new THREE.ShaderMaterial({
    uniforms: { uTime, uDir: { value: dir }, uTop: { value: OCULUS } },
    transparent: true,
    depthWrite: false,
    side: THREE.BackSide,
    blending: THREE.AdditiveBlending,
    vertexShader: 'varying vec3 vW; varying vec3 vN; void main() { vW = position; vN = normal; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
    fragmentShader: /* glsl */ `
      varying vec3 vW; varying vec3 vN;
      uniform float uTime; uniform vec3 uDir, uTop;
      void main() {
        // Path length through the shaft, seen side-on: full at the middle, nothing at the edge
        vec3 v = normalize(vW - cameraPosition);
        vec3 across = normalize(v - uDir * dot(v, uDir));
        float chord = abs(dot(normalize(vN), across));
        float down = dot(vW - uTop, uDir);
        float drift = .85 + .15 * sin(down * .7 - uTime * .12 + vW.x) * sin(vW.z * 1.3 + uTime * .09);
        float fade = smoothstep(-1., 2., down) * mix(1., .55, down / 24.);
        gl_FragColor = vec4(vec3(1., .92, .78) * .13 * pow(chord, 1.6) * fade * drift, 1.);
      }`,
  }));

  const r = rng(77);
  const count = low ? 350 : 900;
  const pos = new Float32Array(count * 3), seed = new Float32Array(count);
  const side = new THREE.Vector3(0, 1, 0).cross(dir).normalize();
  const up = new THREE.Vector3().crossVectors(dir, side);
  for (let i = 0; i < count; i++) {
    const a = r() * TAU, q = Math.sqrt(r()) * OCULUS_RADIUS, d = 9 + r() * (length - 9);
    const p = OCULUS.clone().addScaledVector(dir, d).addScaledVector(side, Math.cos(a) * q).addScaledVector(up, Math.sin(a) * q);
    pos.set([p.x, p.y, p.z], i * 3);
    seed[i] = r();
  }
  const pg = new THREE.BufferGeometry();
  pg.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  pg.setAttribute('aSeed', new THREE.BufferAttribute(seed, 1));
  const uScale = { value: 900 };
  const dust = new THREE.Points(pg, new THREE.ShaderMaterial({
    uniforms: { uTime, uScale },
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    vertexShader: /* glsl */ `
      attribute float aSeed; uniform float uTime, uScale; varying float vA;
      void main() {
        vec3 p = position; float s = aSeed * 6.283, t = uTime * (.05 + aSeed * .07);
        p += vec3(sin(t * 2.1 + s * 3.), sin(t * 1.3 + s * 5.) * 1.3, cos(t * 1.7 + s * 7.)) * .32;
        vec4 m = modelViewMatrix * vec4(p, 1.);
        gl_Position = projectionMatrix * m;
        float size = (.004 + aSeed * .006) * uScale / -m.z;
        gl_PointSize = max(1.4, size);
        vA = min(1., size / 1.4) * (.35 + .65 * sin(uTime * (.4 + aSeed) + s * 9.) * .5 + .35);
      }`,
    fragmentShader: 'varying float vA; void main() { float d = length(gl_PointCoord - .5) * 2.; gl_FragColor = vec4(vec3(1.5, 1.25, .95) * vA * .55 * smoothstep(1., .2, d), 1.); }',
  }));
  dust.frustumCulled = false;
  group.add(shaft, dust);
  return { group, uScale };
}

/** One hanging bronze oil lamp in every bay. */
export function createLamps(mats, uTime, low) {
  const group = new THREE.Group();
  const lamp = new Bin();
  lamp.add(revolve([[0, -0.1], [0.03, -0.095], [0.045, -0.07], [0.03, -0.05], [0.1, -0.02], [0.17, 0.03], [0.19, 0.07], [0.2, 0.08], [0.17, 0.08], [0.15, 0.05], [0, 0.045]], 40));
  const flames = new Bin();
  for (let i = 0; i < 3; i++) {
    const a = (i / 3) * TAU;
    const at = (q, y) => new THREE.Vector3(Math.cos(a) * q, y, Math.sin(a) * q);
    lamp.add(limb([at(0.15, 0.03), at(0.22, 0.05), at(0.27, 0.085)], [0.035, 0.028, 0.026], 10));
    flames.add(revolve([[0, 0], [0.011, 0.012], [0.015, 0.028], [0.011, 0.055], [0.005, 0.08], [0, 0.1]], 12).translate(at(0.265, 0).x, 0.085, at(0.265, 0).z));
    const b = a + TAU / 6;
    lamp.add(limb([new THREE.Vector3(Math.cos(b) * 0.19, 0.08, Math.sin(b) * 0.19), new THREE.Vector3(0, 0.75, 0)], [0.005, 0.005], 6));
  }
  lamp.add(new THREE.TorusGeometry(0.03, 0.006, 8, 20).translate(0, 0.77, 0));
  lamp.add(limb([new THREE.Vector3(0, 0.8, 0), new THREE.Vector3(0, 2.15, 0)], [0.006, 0.006], 6));

  const RADIUS = 10.35, Y = 3.85;
  const spots = Array.from({ length: BAYS }, (_, i) => facing(bayAngle(i), RADIUS, Y));
  const place = (g, m) => {
    const mesh = new THREE.InstancedMesh(g, m, spots.length);
    spots.forEach((s, i) => mesh.setMatrixAt(i, s));
    mesh.computeBoundingSphere();
    group.add(mesh);
    return mesh;
  };
  place(lamp.build(), mats.bronze);
  place(flames.build(), new THREE.ShaderMaterial({
    uniforms: { uTime },
    vertexShader: /* glsl */ `
      uniform float uTime; varying float vY;
      void main() {
        vec3 p = position; vY = (p.y - .085) / .1;
        vec4 w = instanceMatrix * vec4(p, 1.);
        float s = w.x * 5. + w.z * 7.;
        w.x += sin(uTime * 7. + s) * .006 * vY * vY; w.z += cos(uTime * 5.7 + s) * .006 * vY * vY;
        w.y += vY * .012 * sin(uTime * 9. + s * 2.);
        gl_Position = projectionMatrix * viewMatrix * w;
      }`,
    fragmentShader: 'varying float vY; void main() { gl_FragColor = vec4(mix(vec3(9., 4.6, 1.5), vec3(7., 2.4, .45), smoothstep(.3, 1., vY)), 1.); }',
  }));

  const lights = [];
  for (let i = 0; i < BAYS; i++) {
    if (low && i % 2) continue;
    const l = new THREE.PointLight(0xffb272, low ? 16 : 9, 9, 2);
    const a = bayAngle(i);
    // Slightly in front of the lamp, so the light rakes along the shelves and not the bowl
    l.position.set(Math.sin(a) * (RADIUS - 0.5), Y + 0.1, Math.cos(a) * (RADIUS - 0.5));
    group.add(l);
    lights.push(l);
  }
  const base = lights[0].intensity;
  const flicker = (t) => lights.forEach((l, i) => {
    l.intensity = base * (1 + 0.05 * Math.sin(t * 6.1 + i * 2.3) + 0.04 * Math.sin(t * 10.7 + i * 5.1));
  });
  return { group, flicker };
}
