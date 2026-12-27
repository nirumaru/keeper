import * as THREE from 'three';

const EYE = 1.68;
const clamp = THREE.MathUtils.clamp;
const KEYS = {
  KeyW: 'forward', KeyS: 'back', KeyA: 'left', KeyD: 'right',
  ArrowLeft: 'turnLeft', ArrowRight: 'turnRight', ArrowUp: 'lookUp', ArrowDown: 'lookDown',
};

/** Stand in the room: drag to look, scroll or pinch to zoom, W A S D to walk. */
export class LookControls {
  yaw = 0.1;
  pitch = 0.13;
  fov = 62;
  held = new Set();
  pointers = new Map();
  touched = false;

  constructor(camera, element, { solid, inner, outer, drift, onFirstInput }) {
    Object.assign(this, { camera, element, solid, inner, outer, drift, onFirstInput });
    this.goal = { yaw: this.yaw, pitch: this.pitch, fov: this.fov };
    this.position = new THREE.Vector3(0.6, EYE, 7.9);
    this.velocity = new THREE.Vector3();

    element.addEventListener('pointerdown', (e) => {
      element.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId, [e.clientX, e.clientY]);
      element.classList.add('dragging');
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
    const release = (e) => {
      this.pointers.delete(e.pointerId);
      if (!this.pointers.size) element.classList.remove('dragging');
    };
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
    });
    addEventListener('keyup', (e) => this.held.delete(KEYS[e.code]));
    addEventListener('blur', () => this.held.clear());
  }

  wake() {
    if (this.touched) return;
    this.touched = true;
    this.onFirstInput();
  }

  zoom(factor) {
    this.goal.fov = clamp(this.goal.fov * factor, 28, 78);
    this.wake();
  }

  update(dt, time) {
    const on = (k) => (this.held.has(k) ? 1 : 0);
    const g = this.goal;
    g.yaw += (on('turnLeft') - on('turnRight')) * dt * 1.1;
    g.pitch = clamp(g.pitch + (on('lookUp') - on('lookDown')) * dt * 0.9, -1.35, 1.5);
    const idle = this.drift && !this.touched ? Math.sin(time * 0.07) * 0.16 : 0;
    const ease = 1 - Math.exp(-dt * 9);
    this.yaw += (g.yaw + idle - this.yaw) * ease;
    this.pitch += (g.pitch - this.pitch) * ease;
    this.fov += (g.fov - this.fov) * ease;
    // Keep the view where it is when the idle drift ends
    if (idle && !this.touched) this.lastIdle = idle;
    else if (this.lastIdle) { g.yaw += this.lastIdle; this.lastIdle = 0; }

    const f = on('forward') - on('back'), s = on('right') - on('left');
    const l = Math.hypot(f, s) || 1;
    const sin = Math.sin(this.yaw), cos = Math.cos(this.yaw);
    const speed = 1.9;
    const go = 1 - Math.exp(-dt * 6);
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
