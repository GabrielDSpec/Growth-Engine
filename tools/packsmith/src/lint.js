// Warnings for what the engine rules in check.js let through but a look at the sheet would catch:
// parts that float, parts nobody can see, a footprint far bigger than the asset, colours that
// do not tell two roles apart. Warnings, not errors: the agent decides, but without needing eyes.
import * as THREE from 'three';
import { acceleratedRaycast, computeBoundsTree } from 'three-mesh-bvh';
import { toSolid } from './kit.js';

THREE.Mesh.prototype.raycast = acceleratedRaycast;
THREE.BufferGeometry.prototype.computeBoundsTree = computeBoundsTree;

const TOUCH = 0.02; // metres: surfaces (boxes, for open sheets) closer than this count as touching
// 6 axes and 8 diagonals: a part with no vertex that sees out along any of them is buried
const DIRS = [-1, 0, 1].flatMap((x) => [-1, 0, 1].flatMap((y) => [-1, 0, 1].map((z) => new THREE.Vector3(x, y, z))))
  .filter((v) => v.lengthSq() === 1 || v.lengthSq() === 3)
  .map((v) => v.normalize());
const SAMPLES = 32;
const LEGS = [0.15, 0.5]; // metres above the base: where a player walking by meets an asset (cut a hair lower: a 0.5 m collider counts)
const REACH = 0.1; // metres a part may stick out past a collider set by hand
// a part this many triangles or more, at this many per square metre of its surface, is a small
// bit spending like a big one (a smooth style's rounded box: ~200/m², a fused rock ~450/m²)
const DENSE = { tris: 100, perArea: 3000 };
// placed assets run into each other when one has this share of its volume inside the other: a
// post set 5 cm into a wall's end is a joint, a tree half inside a house is not
const OVERLAP = 0.2;

const where = (m) => {
  const c = new THREE.Box3().setFromObject(m, true).getCenter(new THREE.Vector3());
  return `'${m.material.name}' part at [${c.toArray().map((v) => v.toFixed(2)).join(', ')}]`;
};

/** Warnings for one built asset (already rested on its base). */
export function lint(asset, obj) {
  obj.updateMatrixWorld(true);
  const meshes = [];
  obj.traverse((m) => m.isMesh && meshes.push(m));
  const boxes = meshes.map((m) => new THREE.Box3().setFromObject(m, true));
  const out = [];

  // Floating: pieces not connected to one that stands on the base. Each closed part is split into
  // its separate pieces (a fused lump that came apart, a carve that cut a part in two) and pieces
  // touch when their surfaces come within TOUCH; open parts (sheets) fall back to their boxes.
  // Not for tiles: a water surface above its bed is meant to float.
  const base = asset.base ?? 0;
  const pieces = meshes.flatMap((m, i) => {
    let solid = null;
    try {
      solid = toSolid(m, m.matrixWorld);
    } catch {
      return [{ i, box: boxes[i] }];
    }
    const parts = solid.decompose();
    solid.delete();
    return parts.map((p) => {
      const { min, max } = p.boundingBox();
      return { i, name: m.material.name, solid: p, box: new THREE.Box3(new THREE.Vector3(...min), new THREE.Vector3(...max)), split: parts.length > 1 };
    });
  });
  // smoke (k.smoke) is meant to float
  const grounded = pieces.map((p) => asset.kind === 'tile' || p.box.min.y <= base + 0.03 || meshes[p.i].userData.rise);
  const grown = pieces.map((p) => p.box.clone().expandByScalar(TOUCH));
  const touch = (a, b) => grown[a].intersectsBox(grown[b]) && (!pieces[a].solid || !pieces[b].solid || pieces[a].solid.minGap(pieces[b].solid, TOUCH) < TOUCH);
  for (let changed = true; changed; ) {
    changed = false;
    for (let a = 0; a < pieces.length; a++) {
      if (grounded[a]) continue;
      if (pieces.some((_, b) => grounded[b] && touch(a, b))) changed = grounded[a] = true;
    }
  }
  pieces.forEach((p, a) => {
    if (grounded[a]) return;
    const c = p.box.getCenter(new THREE.Vector3()).toArray().map((v) => v.toFixed(2)).join(', ');
    out.push(`floats: '${meshes[p.i].material.name}' ${p.split ? 'piece (the part came apart)' : 'part'} at [${c}] touches nothing that reaches the ground`);
  });
  out.push(...lintCollider(asset, pieces));
  for (const p of pieces) p.solid?.delete();
  const standing = meshes.map((_, i) => pieces.some((p, a) => p.i === i && grounded[a]));

  // Hidden: no sampled vertex can see out past the other parts in any direction.
  for (const m of meshes) m.geometry.computeBoundsTree();
  // from inside a solid a ray meets only back faces, which a front-side material lets through
  const sides = new Map(meshes.map((m) => [m.material, m.material.side]));
  for (const mat of sides.keys()) mat.side = THREE.DoubleSide;
  const ray = new THREE.Raycaster();
  ray.firstHitOnly = true;
  const p = new THREE.Vector3();
  meshes.forEach((m, i) => {
    if (!standing[i] || m.userData.rise) return; // already reported; smoke starts each puff tiny
    const others = meshes.filter((_, j) => j !== i && boxes[j].clone().expandByScalar(TOUCH).intersectsBox(boxes[i]));
    if (!others.length) return;
    // triangle centres and corners: a plank's corners may sit inside the beams it rests on, a
    // mark's faces inside the trunk with only its corners showing
    const pos = m.geometry.attributes.position;
    const idx = m.geometry.index;
    const at = (i) => (idx ? idx.getX(i) : i);
    const count = (idx ? idx.count : pos.count) / 3;
    const step = Math.max(1, Math.floor(count / SAMPLES));
    const points = [];
    for (let t = 0; t < count; t += step) {
      const tri = [0, 1, 2].map((c) => new THREE.Vector3().fromBufferAttribute(pos, at(t * 3 + c)).applyMatrix4(m.matrixWorld));
      points.push(tri[0].clone().add(tri[1]).add(tri[2]).divideScalar(3), tri[0]);
    }
    for (const point of points)
      for (const d of DIRS) {
        ray.set(p.copy(point).addScaledVector(d, 1e-3), d);
        if (!ray.intersectObjects(others, false).length) return; // sees out: visible
      }
    out.push(`hidden: ${where(m)} is buried inside other parts (${tris(m)} triangles nobody sees)`);
  });
  for (const m of meshes) delete m.geometry.boundsTree;

  // Dense: small parts with the triangles of big ones, which a level then repeats; one line per role.
  const dense = new Map();
  for (const m of meshes) {
    const n = tris(m);
    if (n < DENSE.tris) continue;
    const area = surface(m);
    if (n / area <= DENSE.perArea) continue;
    const d = dense.get(m.material.name) ?? { parts: 0, n: 0, area: 0, m };
    dense.set(m.material.name, { ...d, parts: d.parts + 1, n: d.n + n, area: d.area + area });
  }
  for (const [name, { parts, n, area, m }] of dense)
    out.push(`dense: ${parts > 1 ? `${parts} '${name}' parts (one at ${where(m).split(' at ')[1]})` : where(m)} spend${parts > 1 ? '' : 's'} ${n} triangles on ${(area * 1e4).toFixed(0)} cm² of surface: fewer sides (o.sides), o.detail on a blob, sharp: true, or a coarser fuse edge`);
  for (const [mat, side] of sides) mat.side = side;
  return out;
}

