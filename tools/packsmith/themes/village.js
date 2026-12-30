// Theme: village. A riverside village: timber-framed houses, a watchtower, a walled gate over the
// road, a bridge, a well. Each asset is a function of the style kit only (no fixed colours).
// Conventions an engine needs: metres, 1 m grid, origin at the centre of the footprint, base at
// y = 0 (tiles: top at y = 0, nothing past ±0.5 so neighbours meet without seams).
import * as THREE from 'three';
import { shoreAt, walkway } from '../src/kit.js';

/** A group at a place, turned about y: what is built in it faces +z, wherever that ends up. */
const group = (parent, at = [0, 0, 0], turn = 0) => {
  const g = new THREE.Group();
  g.position.set(...at);
  g.rotation.y = turn;
  parent?.add(g);
  return g;
};
const ALONG_Z = [Math.PI / 2, 0, 0]; // a cylinder turned to run toward +z
/** A sharp board or beam on its base centre: thin parts need no rounding. */
const board = (k, g, w, h, d, role, at, rot = [0, 0, 0]) => k.box(w, h, d, role, { at, rot, sharp: true, parent: g });

/**
 * A window on a wall face (a group whose z = 0 is the wall's surface): sill at y, glazing bars, a
 * frame, and shutters if there is room. Returns the cutter for its recess, for k.carve.
 */
function windowOn(k, face, x, y, { w = 0.24, h = 0.28, shutters = false, flowers = false } = {}) {
  const f = 0.03;
  board(k, face, w, h, 0.02, 'glow', [x, y, -0.05]);
  board(k, face, 0.016, h, 0.03, 'wood', [x, y, -0.03]);
  board(k, face, w, 0.016, 0.03, 'wood', [x, y + h * 0.5, -0.03]);
  for (const s of [-1, 1]) board(k, face, f, h, 0.05, 'wood', [x + s * (w + f) / 2, y, 0.005]);
  board(k, face, w + 2 * f, f, 0.05, 'wood', [x, y + h, 0.005]);
  board(k, face, w + 0.1, 0.035, 0.1, 'wood', [x, y - 0.035, 0.02]);
  if (shutters) for (const s of [-1, 1]) board(k, face, w * 0.5, h + 0.03, 0.025, 'accent', [x + s * (w * 0.78 + f), y - 0.01, 0.022], [0, s * -0.12, 0]);
  if (flowers) {
    board(k, face, w + 0.06, 0.07, 0.09, 'woodDark', [x, y - 0.1, 0.065]);
    for (const i of [-1, 0, 1]) k.blob(0.055, i ? 'foliage' : 'foliageDark', { at: [x + i * w * 0.36, y - 0.02, 0.07], detail: 0, parent: face });
    for (const i of [-1, 1]) k.blob(0.03, 'accent', { at: [x + i * w * 0.2, y + 0.025, 0.1], detail: 0, parent: face });
  }
  return k.box(w, h, 0.12, 'plaster', { at: [x, y, 0], sharp: true, parent: face });
}

/** A boarded door on a wall face, its frame, hinges and step. Returns the cutter for its recess. */
function doorOn(k, face, x, y, { w = 0.3, h = 0.58, step = true } = {}) {
  for (const i of [-1, 0, 1]) board(k, face, w / 3 - 0.008, h, 0.03, 'wood', [x + (i * w) / 3, y, -0.035]);
  for (const v of [0.18, 0.72]) board(k, face, w * 0.8, 0.03, 0.02, 'metal', [x - w * 0.08, y + h * v, -0.015]);
  k.blob(0.02, 'metal', { at: [x + w * 0.36, y + h * 0.48, -0.01], detail: 0, parent: face });
  for (const s of [-1, 1]) board(k, face, 0.045, h, 0.07, 'woodDark', [x + s * (w / 2 + 0.022), y, 0.01]);
  board(k, face, w + 0.14, 0.06, 0.09, 'woodDark', [x, y + h, 0.015]);
  if (step) board(k, face, w + 0.12, y * 0.55, 0.16, 'stone', [x, 0, 0.12]);
  return k.box(w, h, 0.12, 'plaster', { at: [x, y, 0], sharp: true, parent: face });
}

/** Timbers on a wall face w wide, from y up h: posts, rails, and a brace in each corner. */
function timbers(k, face, w, y, h, braces = true) {
  const t = k.chunk(0.055);
  for (const s of [-1, 1]) {
    board(k, face, t, h, 0.05, 'woodDark', [s * (w / 2 - t / 2 + 0.012), y, 0]);
    if (braces) board(k, face, t * 0.7, 0.38, 0.03, 'woodDark', [s * (w / 2 - t * 0.8), y + h - t - 0.3, 0.002], [0, 0, s * 0.62]);
  }
  for (const v of [y, y + h - t]) board(k, face, w, t, 0.045, 'woodDark', [0, v, 0]);
}

/** k.shingles in tiles, with the half tiles its offset rows leave out at the two ends. */
function tiled(k, slope, w, l, { row = 0.23, tile = 0.48, y = 0 } = {}) {
  k.shingles(w, l, 'roof', { row, tile, at: [0, y, 0], parent: slope });
  const n = Math.max(1, Math.round(l / row));
  const half = w / Math.max(1, Math.round(w / tile)) / 2;
  const t = k.chunk(0.025);
  for (let i = 1; i < n; i += 2) for (const e of [-1, 1])
    board(k, slope, half - 0.012, t, (l / n) * 1.25, 'roof', [e * (w - half) / 2, y + t * 0.6, (l / n) * (i + 0.5)], [-0.1, 0, 0]);
}

/**
 * A gable roof, ridge along z: the plastered gables with their timbers, a slab, tiles and
 * bargeboards on each slope, a ridge. half: half the walls' width; depth: their depth.
 */
function gableRoof(k, g, { half, eave, depth, over = 0.14 }) {
  const pitch = k.style.roofPitch;
  const rise = half * pitch;
  const long = depth + 2 * over;
  const run = (half + over) * Math.hypot(1, pitch);
  k.extrude([[-half, 0], [half, 0], [0, rise]], depth, 'plaster', { at: [0, eave, 0], parent: g });
  for (const turn of [0, Math.PI]) {
    const face = group(g, [Math.sin(turn) * depth / 2, eave, Math.cos(turn) * depth / 2], turn);
    for (const x of [-0.3, 0.3]) board(k, face, k.chunk(0.05), rise * 0.46, 0.04, 'woodDark', [x * half, 0, 0]);
    board(k, face, half * 1.06, k.chunk(0.05), 0.045, 'woodDark', [0, rise * 0.46, 0]);
  }
  for (const s of [1, -1]) {
    const slope = group(group(g, [0, eave + rise, 0], (s * Math.PI) / 2));
    slope.rotation.x = Math.atan(pitch);
    board(k, slope, long, 0.045, run + 0.05, 'roof', [0, 0, run / 2 + 0.025]);
    tiled(k, slope, long, run + 0.02, { y: 0.045 });
    for (const e of [-1, 1]) board(k, slope, 0.04, 0.12, run + 0.03, 'woodDark', [e * (long / 2 + 0.012), -0.05, run / 2]);
  }
  k.cyl(0.055, 0.055, long + 0.05, 'roof', { at: [0, eave + rise + 0.05, -long / 2 - 0.025], rot: ALONG_Z, sides: 6, parent: g });
  return rise;
}

