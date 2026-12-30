// Asset pack viewer and exporter.
//   ?scene=<style>            (styles/<style>.json)
//   ?style=<json>             overrides knobs and colours of that style (the studio's live edits)
//   ?theme=<theme>            (themes/<theme>.js: ASSETS and layout(place); default village)
//   ?view=sheet (default)     every asset in a labelled grid
//   ?view=scene               a small village assembled from the pack: do the pieces belong together?
//   ?view=asset&asset=<file>  one asset (or variant) close up, from the front and from the back
//   &live                     the scene as the studio shows it: orbit, zoom, a little animation (src/live.js)
// window.pack.glb(name, { parts }) → { b64, tris, verified }: binary glTF, re-imported to check it survived
// export. Still parts of one material are joined into one mesh; parts: true keeps every part apart.
import * as THREE from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { ConvexGeometry } from 'three/addons/geometries/ConvexGeometry.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { check } from './check.js';
import { readCatalog, variantName } from './catalog.js';
import { createKit, glows } from './kit.js';
import { lint, lintFootprint, lintLayout, lintPalette } from './lint.js';
import { Trim, mergeParts } from './merge.js';
import { motionClip } from './motion.js';
import { outline, recolour, shade } from './shade.js';
import { KINDS, peels, repaint, unwrap } from './texture.js';

// What a collider can be. Up here: the scene view below builds colliders while this module loads.
const SHAPES = ['box', 'cylinder', 'capsule', 'sphere', 'hull'];
/** How low a collider box of a list reaches, tilted or not. */
const lowest = ({ size: [w, h, d], at, rot = [0, 0, 0] }) => at[1] - h / 2 - (Math.abs(Math.sin(rot[0])) * d) / 2 - (Math.abs(Math.sin(rot[2])) * w) / 2;

