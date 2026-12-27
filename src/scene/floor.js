import * as THREE from 'three';
import { revolve } from './util.js';

export const POOL_R = 2.6;
const WATER_Y = -0.07;

/** Renders the room mirrored in the plane y = 0; the polished floor and the pool both read it. */
export class Mirror {
  camera = new THREE.PerspectiveCamera();
  matrix = new THREE.Matrix4();
  hidden = [];
  constructor(scale) {
    this.scale = scale;
    this.target = new THREE.WebGLRenderTarget(4, 4, {
      type: THREE.HalfFloatType,
      generateMipmaps: true,
      minFilter: THREE.LinearMipmapLinearFilter,
    });
  }
  setSize(w, h) {
    this.target.setSize(Math.max(4, Math.round(w * this.scale)), Math.max(4, Math.round(h * this.scale)));
  }
  render(renderer, scene, view) {
    const cam = this.camera;
    const eye = new THREE.Vector3().setFromMatrixPosition(view.matrixWorld);
    const ahead = new THREE.Vector3(0, 0, -1).transformDirection(view.matrixWorld).add(eye);
    const up = new THREE.Vector3(0, 1, 0).transformDirection(view.matrixWorld);
    cam.position.set(eye.x, -eye.y, eye.z);
    cam.up.set(-up.x, up.y, -up.z);
    cam.lookAt(ahead.x, -ahead.y, ahead.z);
    cam.updateMatrixWorld();
    cam.projectionMatrix.copy(view.projectionMatrix);
    cam.projectionMatrixInverse.copy(view.projectionMatrixInverse);
    this.matrix.set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1);
    this.matrix.multiply(cam.projectionMatrix).multiply(cam.matrixWorldInverse);

    // Oblique near plane, so nothing below the floor leaks into the reflection
    const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0.0).applyMatrix4(cam.matrixWorldInverse);
    const clip = new THREE.Vector4(plane.normal.x, plane.normal.y, plane.normal.z, plane.constant);
    const p = cam.projectionMatrix.elements;
    const q = new THREE.Vector4((Math.sign(clip.x) + p[8]) / p[0], (Math.sign(clip.y) + p[9]) / p[5], -1, (1 + p[10]) / p[14]);
    clip.multiplyScalar(2 / clip.dot(q));
    p[2] = clip.x; p[6] = clip.y; p[10] = clip.z + 1 - 0.002; p[14] = clip.w;

    for (const o of this.hidden) o.visible = false;
    renderer.setRenderTarget(this.target);
    renderer.clear();
    renderer.render(scene, cam);
    renderer.setRenderTarget(null);
    for (const o of this.hidden) o.visible = true;
  }
}

