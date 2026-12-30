// Light baked into vertex colours, so it ships in the file (glTF COLOR_0, which every engine
// multiplies with the material's colour) instead of living only in the preview:
//   gradient  darker toward the base, lighter on top, the classic stylized-asset look;
//   vary      each part a slightly different shade of its palette colour, so no two planks match;
//   ao        ambient occlusion: creases, corners and the foot of the asset darken, found by casting
//             rays from every vertex at the asset's own parts (and the ground under it);
//   warmth    the hue those shadows lean to: cool (blue) below 0, warm (red) above.
import * as THREE from 'three';
import { acceleratedRaycast, computeBoundsTree } from 'three-mesh-bvh';
import { DEPTH, glows, random } from './kit.js';

THREE.Mesh.prototype.raycast = acceleratedRaycast;
THREE.BufferGeometry.prototype.computeBoundsTree = computeBoundsTree;

const REACH = 0.35; // metres: occluders farther than this do not darken
// 16 directions spread over the hemisphere around +y, denser toward the pole (cosine-weighted)
const DIRS = Array.from({ length: 16 }, (_, i) => {
  const r = Math.sqrt((i + 0.5) / 16);
  const a = i * 2.39996;
  return new THREE.Vector3(r * Math.cos(a), Math.sqrt(1 - r * r), r * Math.sin(a));
});
const UP = new THREE.Vector3(0, 1, 0);
const SUN = new THREE.Vector3(-1, 1.6, 0.8).normalize(); // toon: the preview's sun (stage() in src/main.js)
// toon: a part's outline is at most this share of its thinnest side, so a rope, a shingle or a plank
// keeps a fine line instead of a thick black sleeve (and overlapping thin boards do not stack into a band)
const THIN = 0.3;
const MIN_LINE = 0.001; // metres: thinner than this the hull would not show, so the part gets none
// Open water against the shallows, per channel: darker and cooler. Vertex colours only darken
// (glTF wants 0…1), so the palette's water is the shallow colour and this the deep one.
const DEEP = [0.45, 0.66, 0.8];
// How much less (−) or more (+) each channel darkens in a warm shadow; a cool one is the opposite.
const WARM = [-0.6, 0.1, 0.6];

// What the rays found, per geometry: kept so a new ao, gradient, vary or warmth recolours in a moment
// (recolour) without casting them again. A WeakMap, so it never ends up in the exported file.
const FOUND = new WeakMap();

/**
 * Cast the rays and colour the asset. ground: y of the ground the asset stands on (rays that
 * reach it are blocked), or null for tiles.
 */