const params = new URLSearchParams(location.search);
const name = params.get('scene') ?? 'meadow';
if (!/^[a-z0-9_-]+$/.test(name)) throw new Error(`bad style name: ${name}`);
const res = await fetch(`styles/${name}.json`);
if (!res.ok) throw new Error(`no style "${name}": expected styles/${name}.json`);
// ?style=<json> overrides the style file (the studio and shared links): untrusted, so only known
// knobs in their ranges and colours that are colours are taken.
// Baked shading (src/shade.js), for styles written before it existed.
const style = { ao: 0.5, gradient: 0.25, vary: 0.06, warmth: 0, ...(await res.json()) };
const RANGE = { round: [0, 0.6], facets: [3, 24], chunk: [0.5, 2], jitter: [0, 1], roofPitch: [0.3, 2], ao: [0, 1], gradient: [0, 0.6], vary: [0, 0.2], warmth: [-1, 1] };
/** Take the edits that are valid: known knobs within their ranges, colours that are colours, of roles the style has. */
function applyEdits(o, keys = Object.keys(RANGE)) {
  for (const k of keys) if (k in RANGE && Number.isFinite(o[k])) style[k] = Math.min(RANGE[k][1], Math.max(RANGE[k][0], o[k]));
  style.facets = Math.round(style.facets);
  if (keys.includes('flat') && typeof o.flat === 'boolean') style.flat = o.flat;
  // the studio's toggle: false, or the style's own toon settings (checked below like a file's)
  if (keys.includes('toon') && (o.toon === false || (o.toon && typeof o.toon === 'object'))) style.toon = o.toon;
  // the studio's textures toggle: false, true, or the style's own { role: kind } (checked below)
  if (keys.includes('texture') && (typeof o.texture === 'boolean' || (o.texture && typeof o.texture === 'object'))) style.texture = o.texture;
  for (const [role, c] of Object.entries(o.palette ?? {})) if (role in style.palette && /^#[0-9a-f]{6}$/i.test(c)) style.palette[role] = c;
  // the studio's material sliders, over the file's: roles the style has, numbers kept in 0 … 1
  if (keys.includes('materials') && o.materials && typeof o.materials === 'object')
    for (const [role, m] of Object.entries(o.materials)) {
      if (!(role in style.palette) || !m || typeof m !== 'object') continue;
      for (const k of ['roughness', 'metalness', 'opacity']) if (Number.isFinite(m[k])) {
        style.materials = { ...style.materials, [role]: { ...style.materials?.[role], [k]: Math.min(1, Math.max(0, m[k])) } };
      }
    }
}
if (params.has('style')) applyEdits(JSON.parse(params.get('style')), [...Object.keys(RANGE), 'flat', 'toon', 'texture', 'materials']);
// toon: unlit colours in light and shadow bands, and an ink outline `line` metres wide (src/shade.js)
if (style.toon) {
  const { ink = '#262a36', line = 0.015, shadow = 0.6 } = style.toon;
  if (!/^#[0-9a-f]{6}$/i.test(ink) || !(line >= 0 && line <= 0.05) || !(shadow >= 0 && shadow <= 1))
    throw new Error(`style "${name}": toon wants { "ink": "#rrggbb", "line": 0 … 0.05 (m), "shadow": 0 … 1 }`);
  style.toon = { ink, line, shadow };
} else delete style.toon;
// texture: procedural maps on the roles whose names say what they are, { role: kind | false } over that (src/texture.js)
if (style.texture) {
  const t = style.texture === true ? {} : style.texture;
  for (const [role, kind] of Object.entries(typeof t === 'object' ? t : { [typeof t]: t }))
    if (typeof t !== 'object' || (kind !== false && !KINDS.includes(kind)))
      throw new Error(`style "${name}": texture wants true or { "<role>": ${KINDS.map((k) => `"${k}"`).join(' | ')} | false }, not "${role}": ${JSON.stringify(kind)}`);
  style.texture = t;
} else delete style.texture;
// wear: { painted role: the role showing where its paint peels }, on the assets with wear: true (src/texture.js)
if (style.wear !== undefined) {
  const role = (r) => Object.hasOwn(style.palette, r) && r !== 'background';
  if (!style.wear || typeof style.wear !== 'object' || Array.isArray(style.wear) ||
    !Object.entries(style.wear).every(([paint, bare]) => role(paint) && role(bare) && paint !== 'water' && !glows(paint)))
    throw new Error(`style "${name}": wear wants { "<painted palette role>": "<palette role under it>" }, not water or glow`);
}
// materials (optional): per palette role, how rough, how metallic and how opaque it is (0 … 1),
// over the kit's defaults (src/kit.js); exported as the glTF material's roughness, metalness and alpha
if (style.materials !== undefined) {
  const ok = (v) => v === undefined || (Number.isFinite(v) && v >= 0 && v <= 1);
  const valid = style.materials && typeof style.materials === 'object' && !Array.isArray(style.materials) &&
    Object.entries(style.materials).every(([role, m]) => role in style.palette && m && typeof m === 'object' &&
      Object.keys(m).every((k) => ['roughness', 'metalness', 'opacity'].includes(k)) && ok(m.roughness) && ok(m.metalness) && ok(m.opacity));
  if (!valid) throw new Error(`style "${name}": materials wants { "<palette role>": { "roughness": 0 … 1, "metalness": 0 … 1, "opacity": 0 … 1 } }, each optional`);
}
const view = params.get('view') ?? 'sheet';
const themeName = params.get('theme') ?? 'village';
if (!/^[a-z0-9_-]+$/.test(themeName)) throw new Error(`bad theme name: ${themeName}`);
let theme = await import(`../themes/${themeName}.js`);
if (style.design !== undefined) {
  const { designs = {} } = theme;
  if (typeof style.design !== 'string' || !Object.hasOwn(designs, style.design))
    throw new Error(`style "${name}" refers to unknown design ${JSON.stringify(style.design)} for theme "${themeName}"`);
  theme = await designs[style.design]();
}
const { ASSETS } = theme;
const { byName, byVariant, items: ITEMS } = readCatalog(theme, themeName);

// The kit sees the style through this, so the studio can tell which knobs the theme uses (a
// theme of flat roofs never reads roofPitch: its knob would do nothing).
const reads = new Set();
const watched = new Proxy(style, { get: (t, k) => (reads.add(k), t[k]) });
// Same seed per asset name in every style: only the style changes between packs.
const seedOf = (s) => [...s].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0, 2166136261);
// draft=1 (scripts/check.mjs and capture.mjs): a broken asset is drawn as far as it goes, and named
// on the image, instead of taking every other one down with it.
const draft = params.has('draft');
const problems = new Set();
/** The error, naming the variant and, if the theme's code raised it, the line. */
function named(err, asset, variant) {
  const line = /themes\/(?:[\w-]+\/)*[\w-]+\.js[^:\s]*:\d+/.exec(err.stack ?? '')?.[0];
  return new Error(`${variantName(asset, variant)}: ${err.message.replace(`${asset.name}: `, '')}${line ? ` (${line})` : ''}`);
}
/** Stands in for an asset whose build failed: a red box on its footprint. */
function missing({ kind, footprint: [w, d] = [1, 1] }) {
  const box = new THREE.Mesh(new THREE.BoxGeometry(w, kind === 'tile' ? 0.2 : 1, d), new THREE.MeshBasicMaterial({ name: 'missing', color: 0xe02020 }));
  box.position.y = kind === 'tile' ? -0.1 : 0.5;
  return new THREE.Group().add(box);
}
const make = (asset, variant = 0) => {
  const key = `${asset.name}:${variant}`;
  if (!made.has(key)) {
    const seed = seedOf(asset.name) + variant;
    let obj;
    let clip = null;
    let warnings = [];
    let error = null;
    try {
      obj = asset.build(createKit(watched, seed, variant, asset.wear));
    } catch (err) {
      error = named(err, asset, variant);
      obj = missing(asset);
    }
    obj.name = asset.name;
    // Rest every non-tile asset on its base: where a faceted blob's lowest point falls depends on the
    // style's facets, so a piece that sits right in one style would float or sink in another.
    if (asset.kind !== 'tile') {
      const dy = new THREE.Box3().setFromObject(obj, true).min.y - (asset.base ?? 0);
      for (const c of obj.children) c.position.y -= dy;
    }
    const info = check(asset, obj);
    if (!error) try {
      if (info.broken) error = named(new Error(info.broken), asset, variant);
      warnings = lint(asset, obj);
      if (style.texture || (style.wear && asset.wear)) unwrap(obj, style.texture, asset.wear ? style.wear : undefined, seed);
      shade(obj, style, seed, asset.kind === 'tile' ? null : (asset.base ?? 0));
      addLight(asset, obj);
      clip = motionClip(asset, obj);
      // after the checks: a tile's outline would draw the grid, and the hull is not the asset's shape
      if (style.toon?.line && asset.kind !== 'tile') info.tris += outline(obj, style.toon, clip);
    } catch (err) {
      error ??= named(err, asset, variant);
    }
    if (error) problems.add(error.message);
    made.set(key, { obj, info, clip, warnings, error });
  }
  // a copy per use: the scene places the same tile many times, and the baking is the slow part
  const { obj, info, clip, warnings, error } = made.get(key);
  if (error && !draft) throw error;
  return { obj: obj.clone(), info, clip, warnings, error };
};
const made = new Map();
let shown = null; // the live scene, when there is one
/**
 * `light: true` (or { range, intensity }) on an asset: a point light at the centre of its glow
 * parts, in the first one's colour, exported as KHR_lights_punctual (Godot: an OmniLight3D). For real
 * light sources only (lamps, fires, torches): a light behind every window would flood a level.
 */
const glowOf = (obj) => {
  let role = null;
  obj.traverse((m) => (role ??= m.isMesh && glows(m.material.name) ? m.material.name : null));
  return role;
};
function addLight(asset, obj) {
  if (!asset.light) return;
  const { range = 4, intensity = 3 } = asset.light === true ? {} : asset.light;
  const box = new THREE.Box3();
  obj.traverse((m) => m.isMesh && glows(m.material.name) && box.expandByObject(m, true));
  if (box.isEmpty()) throw new Error(`${asset.name}: light: true needs a part in the 'glow' role to shine from`);
  const light = new THREE.PointLight(style.palette[glowOf(obj)], intensity, range, 2);
  light.name = `${asset.name}-light`;
  box.getCenter(light.position);
  obj.add(light);
}
/**
 * The theme's showcase layout as placements. place('cabin-2', …) asks for that variant ('cabin-1' for the first); place('cabin', …)
 * takes the asset's next variant in turn, counted per asset, so the scene shows what a game would get.
 * skip: note a name nothing answers to and go on, instead of stopping there.
 */
function placements(skip = false) {
  const list = [];
  const turn = new Map();
  theme.layout((name, cell, rot = 0, y = 0) => {
    const a = byName.get(name);
    const v = ((turn.get(name) ?? -1) + 1) % (a?.variants ?? 1);
    const item = a ? { a, v } : byVariant.get(name);
    let problem;
    if (!item) problem = `layout places "${name}", which is not an asset or a variant`;
    else if (!Array.isArray(cell) || cell.length !== 2 || ![cell[0], cell[1], rot, y].every(Number.isFinite))
      problem = `layout places "${name}" with invalid coordinates, rotation or height`;
    if (problem) {
      if (!skip) throw new Error(problem);
      return void problems.add(problem);
    }
    if (a) turn.set(name, v);
    list.push({ ...item, cell, rot, y });
  });
  return list;
}

const out = document.getElementById('out');
const W = out.clientWidth;
const H = out.clientHeight;
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(1);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
const draw = (scene, cam) => renderer.render(scene, cam);
const bg = new THREE.Color(style.palette.background);

function stage(reach) {
  const scene = new THREE.Scene();
  scene.background = bg;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x777777, 1.6));
  const sun = new THREE.DirectionalLight(0xfff1dd, 2.6);
  sun.position.set(-reach, reach * 1.6, reach * 0.8);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -reach, right: reach, top: reach, bottom: -reach, near: 0.1, far: reach * 5 });
  sun.shadow.bias = -0.0008;
  scene.add(sun);
  return scene;
}
/** Isometric-ish orthographic camera framing a sphere of radius r at c; side -1 looks from the back. */
function isoCam(c, r, aspect, side = 1) {
  const cam = new THREE.OrthographicCamera(-r * aspect, r * aspect, r, -r, 0.1, 200);
  cam.position.copy(c).add(new THREE.Vector3(side, 0.85, side).normalize().multiplyScalar(50));
  cam.lookAt(c);
  return cam;
}

