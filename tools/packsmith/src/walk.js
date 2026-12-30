// Walk the live scene as a player would: a player-sized capsule, WASD or arrows, stopped by the
// same collider boxes the exported files carry (pieces' solids). The ground is flat at y = 0
// (every tile's collider tops out there), so walking is a circle against rectangles in x/z: no
// physics engine. A preview of what playtest.tscn checks in Godot, not a replacement for it.
// On a touch screen a thumb pad (bottom left) walks instead of the keys: the further the thumb
// from its centre, the faster.
import * as THREE from 'three';

const RADIUS = 0.18; // as godot/walker.gd: a person in the packs' scale, doors ~0.6 m tall
const HEIGHT = 0.9;
const SPEED = 1.6;
const EDGE = 5 - RADIUS; // the showcase is 10 × 10 cells around the origin

/** Push point p (x/z) out of box b by a circle of RADIUS; returns true if it moved. */
export function pushOut(p, b) {
  const cx = Math.min(Math.max(p.x, b.min.x), b.max.x);
  const cz = Math.min(Math.max(p.z, b.min.z), b.max.z);
  let dx = p.x - cx;
  let dz = p.z - cz;
  const d = Math.hypot(dx, dz);
  if (d >= RADIUS - 1e-9) return false; // resting against it is not inside it
  if (d > 1e-6) {
    p.x = cx + (dx / d) * RADIUS;
    p.z = cz + (dz / d) * RADIUS;
    return true;
  }
  // centre inside the box: out through the nearest side
  const sides = [[p.x - b.min.x, -1, 0], [b.max.x - p.x, 1, 0], [p.z - b.min.z, 0, -1], [b.max.z - p.z, 0, 1]];
  [, dx, dz] = sides.sort((a, c) => a[0] - c[0])[0];
  if (dx) p.x = (dx < 0 ? b.min.x : b.max.x) + dx * RADIUS;
  else p.z = (dz < 0 ? b.min.z : b.max.z) + dz * RADIUS;
  return true;
}

export function createWalker(scene, solids) {
  // only what stands in the way at body height: not a canopy overhead, not a pad below the feet
  const walls = solids.filter((b) => b.max.y > 0.08 && b.min.y < HEIGHT);
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(RADIUS, HEIGHT - 2 * RADIUS, 4, 12), new THREE.MeshStandardMaterial({ color: '#e04a3a', roughness: 0.6 }));
  body.castShadow = true;
  body.visible = false;
  scene.add(body);
  const position = new THREE.Vector3();
  // start in the free spot nearest the middle
  search: for (let r = 0; r < 5; r += 0.25)
    for (let a = 0; a < Math.PI * 2; a += 0.4) {
      position.set(Math.cos(a) * r, 0, Math.sin(a) * r);
      if (!walls.some((b) => pushOut(position.clone(), b))) break search;
    }
  const keys = new Set();
  addEventListener('keydown', (e) => {
    if (!walker.on || !/^(Key[WASD]|Arrow)/.test(e.code)) return;
    keys.add(e.code);
    e.preventDefault(); // arrows would scroll
  });
  addEventListener('keyup', (e) => keys.delete(e.code));
  addEventListener('blur', () => keys.clear());

  // the thumb pad: its own element, so dragging it never orbits the camera
  const touch = matchMedia('(pointer: coarse)').matches;
  const stick = { x: 0, y: 0 }; // -1…1, y down as on screen
  const PAD = 120;
  const pad = Object.assign(document.createElement('div'), { role: 'application', ariaLabel: 'Drag to walk' });
  const knob = document.createElement('div');
  Object.assign(pad.style, {
    position: 'fixed', left: '24px', bottom: '24px', width: `${PAD}px`, height: `${PAD}px`, borderRadius: '50%',
    background: '#ffffff55', border: '2px solid #ffffffaa', boxShadow: '0 2px 12px #0003', touchAction: 'none', display: 'none',
  });
  Object.assign(knob.style, {
    position: 'absolute', left: '50%', top: '50%', width: '48px', height: '48px', margin: '-24px', borderRadius: '50%',
    background: '#e04a3a', boxShadow: '0 1px 4px #0004', pointerEvents: 'none',
  });
  pad.append(knob);
  document.body.append(pad);
  const drag = (e) => {
    const r = pad.getBoundingClientRect();
    let x = (e.clientX - r.left - r.width / 2) / (PAD / 2);
    let y = (e.clientY - r.top - r.height / 2) / (PAD / 2);
    const d = Math.hypot(x, y);
    if (d > 1) (x /= d), (y /= d);
    Object.assign(stick, { x, y });
    knob.style.transform = `translate(${(x * PAD) / 2}px, ${(y * PAD) / 2}px)`;
  };
  const release = () => {
    Object.assign(stick, { x: 0, y: 0 });
    knob.style.transform = '';
  };
  pad.addEventListener('pointerdown', (e) => {
    pad.setPointerCapture(e.pointerId);
    drag(e);
  });
  pad.addEventListener('pointermove', (e) => pad.hasPointerCapture(e.pointerId) && drag(e));
  pad.addEventListener('pointerup', release);
  pad.addEventListener('pointercancel', release);
  const place = () => body.position.set(position.x, HEIGHT / 2, position.z);
  place();

  const forward = new THREE.Vector3();
  const right = new THREE.Vector3();
  const walker = {
    on: false,
    position,
    touch,
    pad,
    set(on) {
      walker.on = on;
      body.visible = on;
      keys.clear();
      release();
      pad.style.display = on && touch ? 'block' : 'none';
    },
    /** Keep the pad above the studio's panel when it covers the bottom (phones). */
    lift(bottom) {
      pad.style.bottom = `${bottom + 24}px`;
    },
    /** Move for dt seconds by the keys held or the pad, relative to the camera; returns how far it moved. */
    step(dt, cam) {
      const k = (...codes) => (codes.some((c) => keys.has(c)) ? 1 : 0);
      const ahead = k('KeyW', 'ArrowUp') - k('KeyS', 'ArrowDown') - stick.y;
      const side = k('KeyD', 'ArrowRight') - k('KeyA', 'ArrowLeft') + stick.x;
      const before = position.clone();
      const speed = Math.min(1, Math.hypot(ahead, side)); // the pad walks slower near its centre
      if (speed > 0.15) {
        cam.getWorldDirection(forward).setY(0).normalize();
        right.crossVectors(forward, cam.up).normalize();
        const move = forward.multiplyScalar(ahead).add(right.multiplyScalar(side)).setLength(SPEED * dt * speed);
        // the whole move, else along one axis (sliding along a wall), else stay: never end inside
        for (const m of [move, new THREE.Vector3(move.x, 0, 0), new THREE.Vector3(0, 0, move.z)]) {
          position.copy(before).add(m);
          position.x = Math.max(-EDGE, Math.min(EDGE, position.x));
          position.z = Math.max(-EDGE, Math.min(EDGE, position.z));
          for (let i = 0; i < 4; i++) if (!walls.map((b) => pushOut(position, b)).includes(true)) break;
          if (!walls.some((b) => pushOut(position.clone(), b))) break;
          position.copy(before);
        }
        body.rotation.y = Math.atan2(position.x - before.x, position.z - before.z);
        place();
      }
      return position.clone().sub(before);
    },
  };
  return walker;
}
