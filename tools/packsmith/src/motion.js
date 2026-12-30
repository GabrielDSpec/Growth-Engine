// The asset's motion as one looping glTF animation, `idle-loop` (Godot imports names ending in
// -loop as looping): plants sway (`sway: true`), floating things bob (`base` below 0, unless `bob: false`), parts marked
// with k.swing() swing, water from k.shore() rolls. The studio's live scene plays this same clip,
// so the preview shows what the file holds. Everything loops in LOOP seconds.
import * as THREE from 'three';
import { risen, swollen } from './kit.js';

export const LOOP = 4;
const STEPS = 24;
const times = Array.from({ length: STEPS + 1 }, (_, i) => (i / STEPS) * LOOP);
/** sin over the loop: `cycles` whole cycles, so the last key meets the first. */
const wave = (cycles, phase = 0, at = times) => at.map((t) => Math.sin((2 * Math.PI * cycles * t) / LOOP + phase));
/** Keys for a faster motion: at least 6 to a cycle. */
const keys = (cycles) => (cycles <= STEPS / 6 ? times : Array.from({ length: cycles * 6 + 1 }, (_, i) => (i / (cycles * 6)) * LOOP));

/** A rotation track on node: its own rotation, then [x, y, z] radians at each key. */
function turn(node, angles) {
  const q0 = node.quaternion.clone();
  const e = new THREE.Euler();
  const q = new THREE.Quaternion();
  const values = angles.flatMap((a) => q.copy(q0).multiply(new THREE.Quaternion().setFromEuler(e.set(...a))).toArray());
  return new THREE.QuaternionKeyframeTrack(`${node.name}.quaternion`, times, values);
}

/**
 * Builds the clip for an asset that has just been built, or returns null if nothing moves. The
 * whole-asset motions move a `<name>-motion` group wrapped around the parts, so a collider added to
 * the root later stays still.
 */
export function motionClip(asset, obj) {
  const tracks = [];
  const swinging = [];
  obj.traverse((o) => o.userData.swing && swinging.push(o));
  const bob = asset.bob ?? (asset.base ?? 0) < 0; // `bob: false`: it stands in the water (piles, a rock)
  if (asset.sway || bob) {
    const body = new THREE.Group();
    body.name = `${asset.name}-motion`;
    body.add(...obj.children);
    obj.add(body);
    if (asset.sway) {
      const x = wave(1);
      const z = wave(2, 1);
      tracks.push(turn(body, times.map((_, i) => [x[i] * 0.03, 0, z[i] * 0.024])));
    } else {
      const y = wave(2);
      const z = wave(1, 0.7);
      tracks.push(new THREE.VectorKeyframeTrack(`${body.name}.position`, times, y.flatMap((v) => [0, v * 0.02, 0])));
      tracks.push(turn(body, z.map((v) => [0, 0, v * 0.035])));
    }
  }
  swinging.forEach((part, i) => {
    const { angle, axis } = part.userData.swing;
    delete part.userData.swing; // not for the file's extras
    part.name = `${asset.name}-swing-${i + 1}`;
    const a = wave(2, i * 1.3);
    const at = 'xyz'.indexOf(axis);
    tracks.push(turn(part, a.map((v) => [0, 1, 2].map((c) => (c === at ? v * angle : 0)))));
  });
  // morph loops (waves, flowing water, flames, grass; src/kit.js): two targets in turn, the same in
  // every tile so they meet; userData.waves is how many cycles to the loop (true: one),
  // or a list of them, one per pair of targets (a river's two trains of waves)
  let w = 0;
  obj.traverse((m) => {
    if (!m.userData.waves) return;
    const trains = [m.userData.waves].flat().map(Number);
    delete m.userData.waves;
    m.name = `${asset.name}-waves-${++w}`;
    m.morphTargetInfluences.fill(0.5); // at rest halfway: what a file shows where nothing plays it
    const at = keys(Math.max(...trains)); // the same for all: a glTF node has one set of weight keys
    trains.flatMap((cycles) => [wave(cycles, 0, at), wave(cycles, Math.PI / 2, at)]).forEach((w, i) =>
      tracks.push(new THREE.NumberKeyframeTrack(`${m.name}.morphTargetInfluences[${i}]`, at, w.map((v) => (1 + v) / 2))));
  });
  // smoke (k.smoke): each puff rises and drifts, swelling then shrinking to nothing, a phase apart
  let s = 0;
  obj.traverse((m) => {
    if (!m.userData.rise) return;
    const rise = m.userData.rise;
    delete m.userData.rise;
    m.name = `${asset.name}-smoke-${++s}`;
    const at = keys(8); // fine keys: the jump back down happens while the puff is all but gone
    const u = at.map((t) => (t / LOOP + rise.phase) % 1);
    tracks.push(new THREE.VectorKeyframeTrack(`${m.name}.position`, at, u.flatMap((v) => risen(rise, v))));
    tracks.push(new THREE.VectorKeyframeTrack(`${m.name}.scale`, at, u.flatMap((v) => [0, 0, 0].map(() => swollen(v)))));
  });
  return tracks.length ? new THREE.AnimationClip('idle-loop', LOOP, tracks) : null;
}