/** Collider boxes set by hand that a part, at leg height, sticks out of: walked into, with air bumped into beside it. */
function lintCollider(asset, pieces) {
  if (!Array.isArray(asset.collider) || asset.kind === 'tile') return [];
  const base = asset.base ?? 0;
  const list = (typeof asset.collider[0] === 'object' ? asset.collider : [{ size: asset.collider, at: [0, base + asset.collider[1] / 2, 0], shape: asset.shape }])
    .filter((b) => b.shape !== 'hull'); // a hull wraps the parts: nothing sticks out
  // Manifold slices across z: turn y up to z
  const up = (s) => s.rotate([90, 0, 0]);
  // decks from walkway() and platform() approximate on purpose: ramps over flat planks, posts through the deck
  if (list.some((b) => b.walk)) return [];
  if (!list.length) return [];
  const shells = list.map(({ size, at = [0, 0, 0], rot = [0, 0, 0], shape = 'box' }) => {
    // the shape as exported (src/main.js OmiPhysics): round ones upright, as wide as the box's wider side
    const [w, h, d] = size;
    const r = Math.max(w, d) / 2;
    const m = new THREE.Mesh(
      shape === 'sphere' ? new THREE.SphereGeometry(Math.max(w, h, d) / 2, 16, 8)
        : shape === 'cylinder' ? new THREE.CylinderGeometry(r, r, h, 16)
        : shape === 'capsule' ? new THREE.CapsuleGeometry(r, Math.max(0.001, h - 2 * r), 4, 16)
        : new THREE.BoxGeometry(w, h, d),
    );
    m.position.set(...at);
    m.rotation.set(...rot);
    const s = toSolid(m);
    const u = up(s);
    s.delete();
    return u;
  });
  const parts = pieces.filter((p) => p.solid).map((p) => ({ i: p.i, name: p.name, solid: up(p.solid) }));
  const out = new Set();
  for (const h of LEGS) {
    let wall = null;
    for (const s of shells) {
      const c = s.slice(base + h - 1e-3);
      if (!wall) wall = c;
      else {
        const n = wall.add(c);
        wall.delete();
        c.delete();
        wall = n;
      }
    }
    const room = wall.offset(REACH, 'Square');
    for (const p of parts) {
      const c = p.solid.slice(base + h - 1e-3);
      const past = c.subtract(room);
      if (past.area() > 1e-4) out.add(p.name);
      c.delete();
      past.delete();
    }
    wall.delete();
    room.delete();
  }
  for (const s of [...shells, ...parts.map((p) => p.solid)]) s.delete();
  return [...out].map((name) => `collider: a '${name}' part sticks out more than ${REACH} m past the collider at leg height (${LEGS.join('–')} m up): the player walks into it, and bumps into air beside it`);
}