export function createFloor(mats, mirror) {
  const material = new THREE.MeshStandardMaterial({ roughness: 0.3 });
  material.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, {
      uVeins: { value: mats.baked.veins.map },
      uWear: { value: mats.baked.limestone.roughnessMap },
      uKey: { value: mats.meander },
      uMirror: { value: mirror.target.texture },
      uMirrorMatrix: { value: mirror.matrix },
    });
    s.vertexShader = s.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vW; varying vec4 vM; uniform mat4 uMirrorMatrix;')
      .replace('#include <project_vertex>', '#include <project_vertex>\nvW = (modelMatrix * vec4(transformed, 1.)).xyz; vM = uMirrorMatrix * vec4(vW, 1.);');
    s.fragmentShader = s.fragmentShader
      .replace('#include <common>', /* glsl */ `#include <common>
        varying vec3 vW; varying vec4 vM;
        uniform sampler2D uVeins, uWear, uKey, uMirror;
        float slabGloss; vec2 slabTilt;
        float h21(vec2 p) { vec3 q = fract(vec3(p.xyx) * .1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
        vec3 c3(float r, float g, float b) { return pow(vec3(r, g, b) / 255., vec3(2.2)); }
        // One slab, cut from its own part of the block. kind: 0 pale, 1 verde antico, 2 porphyry, 3 giallo antico
        vec3 slab(vec2 p, vec2 id, float kind, vec2 dx, vec2 dy) {
          float h = h21(id + kind * 7.1), t = h * 6.2831;
          mat2 m = mat2(cos(t), sin(t), -sin(t), cos(t)) * .42;
          vec3 k = textureGrad(uVeins, m * p + h * 17., m * dx, m * dy).rgb;
          vec3 pale = mix(mix(c3(222., 213., 198.), c3(198., 185., 166.), k.y), c3(120., 108., 98.), k.x * .8);
          vec3 green = mix(mix(c3(30., 56., 46.), c3(56., 84., 68.), k.y), c3(168., 184., 166.), k.x * .75);
          vec3 porph = mix(mix(c3(84., 34., 38.), c3(66., 28., 34.), k.y), c3(196., 150., 142.), k.z * .45);
          vec3 yell = mix(mix(c3(196., 150., 84.), c3(172., 118., 58.), k.y), c3(104., 56., 36.), k.x * .7);
          vec3 c = kind < .5 ? pale : kind < 1.5 ? green : kind < 2.5 ? porph : yell;
          return c * (.86 + .28 * h);
        }`)
      .replace('#include <map_fragment>', /* glsl */ `
        vec2 P = vW.xz; float r = length(P), a = atan(P.x, P.y);
        vec2 dx = dFdx(P), dy = dFdy(P);
        float px = max(length(dx), length(dy));
        vec3 col; float joint = 0.; vec2 cell = vec2(0.);
        #define EDGE(d, w) (1. - smoothstep(w, w + px * 1.2 + .001, abs(d)))
        bool key1 = r > 3.42 && r < 3.96, key2 = r > 8.62 && r < 9.16;
        if (key1 || key2) {
          float n = key1 ? 40. : 96.;
          vec2 uv = vec2(a / 6.28318 * n, (r - (key1 ? 3.42 : 8.62)) / .54);
          float du = n / (6.28318 * r);
          float k = textureGrad(uKey, uv, vec2(length(dx) * du, 0.), vec2(0., length(dy) / .54)).r;
          cell = vec2(floor(uv.x / 4.), key1 ? 1. : 2.);
          col = mix(slab(P, cell, key1 ? 2. : 1., dx, dy), slab(P, cell + 3., 0., dx, dy), k);
        } else if (r > 4.08 && r < 8.5) {
          // A fan of triangles that grows with the radius, as in the pavements of the Roman baths
          const float N = 44.;
          vec2 g = vec2(a, log(r / 4.08)) * N / 6.28318;
          cell = floor(g); vec2 f = g - cell;
          float w = px * N / (6.28318 * r);
          float d = (1. - f.y) - abs(f.x * 2. - 1.);
          float tri = smoothstep(-w, w, d * .45);
          float kind = mod(cell.y, 2.) < .5 ? 1. : 2.;
          col = mix(slab(P, cell, 0., dx, dy), slab(P, cell + 40., kind, dx, dy), tri);
          vec2 e = min(f, 1. - f);
          joint = max(1. - smoothstep(.006, .006 + w, min(e.x, e.y)), 1. - smoothstep(.004, .004 + w, abs(d) * .45));
          joint *= 1. - smoothstep(.1, .5, w);
          cell += tri * 40.;
        } else if (r >= 9.28) {
          float n = 40.;
          cell = vec2(floor(a / 6.28318 * n + .5), floor((r - 9.28) / .9) + 20.);
          col = slab(P, cell, 0., dx, dy);
          float sa = (fract(a / 6.28318 * n + .5) - .5);
          joint = max(EDGE((.5 - abs(sa)) * 6.28318 * r / n, .002), EDGE(fract((r - 9.28) / .9) * .9, .002)) * .8;
        } else {
          bool line = r > 8.5 || r > 3.3;
          cell = vec2(floor(a * 6.), line ? 30. : 31.);
          col = slab(P, cell, line ? 3. : 1., dx, dy);
          joint = EDGE(r - 3.3, .003);
        }
        for (int i = 0; i < 6; i++) {
          float e = i == 0 ? 3.42 : i == 1 ? 3.96 : i == 2 ? 4.08 : i == 3 ? 8.5 : i == 4 ? 8.62 : 9.16;
          joint = max(joint, EDGE(r - e, .003) * .8);
        }
        joint = max(joint, EDGE(r - 9.28, .003) * .8);
        float wear = texture2D(uWear, P * .17).g * .6 + texture2D(uWear, P * .9 + .3).g * .4;
        col *= mix(1., .35, joint) * (.8 + wear * .22);
        slabGloss = (1. - joint * .8);
        slabTilt = (vec2(h21(cell), h21(cell + 9.)) - .5) * .006 * (1. - smoothstep(.02, .12, px));
        diffuseColor.rgb = col;
      `)
      .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = clamp(.12 + (wear - .5) * .55 + joint * .5, .08, .9);')
      .replace('#include <lights_fragment_end>', /* glsl */ `#include <lights_fragment_end>
        {
          vec2 uv = vM.xy / vM.w + slabTilt;
          float lod = roughnessFactor * 8.;
          float s = .0016 * lod;
          vec3 refl = vec3(0.);
          refl += textureLod(uMirror, uv, lod).rgb * .28;
          refl += textureLod(uMirror, uv + vec2(s, s * 1.6), lod).rgb * .18;
          refl += textureLod(uMirror, uv + vec2(-s, s * 1.6), lod).rgb * .18;
          refl += textureLod(uMirror, uv + vec2(s, -s * 1.6), lod).rgb * .18;
          refl += textureLod(uMirror, uv + vec2(-s, -s * 1.6), lod).rgb * .18;
          float c = clamp(dot(normalize(cameraPosition - vW), vec3(0., 1., 0.)), 0., 1.);
          float F = .045 + .955 * pow(1. - c, 5.);
          reflectedLight.indirectSpecular = min(refl, vec3(12.)) * F * slabGloss * (1. - roughnessFactor * .55);
        }`);
  };
  const floor = new THREE.Mesh(revolve([[11.9, 0], [2.9, 0]], 160), material);
  floor.receiveShadow = true;

  const curb = new THREE.Mesh(
    revolve([[2.96, 0], [2.96, 0.05], [2.94, 0.075], [2.91, 0.085], [2.66, 0.085], [2.62, 0.075], [POOL_R, 0.05], [POOL_R, -0.6]], 160),
    mats.marble,
  );
  curb.castShadow = curb.receiveShadow = true;
  return { floor, curb };
}

