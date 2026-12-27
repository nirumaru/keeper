import * as THREE from 'three';
import { FullScreenQuad } from 'three/addons/postprocessing/Pass.js';
import { canvas, canvasTexture } from './util.js';

/* Every surface is computed on the GPU at start-up, so there are no image files to load.
   Each recipe returns albedo in rgb and height in a; normals come from the height. */

const NOISE = /* glsl */ `
  vec2 hash2(vec2 p) {
    vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973));
    q += dot(q, q.yzx + 33.33);
    return fract((q.xx + q.yz) * q.zy);
  }
  float noise(vec2 p, vec2 per) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * f * (f * (f * 6. - 15.) + 10.);
    #define G(o) dot(normalize(hash2(mod(i + o, per) + 7.3) - .5 + 1e-4), f - o)
    return mix(mix(G(vec2(0, 0)), G(vec2(1, 0)), u.x), mix(G(vec2(0, 1)), G(vec2(1, 1)), u.x), u.y) * 1.4;
  }
  float fbm(vec2 p, vec2 per, int oct) {
    float s = 0., a = .5;
    for (int i = 0; i < 9; i++) {
      if (i >= oct) break;
      s += a * noise(p, per);
      p *= 2.; per *= 2.; a *= .5;
    }
    return s;
  }
  vec3 rgb(float r, float g, float b) { return pow(vec3(r, g, b) / 255., vec3(2.2)); }
`;

const VEINS = /* glsl */ `
  float veins(vec2 uv) {
    vec2 w = vec2(fbm(uv * 3., vec2(3.), 6), fbm(uv * 3. + 11., vec2(3.), 6));
    float a = 1. - abs(fbm(uv * 2. + w * .75, vec2(2.), 7)) * 2.6;
    float b = 1. - abs(fbm(uv * 5. + w * 1. + 4., vec2(5.), 6)) * 3.2;
    float gate = smoothstep(-.15, .35, fbm(uv * 2. + 5., vec2(2.), 3));
    return clamp(pow(max(a, 0.), 9.) * gate + pow(max(b, 0.), 12.) * .45, 0., 1.);
  }
`;

const RECIPES = {
  marble: {
    strength: 0.25,
    code: /* glsl */ `
      ${VEINS}
      vec4 surf(vec2 uv) {
        float v = veins(uv);
        float cloud = fbm(uv * 3. + 2., vec2(3.), 6);
        vec3 c = mix(rgb(226., 219., 207.), rgb(204., 192., 176.), smoothstep(-.3, .5, cloud));
        c = mix(c, rgb(128., 116., 106.), v * .8);
        return vec4(c, v * -.2 + fbm(uv * 40., vec2(40.), 3) * .1);
      }
      float rough(vec2 uv, vec4 s) { return .34 + fbm(uv * 6., vec2(6.), 5) * .22; }`,
  },
  // Grey mask of the same veining; the floor tints it into four different marbles.
  veins: {
    strength: 0,
    code: /* glsl */ `
      ${VEINS}
      vec4 surf(vec2 uv) {
        float cloud = fbm(uv * 4. + 2., vec2(4.), 7) + .5;
        float speck = smoothstep(.12, .4, noise(uv * 230., vec2(230.)) + noise(uv * 131., vec2(131.)) * .5);
        return vec4(veins(uv), cloud, speck, 0.);
      }
      float rough(vec2 uv, vec4 s) { return .5; }`,
  },
  limestone: {
    strength: 1.5,
    code: /* glsl */ `
      vec4 surf(vec2 uv) {
        float bed = fbm(vec2(uv.x * 2., uv.y * 12.) + fbm(uv * 3., vec2(3.), 4) * .8, vec2(2., 12.), 6);
        float mott = fbm(uv * 5., vec2(5.), 7);
        float pit = smoothstep(.34, .55, fbm(vec2(uv.x * 18., uv.y * 46.), vec2(18., 46.), 4) + mott * .35);
        float fine = fbm(uv * 60., vec2(60.), 4);
        vec3 c = mix(rgb(214., 200., 178.), rgb(186., 166., 138.), smoothstep(-.35, .45, bed));
        c = mix(c, rgb(166., 150., 130.), smoothstep(.0, .6, mott) * .5);
        c *= 1. + fine * .16;
        c *= 1. - pit * .42;
        return vec4(c, fine * .22 + mott * .25 - pit * .7);
      }
      float rough(vec2 uv, vec4 s) { return .78 + fbm(uv * 8., vec2(8.), 4) * .2; }`,
  },
  walnut: {
    strength: 0.45,
    code: /* glsl */ `
      vec4 surf(vec2 uv) {
        float warp = fbm(vec2(uv.x * 4., uv.y * 1.), vec2(4., 1.), 5);
        float rings = sin((uv.x * 7. + warp * 2.4) * 6.2831 * 2.);
        float grain = fbm(vec2(uv.x * 70., uv.y * 2.), vec2(70., 2.), 3);
        float pore = smoothstep(.22, .5, noise(vec2(uv.x * 190., uv.y * 9.), vec2(190., 9.)));
        vec3 c = mix(rgb(94., 60., 38.), rgb(58., 35., 22.), rings * .32 + .5 + grain * .7);
        c *= 1. + warp * .35;
        c *= 1. - pore * .4;
        return vec4(c, grain * .3 - pore * .45);
      }
      float rough(vec2 uv, vec4 s) { return .46 + s.a * -.25; }`,
  },
  bronze: {
    strength: 0.5,
    code: /* glsl */ `
      vec4 surf(vec2 uv) {
        float p = fbm(uv * 4., vec2(4.), 7);
        float g = smoothstep(.12, .5, p + fbm(uv * 17., vec2(17.), 4) * .4);
        vec3 c = mix(rgb(150., 114., 72.), rgb(118., 88., 56.), smoothstep(-.4, .4, p));
        c = mix(c, rgb(86., 112., 96.), g * .22);
        return vec4(c, p * .12 + fbm(uv * 50., vec2(50.), 3) * .1);
      }
      float rough(vec2 uv, vec4 s) { return 0.46 + fbm(uv * 9., vec2(9.), 5) * .22; }`,
  },
  bark: {
    strength: 3.2,
    code: /* glsl */ `
      vec4 surf(vec2 uv) {
        vec2 q = uv + fbm(uv * 4., vec2(4.), 4) * .07;
        float ridge = 1. - abs(fbm(vec2(q.x * 9., q.y * 3.), vec2(9., 3.), 6)) * 2.4;
        float fine = fbm(vec2(uv.x * 40., uv.y * 16.), vec2(40., 16.), 5);
        vec3 c = mix(rgb(66., 56., 47.), rgb(150., 138., 122.), clamp(ridge * .7 + fine * .7, 0., 1.));
        c = mix(c, rgb(122., 124., 96.), smoothstep(.1, .5, fbm(uv * 3. + 9., vec2(3.), 5)) * .35);
        return vec4(c, ridge * .8 + fine * .4);
      }
      float rough(vec2 uv, vec4 s) { return .92; }`,
  },
  water: {
    strength: 1,
    code: /* glsl */ `
      vec4 surf(vec2 uv) { return vec4(vec3(.5), fbm(uv * 6., vec2(6.), 4)); }
      float rough(vec2 uv, vec4 s) { return .1; }`,
  },
};