/** Grid cells an asset reserves but none of its variants fills. sizes: [x, z] per variant. */
export function lintFootprint(asset, sizes) {
  if (asset.kind === 'tile' || !sizes.length) return [];
  const [fw, fd] = asset.footprint;
  const x = Math.max(...sizes.map((s) => s[0]));
  const z = Math.max(...sizes.map((s) => s[1]));
  return x < fw * 0.6 && z < fd * 0.6 ? [`footprint: ${x.toFixed(2)}×${z.toFixed(2)} m at most fills little of its ${fw}×${fd} footprint: shrink the footprint`] : [];
}

/** A mesh's surface in m², in the world frame. */
function surface(m) {
  const pos = m.geometry.attributes.position;
  const idx = m.geometry.index;
  const at = (i) => new THREE.Vector3().fromBufferAttribute(pos, idx ? idx.getX(i) : i).applyMatrix4(m.matrixWorld);
  let area = 0;
  for (let t = 0; t < (idx ? idx.count : pos.count); t += 3) {
    const [a, b, c] = [at(t), at(t + 1), at(t + 2)];
    area += b.sub(a).cross(c.sub(a)).length() / 2;
  }
  return area;
}

/**
 * Placed assets that run into each other in the layout: a tree inside a house, a crown through a
 * roof. placed: [{ name, obj (built, at the origin), at: [x, y, z], rot }], tiles left out.
 */
export function lintLayout(placed) {
  const shapes = new Map(); // variant name → its closed parts as one solid, in its own frame
  const shape = (name, obj) => {
    if (shapes.has(name)) return shapes.get(name);
    obj.updateMatrixWorld(true);
    const parts = [];
    obj.traverse((m) => {
      if (!m.isMesh) return;
      try {
        parts.push(toSolid(m, m.matrixWorld));
      } catch {} // open sheets (water) have no inside
    });
    const one = parts.length ? parts.slice(1).reduce((acc, p) => { const n = acc.add(p); acc.delete(); return n; }, parts[0].translate([0, 0, 0])) : null;
    for (const p of parts) p.delete();
    shapes.set(name, one);
    return one;
  };
  const solids = placed.map(({ name, obj, at, rot }) => {
    const s = shape(name, obj);
    if (!s) return null;
    const m = new THREE.Matrix4().compose(new THREE.Vector3(...at), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), rot), new THREE.Vector3(1, 1, 1));
    const w = s.transform(m.elements);
    const { min, max } = w.boundingBox();
    return { w, box: new THREE.Box3(new THREE.Vector3(...min), new THREE.Vector3(...max)) };
  });
  const out = [];
  const cell = ({ at }) => `[${at[0]}, ${at[2]}]`;
  for (let i = 0; i < placed.length; i++)
    for (let j = i + 1; j < placed.length; j++) {
      const [a, b] = [solids[i], solids[j]];
      if (!a || !b || !a.box.intersectsBox(b.box)) continue;
      const both = a.w.intersect(b.w);
      const share = both.volume() / Math.min(a.w.volume(), b.w.volume());
      both.delete();
      if (share > OVERLAP) out.push(`layout: '${placed[i].name}' at ${cell(placed[i])} and '${placed[j].name}' at ${cell(placed[j])} run into each other (${Math.round(share * 100)}% of the smaller inside the other)`);
    }
  for (const s of solids) s?.w.delete();
  for (const s of shapes.values()) s?.delete();
  return out;
}

const tris = (m) => (m.geometry.index ? m.geometry.index.count : m.geometry.attributes.position.count) / 3;

/** Roles used together in one asset (roleSets: one list per asset) whose colours are too close to tell apart. */
export function lintPalette(palette, roleSets) {
  const out = [];
  const together = (a, b) => roleSets.some((set) => set.includes(a) && set.includes(b));
  const used = [...new Set(roleSets.flat())].filter((r) => r in palette).sort();
  for (let i = 0; i < used.length; i++)
    for (let j = i + 1; j < used.length; j++) {
      if (!together(used[i], used[j])) continue;
      // the hex as written (sRGB): THREE.Color is linear, which squeezes dark colours together
      const [a, b] = [palette[used[i]], palette[used[j]]].map((h) => [1, 3, 5].map((n) => parseInt(h.slice(n, n + 2), 16)));
      if (Math.max(...a.map((v, c) => Math.abs(v - b[c]))) < 12)
        out.push(`palette: '${used[i]}' and '${used[j]}' are nearly the same colour (${palette[used[i]]}, ${palette[used[j]]}): parts in them will not read apart`);
    }
  return out;
}