const ctx = out.getContext('2d');
out.width = W;
out.height = H;
ctx.fillStyle = style.palette.background;
ctx.fillRect(0, 0, W, H);
const dark = new THREE.Color(style.palette.background).getHSL({}).l < 0.4;

if (view === 'sheet') {
  const scroll = params.has('scroll');
  const cols = scroll ? Math.max(1, Math.floor(W / 142)) : 6;
  const rows = Math.ceil(ITEMS.length / cols);
  const head = scroll ? 44 : 64;
  const cw = Math.floor(W / cols);
  const ch = scroll ? cw + 38 : Math.floor((H - head - 24) / rows);
  const cell = Math.max(1, Math.min(cw, ch - 44));
  const sheetHeight = scroll ? head + rows * ch + 24 : H;
  if (scroll) {
    out.height = sheetHeight;
    out.style.height = `${sheetHeight}px`;
    document.documentElement.style.overflowY = 'auto';
    document.body.style.overflow = 'visible';
    ctx.fillStyle = style.palette.background;
    ctx.fillRect(0, 0, W, sheetHeight);
  }
  renderer.setSize(cell, cell, false);
  ctx.fillStyle = dark ? '#eee' : '#222';
  ctx.font = scroll ? '600 20px Helvetica, Arial, sans-serif' : '600 30px Helvetica, Arial, sans-serif';
  let title = scroll ? `${themeName} · ${style.name}` : `${themeName} · ${style.name} · ${style.description}`;
  while (ctx.measureText(title).width > W - 48 && title.length > 20) title = `${title.slice(0, -2)}…`;
  ctx.fillText(title, scroll ? 8 : 24, scroll ? 30 : 46);
  let tris = 0;
  ITEMS.forEach(({ a, v }, i) => {
    const { obj, info, error } = make(a, v);
    tris += info.tris;
    const scene = stage(3);
    scene.add(obj);
    const b = new THREE.Box3().setFromObject(obj);
    const s = b.getBoundingSphere(new THREE.Sphere());
    draw(scene, isoCam(s.center, s.radius * 1.08, 1));
    const x = (i % cols) * cw + (cw - cell) / 2;
    const y = head + Math.floor(i / cols) * ch;
    ctx.drawImage(renderer.domElement, x, y, cell, cell);
    ctx.font = scroll ? '500 14px Helvetica, Arial, sans-serif' : '500 17px Helvetica, Arial, sans-serif';
    ctx.fillStyle = error ? '#e02020' : dark ? '#ddd' : '#333';
    ctx.fillText(`${variantName(a, v)}${error ? ' · BROKEN' : ''}`, x + 8, y + cell + 16, scroll ? cw - 16 : undefined);
    ctx.font = scroll ? '400 12px Helvetica, Arial, sans-serif' : '400 14px Helvetica, Arial, sans-serif';
    ctx.fillStyle = dark ? '#999' : '#888';
    ctx.fillText(`${Math.round(info.tris)} tris · ${info.size.x.toFixed(1)}×${info.size.z.toFixed(1)} m`, x + 8, y + cell + 34, scroll ? cw - 16 : undefined);
  });
  ctx.fillStyle = dark ? '#999' : '#777';
  ctx.font = '500 18px Helvetica, Arial, sans-serif';
  if (scroll) {
    ctx.font = '500 12px Helvetica, Arial, sans-serif';
    ctx.fillText(`${ITEMS.length} files · ${Math.round(tris)} triangles`, 8, sheetHeight - 8);
  } else ctx.fillText(`${ASSETS.length} assets, ${ITEMS.length} with variants · ${Math.round(tris)} triangles · 1 m grid, origin at base centre`, 24, H - 8);
} else if (view === 'asset') {
  // Close up, so the detail can be judged: the sheet shows each asset at a sixth of the width.
  const file = params.get('asset');
  const item = ITEMS.find(({ a, v }) => variantName(a, v) === file);
  if (!item) throw new Error(`no asset "${file}" in theme ${themeName}`);
  renderer.setSize(W / 2, H, false);
  for (const side of [1, -1]) {
    const { obj } = make(item.a, item.v);
    const scene = stage(3);
    scene.add(obj);
    const s = new THREE.Box3().setFromObject(obj).getBoundingSphere(new THREE.Sphere());
    draw(scene, isoCam(s.center, s.radius * 1.1, W / 2 / H, side));
    ctx.drawImage(renderer.domElement, side > 0 ? 0 : W / 2, 0, W / 2, H);
  }
  ctx.fillStyle = dark ? '#eee' : '#222';
  ctx.font = '600 30px Helvetica, Arial, sans-serif';
  ctx.fillText(`${file} · ${style.name} · front, back`, 24, 46);
} else if (view === 'scene') {
  renderer.setSize(W, H, false);
  const scene = (shown = stage(9));
  const at = (x, z) => [x - 4.5, 0, z - 4.5];
  const pieces = placements(draft).map(({ a, v, cell: [x, z], rot, y }) => {
    const { obj, clip } = make(a, v);
    obj.position.set(...at(x, z));
    obj.position.y = y;
    obj.rotation.y = rot;
    scene.add(obj);
    return { obj, asset: a, clip, solids: a.kind === 'tile' ? [] : solidsOf(a, obj) };
  });
  const cam = isoCam(new THREE.Vector3(0, 0.6, 0), 5.4, W / H);
  if (params.has('live')) (await import('./live.js')).live({ renderer, scene, cam, draw, pieces });
  else {
    draw(scene, cam);
    ctx.drawImage(renderer.domElement, 0, 0, W, H);
  }
}