export function shade(obj, style, seed, ground) {
  obj.updateMatrixWorld(true);
  const meshes = [];
  obj.traverse((m) => m.isMesh && meshes.push(m));
  // One search tree over every part, in world space: a ray asks it once, not once per part
  // (a house of planks and shingles has ~80 parts, and every vertex casts 16 rays).
  const parts = meshes.map((m) => {
    const g = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry;
    return g.attributes.position.clone().applyMatrix4(m.matrixWorld).array;
  });
  const all = new Float32Array(parts.reduce((s, a) => s + a.length, 0));
  parts.reduce((at, a) => (all.set(a, at), at + a.length), 0);
  const merged = new THREE.BufferGeometry();
  merged.setAttribute('position', new THREE.BufferAttribute(all, 3));
  merged.computeBoundsTree();
  const solid = new THREE.Mesh(merged, new THREE.MeshBasicMaterial()); // front faces, as the parts' own materials
  const box = new THREE.Box3().setFromObject(obj, true);
  const height = box.max.y - box.min.y || 1;
  const rand = random(seed);
  const ray = new THREE.Raycaster();
  ray.firstHitOnly = true;
  ray.far = REACH;
  const p = new THREE.Vector3();
  const n = new THREE.Vector3();
  const d = new THREE.Vector3();
  const q = new THREE.Quaternion();
  for (const m of meshes) {
    const depthAt = DEPTH.get(m.geometry);
    // toon: a colour per face, so the bands stay sharp instead of blending across each triangle
    if (style.toon && m.geometry.index) m.geometry = m.geometry.toNonIndexed();
    const { position, normal } = m.geometry.attributes;
    const nm = new THREE.Matrix3().getNormalMatrix(m.matrixWorld);
    const rands = [rand(), rand(), rand(), rand()]; // this part's shade under any vary
    const blocked = new Float32Array(position.count); // 0 open … 1 enclosed
    const low = new Float32Array(position.count); // 0 at the top of the asset … 1 at its base
    // water: 0 at a shore … 1 open water (plain water tiles are all open water)
    const deep = m.material.name === 'water' ? new Float32Array(position.count).fill(1) : null;
    // toon: how much each face turns to the sun, −1 … 1
    const facing = style.toon ? new Float32Array(position.count) : null;
    if (facing) {
      const [a, b, c] = [0, 1, 2].map(() => new THREE.Vector3());
      for (let f = 0; f < position.count; f += 3) {
        [a, b, c].forEach((v, j) => v.fromBufferAttribute(position, f + j).applyMatrix4(m.matrixWorld));
        facing.fill(b.sub(a).cross(c.sub(a)).normalize().dot(SUN), f, f + 3);
      }
    }
    if (deep && depthAt) for (let i = 0; i < position.count; i++) deep[i] = depthAt(p.fromBufferAttribute(position, i));
    for (let i = 0; i < position.count; i++) {
      p.fromBufferAttribute(position, i).applyMatrix4(m.matrixWorld);
      n.fromBufferAttribute(normal, i).applyMatrix3(nm).normalize();
      q.setFromUnitVectors(UP, n);
      let hits = 0;
      for (const dir of DIRS) {
        d.copy(dir).applyQuaternion(q);
        const toGround = ground !== null && d.y < 0 ? (p.y - ground) / -d.y : Infinity;
        if (toGround < REACH) hits += 0.5; // the ground is the engine's: hint at contact, do not blacken
        else {
          ray.set(p.clone().addScaledVector(n, 0.003), d);
          if (ray.intersectObject(solid, false).length) hits++;
        }
      }
      blocked[i] = hits / DIRS.length;
      low[i] = 1 - (p.y - box.min.y) / height;
    }
    FOUND.set(m.geometry, { rands, blocked, low, deep, facing });
  }
  recolour(obj, style);
}

/** Colour every shaded part of obj for the style's ao, gradient, vary and warmth: no rays, a moment. */
export function recolour(obj, { ao, gradient, vary, warmth = 0, toon }) {
  obj.traverse((m) => {
    const found = m.isMesh && FOUND.get(m.geometry);
    if (!found) return;
    const { rands, blocked, low, deep, facing } = found;
    const smooth = (i) => (1 - gradient * low[i]) * (1 - ao * blocked[i]);
    // toon: the face in light or in shadow, times three steps of its mean ao and gradient
    const banded = (i) => {
      if (glows(m.material.name)) return 1;
      const f = i - (i % 3);
      const s = (smooth(f) + smooth(f + 1) + smooth(f + 2)) / 3;
      return (facing[f] > 0.2 ? 1 : toon.shadow) * (s > 0.72 ? 1 : s > 0.45 ? 0.82 : 0.66);
    };
    const at = toon && facing ? banded : smooth;
    // only ever darker: glTF wants colours in 0…1
    const light = 1 - vary * rands[0];
    const tint = [1, 2, 3].map((r) => light * (1 - vary * 0.3 * rands[r]));
    let attr = m.geometry.attributes.color;
    if (!attr || attr.count !== blocked.length) m.geometry.setAttribute('color', (attr = new THREE.BufferAttribute(new Float32Array(blocked.length * 3), 3)));
    for (let i = 0; i < blocked.length; i++) {
      const shadeAt = at(i);
      for (let c = 0; c < 3; c++) attr.array[i * 3 + c] = tint[c] * shadeAt ** (1 + warmth * WARM[c]) * (deep ? 1 + (DEEP[c] - 1) * deep[i] : 1);
    }
    attr.needsUpdate = true;
    m.material.vertexColors = true;
  });
}