function bake(renderer, { code, strength }, size) {
  const target = (type) =>
    new THREE.WebGLRenderTarget(size, size, {
      type,
      depthBuffer: false,
      generateMipmaps: true,
      minFilter: THREE.LinearMipmapLinearFilter,
      wrapS: THREE.RepeatWrapping,
      wrapT: THREE.RepeatWrapping,
      anisotropy: Math.min(8, renderer.capabilities.getMaxAnisotropy()),
    });
  const run = (body, rt) => {
    const material = new THREE.ShaderMaterial({
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }',
      fragmentShader: `varying vec2 vUv; ${NOISE} ${code} void main() { ${body} }`,
      depthTest: false,
      depthWrite: false,
    });
    const quad = new FullScreenQuad(material);
    renderer.setRenderTarget(rt);
    quad.render(renderer);
    renderer.setRenderTarget(null);
    quad.dispose();
    material.dispose();
    return rt.texture;
  };
  const px = (1 / size).toFixed(8);
  const bump = ((strength * size) / 512).toFixed(4);
  return {
    map: run('gl_FragColor = vec4(surf(vUv).rgb, 1.);', target(THREE.HalfFloatType)),
    normalMap: run(
      `vec2 e = vec2(${px}, 0.);
       float dx = surf(vUv + e.xy).a - surf(vUv - e.xy).a;
       float dy = surf(vUv + e.yx).a - surf(vUv - e.yx).a;
       gl_FragColor = vec4(normalize(vec3(-dx * ${bump}, -dy * ${bump}, .5)) * .5 + .5, 1.);`,
      target(THREE.UnsignedByteType),
    ),
    roughnessMap: run('gl_FragColor = vec4(1., clamp(rough(vUv, surf(vUv)), .04, 1.), 1., 1.);', target(THREE.UnsignedByteType)),
  };
}

/** Sets how many metres one tile covers. */
function tiled(maps, metres) {
  for (const texture of Object.values(maps)) texture.repeat.setScalar(1 / metres);
  return maps;
}

export function meanderCanvas() {
  const rows = ['#######.', '#.....#.', '#.###.#.', '#.#...#.', '#.#####.', '#.......', '########'];
  const s = 16;
  return canvas(8 * s, 9 * s, (c, w, h) => {
    c.fillStyle = '#000';
    c.fillRect(0, 0, w, h);
    c.fillStyle = '#fff';
    rows.forEach((row, y) => [...row].forEach((ch, x) => ch === '#' && c.fillRect(x * s, (y + 1) * s, s, s)));
  });
}

export function createMaterials(renderer, low) {
  const size = low ? 512 : 1024;
  const baked = Object.fromEntries(Object.entries(RECIPES).map(([k, r]) => [k, bake(renderer, r, size)]));
  const std = (maps, params) => new THREE.MeshStandardMaterial({ ...maps, ...params });

  const limestone = tiled(baked.limestone, 2.6);
  const marble = tiled(baked.marble, 2.2);
  const bronze = tiled(baked.bronze, 0.9);

  return {
    baked,
    limestone: std(limestone, {}),
    // The coffers' painted ground: ground lapis over plaster.
    lapis: std({ normalMap: limestone.normalMap, roughnessMap: limestone.roughnessMap }, { color: 0x16315f }),
    marble: std(marble, {}),
    verde: std({ map: marble.map, normalMap: marble.normalMap }, { color: 0x24443a, roughness: 0.35 }),
    walnut: std(tiled(baked.walnut, 0.8), { color: 0xc2b4a8 }),
    bronze: std(bronze, { metalness: 0.9 }),
    gold: std({ normalMap: bronze.normalMap }, { color: 0xd9a441, metalness: 1, roughness: 0.34 }),
    bark: std(tiled(baked.bark, 0.7), {}),
    soil: std({ normalMap: baked.bark.normalMap }, { color: 0x2b2118, roughness: 1 }),
    meander: canvasTexture(meanderCanvas(), { srgb: false, repeat: true, anisotropy: 16 }),
  };
}