if (problems.size && view !== 'none') {
  document.body.dataset.broken = JSON.stringify([...problems]); // for the script that took the image
  ctx.fillStyle = '#e02020';
  ctx.font = '600 20px Helvetica, Arial, sans-serif';
  [...problems].slice(0, 8).forEach((p, i) => ctx.fillText(`BROKEN  ${p.length > 150 ? `${p.slice(0, 150)}…` : p}`, 24, 84 + i * 26));
}

// Collision as the OMI_physics_shape / OMI_physics_body glTF extensions: Godot 4 imports them as a
// static body (or, for a `dynamic` asset, a rigid body) with its shapes; other engines ignore them
// (no stray visible box). A node with userData.collider = [w, h, d] (its bounds) becomes a collider
// centred on it, shaped by userData.shape; the asset's root carries `physicsMotion` if it moves.
class OmiPhysics {
  constructor(writer) {
    this.writer = writer;
    this.name = 'OMI_physics_body';
    this.shapes = [];
  }
  shape([w, h, d], type, hull) {
    const r = Math.max(w, d) / 2;
    if (type === 'hull') {
      const shape = { type: 'convex', convex: { mesh: -1 } };
      // a mesh no node shows; the writer waits for its pending work before it packs the file
      this.writer.pending.push(this.writer.processMeshAsync(new THREE.Mesh(hull, new THREE.MeshBasicMaterial({ name: 'collider' }))).then((i) => (shape.convex.mesh = i)));
      return shape;
    }
    if (type === 'sphere') return { type, sphere: { radius: Math.max(w, h, d) / 2 } };
    if (type === 'cylinder' || type === 'capsule') return { type, [type]: { radius: r, height: h } };
    return { type: 'box', box: { size: [w, h, d] } };
  }
  writeNode(object, nodeDef) {
    const size = object.userData.collider;
    const motion = object.physicsMotion;
    if (!size && !motion) return;
    const body = {};
    if (motion) body.motion = motion;
    if (size) {
      delete nodeDef.extras;
      this.shapes.push(this.shape(size, object.userData.shape, object.userData.hull));
      body.collider = { shape: this.shapes.length - 1 };
    }
    nodeDef.extensions = { ...nodeDef.extensions, OMI_physics_body: body };
    this.writer.extensionsUsed.OMI_physics_body = this.writer.extensionsUsed.OMI_physics_shape = true;
  }
  afterParse() {
    if (!this.shapes.length) return;
    const json = this.writer.json;
    json.extensions = { ...json.extensions, OMI_physics_shape: { shapes: this.shapes } };
  }
}
/** The convex hull of every visible part, in the asset's frame, around its bounds' centre: a rock's collider. */
function hullOf(obj, node) {
  obj.updateMatrixWorld(true);
  const inv = obj.matrixWorld.clone().invert();
  const points = [];
  obj.traverse((m) => {
    if (!m.isMesh) return;
    const p = m.geometry.attributes.position;
    const to = inv.clone().multiply(m.matrixWorld);
    for (let i = 0; i < p.count; i++) points.push(new THREE.Vector3().fromBufferAttribute(p, i).applyMatrix4(to));
  });
  const b = new THREE.Box3().setFromPoints(points);
  b.getCenter(node.position);
  node.userData.collider = b.getSize(new THREE.Vector3()).toArray().map((v) => +v.toFixed(3));
  node.userData.hull = new ConvexGeometry(points.map((p) => p.sub(node.position)));
}