/**
 * Toon ink outline as geometry, so every engine draws it: an inverted hull, a copy of each part
 * pushed out by `line` metres (at most THIN of the part's thinnest side) along normals welded across
 * its seams, its faces turned inside out so only the rim beyond the part shows. A child of its part: it moves, bobs and is skinned with it.
 * Morphing parts (water, flames, grass) get none: a still hull would not follow them.
 * clip: the asset's animation, whose scale tracks (smoke puffs) the hull follows.
 * → the triangles added.
 */
export function outline(obj, { ink, line }, clip = null) {
  const mat = new THREE.MeshBasicMaterial({ name: 'outline', color: ink });
  obj.updateMatrixWorld(true);
  const toObj = obj.matrixWorld.clone().invert();
  const meshes = [];
  obj.traverse((m) => m.isMesh && !m.geometry.morphAttributes.position && meshes.push(m));
  // parts the animation swells and shrinks: built at one moment's scale (a puff at ~0), so the line
  // is set at their full size and swells with them, not divided by that moment's scale
  const swelling = new Set(clip?.tracks.filter((t) => t.name.endsWith('.scale')).map((t) => t.name.slice(0, -'.scale'.length)));
  const scale = new THREE.Vector3();
  const [a, b, c] = [0, 1, 2].map(() => new THREE.Vector3());
  let tris = 0;
  for (const m of meshes) {
    // shortcut: pushed in the part's own frame, divided by its scale; a part scaled unevenly and turned gets a slightly uneven line
    toObj.clone().multiply(swelling.has(m.name) ? m.parent.matrixWorld : m.matrixWorld).decompose(a, new THREE.Quaternion(), scale);
    // shortcut: thinnest side of the part's own box, so a thin part built at a slant (a fused, diagonal rod) keeps the full line
    m.geometry.computeBoundingBox();
    const sides = m.geometry.boundingBox.getSize(b).multiply(scale);
    const width = Math.min(line, THIN * Math.min(sides.x, sides.y, sides.z));
    if (width < MIN_LINE) continue; // a flat sheet (a flag, a sail): its hull would only cover it
    const g = m.geometry.index ? m.geometry.toNonIndexed() : m.geometry.clone();
    for (const k of ['color', 'uv', 'normal']) g.deleteAttribute(k);
    const pos = g.attributes.position;
    const key = (i) => `${Math.round(pos.getX(i) * 1e4)},${Math.round(pos.getY(i) * 1e4)},${Math.round(pos.getZ(i) * 1e4)}`;
    const welded = new Map();
    for (let f = 0; f < pos.count; f += 3) {
      [a, b, c].forEach((v, j) => v.fromBufferAttribute(pos, f + j));
      const n = b.sub(a).cross(c.sub(a)); // area-weighted
      for (let j = 0; j < 3; j++) (welded.get(key(f + j)) ?? welded.set(key(f + j), new THREE.Vector3()).get(key(f + j))).add(n);
    }
    const shifts = Array.from({ length: pos.count }, (_, i) => welded.get(key(i)).clone().normalize().multiplyScalar(width).divide(scale));
    for (let i = 0; i < pos.count; i++) pos.setXYZ(i, pos.getX(i) + shifts[i].x, pos.getY(i) + shifts[i].y, pos.getZ(i) + shifts[i].z);
    // inside out: swap each face's 2nd and 3rd corners (a mirrored part's node flips both alike)
    for (const attr of Object.values(g.attributes))
      for (let f = 0; f < attr.count; f += 3)
        for (let k = 0; k < attr.itemSize; k++) {
          const t = attr.getComponent(f + 1, k);
          attr.setComponent(f + 1, k, attr.getComponent(f + 2, k));
          attr.setComponent(f + 2, k, t);
        }
    g.computeVertexNormals();
    const hull = new THREE.Mesh(g, mat);
    if (m.userData.skin) hull.userData.skin = m.userData.skin; // k.figure's own weights: see src/rig.js
    m.add(hull);
    tris += pos.count / 3;
  }
  return tris;
}
