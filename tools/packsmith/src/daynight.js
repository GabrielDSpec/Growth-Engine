// Day and night for the live scene: the sun and the moon cross an arc above the scene, the light
// follows them (warm and long at dawn and dusk, dim and blue at night), the sky changes colour,
// stars come out and windows glow brighter. Preview only.
//
// The sun and the moon orbit the scene like moons round a small planet, on one vertical circle,
// facing each other: they rise at the horizon, pass overhead at noon (or midnight) and set. They are cut by the ground plane, so they set below the island; the light
// that casts the shadows comes from whichever is up. Stars ride on the camera, behind everything.
import * as THREE from 'three';

const DAY_SECONDS = 36;
const KEY = 'packsmith-sky';
const smooth = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
// the orbit, seen from the home camera (main.js, at +x +z): it rises on the left, sets on the right
const LEFT = new THREE.Vector3(-1, 0, 1).normalize();
const toward = (angle) => LEFT.clone().multiplyScalar(Math.cos(angle)).setY(Math.sin(angle));

export function createSky(scene, cam, renderer) {
  const sun = scene.children.find((o) => o.isDirectionalLight);
  const hemi = scene.children.find((o) => o.isHemisphereLight);
  const day = {
    sun: sun.position.clone(),
    sunColor: sun.color.clone(),
    sunIntensity: sun.intensity,
    hemiIntensity: hemi.intensity,
    hemiColor: hemi.color.clone(),
    background: scene.background.clone(),
  };
  scene.background = day.background.clone();
  const night = { sky: new THREE.Color('#0d1430'), hemi: new THREE.Color('#5a6aa8'), moon: new THREE.Color('#a9bcff') };
  const dusk = { sky: new THREE.Color('#f0a070'), sun: new THREE.Color('#ffa35c') };

  renderer.localClippingEnabled = true;
  const ground = [new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)];
  const orbit = cam.top * 1.15; // the frame's radius: outside the island
  scene.add(cam);
  const sky = new THREE.Group();
  sky.position.z = -120;
  sky.visible = false;
  cam.add(sky);
  // drawn first and never in front of anything, like a body far away; halos add to the sky
  // (opaque, so they sort before the scene: additive blending still applies)
  const disc = (r, color, halo = 0) =>
    Object.assign(
      new THREE.Mesh(
        new THREE.CircleGeometry(r, 40),
        new THREE.MeshBasicMaterial({ color, opacity: halo || 1, toneMapped: false, depthTest: false, depthWrite: false, clippingPlanes: ground, blending: halo ? THREE.AdditiveBlending : THREE.NormalBlending }),
      ),
      { renderOrder: -1 },
    );
  const sunDisc = new THREE.Group().add(disc(1.2, '#ff9a3c', 0.18), disc(0.8, '#ffc46b', 0.25), disc(0.5, '#fff4c2'));
  const moonDisc = new THREE.Group().add(disc(1, '#8fa6ff', 0.04), disc(0.68, '#8fa6ff', 0.06), disc(0.4, '#eef2ff'));
  for (const body of [sunDisc, moonDisc]) body.children.forEach((m, i) => (m.position.z = i * 0.01));
  const starGeo = new THREE.BufferGeometry().setAttribute(
    'position',
    new THREE.Float32BufferAttribute(Array.from({ length: 160 * 3 }, (_, i) => (i % 3 === 2 ? 0 : (Math.random() * 2 - 1) * (i % 3 ? 7 : 13))), 3),
  );
  const stars = new THREE.Points(starGeo, new THREE.PointsMaterial({ color: '#ffffff', size: 2, sizeAttenuation: false, transparent: true, toneMapped: false }));
  sky.add(stars);
  scene.add(sunDisc, moonDisc);

  const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
  let on = saved?.on ?? false;
  let time = saved?.time ?? 0.3; // 0 sunrise, 0.25 noon, 0.5 sunset, 0.75 midnight
  let nightness = 0;
  const save = () => sessionStorage.setItem(KEY, JSON.stringify({ on, time }));

  function reset() {
    sky.visible = sunDisc.visible = moonDisc.visible = false;
    sun.position.copy(day.sun);
    sun.color.copy(day.sunColor);
    sun.intensity = day.sunIntensity;
    hemi.intensity = day.hemiIntensity;
    hemi.color.copy(day.hemiColor);
    scene.background.copy(day.background);
    nightness = 0;
  }

  /** Advance by dt seconds; returns how dark it is, 0 (day) … 1 (night). */
  function update(dt) {
    if (!on) return 0;
    time = (time + dt / DAY_SECONDS) % 1;
    const a = time * Math.PI * 2;
    const height = Math.sin(a); // the sun's: above the horizon when > 0
    const light = smooth(-0.15, 0.25, height);
    const low = Math.exp(-((height / 0.22) ** 2)); // near the horizon: dawn and dusk
    nightness = 1 - light;

    // the light that casts shadows: the sun by day, the moon by night, along the same path
    const d = toward(height >= 0 ? a : a + Math.PI);
    sun.position.copy(d.setY(Math.max(0.15, d.y))).setLength(day.sun.length());
    if (height >= 0) {
      sun.color.copy(dusk.sun).lerp(day.sunColor, smooth(0.05, 0.45, height));
      sun.intensity = day.sunIntensity * smooth(-0.02, 0.3, height);
    } else {
      sun.color.copy(night.moon);
      sun.intensity = 0.8 * smooth(0, 0.3, -height);
    }
    hemi.intensity = 0.55 + (day.hemiIntensity - 0.55) * light;
    hemi.color.copy(night.hemi).lerp(day.hemiColor, light);
    scene.background.copy(night.sky).lerp(day.background, light).lerp(dusk.sky, low * 0.45 * light);

    // the bodies on their orbit, facing the camera; the island hides them when they pass behind it
    // On screen, shadows run opposite the light's ground direction. A body is drawn only where
    // that agrees with where it shows, so you never see a sun its shadows point towards; from
    // above it always shows, from the side only on the far half of the orbit.
    const onScreen = (v) => v.transformDirection(cam.matrixWorldInverse).setZ(0);
    const place = (body, angle) => {
      const d = toward(angle);
      const agree = onScreen(d.clone()).normalize().dot(onScreen(d.clone().setY(0)).normalize()) || 1; // overhead: no ground direction
      // drawn a little lower than it is, so noon stays in the frame above the island; the light keeps the true height
      body.position.set(d.x * orbit, d.y * orbit * 0.95, d.z * orbit);
      body.quaternion.copy(cam.quaternion);
      const shown = Math.max(smooth(0, 0.3, agree), smooth(0.85, 0.97, d.y)); // near overhead shadows are short: any side agrees
      body.visible = d.y > -0.15 && shown > 0; // the ground plane cuts the rest
      body.scale.setScalar(shown * (1 + 0.35 * Math.exp(-((d.y / 0.25) ** 2)))); // bigger near the horizon
    };
    place(sunDisc, a);
    place(moonDisc, a + Math.PI);
    sky.visible = true;
    sky.scale.setScalar(1 / cam.zoom);
    stars.position.set((cam.left + cam.right) / 2, (cam.top + cam.bottom) / 2, -1);
    stars.material.opacity = smooth(0.35, 0.9, nightness);
    return nightness;
  }

  if (!on) reset();
  return {
    update,
    /** A new background colour from the studio: the day's sky. */
    setBackground(c) {
      day.background.copy(c);
      if (!on) scene.background.copy(c);
    },
    get on() {
      return on;
    },
    set on(v) {
      on = v;
      if (!on) reset();
      save();
    },
    save,
    get nightness() {
      return nightness;
    },
  };
}