/** Kilograms for a `dynamic` asset: its colliders' volume at 300 kg/m³ (wood, a hollow crate or barrel). */
function massOf(asset, obj) {
  if (typeof asset.dynamic === 'object' && Number.isFinite(asset.dynamic.mass)) return asset.dynamic.mass;
  let v = 0;
  obj.traverse((n) => {
    if (!n.userData.collider) return;
    const [w, h, d] = n.userData.collider;
    const shape = n.userData.shape ?? 'box';
    v += shape === 'box' ? w * h * d : shape === 'hull' ? (w * h * d) / 2 : shape === 'sphere' ? (Math.PI / 6) * w * h * d : (Math.PI / 4) * w * h * d;
  });
  return +(v * 300).toFixed(1);
}

/**
 * The asset's colliders: `collider: [w, h, d]` on the asset (base centre at 0), a list of
 * `[{ size: [w, h, d], at: [x, y, z] (centre), rot?, shape?, walk? }]` (walkway() in src/kit.js
 * makes one), `false` for none, else its bounds. `shape` (on the asset for its one collider, or
 * per entry) makes it a cylinder, capsule or sphere of that size (upright, y), or 'hull': the
 * convex hull of the whole asset (size and at are then its own).
 */
function addCollider(asset, obj) {
  if (asset.collider === false) {
    if (asset.dynamic) throw new Error(`${asset.name}: dynamic needs a collider, or it falls through the ground`);
    return;
  }
  const known = (shape, where) => {
    if (shape !== undefined && !SHAPES.includes(shape)) throw new Error(`${asset.name}: ${where} shape '${shape}' is none of ${SHAPES.join(', ')}`);
  };
  if (Array.isArray(asset.collider) && typeof asset.collider[0] === 'object') {
    asset.collider.forEach(({ size, at = [0, 0, 0], rot = [0, 0, 0], walk = false, shape }, i) => {
      known(shape, `collider ${i + 1}`);
      const node = new THREE.Object3D();
      node.name = `${asset.name}-collider-${i + 1}`;
      if (shape === 'hull') hullOf(obj, node);
      else {
        if (![size, at, rot].every((v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite)))
          throw new Error(`${asset.name}: collider box ${i + 1} needs size, at and rot as [x, y, z] numbers`);
        node.position.set(...at);
        node.rotation.set(...rot);
        node.userData.collider = size;
      }
      node.userData.shape = shape;
      node.userData.walk = walk;
      obj.add(node);
    });
    return;
  }
  known(asset.shape, 'the asset');
  const node = new THREE.Object3D();
  node.name = `${asset.name}-collider`;
  node.userData.shape = asset.shape;
  if (asset.shape === 'hull') hullOf(obj, node);
  else if (asset.collider) {
    const [w, h, d] = asset.collider;
    node.position.set(0, (asset.base ?? 0) + h / 2, 0);
    node.userData.collider = [w, h, d];
  } else {
    const b = new THREE.Box3().setFromObject(obj, true);
    // tiles are walked on: every tile's box tops out at y = 0, below grass and pebbles, and water
    // too, since one box cannot follow a shore: a lower top would be a step nobody climbs out of
    if (asset.kind === 'tile') b.max.y = 0;
    b.getCenter(node.position);
    node.userData.collider = b.getSize(new THREE.Vector3()).toArray().map((v) => +v.toFixed(3));
  }
  obj.add(node);
}

