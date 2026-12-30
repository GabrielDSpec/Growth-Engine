// Procedural textures (style.texture): wood grain, shingles, stone, ground, plaster, brushed metal,
// drawn in the browser, tiling, as small JPEGs the .glb carries, so engines show them too. The map
// is a grey detail the material's colour tints; a normal map from the same heights gives relief.
// UVs come from unwrap(): a box projection in each part's own frame, so grain follows a log's length.
// Peeling paint (style.wear, on assets with wear: true) is at the end: two palette colours in one map.
import * as THREE from 'three';
import { createNoise4D } from 'simplex-noise';

export const KINDS = ['wood', 'end', 'shingle', 'stone', 'ground', 'plaster', 'metal'];
// what a role's name says it is made of, as src/surface.js does for roughness: stoneDark is stone
const BY_NAME = [
  ['end', /^(woodCut|cut|endGrain)(?![a-z])/],
  ['wood', /^(wood|log|plank|beam|timber|board|deck|crate|barrel|canoe|boat|oar|fence|post)(?![a-z])/],
  ['shingle', /^(roof|shingle)(?![a-z])/],
  ['stone', /^(stone|rock|boulder|scree|cobble|brick|bed|cliff|masonry)(?![a-z])/],
  ['ground', /^(grass|moss|dirt|sand|sawdust|path|soil|mud|earth|gravel)(?![a-z])/],
  ['plaster', /^(plaster|wall|stucco|adobe|clay)(?![a-z])/],
  ['metal', /^(metal|iron|steel|blade|gold|brass|bronze|copper)(?![a-z])/],
];
/** The kind of texture a role gets under style.texture ({ role: kind | false } over the name's), or null. */
export const kindOf = (role, texture) =>
  !texture || role === 'water' || role.startsWith('glow') ? null
    : texture[role] === false ? null : (texture[role] ?? BY_NAME.find(([, name]) => name.test(role))?.[0] ?? null);

const METRES = { wood: 1, end: 0.4, shingle: 1.2, stone: 0.8, ground: 1, plaster: 1.5, metal: 0.6 }; // metres one texture spans
const SIZE = 256;

// seeded (mulberry32), so a pack's textures are the same on every run
let seed = 0x9e3779b9;
const noise = createNoise4D(() => {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
});
/** Noise that tiles over u, v in 0…1: walked round two circles in 4D, fu and fv cycles across. */
const T = (u, v, fu, fv, o = 0) => {
  const [a, b] = [u * 2 * Math.PI, v * 2 * Math.PI];
  const [ru, rv] = [fu / (2 * Math.PI), fv / (2 * Math.PI)];
  return noise(Math.cos(a) * ru + o, Math.sin(a) * ru, Math.cos(b) * rv, Math.sin(b) * rv + o);
};
const fbm = (u, v, fu, fv) => 0.6 * T(u, v, fu, fv) + 0.3 * T(u, v, fu * 2, fv * 2, 3) + 0.1 * T(u, v, fu * 4, fv * 4, 7);
// heights 0…1; wood grain and metal brushing run along u
const HEIGHT = {
  wood: (u, v) => 0.6 + 0.2 * T(u, v, 2, 40) + 0.2 * fbm(u, v, 1, 10),
  end: (u, v) => 0.7 + 0.15 * T(u, v, 6, 6) + 0.15 * T(u, v, 40, 40, 5),
  shingle: (u, v) => {
    const rows = 8;
    const row = Math.floor(v * rows);
    const across = (u * 5 + (row % 2) / 2) % 1;
    const down = (v * rows) % 1; // 0 at a row's lower edge, in the shadow of the row above
    const face = 0.62 + 0.18 * T(u, row / rows, 3, rows) + 0.1 * T(u, v, 30, 30, 2);
    return face * (across < 0.04 ? 0.45 : 1) * (0.55 + 0.45 * Math.min(1, down * 5));
  },
  stone: (u, v) => (0.6 + 0.3 * fbm(u, v, 5, 5) + 0.1 * T(u, v, 48, 48, 4)) * (Math.abs(fbm(u, v, 3, 3)) < 0.03 ? 0.55 : 1),
  ground: (u, v) => 0.6 + 0.2 * fbm(u, v, 8, 8) + 0.2 * T(u, v, 64, 64, 6),
  plaster: (u, v) => 0.85 + 0.1 * fbm(u, v, 10, 10) + 0.05 * T(u, v, 80, 80, 8),
  metal: (u, v) => 0.8 + 0.12 * T(u, v, 2, 128) + 0.08 * fbm(u, v, 6, 6),
};

