import * as THREE from 'three';

const EYE = 1.68;
const WALK = 2.3;
const RUN = 4.4;
const SENSITIVITY = 0.0021; // radians per pixel of mouse travel
const clamp = THREE.MathUtils.clamp;
const KEYS = {
  KeyW: 'forward', KeyS: 'back', KeyA: 'left', KeyD: 'right',
  ShiftLeft: 'run', ShiftRight: 'run',
  ArrowLeft: 'turnLeft', ArrowRight: 'turnRight', ArrowUp: 'lookUp', ArrowDown: 'lookDown',
};

/**
 * First-person controls. The mouse looks around with no button held, W A S D walks, Shift runs
 * and the wheel zooms; on a touch screen, drag to look and pinch to zoom.
 *
 * Looking works from the first mouse movement. Browsers only allow the pointer to be captured
 * after a key or a click, so the first of those captures it; until then, resting the pointer
 * against the side of the window keeps the view turning. Esc gives the pointer back.
 */
export class LookControls {
  yaw = 0.1;
  pitch = 0.13;
  fov = 62;
  held = new Set();
  pointers = new Map();
  touched = false;
  /** True while the pointer is showing and the mouse no longer steers. */
  released = false;
  edge = 0;
  idle = 0;

  constructor(camera, element, { solid, inner, outer, drift, onFirstInput, onRelease }) {
    Object.assign(this, { camera, element, solid, inner, outer, drift, onFirstInput, onRelease });
    this.goal = { yaw: this.yaw, pitch: this.pitch, fov: this.fov };
    this.position = new THREE.Vector3(0.6, EYE, 7.9);
    this.velocity = new THREE.Vector3();

    this.listenToMouse();
    element.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse') return;
      element.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
    });
    element.addEventListener('pointermove', (e) => {
      const last = this.pointers.get(e.pointerId);
      if (!last) return;
      const others = [...this.pointers].filter(([id]) => id !== e.pointerId);
      const now = [e.clientX, e.clientY];
      if (others.length) {
        const [, o] = others[0];
        const spread = (p) => Math.hypot(p[0] - o[0], p[1] - o[1]) || 1;
        this.zoom(spread(last) / spread(now));
      } else {
        // The scene follows the hand
        const k = THREE.MathUtils.degToRad(this.fov) / element.clientHeight;
        this.goal.yaw += (now[0] - last[0]) * k;
        this.goal.pitch += (now[1] - last[1]) * k;
        if (now[0] !== last[0] || now[1] !== last[1]) this.wake();
      }
      this.pointers.set(e.pointerId, now);
    });
    const release = (e) => this.pointers.delete(e.pointerId);
    element.addEventListener('pointerup', release);
    element.addEventListener('pointercancel', release);
    element.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.zoom(Math.exp(clamp(e.deltaY, -120, 120) * 0.0011));
    }, { passive: false });
    addEventListener('keydown', (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || !KEYS[e.code]) return;
      e.preventDefault();
      this.held.add(KEYS[e.code]);
      this.wake();
      if (!this.released) this.capture();
    });
    addEventListener('keyup', (e) => this.held.delete(KEYS[e.code]));
    addEventListener('blur', () => this.held.clear());
  }

  listenToMouse() {
    const { element } = this;
    const locked = () => document.pointerLockElement === element;
    let unlockedAt = -Infinity;

    addEventListener('mousemove', (e) => {
      if (this.released || e.sourceCapabilities?.firesTouchEvents) return;
      const x = e.clientX / innerWidth;
      this.edge = locked() ? 0 : x < 0.02 ? 1 : x > 0.98 ? -1 : 0;
      // Some browsers report a wild jump as the pointer is captured
      if (Math.abs(e.movementX) > 400 || Math.abs(e.movementY) > 400) return;
      if (!e.movementX && !e.movementY) return;
      const k = SENSITIVITY * (this.fov / 62);
      this.goal.yaw -= e.movementX * k;
      this.goal.pitch -= e.movementY * k;
      this.wake();
    });
    document.documentElement.addEventListener('mouseleave', () => { this.edge = 0; });
    element.addEventListener('mousedown', (e) => {
      if (e.sourceCapabilities?.firesTouchEvents) return;
      this.release(false);
      this.capture();
    });
    // While the pointer is captured the browser may keep Esc to itself, so watch for both
    addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || e.repeat || performance.now() - unlockedAt < 250) return;
      const wasLocked = locked();
      if (wasLocked) document.exitPointerLock();
      this.release(wasLocked || !this.released);
    });
    document.addEventListener('pointerlockchange', () => {
      if (locked()) { this.edge = 0; return; }
      unlockedAt = performance.now();
      // Switching to another window also ends the capture; only Esc should bring the pointer back
      if (document.hasFocus()) this.release(true);
    });
  }

  capture() {
    if (document.pointerLockElement || !this.element.requestPointerLock) return;
    // Refused for a moment after Esc; looking still works, and the next key tries again
    Promise.resolve(this.element.requestPointerLock()).catch(() => {});
  }

  release(on) {
    this.released = on;
    this.edge = 0;
    this.onRelease(on);
  }

  wake() {
    if (this.touched) return;
    this.touched = true;
    this.goal.yaw += this.idle; // carry on from wherever the idle drift had turned to
    this.onFirstInput();
  }

  zoom(factor) {
    this.goal.fov = clamp(this.goal.fov * factor, 28, 78);
    this.wake();
  }

  update(dt, time) {
    const on = (k) => (this.held.has(k) ? 1 : 0);
    const g = this.goal;
    g.yaw += (on('turnLeft') - on('turnRight') + this.edge) * dt * 1.5;
    g.pitch = clamp(g.pitch + (on('lookUp') - on('lookDown')) * dt * 0.9, -1.35, 1.5);
    this.idle = this.drift && !this.touched ? Math.sin(time * 0.07) * 0.16 : 0;
    const ease = 1 - Math.exp(-dt * 9);
    // Just enough smoothing to hide uneven mouse reports
    const aim = 1 - Math.exp(-dt * 32);
    this.yaw += (g.yaw + this.idle - this.yaw) * aim;
    this.pitch += (g.pitch - this.pitch) * aim;
    this.fov += (g.fov - this.fov) * ease;

    const f = on('forward') - on('back'), s = on('right') - on('left');
    const l = Math.hypot(f, s) || 1;
    const sin = Math.sin(this.yaw), cos = Math.cos(this.yaw);
    const speed = on('run') ? RUN : WALK;
    const go = 1 - Math.exp(-dt * 11);
    this.velocity.x += (((-sin * f + cos * s) / l) * speed - this.velocity.x) * go;
    this.velocity.z += (((-cos * f - sin * s) / l) * speed - this.velocity.z) * go;
    const p = this.position.addScaledVector(this.velocity, dt);
    const push = (x, z, min) => {
      const d = Math.hypot(p.x - x, p.z - z);
      if (d < min && d > 0) { p.x = x + ((p.x - x) / d) * min; p.z = z + ((p.z - z) / d) * min; }
    };
    for (const [x, z, radius] of this.solid) push(x, z, radius + 0.3);
    push(0, 0, this.inner);
    const d = Math.hypot(p.x, p.z);
    if (d > this.outer) { p.x *= this.outer / d; p.z *= this.outer / d; }

    this.camera.position.copy(p);
    this.camera.rotation.set(this.pitch, this.yaw, 0, 'YXZ');
    // On tall screens widen the lens, so the room still reads
    const aspect = this.camera.aspect;
    this.camera.fov = aspect < 1 ? Math.min(88, this.fov * (1 + (1 - aspect) * 0.5)) : this.fov;
    this.camera.updateProjectionMatrix();
    this.camera.updateMatrixWorld();
  }
}