/**
 * The world boxes an asset's exported colliders fill once placed, for walking the live scene: the
 * same boxes the files carry (addCollider), where the piece stands. Floors (walk) are left out:
 * the studio's walker has no height, it walks on them anyway.
 */
function solidsOf(asset, obj) {
  // as exported: built on a copy at the origin, unturned; then moved where the piece stands
  const probe = new THREE.Group();
  for (const c of obj.children) probe.add(c.clone());
  addCollider(asset, probe);
  obj.updateMatrixWorld(true);
  return probe.children
    .filter((n) => n.userData.collider && !n.userData.walk)
    .map((n) => {
      n.updateMatrix();
      const half = new THREE.Vector3(...n.userData.collider).multiplyScalar(0.5);
      return new THREE.Box3(half.clone().negate(), half).applyMatrix4(obj.matrixWorld.clone().multiply(n.matrix));
    });
}
const exporter = new GLTFExporter().register((writer) => new OmiPhysics(writer)).register((writer) => new Trim(writer));
const loader = new GLTFLoader();
// Triangle budgets per detail level, for a smooth style (SKILL.md, Triangles): per asset by kind
// (nature as props), and for the 10×10 showcase as placed, which is what an engine draws and so
// counts what a level repeats. The pack's own total has none: a variant costs memory, not frame time.
export const BUDGETS = {
  light: { tile: 200, prop: 500, structure: 1200, scene: 40000 },
  standard: { tile: 400, prop: 1000, structure: 2500, scene: 80000 },
  rich: { tile: 800, prop: 2000, structure: 5000, scene: 160000 },
};
/** Triangles of the showcase layout as placed, from each variant's count (by variant name). */
const sceneTris = (count) => placements().reduce((s, { a, v }) => s + (count.get(variantName(a, v)) ?? 0), 0);
window.pack = {
  names: ITEMS.map(({ a, v }) => variantName(a, v)),
  /**
   * For the studio: the whole pack's triangles and the style keys its assets read. Pieces not on
   * show are built bare (no shading, the slow part) just to count them.
   */
  summary() {
    const count = new Map();
    for (const { a, v } of ITEMS) {
      const ready = made.get(`${a.name}:${v}`);
      let tris = 0;
      if (ready) tris = ready.info.tris;
      else
        a.build(createKit(watched, seedOf(a.name) + v, v)).traverse((m) => {
          if (m.isMesh) tris += (m.geometry.index ? m.geometry.index.count : m.geometry.attributes.position.count) / 3;
        });
      count.set(variantName(a, v), tris);
    }
    const tris = [...count.values()].reduce((s, n) => s + n, 0);
    return { tris: Math.round(tris), scene: Math.round(sceneTris(count)), uses: [...reads] };
  },
  /**
   * Every asset at once, for scripts/check.mjs: its errors (the rule it breaks), warnings (lint),
   * triangles against the detail level's budget. Errors do not stop the report, so all show at once.
   */
  report(detail = 'standard') {
    const budget = BUDGETS[detail];
    if (!budget) throw new Error(`detail must be one of ${Object.keys(BUDGETS).join(', ')}`);
    const roleSets = [];
    const assets = ITEMS.map(({ a, v }) => {
      const row = { name: variantName(a, v), kind: a.kind, budget: budget[a.kind] ?? budget.prop };
      try {
        const { obj, info, warnings, error } = make(a, v);
        if (error) throw error;
        const roles = new Set();
        obj.traverse((m) => m.isMesh && roles.add(m.material.name));
        roleSets.push([...roles]);
        Object.assign(row, { tris: Math.round(info.tris), size: [info.size.x, info.size.y, info.size.z].map((n) => +n.toFixed(2)), warnings });
      } catch (err) {
        row.error = err.message.replace(`${row.name}: `, ''); // the row names it
      }
      return row;
    });
    // footprint: against the widest variant, since a placement reserves cells for any of them
    for (const a of ASSETS) {
      const rows = assets.filter((_, i) => ITEMS[i].a === a);
      const sizes = rows.filter((r) => r.size).map((r) => [r.size[0], r.size[2]]);
      rows[0]?.warnings?.push(...lintFootprint(a, sizes));
    }
    let layout = null;
    let scene = 0;
    let overlaps = [];
    try {
      scene = sceneTris(new Map(assets.map((r) => [r.name, r.tris ?? 0])));
      const placed = placements().filter(({ a, v }) => a.kind !== 'tile' && !assets.find((r) => r.name === variantName(a, v)).error);
      overlaps = lintLayout(placed.map(({ a, v, cell, rot, y }) => ({ name: variantName(a, v), obj: make(a, v).obj, at: [cell[0], y, cell[1]], rot })));
    } catch (err) {
      layout = err.message;
    }
    const tris = assets.reduce((s, r) => s + (r.tris ?? 0), 0);
    return { detail, budget: budget.scene, scene, tris, assets, layout, overlaps, palette: lintPalette(style.palette, roleSets) };
  },
  /** What an engine needs besides the files: sizes, colliders, variants, the showcase layout. */
  meta: () => ({
    background: style.palette.background,
    assets: ASSETS.map(({ name, kind, footprint, base = 0, collider = true, variants = 1, sway = false, light = false }, i) => ({
      name, kind, footprint, base, collider, variants, sway, light: Boolean(light),
      shape: ASSETS[i].shape ?? 'box', dynamic: Boolean(ASSETS[i].dynamic),
      // walked along its length (z): a bridge, a pier; godot/playtest.gd walks it end to end. Not a
      // raised floor, which the player reaches by another asset (a deck on piles, up its steps)
      walkway: Array.isArray(collider) && collider.some((c) => c?.walk && lowest(c) < 0.05),
      // a floor with a ramp along x (platform()): stepped onto from the sides too
      platform: Array.isArray(collider) && collider.some((c) => c?.walk && c.rot?.[2]),
      // variants may differ (a house with a smoking chimney, one without): the files that do not move
      animation: Array.from({ length: variants }, (_, v) => make(ASSETS[i], v).clip).some(Boolean) ? 'idle-loop' : null,
      still: Array.from({ length: variants }, (_, v) => v).filter((v) => !make(ASSETS[i], v).clip).map((v) => variantName(ASSETS[i], v)),
    })),
    layout: placements().map(({ a, v, cell, rot, y }) => ({ file: variantName(a, v), cell, rot, y })),
  }),
  /**
   * The asset as a sprite for a 2D isometric game: an exact 2:1 view from +x +z (+x to the
   * bottom-right), transparent, `tile` px across a 1 m tile's diamond. The footprint's centre is on
   * the image's vertical centre line and its front corner on the bottom edge, so a game anchors it
   * there. outline: an ink colour round the silhouette, `line` px wide. turn: quarter turns, as in
   * layout (1 puts the front toward the bottom-right); by default the asset's own `turn`, else 0.
   * → PNG as base64.
   */
  sprite(fileName, { tile = 128, outline = null, line = 3, turn } = {}) {
    const item = ITEMS.find(({ a, v }) => variantName(a, v) === fileName);
    if (!item) throw new Error(`no asset ${fileName}`);
    turn ??= item.a.turn ?? 0;
    const { obj, error } = make(item.a, item.v);
    if (error) throw error;
    const scene = stage(3);
    scene.background = null;
    obj.rotation.y = (turn * Math.PI) / 2;
    scene.add(obj);
    // 2:1 pixel isometry: the camera 30° above the ground, 45° round
    const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 200);
    cam.position.set(1, Math.SQRT2 * Math.tan(Math.PI / 6), 1).normalize().multiplyScalar(50);
    cam.lookAt(0, 0, 0);
    cam.updateMatrixWorld();
    const seen = (x, y, z) => new THREE.Vector3(x, y, z).applyMatrix4(cam.matrixWorldInverse);
    const b = new THREE.Box3().setFromObject(obj, true);
    let half = 0;
    let top = 0;
    for (const x of [b.min.x, b.max.x]) for (const y of [b.min.y, b.max.y]) for (const z of [b.min.z, b.max.z]) {
      const p = seen(x, y, z);
      half = Math.max(half, Math.abs(p.x));
      top = Math.max(top, p.y);
    }
    const [fw, fd] = turn % 2 ? [...item.a.footprint].reverse() : item.a.footprint;
    const bottom = seen(fw / 2, 0, fd / 2).y;
    const ppm = tile / Math.SQRT2; // a 1 m tile's diagonal lies across the view
    const pad = outline ? line : 0;
    const w = 2 * (Math.ceil(half * ppm) + pad);
    const h = Math.ceil((top - bottom) * ppm) + pad;
    Object.assign(cam, { left: -w / 2 / ppm, right: w / 2 / ppm, top: bottom + h / ppm, bottom });
    cam.updateProjectionMatrix();
    const SUPER = 3; // drawn larger, then shrunk: smooth edges at any size
    const gl = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    gl.toneMapping = renderer.toneMapping;
    gl.shadowMap.enabled = true;
    gl.setPixelRatio(1);
    gl.setSize(w * SUPER, h * SUPER, false);
    gl.render(scene, cam);
    const paint = (from, fill) => {
      const c = Object.assign(document.createElement('canvas'), { width: w, height: h });
      const x = c.getContext('2d');
      x.drawImage(from, 0, 0, w, h);
      if (fill) Object.assign(x, { globalCompositeOperation: 'source-in', fillStyle: fill }).fillRect(0, 0, w, h);
      return c;
    };
    const body = paint(gl.domElement);
    gl.dispose();
    const out = Object.assign(document.createElement('canvas'), { width: w, height: h });
    const x = out.getContext('2d');
    if (outline) {
      const ink = paint(body, outline);
      for (let i = 0; i < 16; i++) x.drawImage(ink, Math.cos((i * Math.PI) / 8) * line, Math.sin((i * Math.PI) / 8) * line);
    }
    x.drawImage(body, 0, 0);
    return out.toDataURL('image/png').split(',')[1];
  },
  async glb(fileName, { parts = false } = {}) {
    const item = ITEMS.find(({ a, v }) => variantName(a, v) === fileName);
    if (!item) throw new Error(`no asset ${fileName}`);
    const asset = item.a;
    const { obj, info, clip, error } = make(asset, item.v);
    if (error) throw error;
    obj.traverse((m) => {
      if (!m.isMesh) return;
      // glTF has no flat-shading flag: bake the facets into the normals, one per face.
      if (style.flat) (m.geometry = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry.clone()).computeVertexNormals();
      else m.geometry = m.geometry.clone();
      // UVs only where a texture reads them (style.texture, style.wear), else left over from three's shapes. Morphing meshes (water, flames, grass) keep
      // theirs: without, Godot logs an error for each when it imports them
      if (!m.geometry.morphAttributes.position && !m.material.map) m.geometry.deleteAttribute('uv');
      // shades of the material's colour, 0…1: a byte each is plenty, floats were a fifth of the file
      const c = m.geometry.attributes.color;
      if (c) m.geometry.setAttribute('color', new THREE.BufferAttribute(Uint8Array.from(c.array, (v) => Math.round(Math.min(1, v) * 255)), 3, true));
    });
    const motion = mergeParts(obj, clip, parts);
    addCollider(asset, obj);
    // pushed about and knocked over in a game: a rigid body, its mass from its colliders
    obj.physicsMotion = asset.dynamic ? { type: 'dynamic', mass: massOf(asset, obj) } : undefined;
    const buf = await exporter.parseAsync(obj, { binary: true, trs: true, animations: motion ? [motion] : [] });
    // Re-import and count triangles: the file must carry the whole asset, its light and its motion.
    const back = await loader.parseAsync(buf, '');
    let lights = 0;
    back.scene.traverse((o) => o.isLight && lights++);
    let tris = 0;
    back.scene.traverse((m) => {
      if (m.isMesh) tris += (m.geometry.index ? m.geometry.index.count : m.geometry.attributes.position.count) / 3;
    });
    let bin = '';
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    const verified = Math.round(tris) === Math.round(info.tris) && lights === (asset.light ? 1 : 0) && back.animations.length === (clip ? 1 : 0);
    return { b64: btoa(bin), tris: Math.round(info.tris), verified };
  },
};
/**
 * The studio's instant edits: colours, contact shadows, light from above, colour variation
 * and shadow warmth change no shape, so they recolour what is built instead of building it again. Other knobs
 * need a reload. Takes the same edits as ?style=.
 */
window.restyle = (o) => {
  applyEdits(o, ['ao', 'gradient', 'vary', 'warmth']);
  for (const { obj } of made.values()) recolour(obj, style); // the scene's copies share these geometries
  repaint(style);
  for (const root of [...[...made.values()].map((m) => m.obj), ...(shown ? [shown] : [])])
    root.traverse((m) => {
      if (m.isMesh && m.material.name in style.palette) {
        if (!peels(m.material)) m.material.color.set(style.palette[m.material.name]);
        if (glows(m.material.name)) m.material.emissive?.set(style.palette[m.material.name]);
      }
      if (m.isPointLight) m.color.set(style.palette[glowOf(m.parent)]);
    });
  bg.set(style.palette.background);
  window.viewer?.setBackground(bg);
};
document.body.dataset.ready = '1';
