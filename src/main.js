import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { SMAAPass } from 'three/addons/postprocessing/SMAAPass.js';
import { N8AOPass } from 'n8ao';
import { createMaterials } from './scene/materials.js';
import { createArchitecture } from './scene/architecture.js';
import { createShelves } from './scene/shelves.js';
import { Mirror, POOL_R, createFloor, createWater } from './scene/floor.js';
import { createTree } from './scene/tree.js';
import { createProps } from './scene/props.js';
import { SUN, createBeam, createLamps, createSky, createSun } from './scene/light.js';
import { LookControls } from './controls.js';

const view = document.getElementById('view');
const hint = document.getElementById('hint');
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
const low = matchMedia('(pointer: coarse)').matches;
if (!low) hint.textContent = 'Drag to look around, W A S D to walk, Esc for your pointer';

// The pointer stays hidden until Esc; Esc again, or taking hold of the scene, hides it
const showPointer = (on) => document.body.classList.toggle('pointer', on);
addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !e.repeat) showPointer();
});
view.addEventListener('pointerdown', () => showPointer(false));

/** Light the room by what it looks like: photograph it from the middle and use that as its ambient light. */
function gatherBounceLight(renderer, scene, passes) {
  const target = new THREE.WebGLCubeRenderTarget(256, { type: THREE.HalfFloatType });
  const probe = new THREE.CubeCamera(0.1, 60, target);
  probe.position.set(1.5, 5.6, 3.5);
  const pmrem = new THREE.PMREMGenerator(renderer);
  let previous;
  for (let i = 0; i < passes; i++) {
    probe.update(renderer, scene);
    const next = pmrem.fromCubemap(target.texture);
    scene.environment = next.texture;
    previous?.dispose();
    previous = next;
  }
  pmrem.dispose();
  target.dispose();
}

async function start() {
  // The inscriptions and spines are drawn with this face, so it has to be here first
  await Promise.all([
    document.fonts.load('700 100px "GFS Neohellenic"', 'ΜΝΗΜΟΣΥΝΗ'),
    document.fonts.load('400 100px "GFS Neohellenic"', 'ΜΟΥΣΑ'),
  ]).catch(() => {});

  const renderer = new THREE.WebGLRenderer({ canvas: view, powerPreference: 'high-performance' });
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.5;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0b0906);
  const camera = new THREE.PerspectiveCamera(62, 1, 0.08, 80);
  const uTime = { value: 0 };

  const mats = createMaterials(renderer, low);
  const mirror = new Mirror(low ? 0.4 : 0.6);
  const { floor, curb } = createFloor(mats, mirror);
  const water = createWater(mats, mirror, SUN);
  water.material.uniforms.uTime = uTime;
  const tree = createTree(mats, low);
  const props = createProps(mats);
  const sun = createSun();
  const beam = createBeam(uTime, low);
  const lamps = createLamps(mats, uTime, low);
  mirror.hidden.push(floor, water);
  scene.add(createArchitecture(mats), createShelves(mats), floor, curb, water, tree.group, props.group, sun.group, beam.group, lamps.group, createSky(uTime));

  // Nothing that casts a shadow moves, so the shadow map is drawn once
  renderer.shadowMap.autoUpdate = false;
  renderer.shadowMap.needsUpdate = true;
  beam.group.visible = false;
  gatherBounceLight(renderer, scene, 3);
  beam.group.visible = true;
  sun.sky.intensity = 0.4;

  const composer = new EffectComposer(renderer);
  const ao = new N8AOPass(scene, camera, 1, 1);
  Object.assign(ao.configuration, { aoRadius: 0.7, distanceFalloff: 0.6, intensity: 2.6, gammaCorrection: false, transparencyAware: false, halfRes: low });
  ao.setQualityMode(low ? 'Performance' : 'Medium');
  composer.addPass(ao);
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(256, 256), 0.14, 0.5, 2));
  composer.addPass(new OutputPass());
  composer.addPass(new SMAAPass());

  const controls = new LookControls(camera, view, {
    solid: props.solid,
    inner: POOL_R + 0.65,
    outer: 9.55,
    drift: !calm,
    onFirstInput: () => hint.classList.add('done'),
  });

  const best = Math.min(devicePixelRatio, low ? 1.5 : 1.75);
  let ratio = best;
  const resize = () => {
    const w = innerWidth, h = innerHeight;
    camera.aspect = w / h;
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    composer.setPixelRatio(ratio);
    composer.setSize(w, h);
    mirror.setSize(w * ratio, h * ratio);
    beam.uScale.value = (h * ratio) / (2 * Math.tan(THREE.MathUtils.degToRad(31)));
  };
  addEventListener('resize', resize);
  resize();

  // Time one real frame, and start at a resolution this machine can keep up with
  const draw = (dt) => {
    mirror.render(renderer, scene, camera);
    composer.render(dt);
  };
  const settle = () => renderer.getContext().readPixels(0, 0, 1, 1, 0x1908, 0x1401, new Uint8Array(4));
  controls.update(0, 0);
  draw(0);
  settle();
  const adapt = () => {
    // Best of a few, since the first frames after a pause run on a sleepy GPU
    let cost = Infinity;
    for (let i = 0; i < 8 && cost >= 18; i++) {
      const began = performance.now();
      draw(0);
      settle();
      cost = Math.min(cost, performance.now() - began);
    }
    if (import.meta.env.DEV) console.debug(`frame cost ${cost.toFixed(1)}ms at ${ratio.toFixed(2)}x`);
    if (cost < 18 || ratio <= 0.75) return;
    ratio = Math.max(0.75, ratio * Math.sqrt(16 / cost));
    resize();
  };
  adapt();

  let last = performance.now();
  let slow = 0;
  const frame = (now) => {
    const raw = now - last;
    last = now;
    const dt = Math.min(0.05, raw / 1000);
    if (!calm) uTime.value += dt;
    tree.uTime.value = uTime.value;
    lamps.flicker(uTime.value);
    controls.update(dt, uTime.value);
    draw(dt);

    // Late frames can also mean a throttled tab, so measure before trading sharpness for speed
    slow = raw > 250 ? 0 : raw > 24 ? slow + 1 : Math.max(0, slow - 1);
    if (slow > 60) {
      slow = 0;
      adapt();
    }
  };
  document.addEventListener('visibilitychange', () => {
    if (document.hidden || ratio === best) return;
    ratio = best;
    slow = 0;
    resize();
  });
  frame(last);
  renderer.setAnimationLoop(frame);
  view.classList.add('ready');
  if (import.meta.env.DEV) console.debug(`ready after ${Math.round(performance.now())}ms`);
  if (import.meta.env.DEV) window.keeper = { THREE, renderer, scene, camera, controls, composer, ao, sun, mirror, mats };
}

start().catch((error) => {
  console.error(error);
  showPointer(true);
  hint.textContent = 'The library needs WebGL 2. Try another browser, or turn on hardware acceleration.';
});
