// The live scene for the studio: orbit, zoom and pan, a slow turntable, and a little life
// (swaying plants, bobbing boats, flickering lights, glinting water), and day and night on demand
// (src/daynight.js). Preview only: the exported
// files stay static. The camera is kept in sessionStorage, so a restyle reloads the page in
// the same view.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { createSky } from './daynight.js';
import { glows } from './kit.js';
import { createWalker } from './walk.js';

const KEY = 'packsmith-camera';

/**
 * pieces: [{ obj, asset, clip, solids }] as placed in the scene; clip is the asset's exported
 * animation (src/motion.js), solids the world boxes of its exported colliders that stand in the way.
 */
export function live({ renderer, scene, cam, draw, pieces }) {
  const canvas = renderer.domElement;
  document.getElementById('out').replaceWith(canvas);
  Object.assign(canvas.style, { display: 'block', width: '100vw', height: '100vh', touchAction: 'none' });

  const controls = new OrbitControls(cam, canvas);
  controls.target.set(0, 0.6, 0);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.08, minZoom: 0.25, maxZoom: 6, maxPolarAngle: 1.35, autoRotateSpeed: 0.6 });
  const home = { position: cam.position.clone(), target: controls.target.clone(), zoom: cam.zoom };
  const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
  if (saved) {
    cam.position.fromArray(saved.position);
    controls.target.fromArray(saved.target);
    cam.zoom = saved.zoom;
    controls.autoRotate = saved.spin;
    cam.updateProjectionMatrix();
  } else controls.autoRotate = true;
  const save = () =>
    sessionStorage.setItem(KEY, JSON.stringify({ position: cam.position.toArray(), target: controls.target.toArray(), zoom: cam.zoom, spin: controls.autoRotate }));
  controls.addEventListener('end', save);
  controls.addEventListener('start', () => (controls.autoRotate = false));

  // Fit the scene around the Studio panel and the phone toolbar.
  const R = cam.top;
  const q = new URLSearchParams(location.search);
  let pad = { left: Number(q.get('pad')) || 0, bottom: Number(q.get('padb')) || 0, top: Number(q.get('padt')) || 0 };
  function resize() {
    const w = innerWidth;
    const h = innerHeight;
    renderer.setSize(w, h, false);
    const half = R * (w / h);
    home.zoom = fit();
    // in world units at the fitted zoom, which divides the frustum but not its offset
    const sx = ((pad.left / w) * 2 * half) / home.zoom;
    const sy = (((pad.bottom - pad.top) / h) * 2 * R) / home.zoom;
    // shifting the frustum by half the covered width or height moves the scene into the free part
    Object.assign(cam, { left: -half - sx / 2, right: half - sx / 2, top: R - sy / 2, bottom: -R - sy / 2 });
    cam.updateProjectionMatrix();
  }
  // the scene spans about 15 × 9 world units seen from the default angle
  const fit = () => {
    const w = innerWidth;
    const h = innerHeight;
    return Math.min(1.1, (2 * R * (w - pad.left)) / (h * 15), (2 * R * (h - pad.bottom - pad.top)) / (h * 9.2));
  };
  addEventListener('resize', resize);
  resize();
  if (!saved) cam.zoom = home.zoom;
  cam.updateProjectionMatrix();

  // What moves, and how: decided once. Motion is the files' own animation, started at a different
  // point of its loop for each piece; glow and water are preview touches.
  const mixers = [];
  const glow = [];
  const water = [];
  const lights = [];
  pieces.forEach(({ obj, asset, clip }, i) => {
    const phase = i * 2.39996; // golden angle: neighbours never move in step
    if (clip) {
      const mixer = new THREE.AnimationMixer(obj);
      mixer.clipAction(clip).play();
      // tiles in step, so the waves of neighbouring water tiles meet
      mixer.setTime(asset.kind === 'tile' ? 0 : phase % clip.duration);
      mixers.push(mixer);
    }
    obj.traverse((m) => {
      if (m.isPointLight) lights.push({ light: m, phase, base: m.intensity });
      if (!m.isMesh) return;
      const mat = m.material;
      if (glows(mat.name) && !glow.some((g) => g.mat === mat)) glow.push({ mat, phase });
      // not a river (two trains of waves, four targets): one pulse would light it all at once
      if (mat.name === 'water' && !(m.morphTargetInfluences?.length > 2) && !water.some((w) => w.mat === mat)) water.push({ mat, phase: obj.position.x * 0.9 + obj.position.z * 0.6 });
    });
  });

  const sky = createSky(scene, cam, renderer);
  const walker = createWalker(scene, pieces.flatMap((p) => p.solids));
  walker.lift(pad.bottom);
  const clock = new THREE.Clock();
  let savedAt = 0;
  let last = 0;
  function frame() {
    const t = clock.getElapsedTime();
    const dt = t - last;
    const dark = sky.update(dt);
    last = t;
    for (const mixer of mixers) mixer.update(dt);
    // windows and lanterns light up at night; water glints only in daylight
    for (const { light, phase, base } of lights) light.intensity = base * (0.3 + 1.7 * dark) * (1 + Math.sin(t * 9 + phase) * 0.08);
    for (const { mat, phase } of glow) mat.emissiveIntensity = (1.15 + Math.sin(t * 6 + phase) * 0.12 + Math.sin(t * 15.7 + phase) * 0.06) * (1 + 1.8 * dark);
    for (const { mat, phase } of water) mat.emissive?.copy(mat.color).multiplyScalar((0.08 + 0.06 * Math.sin(t * 1.8 + phase)) * (1 - 0.8 * dark));
    if (walker.on) {
      // walk relative to the camera, and carry the camera along so orbit and zoom still work
      const moved = walker.step(Math.min(dt, 0.05), cam);
      cam.position.add(moved);
      controls.target.add(moved);
    }
    controls.update();
    // the turntable's angle and the time of day survive a restyle
    if ((controls.autoRotate || sky.on) && t - savedAt > 0.5) (save(), sky.save(), (savedAt = t));
    draw(scene, cam);
    requestAnimationFrame(frame);
  }
  frame();

  /** The studio's toolbar talks to this. */
  window.viewer = {
    get spinning() {
      return controls.autoRotate;
    },
    spin(on) {
      controls.autoRotate = on;
      save();
    },
    home() {
      cam.position.copy(home.position);
      controls.target.copy(home.target);
      cam.zoom = home.zoom;
      cam.updateProjectionMatrix();
      save();
    },
    get cycling() {
      return sky.on;
    },
    cycle(on) {
      sky.on = on;
    },
    get walking() {
      return walker.on;
    },
    /** Where the walker stands, [x, y, z], and the solids it walks among (for the tests). */
    get where() {
      return walker.position.toArray();
    },
    solids: pieces.flatMap((p) => p.solids).map((b) => [...b.min.toArray(), ...b.max.toArray()]),
    walk(on) {
      walker.set(on);
      if (on) {
        controls.autoRotate = false;
        cam.position.sub(controls.target).add(walker.position);
        controls.target.copy(walker.position);
        cam.zoom = Math.max(cam.zoom, 2.2);
        cam.updateProjectionMatrix();
        canvas.tabIndex = 0;
        canvas.focus(); // the keys reach this page only when it has focus
      }
    },
    setBackground: (c) => sky.setBackground(c),
    snapshot: () => canvas.toDataURL('image/png'),
    setPad(left, bottom = 0, top = 0) {
      const atFitZoom = Math.abs(cam.zoom - home.zoom) < 0.001;
      pad = { left, bottom, top };
      home.zoom = fit();
      if (atFitZoom && !walker.on) cam.zoom = home.zoom;
      walker.lift(bottom);
      resize();
    },
  };
}