/** The pool of Mnemosyne: whoever drinks from it remembers. */
export function createWater(mats, mirror, sun) {
  const material = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uNoise: { value: mats.baked.water.normalMap },
      uVeins: { value: mats.baked.veins.map },
      uMirror: { value: mirror.target.texture },
      uMirrorMatrix: { value: mirror.matrix },
      uSunFrom: { value: sun.from },
      uSunDir: { value: sun.dir },
      uSunRadius: { value: sun.radius },
      uAmbient: { value: new THREE.Color(0.32, 0.36, 0.38) },
    },
    vertexShader: /* glsl */ `
      varying vec3 vW; varying vec4 vM; uniform mat4 uMirrorMatrix;
      void main() {
        vec4 w = modelMatrix * vec4(position, 1.);
        vW = w.xyz; vM = uMirrorMatrix * w;
        gl_Position = projectionMatrix * viewMatrix * w;
      }`,
    fragmentShader: /* glsl */ `
      varying vec3 vW; varying vec4 vM;
      uniform sampler2D uNoise, uMirror, uVeins;
      uniform float uTime, uSunRadius;
      uniform vec3 uSunFrom, uSunDir, uAmbient;
      float h1(float n) { return fract(sin(n * 127.1) * 43758.5453); }
      vec2 rings(vec2 p) {
        // Now and then a drop falls
        vec2 n = vec2(0.);
        for (int i = 0; i < 3; i++) {
          float t = uTime / 7. + float(i) / 3.;
          float k = floor(t), f = fract(t) * 7.;
          float a = h1(k + float(i) * 31.) * 6.283, q = 1.2 + h1(k * 3. + float(i)) * 1.1;
          vec2 d = p - vec2(cos(a), sin(a)) * q;
          float l = length(d) + 1e-4, x = l - f * .42;
          n += d / l * sin(x * 42.) * exp(-x * x * 34.) * exp(-f * .8) * .11;
        }
        return n;
      }
      vec3 tile(vec2 p) {
        // Glass mosaic: rings of tesserae
        float r = length(p), n = floor(r / .035);
        float cnt = floor(6.2831 * (n + .5));
        float a = atan(p.x, p.y) / 6.2831 * cnt;
        float h = h1(floor(a) * 1.37 + n * 17.3);
        float px = fwidth(r) / .035;
        vec2 e = abs(fract(vec2(a, r / .035)) - .5);
        float grout = smoothstep(.38, .46, max(e.x, e.y)) * (1. - smoothstep(.3, 1., px));
        vec3 c = mix(vec3(.012, .07, .10), vec3(.03, .17, .19), h);
        float wave = sin(atan(p.x, p.y) * 14. + r * 9.);
        if (abs(r - 1.75 - wave * .07) < .05) c = mix(vec3(.34, .27, .2), vec3(.5, .42, .33), h);
        return c * mix(1., .4, grout);
      }
      void main() {
        vec2 p = vW.xz;
        vec2 n = (texture2D(uNoise, p * .11 + uTime * vec2(.006, .004)).xy - .5) * .05;
        n += (texture2D(uNoise, p * .27 - uTime * vec2(.005, .009)).xy - .5) * .035;
        n += rings(p);
        vec3 N = normalize(vec3(n.x, 1., n.y));
        vec3 V = normalize(cameraPosition - vW);
        vec3 R = refract(-V, N, 1. / 1.33);
        vec3 b = vW + R * (.5 / max(.2, -R.y));
        vec3 base = tile(b.xz);
        vec3 q = b - uSunFrom; float along = dot(q, uSunDir);
        float off = length(q - uSunDir * along);
        float lit = 1. - smoothstep(uSunRadius * .9, uSunRadius * 1.1, off);
        float c1 = texture2D(uNoise, b.xz * .35 + uTime * .013).x, c2 = texture2D(uNoise, b.xz * .35 - uTime * .011 + .4).y;
        float caustic = pow(1. - min(1., abs(c1 + c2 - 1.) * 5.), 6.);
        vec3 under = base * (uAmbient + lit * vec3(7., 6.2, 5.) * (.35 + caustic * 2.));
        under *= exp(-vec3(1.5, .5, .4) * .5 / max(.25, -R.y));
        vec2 uv = vM.xy / vM.w + n * vec2(.55, .9);
        vec3 refl = min(textureLod(uMirror, uv, 0.).rgb, vec3(20.));
        float F = .02 + .98 * pow(1. - clamp(dot(N, V), 0., 1.), 5.);
        gl_FragColor = vec4(mix(under, refl, F), 1.);
      }`,
  });
  const mesh = new THREE.Mesh(new THREE.CircleGeometry(POOL_R + 0.01, 96).rotateX(-Math.PI / 2).translate(0, WATER_Y, 0), material);
  mesh.onBeforeRender = () => {};
  return mesh;
}