/** Fills a texture's canvas, pixel by pixel. */
function paint(t, pixel) {
  const { width, height } = t.image;
  const x = t.image.getContext('2d');
  const d = x.createImageData(width, height);
  for (let y = 0; y < height; y++) for (let i = 0; i < width; i++) d.data.set([...pixel(i, y), 255], (y * width + i) * 4);
  x.putImageData(d, 0, 0);
  t.needsUpdate = true;
}
function draw(size, pixel) {
  const t = new THREE.CanvasTexture(Object.assign(document.createElement('canvas'), { width: size, height: size }));
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.userData.mimeType = 'image/jpeg'; // GLTFExporter: a tenth of a PNG for noise like this
  paint(t, pixel);
  return t;
}
/** The normal map of heights h, size × size and tiling. */
function relief(size, h, strength) {
  const at = (x, y) => h[((y + size) % size) * size + ((x + size) % size)];
  return draw(size, (x, y) => {
    const [dx, dy] = [(at(x + 1, y) - at(x - 1, y)) * strength, (at(x, y + 1) - at(x, y - 1)) * strength];
    const l = Math.hypot(dx, dy, 1);
    return [(-dx / l) * 127.5 + 127.5, (dy / l) * 127.5 + 127.5, (1 / l) * 127.5 + 127.5];
  });
}

const made = new Map();
/** The kind's colour detail and normal map, drawn once per page. */
function maps(kind) {
  if (!made.has(kind)) {
    const h = new Float32Array(SIZE * SIZE);
    for (let y = 0; y < SIZE; y++) for (let x = 0; x < SIZE; x++) h[y * SIZE + x] = Math.min(1, Math.max(0, HEIGHT[kind](x / SIZE, y / SIZE)));
    const map = draw(SIZE, (x, y) => Array(3).fill(Math.round(255 * (0.5 + 0.5 * h[y * SIZE + x]))));
    map.colorSpace = THREE.SRGBColorSpace;
    const normalMap = relief(SIZE, h, 2.5);
    made.set(kind, { map, normalMap });
  }
  return made.get(kind);
}

/** What src/kit.js puts on a role's material: its maps (only the colour map on an unlit one), or nothing. */
export function textured(role, texture, unlit) {
  const kind = kindOf(role, texture);
  if (!kind) return {};
  const { map, normalMap } = maps(kind);
  return unlit ? { map } : { map, normalMap };
}

/**
 * UVs for every textured part of obj: each face projected along the axis of the part's own frame it
 * turns to most, in metres over the kind's span; of the other two axes u runs along the part's
 * longest side, so grain follows a log or a plank and shingle rows run along a roof board.
 * wear: the roles whose paint peels ({ role: role under it }), laid over the asset as a whole (peel()).
 */
export function unwrap(obj, texture, wear = {}, seed = 0) {
  obj.updateMatrixWorld(true);
  const toObj = obj.matrixWorld.clone().invert();
  const scale = new THREE.Vector3();
  const [a, b, c] = [0, 1, 2].map(() => new THREE.Vector3());
  const feet = {}; // where each peeling role starts: a house on piles peels from its sill, not from the sea
  const box = new THREE.Box3();
  obj.traverse((m) => {
    if (m.isMesh && wear[m.material.name]) feet[m.material.name] = Math.min(feet[m.material.name] ?? Infinity, box.setFromObject(m, true).min.y);
  });
  obj.traverse((m) => {
    if (m.isMesh && wear[m.material.name]) return void peel(m, seed, feet[m.material.name]);
    const kind = m.isMesh && m.material.map && kindOf(m.material.name, texture);
    if (!kind) return;
    toObj.clone().multiply(m.matrixWorld).decompose(a, new THREE.Quaternion(), scale);
    const g = (m.geometry = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry);
    g.computeBoundingBox();
    const size = g.boundingBox.getSize(new THREE.Vector3()).multiply(scale).toArray();
    const long = size.indexOf(Math.max(...size));
    const pos = g.attributes.position;
    const uv = new Float32Array(pos.count * 2);
    const k = scale.toArray().map((s) => s / METRES[kind]);
    for (let f = 0; f < pos.count; f += 3) {
      [a, b, c].forEach((v, j) => v.fromBufferAttribute(pos, f + j).multiply(scale));
      const n = b.clone().sub(a).cross(c.clone().sub(a)).toArray().map(Math.abs);
      const drop = n.indexOf(Math.max(...n));
      const [i, j] = [0, 1, 2].filter((x) => x !== drop);
      const [ua, va] = long === j || (long === drop && size[j] > size[i]) ? [j, i] : [i, j];
      for (let q = 0; q < 3; q++) uv.set([pos.getComponent(f + q, ua) * k[ua], pos.getComponent(f + q, va) * k[va]], (f + q) * 2);
    }
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  });
}