/** A square chimney from y up to top, capped. Returns its mouth, for the smoke. */
function chimney(k, g, x, z, y, top) {
  const w = 0.22;
  board(k, g, w, top - y, w, 'stoneDark', [x, y, z]);
  for (let i = 0; i < 3; i++) { // a few stones standing proud
    const a = (Math.floor(k.rand() * 4) * Math.PI) / 2;
    board(k, group(g, [x + Math.sin(a) * w / 2, 0, z + Math.cos(a) * w / 2], a), 0.1, 0.07, 0.025, 'stone', [(k.rand() - 0.5) * 0.1, top - 0.1 - i * 0.08, 0]);
  }
  k.box(w + 0.08, 0.06, w + 0.08, 'stone', { at: [x, top, z], sharp: true, parent: g });
  k.cyl(0.05, 0.06, 0.1, 'roof', { at: [x, top + 0.06, z], sides: 8, parent: g });
  return [x, top + 0.16, z];
}

/** How far out of a leafy clump (a share of its radius) flowers and berries sit: a low-poly fuse is smaller than its spheres. */
const outward = (k) => Math.min(1, 0.44 + 0.047 * k.style.facets);

export const ASSETS = [
  { name: 'tile-grass', kind: 'tile', variants: 3, footprint: [1, 1], build(k) {
    const g = group();
    k.slab(g, 'grass');
    for (let i = 0; i < 4; i++) k.tuft(i % 2 ? 'foliage' : 'foliageDark', { at: [k.inside(), 0, k.inside()], h: 0.1 + k.rand() * 0.06, parent: g });
    // the first plain, the others with daisies or a stone: a meadow of flowers everywhere reads as noise
    if (k.variant === 1) for (let i = 0; i < 5; i++) {
      const [x, z] = [k.inside(0.36), k.inside(0.36)];
      k.cyl(0.006, 0.006, 0.06, 'foliageDark', { at: [x, 0, z], sides: 3, parent: g });
      k.cyl(0.026, 0.018, 0.016, i % 3 ? 'plaster' : 'accent', { at: [x, 0.06, z], sides: 5, parent: g });
    }
    if (k.variant === 2) k.blob(0.07, 'stone', { at: [k.inside(0.3), 0, k.inside(0.3)], scale: [1.2, 0.5, 1], detail: 0, parent: g });
    return g;
  } },
  { name: 'tile-path', kind: 'tile', variants: 3, footprint: [1, 1], build(k) {
    const g = group();
    k.slab(g, 'dirt');
    // worn flagstones trodden into the dirt, one per quarter so they never pile up, and pebbles
    for (const [qx, qz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      if (k.rand() < 0.2) continue;
      const r = 0.11 + k.rand() * 0.06;
      const points = Array.from({ length: 7 }, (_, i) => {
        const a = (i / 7) * Math.PI * 2;
        const d = r * (0.8 + 0.35 * k.rand());
        return [Math.cos(a) * d * 1.15, Math.sin(a) * d];
      });
      k.extrude(points, 0.03, k.rand() < 0.3 ? 'stoneDark' : 'stone', { hull: true, at: [qx * 0.24 + k.inside(0.05), 0, qz * 0.24 + k.inside(0.05)], rot: [-Math.PI / 2, 0, 0], parent: g });
    }
    for (let i = 0; i < 5; i++) k.blob(0.025 + k.rand() * 0.02, 'stoneDark', { at: [k.inside(0.44), 0.004, k.inside(0.44)], scale: [1, 0.6, 1], detail: 0, parent: g });
    return g;
  } },
  { name: 'tile-water', kind: 'tile', variants: 3, footprint: [1, 1], build(k) {
    const g = group();
    k.shore(g, 'open', { bed: 'dirt', water: 'water', flow: true }); // the river runs along z
    return g;
  } },
  // the river's banks, named looking downstream, the water on both running the same way
  ...['left', 'right'].map((bank) => ({
    name: `tile-river-${bank}`, kind: 'tile', variants: 3, footprint: [1, 1], build(k) {
      const g = group();
      k.shore(g, 'edge', { land: 'grass', bed: 'dirt', water: 'water', flow: bank });
      return g;
    },
  })),
  // still water's shore tiles: pick and turn them with shoreAt(isWater, x, z) in the layout
  ...['edge', 'outer', 'inner'].map((shape) => ({
    name: shape === 'edge' ? 'tile-shore' : `tile-shore-${shape}`, kind: 'tile', footprint: [1, 1],
    build(k) {
      const g = group();
      k.shore(g, shape, { land: 'grass', bed: 'dirt', water: 'water' });
      return g;
    },
  })),
  { name: 'tile-stone', kind: 'tile', variants: 3, footprint: [1, 1], build(k) {
    // the square's paving: courses of setts of uneven length, some darker, joints between
    const g = group();
    k.slab(g, 'stoneDark', -0.02);
    const rows = 4;
    for (let r = 0; r < rows; r++) {
      const cuts = [-0.5, -0.22 + (r % 2) * 0.12 + k.inside(0.05), 0.12 + (r % 2) * 0.12 + k.inside(0.05), 0.5];
      for (let i = 0; i < 3; i++) {
        const w = cuts[i + 1] - cuts[i];
        board(k, g, w - 0.022, 0.036 + k.rand() * 0.008, 1 / rows - 0.022, k.rand() < 0.14 ? 'stoneDark' : 'stone', [cuts[i] + w / 2, -0.02, -0.5 + (r + 0.5) / rows]);
      }
    }
    return g;
  } },
  { name: 'wall', kind: 'structure', footprint: [1, 0.4], build(k) {
    const g = group();
    const d = k.chunk(0.26);
    board(k, g, 0.98, 1.1, d, 'stoneDark', [0, 0, 0]); // the mortar behind the stones
    for (const turn of [0, Math.PI]) k.stones(0.98, 1.1, 'stone', { alt: 'stoneDark', depth: 0.05, at: [0, 0, (Math.cos(turn) * d) / 2], rot: [0, turn, 0], parent: g });
    board(k, g, 1, 0.1, d + 0.13, 'stoneDark', [0, 0, 0]); // footing
    // coping stones laid one by one, and moss in a joint
    for (const x of [-0.335, 0, 0.335]) k.box(0.325, 0.1, d + 0.12, 'stone', { at: [x, 1.1 + k.jit(0.008), 0], rot: [0, 0, k.jit(0.02)], sharp: true, parent: g });
    k.blob(0.1, 'foliage', { at: [0.17, 1.2, d * 0.3], scale: [1.3, 0.3, 0.9], detail: 1, parent: g });
    return g;
  } },
  { name: 'wall-post', kind: 'structure', footprint: [0.5, 0.5], build(k) {
    const g = group();
    const s = k.chunk(0.36);
    board(k, g, s, 1.35, s, 'stoneDark', [0, 0, 0]);
    for (let i = 0; i < 4; i++) {
      const a = (i * Math.PI) / 2;
      k.stones(s + 0.02, 1.35, 'stone', { alt: 'stoneDark', course: 0.22, depth: 0.03, at: [(Math.sin(a) * s) / 2, 0, (Math.cos(a) * s) / 2], rot: [0, a, 0], parent: g });
    }
    board(k, g, s + 0.1, 0.12, s + 0.1, 'stoneDark', [0, 0, 0]);
    k.box(s + 0.12, 0.1, s + 0.12, 'stone', { at: [0, 1.35, 0], parent: g });
    k.cyl(s * 0.2, s * 0.44, 0.1, 'stoneDark', { at: [0, 1.45, 0], parent: g });
    k.blob(s * 0.3, 'stone', { at: [0, 1.53 + s * 0.24, 0], lumpy: 0, parent: g });
    return g;
  } },
  { name: 'gate', kind: 'structure', footprint: [1, 0.4], build(k) {
    // stone piers, a tiled roof on a beam, two boarded leaves standing open, a banner in the wind
    const g = group();
    const p = k.chunk(0.17);
    for (const s of [-1, 1]) {
      const x = s * (0.5 - p / 2);
      board(k, g, p, 1.5, p + 0.05, 'stoneDark', [x, 0, 0]);
      for (const turn of [0, Math.PI]) k.stones(p, 1.5, 'stone', { alt: 'stoneDark', course: 0.25, depth: 0.03, at: [x, 0, Math.cos(turn) * (p / 2 + 0.025)], rot: [0, turn, 0], parent: g });
      const leaf = group(g, [s * (0.5 - p), 0.03, 0], s * 1.15); // hinged on the pier
      const w = 0.5 - p - 0.01;
      for (let i = 0; i < 3; i++) board(k, leaf, w / 3 - 0.006, 1.02 - i * 0.05, 0.035, 'wood', [-s * (w / 3) * (i + 0.5), 0, 0]);
      for (const y of [0.2, 0.75]) board(k, leaf, w, 0.05, 0.055, 'metal', [(-s * w) / 2, y, 0]);
    }
    board(k, g, 1.04, 0.13, p + 0.1, 'woodDark', [0, 1.5, 0]);
    const pitch = 0.5 * k.style.roofPitch;
    const half = p / 2 + 0.12;
    k.extrude([[-half, 0], [half, 0], [0, half * pitch]], 1, 'woodDark', { at: [0, 1.63, 0], rot: [0, Math.PI / 2, 0], parent: g });
    for (const turn of [0, Math.PI]) {
      const slope = group(group(g, [0, 1.63 + half * pitch, 0], turn));
      slope.rotation.x = Math.atan(pitch);
      tiled(k, slope, 1.06, half * Math.hypot(1, pitch) + 0.03, { row: 0.12, tile: 0.2 });
    }
    k.cyl(0.035, 0.035, 1.08, 'roof', { at: [-0.54, 1.66 + half * pitch, 0], rot: [0, 0, -Math.PI / 2], sides: 6, parent: g });
    const banner = group(g, [0, 1.5, p / 2 + 0.07]);
    board(k, banner, 0.3, 0.025, 0.025, 'metal', [0, -0.03, 0]);
    k.extrude([[-0.12, 0], [0.12, 0], [0.12, -0.3], [0, -0.38], [-0.12, -0.3]], 0.014, 'accent', { at: [0, -0.02, 0], parent: banner });
    k.cyl(0.05, 0.05, 0.012, 'plaster', { at: [0, -0.17, 0.004], rot: ALONG_Z, sides: 8, parent: banner });
    k.swing(banner, 0.12, 'x');
    return g;
  } },
  { name: 'house', kind: 'structure', variants: 3, footprint: [2, 2], build(k) {
    // Three houses, not one with jitter (k.variant): a cottage with a stone chimney up its side; a
    // two-storey house, stone below and timber jettied out above; a low one with a woodshed.
    const g = group();
    const form = ['cottage', 'tall', 'shed'][k.variant % 3];
    const w = { cottage: 1.42, tall: 1.26, shed: 1.14 }[form] + k.rand() * 0.08;
    const d = { cottage: 1.4, tall: 1.34, shed: 1.46 }[form] + k.rand() * 0.08;
    const x0 = { cottage: 0.08, tall: 0, shed: -0.24 }[form]; // makes room for the chimney or the shed
    const h = { cottage: 0.84, tall: 0.74, shed: 0.8 }[form] + k.rand() * 0.06;
    const foot = 0.16;
    const house = group(g, [x0, 0, 0]);
    k.box(w + 0.1, foot, d + 0.1, 'stoneDark', { sharp: form === 'tall', parent: house });
    /** The four faces of a storey, z = 0 on the wall: front, right, back, left. */
    const faces = (fw, fd) => [0, 1, 2, 3].map((i) => group(house, [[0, fw / 2, 0, -fw / 2][i], 0, [fd / 2, 0, -fd / 2, 0][i]], (i * Math.PI) / 2));

    const walls = k.box(w, h, d, form === 'tall' ? 'stone' : 'plaster', { at: [0, foot, 0], sharp: true, parent: house });
    const [front, right, back, left] = faces(w, d);
    const side = k.rand() < 0.5 ? -1 : 1;
    const door = form === 'cottage' ? side * 0.34 : side * 0.26;
    const y = foot + 0.3;
    const holes = [doorOn(k, front, door, foot), windowOn(k, front, -door * (form === 'cottage' ? 0.75 : 1), y, { flowers: form !== 'tall' })];
    if (form === 'tall') {
      holes.push(windowOn(k, right, 0, y), windowOn(k, back, 0.25, y));
      const rows = 4;
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) for (let i = 0; i < rows; i++) { // quoins: long and short in turn
        const [qx, qz] = i % 2 ? [0.24, 0.15] : [0.15, 0.24];
        board(k, house, qx, h / rows - 0.014, qz, i % 2 ? 'stoneDark' : 'stone', [sx * (w / 2 - qx / 2 + 0.022), foot + (i * h) / rows, sz * (d / 2 - qz / 2 + 0.022)]);
      }
    } else {
      if (form === 'cottage') for (const z of [-0.36, 0.36]) holes.push(windowOn(k, right, z, y, { shutters: true }));
      holes.push(windowOn(k, back, form === 'cottage' ? 0.3 : 0, y, { shutters: true }));
      if (form === 'shed') holes.push(windowOn(k, left, 0.3, y, { shutters: true }), windowOn(k, left, -0.36, y));
      for (const [face, fw] of [[front, w], [right, d], [back, w], [left, d]]) timbers(k, face, fw, foot, h, face !== front && form === 'cottage');
    }
    k.carve(walls, ...holes);

    let [rw, rd, eave] = [w, d, foot + h];
    if (form === 'tall') {
      [rw, rd] = [w + 0.16, d + 0.16];
      const up = 0.6;
      for (const x of [-0.4, 0, 0.4]) board(k, house, 0.07, 0.08, rd + 0.05, 'woodDark', [x * w, eave - 0.07, 0]); // joist ends
      const storey = k.box(rw, up, rd, 'plaster', { at: [0, eave, 0], sharp: true, parent: house });
      const [f, r, b, l] = faces(rw, rd);
      k.carve(storey,
        ...[-0.32, 0.32].map((x) => windowOn(k, f, x, eave + 0.17, { flowers: x * side > 0 })),
        windowOn(k, r, 0, eave + 0.17, { shutters: true }), windowOn(k, b, 0, eave + 0.17, { shutters: true }), windowOn(k, l, 0, eave + 0.17));
      for (const [face, fw] of [[f, rw], [r, rd], [b, rw], [l, rd]]) timbers(k, face, fw, eave, up, face !== f);
      eave += up;
    }
    const rise = gableRoof(k, house, { half: rw / 2, eave, depth: rd });

    let mouth;
    if (form === 'cottage') {
      // the hearth outside the left wall, stepping in to the stack
      k.box(0.2, foot + 0.5, 0.46, 'stoneDark', { at: [-w / 2 - 0.08, 0, -0.1], sharp: true, parent: house });
      k.stones(0.46, foot + 0.48, 'stone', { alt: 'stoneDark', course: 0.16, depth: 0.03, at: [-w / 2 - 0.18, 0, -0.1], rot: [0, -Math.PI / 2, 0], parent: house });
      mouth = chimney(k, house, -w / 2 - 0.06, -0.1, foot + 0.5, eave + rise + 0.12);
    } else if (form === 'tall') mouth = chimney(k, house, side * rw * 0.22, -rd * 0.22, eave + rise * 0.3, eave + rise + 0.2);
    else {
      // a lean-to on the right with the winter's logs under it
      const [sw, sd, high, low] = [0.5, 1.1, foot + h - 0.08, 0.62];
      const tilt = Math.atan2(high - low, sw);
      const lean = group(house, [w / 2, high, -0.08], Math.PI / 2);
      const top = group(lean);
      top.rotation.x = tilt;
      const run = Math.hypot(sw, high - low) + 0.08;
      board(k, top, sd + 0.1, 0.035, run, 'woodDark', [0, 0, run / 2]);
      tiled(k, top, sd + 0.12, run, { y: 0.035 });
      for (const z of [-1, 1]) board(k, house, k.chunk(0.055), low + 0.02, k.chunk(0.055), 'woodDark', [w / 2 + sw - 0.06, 0, -0.08 + z * (sd / 2 - 0.05)]);
      const r = 0.055;
      for (let row = 0; row < 4; row++) for (let i = 0; i < 3 - (row > 2); i++)
        k.cyl(r, r, sd - 0.24, row % 2 ? 'wood' : 'woodDark', { at: [w / 2 + 0.12 + i * 2 * r + (row % 2) * r * 0.6, r + row * r * 1.75, -0.08 - (sd - 0.24) / 2], rot: ALONG_Z, sides: 6, parent: house });
    }
    if (mouth) k.smoke('smoke', { at: mouth, parent: house });
    return g;
  } },
  { name: 'tower', kind: 'structure', footprint: [1.5, 1.5], shape: 'cylinder', build(k) {
    // a stone shaft, a timbered watch room jutting out on brackets, a tiled cone
    const g = group();
    const H = 2;
    const at = (y) => 0.64 - 0.09 * (y / H); // the shaft's radius
    k.cyl(at(H), at(0), H, 'stone', { parent: g });
    k.cyl(0.69, 0.72, 0.14, 'stoneDark', { parent: g });
    const flat = Math.cos(Math.PI / k.style.facets); // a faceted shaft's faces sit inside its radius
    const front = group(g, [0, 0, at(0.4) * (k.style.facets % 2 ? 1 : flat)]);
    for (let i = 0; i < 34; i++) {
      const a = i * 2.39996; // golden angle: spread, never lined up
      const y = 0.2 + (i / 34) * (H - 0.4);
      if (Math.cos(a) > 0.8 && y < 0.95) continue; // the door
      const face = Math.round((a / (2 * Math.PI)) * k.style.facets - 0.5) + 0.5; // centred on a facet
      const turn = (face / k.style.facets) * 2 * Math.PI;
      const r = at(y) * flat - 0.012;
      board(k, group(g, [Math.sin(turn) * r, y, Math.cos(turn) * r], turn), Math.min(0.24, at(y) * 5 / k.style.facets), 0.1, 0.05, i % 3 ? 'stoneDark' : 'stone', [0, 0, 0]);
    }
    board(k, front, 0.44, 0.74, 0.1, 'stoneDark', [0, 0, -0.01]);
    const inset = group(front, [0, 0, 0.075]);
    doorOn(k, inset, 0, 0.12, { w: 0.28, h: 0.52, step: false }).removeFromParent(); // on the surround: nothing to cut
    board(k, front, 0.42, 0.1, 0.2, 'stone', [0, 0, 0.1]);
    for (const [turn, y] of [[0, 1.25], [Math.PI / 2, 0.85], [Math.PI, 1.3], [-Math.PI / 2, 0.95]]) {
      const r = at(y);
      const slit = group(g, [Math.sin(turn) * r, y, Math.cos(turn) * r], turn);
      board(k, slit, 0.18, 0.4, 0.26, 'stoneDark', [0, 0, -0.11]); // deep: a faceted shaft's faces lie inside its radius
      board(k, slit, 0.08, 0.3, 0.02, 'glow', [0, 0.05, 0.025]);
    }
    const room = 0.62;
    k.cyl(0.7, 0.7, 0.08, 'woodDark', { at: [0, H, 0], sides: 8, rot: [0, Math.PI / 8, 0], parent: g });
    k.cyl(0.66, 0.66, room, 'plaster', { at: [0, H + 0.08, 0], sides: 8, rot: [0, Math.PI / 8, 0], parent: g });
    for (let i = 0; i < 8; i++) {
      const a = (i * Math.PI) / 4;
      const c = a + Math.PI / 8;
      const t = k.chunk(0.05);
      board(k, group(g, [Math.sin(c) * 0.655, H + 0.08, Math.cos(c) * 0.655], c), t, room, t, 'woodDark', [0, 0, -t * 0.25]);
      const bracket = group(g, [Math.sin(a) * 0.52, H - 0.2, Math.cos(a) * 0.52], a);
      board(k, bracket, 0.06, 0.24, 0.06, 'woodDark', [0, 0, 0], [0.55, 0, 0]);
      const face = group(g, [Math.sin(a) * 0.61, H + 0.08, Math.cos(a) * 0.61], a);
      if (i % 2) board(k, face, 0.045, 0.56, 0.03, 'woodDark', [0, 0.03, 0], [0, 0, (i % 4 === 1 ? 1 : -1) * 0.5]);
      else {
        board(k, face, 0.24, 0.28, 0.03, 'wood', [0, 0.17, 0]);
        board(k, face, 0.18, 0.22, 0.03, 'glow', [0, 0.2, 0.01]);
        board(k, face, 0.018, 0.22, 0.03, 'wood', [0, 0.2, 0.02]);
        board(k, face, 0.3, 0.035, 0.09, 'wood', [0, 0.14, 0.03]);
      }
    }
    // the cone in courses, each lapping over the one below
    const eave = H + 0.08 + room;
    const rh = 1.25 * k.style.roofPitch;
    const n = 6;
    for (let i = 0; i < n; i++) {
      const y = (rh * i) / n;
      k.cyl(0.84 * (1 - (i + 1) / n) + (i < n - 1 ? 0.01 : 0), 0.84 * (1 - i / n) + (i ? 0.035 : 0), rh / n + 0.02, 'roof', { at: [0, eave - 0.02 + y, 0], parent: g });
    }
    const tip = eave + rh;
    k.cyl(0.016, 0.02, 0.56, 'metal', { at: [0, tip - 0.08, 0], sides: 6, parent: g });
    k.blob(0.045, 'metal', { at: [0, tip + 0.02, 0], lumpy: 0, parent: g });
    // the flag swings from the pole: a group at the pole, the cloth beside it
    const flag = group(g, [0, tip + 0.26, 0]);
    k.extrude([[0, 0], [0.38, 0.03], [0.28, 0.1], [0.38, 0.17], [0, 0.2]], 0.016, 'accent', { at: [0.008, 0, 0], parent: flag });
    k.swing(flag, 0.4);
    return g;
  } },
  // deck at the planks' top (~7 cm), rails along both sides
  { name: 'bridge', kind: 'structure', footprint: [1, 3], collider: walkway({ width: 0.76, length: 3, deck: 0.07, rails: 0.56 }), build(k) {
    const g = group();
    k.planks(0.9, 3, 'wood', { at: [0, 0.02, 0], parent: g });
    const p = k.chunk(0.075);
    for (const x of [-0.42, 0.42]) {
      board(k, g, 0.08, 0.1, 3, 'woodDark', [x, 0, 0]);
      for (const z of [-1.4, -0.47, 0.47, 1.4]) {
        const end = Math.abs(z) > 1;
        board(k, g, p, end ? 0.66 : 0.56, p, 'woodDark', [x, 0, z]);
        if (end) k.blob(p * 0.72, 'woodDark', { at: [x, 0.69, z], lumpy: 0, detail: 1, parent: g });
      }
      board(k, g, 0.075, 0.05, 2.84, 'wood', [x, 0.52, 0]);
      for (const z of [-0.935, 0, 0.935]) for (const s of [-1, 1]) // crossed braces under the rail
        board(k, g, 0.025, 0.98, 0.03, 'wood', [x + s * 0.01, 0.32 - Math.cos(1.2) * 0.49, z - s * Math.sin(1.2) * 0.49], [1.2 * s, 0, 0]);
    }
    return g;
  } },
  { name: 'well', kind: 'structure', footprint: [1, 1], collider: [0.8, 1.3, 0.8], shape: 'cylinder', build(k) {
    // a ring of stones round dark water, a tiled roof on two posts, a bucket on the windlass
    const g = group();
    const n = 10;
    k.lathe([[0.27, 0], [0.38, 0], [0.38, 0.4], [0.27, 0.4], [0.27, 0]], 'stoneDark', { parent: g });
    k.cyl(0.28, 0.28, 0.02, 'water', { at: [0, 0.2, 0], parent: g });
    for (let row = 0; row < 3; row++) for (let i = 0; i < n; i++) {
      const a = ((i + (row % 2) / 2) / n) * Math.PI * 2;
      board(k, group(g, [Math.sin(a) * 0.36, row * 0.14, Math.cos(a) * 0.36], a), 0.21, 0.125, 0.06 + k.rand() * 0.02, k.rand() < 0.3 ? 'stoneDark' : 'stone', [0, 0.004, 0.02]);
    }
    k.lathe([[0.25, 0.41], [0.43, 0.41], [0.43, 0.48], [0.25, 0.48], [0.25, 0.41]], 'stone', { parent: g });
    const eave = 1.12;
    for (const s of [-1, 1]) board(k, g, k.chunk(0.06), eave - 0.42, k.chunk(0.06), 'woodDark', [s * 0.34, 0.44, 0]);
    k.cyl(0.035, 0.035, 0.8, 'wood', { at: [-0.4, 0.86, 0], rot: [0, 0, -Math.PI / 2], sides: 8, parent: g });
    board(k, g, 0.03, 0.16, 0.03, 'metal', [0.41, 0.76, 0]); // the crank
    k.cyl(0.014, 0.014, 0.1, 'metal', { at: [0.4, 0.77, 0], rot: [0, 0, -Math.PI / 2], sides: 5, parent: g });
    const pitch = 0.75 * k.style.roofPitch;
    const half = 0.36;
    board(k, g, 0.82, 0.05, 0.07, 'woodDark', [0, eave, 0]);
    k.extrude([[-half, 0], [half, 0], [0, half * pitch]], 0.76, 'woodDark', { at: [0, eave + 0.03, 0], rot: [0, Math.PI / 2, 0], parent: g });
    for (const turn of [0, Math.PI]) {
      const slope = group(group(g, [0, eave + 0.03 + half * pitch, 0], turn));
      slope.rotation.x = Math.atan(pitch);
      tiled(k, slope, 0.9, half * Math.hypot(1, pitch) + 0.05, { row: 0.14, tile: 0.22 });
    }
    k.cyl(0.035, 0.035, 0.92, 'roof', { at: [-0.46, eave + 0.07 + half * pitch, 0], rot: [0, 0, -Math.PI / 2], sides: 6, parent: g });
    const bucket = group(g, [0, 0.86, 0]);
    k.cyl(0.008, 0.008, 0.2, 'plaster', { at: [0, -0.22, 0], sides: 4, parent: bucket });
    k.cyl(0.075, 0.06, 0.13, 'wood', { at: [0, -0.34, 0], sides: 8, parent: bucket });
    k.cyl(0.079, 0.077, 0.02, 'metal', { at: [0, -0.25, 0], sides: 8, parent: bucket });
    k.swing(bucket, 0.08, 'x');
    return g;
  } },
  { name: 'tree-round', kind: 'nature', sway: true, variants: 3, footprint: [1, 1], shape: 'cylinder', collider: [0.3, 1.5, 0.3], build(k) {
    const g = group();
    const trunk = 0.6 + k.rand() * 0.35;
    // a gentle lean, its own per seed (k.noise, so k.rand's sequence and the forms stay put)
    const lean = [0.12 * k.noise(1.3, 0.2, 0), 0.12 * k.noise(0, 2.1, 0.7)];
    const r0 = k.chunk(0.085);
    // up into the canopy, which a low-poly style's coarser fuse makes smaller
    k.deform(k.cyl(r0 * 0.7, r0, trunk + 0.2, 'woodDark', { parent: g }), (p) => {
      const t = Math.min(1, p[1] / trunk) ** 2;
      p[0] += lean[0] * t;
      p[2] += lean[1] * t;
    }, { edge: trunk / 4 }); // a lean only needs a few cuts along the trunk
    for (let i = 0; i < 4; i++) { // roots gripping the ground
      const a = i * 1.57 + k.rand() * 0.6;
      k.cone(r0 * 0.5, 0.2, 'woodDark', { at: [Math.cos(a) * r0 * 1.5, 0, Math.sin(a) * r0 * 1.5], rot: [Math.sin(a) * -0.6, 0, Math.cos(a) * 0.6], sides: 5, parent: g });
    }
    // two canopies of clumps melted together: a shaded skirt, and a lit crown sitting in it
    const r = 0.3 + k.rand() * 0.06;
    const edge = 1 / (0.62 * k.style.facets); // from the style, never a fixed number
    const n = 4 + Math.floor(k.rand() * 2);
    const ring = (count, dist, y, size, turn) => Array.from({ length: count }, (_, i) => {
      const a = ((i + k.rand() * 0.3) / count) * Math.PI * 2 + turn;
      return ['sphere', [Math.cos(a) * dist, y + k.rand() * 0.08, Math.sin(a) * dist], size + k.rand() * 0.04];
    });
    const skirt = ring(n, 0.25, trunk + 0.08, 0.17, 0);
    k.fuse([['sphere', [0, trunk + 0.12, 0], 0.26], ...skirt], 'foliageDark', { blend: 0.04, edge, at: [lean[0], 0, lean[1]], parent: g });
    k.fuse([['sphere', [0, trunk + 0.42, 0], r], ...ring(3, 0.19, trunk + 0.34, 0.2, 0.7)], 'foliage', { blend: 0.03, edge, at: [lean[0], 0, lean[1]], parent: g });
    if (k.variant === 1 && k.style.facets >= 10) for (const [, [x, y, z], size] of skirt) for (const turn of [-0.5, 0.6]) { // one of the three bears fruit; not in a low-poly style, whose coarse clumps it would float beside
      const a = Math.atan2(z, x) + turn;
      k.blob(0.045, 'accent', { at: [lean[0] + x + Math.cos(a) * size * 0.8, y - 0.02, lean[1] + z + Math.sin(a) * size * 0.8], detail: 0, parent: g });
    }
    return g;
  } },
  { name: 'tree-oak', kind: 'nature', sway: true, variants: 2, footprint: [1.5, 1.5], shape: 'cylinder', collider: [0.3, 1.5, 0.3], build(k) {
    // old and wide: a short trunk forking low (k.branch: each seed its own crook), the boughs
    // showing under a broad crown of flattened clumps, one on every twig
    const g = group();
    const { tips } = k.branch(0.52 + k.rand() * 0.08, k.chunk(0.1), 'woodDark', { levels: 1, split: k.variant % 2 ? 5 : 4, shrink: 0.95, spread: 0.95, lift: 0.12, lead: true, parent: g });
    const edge = 1 / (0.55 * k.style.facets);
    const clump = (t, i) => ['ellipsoid', [t.at[0], t.at[1] + 0.07, t.at[2]], [0.25 + k.rand() * 0.04, 0.16 + (i % 2) * 0.03, 0.25 + k.rand() * 0.04]];
    const middle = tips.reduce((m, t) => m.map((v, i) => v + t.at[i] / tips.length), [0, 0, 0]);
    k.fuse(tips.map(clump), 'foliageDark', { blend: 0.06, edge, parent: g });
    k.fuse([['ellipsoid', [middle[0], middle[1] + 0.24, middle[2]], [0.36, 0.24, 0.36]], ...tips.slice(0, 4).map((t) => ['sphere', [t.at[0] * 0.55, middle[1] + 0.22, t.at[2] * 0.55], 0.2 + k.rand() * 0.04])], 'foliage', { blend: 0.04, edge, parent: g });
    return g;
  } },
  { name: 'tree-pine', kind: 'nature', sway: true, variants: 3, footprint: [1, 1], collider: [0.7, 1.5, 0.7] /* the low boughs block too */, build(k) {
    // skirts of boughs that droop and flare at the hem, each a little askew, narrowing to a spire
    const g = group();
    const tall = 1.35 + k.rand() * 0.45;
    const tiers = 5 + Math.floor(k.rand() * 2);
    k.cyl(k.chunk(0.05), k.chunk(0.075), 0.45, 'woodDark', { parent: g });
    for (let i = 0; i < tiers; i++) {
      const t = i / tiers;
      const r = 0.5 * (1 - t * 0.78);
      const h = (tall / tiers) * 1.75;
      k.lathe([[0, h], [r * 0.34, h * 0.42], [r, 0], [r * 0.7, h * 0.1], [0, h * 0.16]], i % 2 ? 'foliage' : 'foliageDark', { at: [0, 0.24 + t * tall, 0], rot: [k.jit(0.1), k.rand() * 3, k.jit(0.1)], sides: Math.min(10, k.style.facets), parent: g });
    }
    return g;
  } },
  { name: 'rock', kind: 'nature', variants: 3, footprint: [1, 1], shape: 'hull', build(k) {
    const g = group();
    // Centres at radius × height scale, so the blobs rest on y = 0 whatever their rotation.
    const n = 2 + k.variant; // a boulder and its fragment, then more of them
    for (let i = 0; i < n; i++) {
      const r = i ? 0.1 + k.rand() * 0.1 : 0.27 + k.rand() * 0.08;
      const sy = 0.65 + k.rand() * 0.35;
      const a = k.rand() * 0.9 + i * 1.9;
      const d = i ? 0.3 : 0;
      k.blob(r, i % 2 ? 'stoneDark' : 'stone', { at: [Math.cos(a) * d, r * sy, Math.sin(a) * d], scale: [1.2, sy, 1], rot: [0, k.rand() * 3, 0], lumpy: 0.34, parent: g });
      if (!i) k.blob(r * 0.62, 'foliage', { at: [-0.03, r * sy * 1.52, 0], scale: [1.15, 0.45, 1], lumpy: 0.3, detail: 1, parent: g }); // moss on its back
    }
    return g;
  } },
  { name: 'bush', kind: 'nature', sway: true, variants: 3, footprint: [0.8, 0.8], build(k) {
    const g = group();
    const n = 3 + k.variant;
    const clumps = [['sphere', [0, 0.2, 0], 0.22]];
    for (let i = 0; i < n; i++) {
      const a = (i / n) * Math.PI * 2 + k.rand() * 0.6;
      clumps.push(['sphere', [Math.cos(a) * 0.19, 0.12 + k.rand() * 0.06, Math.sin(a) * 0.19], 0.13 + k.rand() * 0.03]);
    }
    k.trim(k.fuse(clumps, 'foliageDark', { blend: 0.03, edge: 0.6 / (0.62 * k.style.facets), parent: g }), { below: 0 });
    k.blob(0.18, 'foliage', { at: [0.02, 0.29, 0.03], scale: [1.1, 0.8, 1.1], detail: 1, parent: g }); // the lit top
    // in flower, in berry, or plain, sunk a little into the leaves
    if (k.variant < 2) for (let i = 0; i < 7; i++) {
      const c = clumps[1 + (i % n)];
      const a = Math.atan2(c[1][2], c[1][0]) + (i < n ? 0 : 0.5);
      const out = c[2] * outward(k);
      k.blob(k.variant ? 0.04 : 0.048, k.variant || i % 2 ? 'accent' : 'plaster', { at: [c[1][0] + Math.cos(a) * out * 0.7, c[1][1] + out * 0.62, c[1][2] + Math.sin(a) * out * 0.7], detail: 0, parent: g });
    }
    return g;
  } },
  { name: 'crate', kind: 'prop', footprint: [0.5, 0.5], dynamic: true, build(k) {
    const g = group();
    const s = 0.46;
    const c = 0.06;
    board(k, g, s - 0.05, s - 0.03, s - 0.05, 'woodDark', [0, 0.01, 0]); // dark between the boards
    for (let i = 0; i < 4; i++) {
      const face = group(g, [Math.sin((i * Math.PI) / 2) * (s / 2 - 0.02), 0, Math.cos((i * Math.PI) / 2) * (s / 2 - 0.02)], (i * Math.PI) / 2);
      for (let j = 0; j < 4; j++) board(k, face, s - 0.03, s / 4 - 0.012, 0.022, 'wood', [0, 0.008 + (j * s) / 4, 0]);
      board(k, face, 0.055, Math.hypot(s, s) * 0.68, 0.02, 'woodDark', [0.153, s / 2 - 0.153, 0.012], [0, 0, Math.PI / 4]);
    }
    for (const x of [-1, 1]) for (const z of [-1, 1]) board(k, g, c, s, c, 'woodDark', [x * (s / 2 - c / 2 + 0.008), 0, z * (s / 2 - c / 2 + 0.008)]);
    for (let j = 0; j < 4; j++) board(k, g, s - 0.01, 0.025, s / 4 - 0.012, 'wood', [0, s - 0.012, -s / 2 + ((j + 0.5) * s) / 4]);
    g.rotation.y = k.jit(0.2);
    return g;
  } },
  { name: 'barrel', kind: 'prop', footprint: [0.5, 0.5], shape: 'cylinder', dynamic: true, build(k) {
    const g = group();
    k.lathe([[0, 0], [0.17, 0], [0.205, 0.13], [0.218, 0.25], [0.205, 0.37], [0.17, 0.5], [0.148, 0.5], [0.148, 0.465], [0, 0.465]], 'wood', { parent: g });
    for (const [y, r] of [[0.05, 0.184], [0.15, 0.209], [0.35, 0.209], [0.45, 0.184]]) k.cyl(r + 0.006, r + 0.006, 0.035, 'metal', { at: [0, y - 0.0175, 0], parent: g });
    k.cyl(0.02, 0.024, 0.025, 'woodDark', { at: [0.04, 0.46, 0.075], sides: 6, parent: g }); // the bung, on the lid: on the side it would push the round collider off centre
    board(k, g, 0.27, 0.012, 0.04, 'woodDark', [0, 0.462, 0]); // the lid's batten
    return g;
  } },
  { name: 'cart', kind: 'prop', footprint: [1, 1.5], build(k) {
    // a two-wheeled handcart resting on its legs, shafts to the front, loaded with sacks
    const g = group();
    const floor = 0.34;
    k.planks(0.62, 0.9, 'wood', { board: 0.13, at: [0, floor, -0.2], parent: g });
    for (const s of [-1, 1]) {
      board(k, g, 0.05, 0.06, 1.4, 'woodDark', [s * 0.25, floor - 0.05, 0]); // the shafts, one with the frame
      for (const y of [0.07, 0.19]) board(k, g, 0.03, 0.09, 0.9, 'wood', [s * 0.31, floor + y - 0.02, -0.2]);
      for (const z of [-0.6, 0.2]) board(k, g, 0.045, 0.32, 0.045, 'woodDark', [s * 0.3, floor - 0.02, z]);
      board(k, g, 0.05, floor, 0.05, 'woodDark', [s * 0.25, 0, 0.32]);
      const wheel = group(g, [s * 0.4, 0.27, -0.25]);
      k.torus(0.235, 0.032, 'woodDark', { sides: Math.min(14, k.style.facets * 2), rot: [0, Math.PI / 2, 0], parent: wheel });
      for (let i = 0; i < 3; i++) board(k, wheel, 0.03, 0.45, 0.035, 'wood', [0, -Math.cos((i * Math.PI) / 3) * 0.225, -Math.sin((i * Math.PI) / 3) * 0.225], [(i * Math.PI) / 3, 0, 0]);
      k.cyl(0.055, 0.055, 0.1, 'metal', { at: [-0.05, 0, 0], rot: [0, 0, -Math.PI / 2], sides: 8, parent: wheel });
    }
    k.cyl(0.025, 0.025, 0.8, 'metal', { at: [-0.4, 0.27, -0.25], rot: [0, 0, -Math.PI / 2], sides: 6, parent: g });
    for (const y of [0.07, 0.19]) board(k, g, 0.6, 0.09, 0.03, 'wood', [0, floor + y - 0.02, -0.63]);
    k.cyl(0.022, 0.022, 0.56, 'wood', { at: [-0.28, floor - 0.02, 0.66], rot: [0, 0, -Math.PI / 2], sides: 6, parent: g });
    for (const [x, z, turn, role] of [[-0.13, -0.42, 0.3, 'plaster'], [0.14, -0.38, -0.4, 'dirt'], [-0.02, -0.06, 1.3, 'plaster']]) {
      const sack = group(g, [x, floor + 0.03, z], turn);
      k.blob(0.16, role, { at: [0, 0.13, 0], scale: [0.95, 1, 0.8], lumpy: 0.15, detail: 1, parent: sack });
      k.cyl(0.055, 0.03, 0.07, role, { at: [0, 0.25, 0], sides: 6, parent: sack });
    }
    return g;
  } },
  { name: 'fence', kind: 'prop', footprint: [1, 0.2], build(k) {
    const g = group();
    const p = k.chunk(0.07);
    for (const x of [-0.45, 0.45]) {
      const post = group(g, [x, 0, 0]);
      post.rotation.set(k.jit(0.06), 0, k.jit(0.06));
      board(k, post, p, 0.58, p, 'woodDark', [0, 0, 0]);
      k.cone(p * 0.74, 0.08, 'woodDark', { at: [0, 0.58, 0], sides: 4, rot: [0, Math.PI / 4, 0], parent: post });
    }
    for (const y of [0.16, 0.41]) board(k, g, 0.98, 0.05, 0.035, 'woodDark', [0, y, 0]);
    for (let i = 0; i < 5; i++) { // pointed pales nailed to the rails
      const h = 0.52 + k.jit(0.05);
      k.extrude([[-0.05, 0], [0.05, 0], [0.05, h - 0.06], [0, h], [-0.05, h - 0.06]], 0.025, 'wood', { at: [-0.3 + i * 0.15, 0.03, 0.028], rot: [0, 0, k.jit(0.06)], parent: g });
    }
    return g;
  } },
  { name: 'lamp-post', kind: 'prop', footprint: [0.3, 0.3], light: true, build(k) {
    const g = group();
    k.cyl(k.chunk(0.085), k.chunk(0.1), 0.08, 'stoneDark', { parent: g });
    k.cyl(k.chunk(0.045), k.chunk(0.07), 0.14, 'metal', { at: [0, 0.08, 0], parent: g });
    k.cyl(k.chunk(0.022), k.chunk(0.03), 1.3, 'metal', { at: [0, 0.2, 0], sides: 8, parent: g });
    for (const y of [0.5, 1.4]) k.cyl(k.chunk(0.038), k.chunk(0.038), 0.035, 'metal', { at: [0, y, 0], sides: 8, parent: g });
    // the lantern: glass flaring upward between four bars, a pitched cap, a finial
    k.cyl(0.13, 0.08, 0.04, 'metal', { at: [0, 1.48, 0], sides: 4, rot: [0, Math.PI / 4, 0], parent: g });
    k.cyl(0.145, 0.105, 0.25, 'glow', { at: [0, 1.52, 0], sides: 4, rot: [0, Math.PI / 4, 0], parent: g });
    for (let i = 0; i < 4; i++) {
      const a = Math.PI / 4 + (i * Math.PI) / 2;
      k.box(0.022, 0.255, 0.022, 'metal', { at: [Math.sin(a) * 0.108, 1.52, Math.cos(a) * 0.108], rot: [Math.cos(a) * 0.16, 0, Math.sin(a) * -0.16], sharp: true, parent: g });
    }
    k.cyl(0.05, 0.2, 0.12, 'metal', { at: [0, 1.77, 0], sides: 4, rot: [0, Math.PI / 4, 0], parent: g });
    k.cone(0.03, 0.1, 'metal', { at: [0, 1.88, 0], sides: 6, parent: g });
    return g;
  } },
];