const PEEL = 512; // pixels across the peeling paint's maps
const SPAN = 2; // metres they cover, across the asset and up from the paint's foot
const step = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
let peeling = null;
/** Where the paint still holds (cover 0…1), the wood's grain and their relief: the same under any colours, drawn once per page. */
function flakes() {
  if (peeling) return peeling;
  const [cover, grain, h] = [0, 1, 2].map(() => new Float32Array(PEEL * PEEL));
  for (let y = 0; y < PEEL; y++) for (let x = 0; x < PEEL; x++) {
    const [u, v] = [x / PEEL, 1 - y / PEEL]; // a canvas's rows run down, v runs up
    const i = y * PEEL + x;
    grain[i] = 0.5 + 0.5 * (0.6 * T(u, v, 90, 4) + 0.4 * T(u, v, 30, 3, 3));
    const lift = 0.45 * T(u, v, 5, 3, 11) + 0.35 * T(u, v, 34, 7, 13) + 0.2 * T(u, v, 90, 20, 17) + 0.25 * (grain[i] - 0.5);
    // most is lost at the foot; none at the top edge, which everything above SPAN repeats
    const holds = 0.4 - 0.52 * (1 - step(0, 0.5, v)) + step(0.75, 0.95, v);
    cover[i] = 1 - step(holds, holds + 0.05, lift);
    h[i] = 0.55 * cover[i] + 0.25 * grain[i] * (1 - 0.7 * cover[i]);
  }
  return (peeling = { cover, grain, normalMap: relief(PEEL, h, 1.6) });
}

const worn = new Map(); // role → its map
const painted = new Map(); // role → the colours it is painted in
function paintWorn(map, role, { palette, wear }) {
  const colours = `${palette[role]} ${palette[wear[role]]}`;
  if (painted.get(role) === colours) return; // a slider sends many edits that leave it alone
  painted.set(role, colours);
  const { cover, grain } = flakes();
  const [coat, wood] = [palette[role], palette[wear[role]]].map((c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16)));
  paint(map, (x, y) => {
    const i = y * PEEL + x;
    const [c, g] = [cover[i], grain[i]];
    return [0, 1, 2].map((k) => c * coat[k] * (0.93 + 0.07 * g) + (1 - c) * wood[k] * (0.8 + 0.3 * g));
  });
}
/** What src/kit.js puts on a role that peels: both colours are in the map, so the material's own is white. */
export function peeled(role, style, unlit) {
  if (!worn.has(role)) {
    const map = draw(PEEL, () => [0, 0, 0]);
    map.colorSpace = THREE.SRGBColorSpace;
    paintWorn(map, role, style);
    worn.set(role, map);
  }
  return { color: 0xffffff, map: worn.get(role), ...(!unlit && { normalMap: flakes().normalMap }) };
}
/** Does this material peel? Its colour then lives in its map: see repaint(). */
export const peels = (material) => Boolean(material.map) && worn.get(material.name) === material.map;
/** Paints the peeling roles again in the style's colours, for the studio's instant edits. */
export function repaint(style) {
  for (const [role, map] of worn) paintWorn(map, role, style);
}

/** UVs over the whole asset, across it in u and up from the paint's foot in v; the seed shifts u, so variants differ. */
function peel(m, seed, foot) {
  const g = (m.geometry = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry);
  const pos = g.attributes.position;
  const uv = new Float32Array(pos.count * 2);
  const corners = [0, 1, 2].map(() => new THREE.Vector3());
  const [e, n] = [new THREE.Vector3(), new THREE.Vector3()];
  for (let f = 0; f < pos.count; f += 3) {
    const [a, b, c] = corners.map((p, j) => p.fromBufferAttribute(pos, f + j).applyMatrix4(m.matrixWorld));
    n.subVectors(b, a).cross(e.subVectors(c, a));
    const side = Math.abs(n.x) > Math.abs(n.z);
    corners.forEach((p, j) => uv.set([(side ? p.z + 0.7 : p.x) / SPAN + (seed % 97) / 97, Math.min(0.999, Math.max(0.001, (p.y - foot) / SPAN))], (f + j) * 2));
  }
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
}