/** A 10×10 showcase scene: place(asset, [col, row], rotationY). Cells are 1 m, [0, 0] the far-left corner. */
export function layout(place) {
  // the river, a bank tile on each side, flowing toward +z; it runs off both ends
  const isWater = (x) => x === 6 || x === 7;
  for (let x = 0; x < 10; x++)
    for (let z = 0; z < 10; z++) {
      const shore = shoreAt(isWater, x, z);
      if (shore) place(x === 7 ? 'tile-river-left' : 'tile-river-right', [x, z], shore[1]);
      else place(z === 4 ? 'tile-path' : x >= 1 && x <= 5 && (z === 2 || z === 3) ? 'tile-stone' : 'tile-grass', [x, z]);
    }
  // the road comes in through the gate, along the square and over the bridge
  place('gate', [0.3, 4], Math.PI / 2);
  for (const z of [3, 5, 6]) place('wall', [0.3, z], Math.PI / 2);
  for (const z of [2.25, 6.75]) place('wall-post', [0.3, z]);
  place('bridge', [6.5, 4], Math.PI / 2);
  // houses round the square, the woodshed one across the road with a garden
  place('house-1', [1.7, 1.1]);
  place('house-2', [4.2, 1.1]);
  place('house-3', [2.3, 7]);
  place('tower', [8.9, 1.2]);
  place('well', [3, 3]);
  place('cart', [4.6, 5.2], 1.9);
  for (const x of [2, 3, 4]) place('fence', [x, 9.3]);
  for (const p of [[5.1, 3.4], [8.2, 4.7]]) place('lamp-post', p);
  place('crate', [5.25, 1.9]);
  place('crate', [5.3, 1.35]);
  place('barrel', [5.15, 2.45]);
  place('barrel', [2.95, 1.75]);
  for (const p of [[8.6, 6.1], [9.2, 7.3], [8.5, 8.4], [9.3, 9.2], [0.5, 9.2]]) place('tree-pine', p);
  for (const p of [[4.9, 7.2], [9.3, 3], [0.4, 0.4]]) place('tree-round', p);
  for (const p of [[4.8, 8.7], [0.6, 7.9]]) place('tree-oak', p);
  for (const p of [[9.2, 5.4], [8.4, 7.3], [5.2, 6.1]]) place('rock', p);
  for (const p of [[3, 0.3], [8.4, 2.7], [1.2, 5.2], [3.8, 8], [8.4, 9.4]]) place('bush', p);
}
