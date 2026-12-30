// A style turned into building blocks. Every asset is made only from these, so changing the
// style (palette, roundness, facets, proportions, jitter) regenerates the whole pack coherently.
import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { TessellateModifier } from 'three/addons/modifiers/TessellateModifier.js';
import { mergeGeometries, mergeVertices } from 'three/addons/utils/BufferGeometryUtils.js';
import Module from 'manifold-3d';
import { createNoise3D } from 'simplex-noise';
import { surface } from './surface.js';
import { peeled, textured } from './texture.js';

/** Seeded random in [0, 1) (mulberry32). */
export function random(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), a | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Manifold (the geometry library behind Blender's boolean solver), compiled to WebAssembly:
// robust booleans for k.carve and signed-distance modelling for k.fuse.
const wasm = await Module();
wasm.setup?.();
const { CrossSection, Manifold, Mesh } = wasm;

/** Roles that shine: `glow` and any other whose name starts with it (`glowNeon`), each in its own colour. */
export const glows = (role) => role.startsWith('glow');

/** A kit mesh, in its parent's frame (or the given one), as a closed Manifold solid. */
export function toSolid(m, matrix = (m.updateMatrix(), m.matrix)) {
  // positions only, corners joined: a box or cylinder repeats them at every seam
  const bare = new THREE.BufferGeometry().setAttribute('position', m.geometry.attributes.position.clone());
  if (m.geometry.index) bare.setIndex(m.geometry.index.clone());
  const g = mergeVertices(bare.applyMatrix4(matrix));
  const mesh = new Mesh({ numProp: 3, vertProperties: Float32Array.from(g.attributes.position.array), triVerts: Uint32Array.from(g.index.array) });
  try {
    return new Manifold(mesh);
  } catch {
    throw new Error('k.carve: every shape must be a closed solid (box, cyl, cone, blob, lathe closed at both ends, extrude)');
  }
}
// How far (as a share of the triangles' edge) k.fuse, k.deform and k.smooth may let the surface
// stray to drop triangles where it is nearly flat: o.simplify (metres) overrides, 0 keeps all.
// 0.1 looks the same and saves 3–10% of a pack; 0.3 saves ~15% but facets trunks and rocks.
const SIMPLIFY = 0.1;
/** solid with triangles merged wherever the surface moves less than tol (Manifold's edge collapse). Frees solid. */
function lean(solid, tol) {
  if (!(tol > 0)) return solid;
  const out = solid.simplify(tol);
  solid.delete();
  return out;
}

/** A Manifold solid back to a three.js geometry: smooth where it curves, sharp at edges over 50°. Frees the solid. */
function toGeometry(solid) {
  const lit = solid.calculateNormals(50);
  const { numProp, vertProperties: v, triVerts } = lit.getMesh();
  lit.delete();
  solid.delete();
  const n = v.length / numProp;
  const position = new Float32Array(n * 3);
  const normal = new Float32Array(n * 3);
  for (let i = 0; i < n; i++)
    for (let c = 0; c < 3; c++) {
      position[i * 3 + c] = v[i * numProp + c];
      normal[i * 3 + c] = v[i * numProp + 3 + c];
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(position, 3));
  g.setAttribute('normal', new THREE.BufferAttribute(normal, 3));
  g.setIndex(new THREE.BufferAttribute(triVerts, 1));
  return g;
}

// Signed distances for k.fuse, negative inside, and the smooth union that melts them together.
const FIELDS = {
  sphere: ([cx, cy, cz], r) => (x, y, z) => Math.hypot(x - cx, y - cy, z - cz) - r,
  // a close approximation, exact for a sphere: fine for blending
  ellipsoid: ([cx, cy, cz], [rx, ry, rz]) => (x, y, z) => (Math.hypot((x - cx) / rx, (y - cy) / ry, (z - cz) / rz) - 1) * Math.min(rx, ry, rz),
  capsule: (a, b, r) => (x, y, z) => {
    const ab = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const ap = [x - a[0], y - a[1], z - a[2]];
    const t = Math.min(1, Math.max(0, (ap[0] * ab[0] + ap[1] * ab[1] + ap[2] * ab[2]) / (ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2 || 1)));
    return Math.hypot(ap[0] - ab[0] * t, ap[1] - ab[1] * t, ap[2] - ab[2] * t) - r;
  },
  box: ([cx, cy, cz], [w, h, d], round = 0) => (x, y, z) => {
    const q = [Math.abs(x - cx) - w / 2 + round, Math.abs(y - cy) - h / 2 + round, Math.abs(z - cz) - d / 2 + round];
    return Math.hypot(...q.map((v) => Math.max(v, 0))) + Math.min(Math.max(...q), 0) - round;
  },
};
/** How far each shape reaches from its centre, for the grid's bounds. */
const REACH = {
  sphere: (c, r) => [c, [r, r, r]],
  ellipsoid: (c, r) => [c, r],
  capsule: (a, b, r) => [a.map((v, i) => (v + b[i]) / 2), a.map((v, i) => Math.abs(v - b[i]) / 2 + r)],
  box: (c, [w, h, d]) => [c, [w / 2, h / 2, d / 2]],
};
const smin = (a, b, k) => {
  const h = Math.max(k - Math.abs(a - b), 0) / k;
  return Math.min(a, b) - h * h * k * 0.25;
};

/** variant: which of the asset's `variants` is being built (0 = the first), for forms that must differ. */
/**
 * How deep water is, 0 at the shore … 1 open water, per water geometry: a function of a vertex's
 * position in its mesh. src/shade.js colours by it. A WeakMap, so it never reaches the files.
 */
export const DEPTH = new WeakMap();
// Colours a style may leave out: the kit has a sensible one.
const FALLBACK = { foam: '#f2f7f6', smoke: '#d9d5cd' };
// what glossy and metallic roles reflect in the preview: the style's background as a sky, lighter
// at the horizon, over a darker ground, so a night style reflects night; one texture per colour
const skies = new Map();
const sky = (background) => {
  if (!skies.has(background)) {
    const bg = new THREE.Color(background);
    // first row at the bottom (v = 0, straight down) up to the zenith
    const rows = [-0.6, -0.55, -0.45, -0.3, 0.8, 0.65, 0.5, 0.35].map((t) =>
      t > 0 ? bg.clone().lerp(new THREE.Color(1, 1, 1), t) : bg.clone().multiplyScalar(1 + t));
    const data = new Uint8Array(rows.flatMap((c) => [c, c]).flatMap((c) => [...c.toArray().map((v) => Math.round(v * 255)), 255]));
    const t = new THREE.DataTexture(data, 2, rows.length);
    t.mapping = THREE.EquirectangularReflectionMapping;
    t.colorSpace = THREE.SRGBColorSpace;
    t.magFilter = THREE.LinearFilter;
    t.needsUpdate = true;
    skies.set(background, t);
  }
  return skies.get(background);
};
const FOAM = 0.06; // metres of foam along a shore
const SWELL = 0.014; // metres the water rises and falls at most
// The light turns with the waves this many times more than their true slope: from above, height
// alone barely shows, the glints are what read as waves.
const GLINT = 4;
const RIVER_GLINT = 14; // a river's waves are longer and lower, and its water paler: less would look still

/**
 * Gives a water sheet in tile coordinates two morph targets per field that src/motion.js plays like
 * loop()'s: each point rises and falls by size·SWELL, field(x, z) giving { size, phase }, so the
 * waves travel where the phase grows; several fields add up. Normals follow the slope (glint times
 * steeper), from the field by finite differences. The rest shape sits halfway, so the weights stay 0…1.
 */
function swell(g, fields, glint) {
  g.morphAttributes.position = [];
  g.morphAttributes.normal = [];
  g.morphTargetsRelative = true;
  for (const field of fields) roll(g, field, glint);
  return g;
}
function roll(g, field, glint) {
  const p = g.attributes.position;
  const n = g.attributes.normal;
  const [a, b, na, nb] = [0, 0, 0, 0].map(() => new Float32Array(p.count * 3));
  const h = (x, z) => {
    const { size, phase } = field(x, z);
    return [2 * SWELL * size * Math.sin(phase), 2 * SWELL * size * Math.cos(phase)];
  };
  const e = 0.005;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i);
    const z = p.getZ(i);
    [a[i * 3 + 1], b[i * 3 + 1]] = h(x, z);
    const [xa, xb] = h(x + e, z).map((v, k) => v - h(x - e, z)[k]);
    const [za, zb] = h(x, z + e).map((v, k) => v - h(x, z - e)[k]);
    // normal ≈ (−∂h/∂x, 1, −∂h/∂z)
    [na[i * 3], na[i * 3 + 2], nb[i * 3], nb[i * 3 + 2]] = [xa, za, xb, zb].map((d) => (-glint * d) / (2 * e));
    p.setY(i, p.getY(i) - (a[i * 3 + 1] + b[i * 3 + 1]) / 2);
    n.setXYZ(i, n.getX(i) - (na[i * 3] + nb[i * 3]) / 2, n.getY(i), n.getZ(i) - (na[i * 3 + 2] + nb[i * 3 + 2]) / 2);
  }
  g.morphAttributes.position.push(new THREE.BufferAttribute(a, 3), new THREE.BufferAttribute(b, 3));
  g.morphAttributes.normal.push(new THREE.BufferAttribute(na, 3), new THREE.BufferAttribute(nb, 3));
}

/** Where a k.smoke puff is, and how big (0…1), at u (0…1) of its rise: shared with src/motion.js. */
export const risen = ({ height, drift }, u) => [drift[0] * u, height * u, drift[2] * u];
export const swollen = (u) => Math.max(0.001, Math.sin(Math.PI * u) * (0.6 + 0.8 * u)); // and wider as it climbs

/**
 * Two morph targets that src/motion.js plays like the waves' (weights (1 + sin t)/2 and
 * (1 + cos t)/2), so each point moves by amp·cos(t − phase): a wave that travels where the phase
 * grows. move([x, y, z]) gives { amp: [x, y, z], phase } and optionally normal: { amp, phase } for
 * its normal. The rest shape sits halfway, so the weights stay 0…1.
 */
function loop(g, move) {
  const p = g.attributes.position;
  const n = g.attributes.normal;
  const [a, b, na, nb] = [0, 0, 0, 0].map(() => new Float32Array(p.count * 3));
  const set = (attr, i, ta, tb, { amp, phase }) => {
    for (let c = 0; c < 3; c++) {
      ta[i * 3 + c] = 2 * amp[c] * Math.sin(phase);
      tb[i * 3 + c] = 2 * amp[c] * Math.cos(phase);
      attr.setComponent(i, c, attr.getComponent(i, c) - (ta[i * 3 + c] + tb[i * 3 + c]) / 2);
    }
  };
  for (let i = 0; i < p.count; i++) {
    const m = move([p.getX(i), p.getY(i), p.getZ(i)]);
    set(p, i, a, b, m);
    if (m.normal) set(n, i, na, nb, m.normal);
  }
  g.morphAttributes.position = [new THREE.BufferAttribute(a, 3), new THREE.BufferAttribute(b, 3)];
  g.morphAttributes.normal = [new THREE.BufferAttribute(na, 3), new THREE.BufferAttribute(nb, 3)];
  g.morphTargetsRelative = true;
  return g;
}

/** wears: the asset's paint may peel (its `wear: true`), on the roles style.wear names. */
export function createKit(style, seed = 1, variant = 0, wears = false) {
  const rand = random(seed);
  // Lumps draw from their own stream: adding them must not change the shapes a theme draws from rand().
  let lumps = 0;
  const mats = new Map();
  // the style's materials (src/main.js checks them) over the name's defaults; only glossy or
  // metallic roles get the sky to reflect, so matte ones look as before (the file keeps no envMap)
  const shine = (role) => {
    const { roughness = surface(role).roughness, metalness = surface(role).metalness } = style.materials?.[role] ?? {};
    const shiny = (roughness < 0.6 || metalness > 0) && style.palette.background;
    return { roughness, metalness, ...(shiny && { envMap: sky(style.palette.background) }) };
  };
  const skin = (role, unlit) => (wears && style.wear?.[role] ? peeled(role, style, unlit) : textured(role, style.texture, unlit));
  const mat = (role) => {
    if (!(role in style.palette) && !(role in FALLBACK)) throw new Error(`style ${style.name} has no colour for "${role}"`);
    if (!mats.has(role)) {
      const glow = glows(role);
      // toon: unlit (glTF KHR_materials_unlit), the light is the bands baked by src/shade.js
      if (style.toon) mats.set(role, new THREE.MeshBasicMaterial({ name: role, color: style.palette[role] ?? FALLBACK[role], ...skin(role, true) }));
      else mats.set(role, new THREE.MeshStandardMaterial({
        name: role,
        color: style.palette[role] ?? FALLBACK[role],
        emissive: glow ? style.palette[role] : 0x000000,
        emissiveIntensity: glow ? 1.2 : 0,
        ...shine(role),
        ...skin(role, false),
        // below 1 the file says alphaMode BLEND: glass, water, ice
        ...(style.materials?.[role]?.opacity < 1 && { transparent: true, opacity: style.materials[role].opacity }),
        flatShading: style.flat,
      }));
    }
    return mats.get(role);
  };
  const place = (obj, { at = [0, 0, 0], rot = [0, 0, 0], scale = [1, 1, 1], parent }) => {
    obj.position.set(...at);
    obj.rotation.set(...rot);
    obj.scale.set(...scale);
    parent.add(obj);
    return obj;
  };
  const put = (geo, role, o) => {
    const m = place(new THREE.Mesh(geo, mat(role)), o);
    m.castShadow = m.receiveShadow = true;
    return m;
  };
  /** Random in [-1, 1] scaled by the style's jitter: how hand-made vs machined the pack feels. */
  const jit = (amount = 1) => (rand() * 2 - 1) * style.jitter * amount;

  let noise = null;
  /** part re-made through Manifold: optionally smoothed, then (to deform it) refined and shaped. */
  const remesh = (part, o, shape) => {
    const solid = toSolid(part);
    const b = solid.boundingBox();
    const sides = b.max.map((v, i) => v - b.min[i]);
    const edge = o.edge ?? Math.max(...sides) / style.facets;
    let base = solid;
    if (o.smooth) {
      // a true bevel: shrink by r, then grow back by a ball of r (morphological opening)
      const r = o.round ?? Math.min(...sides) / 3;
      const ball = Manifold.sphere(r, style.facets);
      const inner = solid.minkowskiDifference(ball);
      base = inner.minkowskiSum(ball);
      for (const m of [ball, inner, solid]) m.delete();
    }
    let shaped = base;
    if (shape) {
      const fine = base.refineToLength(edge);
      shaped = shape(fine);
      for (const m of new Set([base, fine])) if (m !== shaped) m.delete();
    }
    part.geometry = toGeometry(lean(shaped, o.simplify ?? edge * SIMPLIFY)).applyMatrix4(part.matrix.clone().invert());
    return part;
  };

  const k = {
    style,
    variant,
    rand,
    jit,
    /** Thickness multiplier for posts, beams and trunks: chunky vs slender. */
    chunk: (v) => v * style.chunk,
    /** The ground slab of a tile: sharp, exactly 1×1, top at y = top, so tiles butt together. */
    slab(parent, role, top = 0) {
      return this.box(1, 0.2 + top, 1, role, { at: [0, -0.2, 0], sharp: true, parent });
    },
    /** A random offset that keeps tile details inside the tile, away from its edges. */
    inside: (margin = 0.38) => (rand() * 2 - 1) * margin,
    /** Box standing on its base centre. Rounded by the style unless o.sharp (tiles must stay seamless). */
    box(w, h, d, role, o = {}) {
      // Capped: a house body rounded by half its size swells like a pillow; 0.2 m keeps props as they were.
      const r = o.sharp ? 0 : Math.min(Math.min(w, h, d) * 0.5, 0.2) * style.round;
      // Rounding tiny parts (planks, rails) costs ~200 triangles each and is invisible: skip it.
      const g = r > 0.012 ? new RoundedBoxGeometry(w, h, d, 2, r) : new THREE.BoxGeometry(w, h, d);
      return put(g.translate(0, h / 2, 0), role, o);
    },
    cyl: (rTop, rBottom, h, role, o = {}) => put(new THREE.CylinderGeometry(rTop, rBottom, h, o.sides ?? style.facets).translate(0, h / 2, 0), role, o),
    cone: (r, h, role, o = {}) => put(new THREE.ConeGeometry(r, h, o.sides ?? style.facets).translate(0, h / 2, 0), role, o),
    /**
     * A blob: low facets read as cut stone or low-poly foliage, high facets as soft clay. Lumpy by
     * the style's jitter (o.lumpy 0…0.4 to choose); lumps only push inward, so it never outgrows r.
     */
    blob(r, role, o = {}) {
      // o.detail (0–2) caps the subdivision: 1 is 80 triangles, 0 is 20. Under 8 cm (scaled) a blob
      // is a bead, a knob, a pebble: 80 already reads round, so 180 would be spent on nothing
      const small = r * Math.max(...(o.scale ?? [1])) < 0.08;
      let g = new THREE.IcosahedronGeometry(r, Math.min(o.detail ?? (small ? 1 : 2), style.facets >= 10 ? 2 : style.facets >= 7 ? 1 : 0));
      const lumpy = o.lumpy ?? 0.06 + 0.12 * style.jitter;
      if (lumpy > 0) {
        const r2 = random(seed * 31 + ++lumps * 7919);
        const waves = Array.from({ length: 3 }, () => [new THREE.Vector3(r2() - 0.5, r2() - 0.5, r2() - 0.5).setLength(2 + r2() * 3), r2() * 6.3]);
        const p = g.attributes.position;
        const v = new THREE.Vector3();
        for (let i = 0; i < p.count; i++) {
          v.fromBufferAttribute(p, i);
          const d = v.clone().normalize();
          const n = waves.reduce((s, [f, ph]) => s + Math.sin(d.dot(f) + ph), 0) / 3; // -1…1, a function of direction: shared corners move together
          v.multiplyScalar(1 - lumpy * (0.5 + 0.5 * n));
          p.setXYZ(i, v.x, v.y, v.z);
        }
        g.deleteAttribute('normal');
        g.deleteAttribute('uv');
        g = mergeVertices(g);
        g.computeVertexNormals();
      }
      return put(g, role, o);
    },
    // around the ring (o.sides), segments grow with its size: twice the style's facets at 15 cm and
    // up (a band round a jar must stay round), 8 at least (a handle, a halter); around the tube 4
    // sides under 2 cm thick (a band, a binding), 6 above
    torus: (r, tube, role, o = {}) => put(new THREE.TorusGeometry(r, tube, tube < 0.02 ? 4 : 6, o.sides ?? Math.max(8, Math.round(style.facets * 2 * Math.min(1, r / 0.15)))), role, o),
    /**
     * A profile [[r, y], …] spun around y. o.turn: degrees of the turn, for part of one (an arch,
     * a half dome, a curved wall, a mudguard): a closed solid with flat ends, the profile closed
     * by a straight line from its last point back to its first.
     */
    lathe(profile, role, o = {}) {
      // listed top down it would come out inside out: ∫ r² dy, the spun volume, tells
      const up = profile.slice(1).reduce((s, [r, y], i) => s + (r * r + r * profile[i][0] + profile[i][0] ** 2) * (y - profile[i][1]), 0) >= 0;
      if (!o.turn || Math.abs(o.turn) >= 360) return put(new THREE.LatheGeometry((up ? profile : [...profile].reverse()).map(([r, y]) => new THREE.Vector2(r, y)), o.sides ?? style.facets), role, o);
      const area = profile.reduce((s, [x, y], i) => s + x * profile[(i + 1) % profile.length][1] - profile[(i + 1) % profile.length][0] * y, 0);
      const cs = new CrossSection([area > 0 ? profile : [...profile].reverse()]);
      const spun = Manifold.revolve(cs, o.sides ?? style.facets, o.turn); // around y, which comes out as z
      cs.delete();
      const solid = spun.rotate([-90, 0, 0]);
      spun.delete();
      return put(toGeometry(solid), role, o);
    },
    /**
     * Cuts a closed kit shape flat: o.below drops what is under that height, o.above what is over
     * it (parent's frame). A fused rock or stump sitting flat on the ground, a log sawn level.
     */
    trim(part, { below, above }) {
      let solid = toSolid(part);
      for (const [n, d] of [[[0, 1, 0], below], [[0, -1, 0], above === undefined ? undefined : -above]]) {
        if (d === undefined) continue;
        const cut = solid.trimByPlane(n, d);
        solid.delete();
        solid = cut;
      }
      part.geometry = toGeometry(solid).applyMatrix4(part.matrix.clone().invert());
      return part;
    },
    /**
     * A shore tile: land (top at y = 0) and water (bed, then water up to `surface`) split by a
     * shoreline that meets the tile edges at their midpoints, so shore tiles join each other and
     * plain water tiles. shape: 'edge' land toward -z; 'outer' water only in the +x+z corner (a
     * lake's convex corner); 'inner' land only in the -x-z corner (a concave one). See shoreAt.
     * flow: a river's current. An 'open' tile's runs toward +z; an 'edge' tile's along its bank,
     * toward +x with 'left' (the left bank, looking downstream) and toward -x with 'right'.
     * shortcut: corners do not flow, so a river is straight; give them a flow if a theme needs bends.
     */
    shore(parent, shape, { land, bed, water, surface = -0.05, flow = false }) {
      const open = shape === 'open'; // a whole tile of water
      const arc = (cx, cz, a0, a1, r = 0.5) => Array.from({ length: 7 }, (_, i) => {
        const a = a0 + ((a1 - a0) * i) / 6;
        return [cx + r * Math.cos(a), cz + r * Math.sin(a)];
      });
      const [dry, wet] = {
        open: [null, [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]]],
        edge: [[[-0.5, -0.5], [0.5, -0.5], [0.5, 0], [-0.5, 0]], [[-0.5, 0], [0.5, 0], [0.5, 0.5], [-0.5, 0.5]]],
        outer: [[[-0.5, -0.5], [0.5, -0.5], ...arc(0.5, 0.5, -Math.PI / 2, -Math.PI), [-0.5, 0.5]], [[0.5, 0.5], ...arc(0.5, 0.5, -Math.PI / 2, -Math.PI)]],
        inner: [[[-0.5, -0.5], ...arc(-0.5, -0.5, 0, Math.PI / 2)], [[0.5, -0.5], [0.5, 0.5], [-0.5, 0.5], ...arc(-0.5, -0.5, Math.PI / 2, 0)]],
      }[shape];
      // an outline in tile coordinates (x, z), laid flat between two heights
      const flat = (outline, bottom, top, role) =>
        this.extrude(outline.map(([x, z]) => [x, -z]), top - bottom, role, { at: [0, (top + bottom) / 2, 0], rot: [-Math.PI / 2, 0, 0], parent });
      if (dry) flat(dry, -0.2, 0, land);
      flat(wet, -0.2, surface - 0.05, bed);
      // the water, in small triangles so its colour can deepen away from the shore: 0 at the
      // shoreline, 1 half a tile out, where every neighbour (and plain water) is 1 too
      const deep = {
        open: () => 1,
        edge: (x, z) => z / 0.5,
        outer: (x, z) => (0.5 - Math.hypot(x - 0.5, z - 0.5)) / 0.5,
        inner: (x, z) => (Math.hypot(x + 0.5, z + 0.5) - 0.5) / 0.5,
      }[shape];
      // the body under the lowest wave, and on it a sheet of small triangles (its top only) that
      // carries the waves (src/motion.js plays them)
      flat(wet, surface - 0.05, surface - SWELL - 0.004, water);
      // The waves' field. At the tile's edges only terms that repeat every metre and look the same
      // turned by any quarter turn, so neighbouring water tiles meet wherever they lie and however
      // they are turned; inside, past a band `inner` fades in over (0 and flat at the edges), the
      // asset's own noise and its own shift in time, so each variant's waves differ and run out
      // of step, and a sea of them does not read as a grid.
      const TAU = 2 * Math.PI;
      const cos = (v) => Math.cos(TAU * v);
      const fade = (v) => {
        const d = Math.min(1, (0.5 - Math.abs(v)) / 0.3);
        return d * d * (3 - 2 * d);
      };
      const inner = (x, z) => fade(x) * fade(z);
      const shift = 2.5 * this.noise(17, 3, 5); // this variant's own moment of the wave
      const clamp = (lo, v) => Math.min(1, Math.max(lo, v)); // never past SWELL: the body stays under the troughs
      const own = (x, z, k) => inner(x, z) * this.noise(x * 2, k, z * 2);
      // A river: long waves and shorter, quicker ones over them, all travelling downstream (s; c runs
      // across). What bends and swells them repeats every three metres, so variants 0, 1, 2 laid in
      // that order downstream never move in step; in another order they meet within a centimetre or
      // two. It grows slower along s than the phase does, or the water would run backwards there.
      const river = { open: (x, z) => [z, x], edge: (x, z) => (flow === 'right' ? [-x, z] : [x, -z]) }[shape];
      const flowing = Boolean(flow && river);
      const along = (wave) => (x, z) => {
        const [s, c] = river(x, z);
        return wave(s + variant, c);
      };
      const W = TAU / 3;
      const fields = flowing
        ? [
            along((s, c) => ({
              phase: TAU * s + 1.1 * Math.sin(TAU * c + W * s + 0.7) + 0.7 * Math.sin(2 * W * s + 2.1),
              size: 0.6 * (0.6 + 0.4 * Math.sin(TAU * c - W * s + 1)),
            })),
            along((s, c) => ({
              phase: TAU * (2 * s + c) + 1.2 * Math.sin(TAU * c - 2 * W * s) + 1.2 * Math.sin(W * s + 4),
              size: 0.4 * (0.55 + 0.45 * Math.sin(TAU * c + 2 * W * s + 2)),
            })),
          ]
        : [(x, z) => ({
            phase: 0.7 * (cos(x) + cos(z)) + 0.5 * (cos(x + z) + cos(x - z)) + 0.25 * (cos(x + 2 * z) + cos(2 * x - z)) + 2 * own(x, z, 3) + shift * inner(x, z),
            size: clamp(0.25, 0.7 + 0.15 * cos(x) * cos(z) + 0.15 * (cos(2 * x) + cos(2 * z)) / 2 + 0.45 * own(x, z, 7)),
          })];
      const cycles = flowing ? [2, 5] : 2; // waves that pass a point in the loop, per field: 0.5 and 0.63 m/s
      const sheet = (outline, y, edge) =>
        swell(new TessellateModifier(edge, 8).modify(new THREE.ShapeGeometry(new THREE.Shape(outline.map(([x, z]) => new THREE.Vector2(x, -z))))).rotateX(-Math.PI / 2).translate(0, y, 0), fields, flowing ? RIVER_GLINT : GLINT);
      const g = sheet(wet, surface, 0.15);
      DEPTH.set(g, (p) => Math.min(1, Math.max(0, deep(p.x, p.z))));
      put(g, water, { parent }).userData.waves = cycles;
      if (open) return;
      // foam: a thin band along the shoreline, on the water
      const band = {
        edge: [[-0.5, 0], [0.5, 0], [0.5, FOAM], [-0.5, FOAM]],
        outer: [...arc(0.5, 0.5, -Math.PI / 2, -Math.PI), ...arc(0.5, 0.5, -Math.PI, -Math.PI / 2, 0.5 - FOAM)],
        inner: [...arc(-0.5, -0.5, 0, Math.PI / 2), ...arc(-0.5, -0.5, Math.PI / 2, 0, 0.5 + FOAM)],
      }[shape];
      put(sheet(band, surface + 0.004, 0.08), 'foam', { parent }).userData.waves = cycles;
    },
    /**
     * Boards side by side, the floor of a deck, jetty or bridge: each board runs along x (length w),
     * laid along z over d, on its base centre, top at the board's thickness. o.board: board width.
     */
    planks(w, d, role, o = {}) {
      const g = place(new THREE.Group(), o);
      const board = o.board ?? 0.16;
      const n = Math.max(1, Math.round(d / board));
      const t = k.chunk(0.04);
      for (let i = 0; i < n; i++) {
        const z = -d / 2 + (d / n) * (i + 0.5);
        k.box(w + k.jit(0.03), t, d / n - 0.014, role, { at: [k.jit(0.02), k.jit(0.006), z], rot: [0, k.jit(0.03), 0], sharp: true, parent: g });
      }
      return g;
    },
    /**
     * Rows of shingles over a w × l rectangle in the xz plane, rows along x stacked toward +z, each
     * row's lower edge lifted so it overlaps the next. Nest it in a group turned onto the roof slope.
     * o.tile: split rows into tiles this wide (more detail, more triangles); default whole rows.
     */
    shingles(w, l, role, o = {}) {
      const g = place(new THREE.Group(), o);
      const row = o.row ?? 0.16;
      const n = Math.max(1, Math.round(l / row));
      const t = k.chunk(0.025);
      for (let i = 0; i < n; i++) {
        const z = (l / n) * (i + 0.5);
        const tiles = o.tile ? Math.max(1, Math.round(w / o.tile)) : 1;
        const shift = o.tile && i % 2 ? w / tiles / 2 : 0;
        // each row tilted so its lower edge stands proud of the row below
        for (let j = 0; j < tiles; j++) {
          const tw = w / tiles - (o.tile ? 0.012 : 0);
          const x = -w / 2 + (w / tiles) * (j + 0.5) + shift;
          if (x + tw / 2 > w / 2 + 1e-6) continue; // the offset row's last tile would hang past the side
          k.box(tw, t, (l / n) * 1.25, role, { at: [x, t * 0.6 + k.jit(0.005), z], rot: [-0.1 + k.jit(0.02), k.jit(0.02), 0], sharp: true, parent: g });
        }
      }
      return g;
    },
    /**
     * A face of masonry w wide and h high in the xy plane, standing on its base centre and facing +z
     * (stones stick out up to o.depth along +z): put one on each face of a wall body.
     * o.alt: a second role some stones take; o.course: course height.
     */
    stones(w, h, role, o = {}) {
      const g = place(new THREE.Group(), o);
      const course = o.course ?? 0.18;
      const rows = Math.max(1, Math.round(h / course));
      const depth = o.depth ?? 0.04;
      for (let r = 0; r < rows; r++) {
        const ch = h / rows;
        let x = -w / 2 + (r % 2 ? 0.12 + k.rand() * 0.08 : 0);
        if (x > -w / 2) k.box(x + w / 2 - 0.012, ch - 0.014, depth * (0.6 + 0.4 * k.rand()), o.alt && k.rand() < 0.3 ? o.alt : role, { at: [(x - w / 2) / 2, r * ch, 0], sharp: true, parent: g });
        while (x < w / 2 - 0.05) {
          const len = Math.min(0.22 + k.rand() * 0.16, w / 2 - x);
          k.box(len - 0.012, ch - 0.014, depth * (0.6 + 0.4 * k.rand()), o.alt && k.rand() < 0.3 ? o.alt : role, { at: [x + len / 2, r * ch + k.jit(0.004), 0], rot: [0, 0, k.jit(0.02)], sharp: true, parent: g });
          x += len;
        }
      }
      return g;
    },
    /**
     * Cut cutters out of target: doorways, recessed windows, a cannon's bore. Cutters are any
     * closed kit shapes, in target's parent or in a group of their own; they are removed once
     * used, and one that cuts nothing is an error. Rounded boxes cut square. Returns target.
     */
    /**
     * Smooth coherent noise in −1…1 at a point, the same for the same asset and seed: for
     * k.deform (dents, bulges, sagging) or anything that should vary smoothly over space.
     * Features are about 1 m apart: scale the point to change that, k.noise(x * 5, y * 5, z * 5).
     */
    noise(x, y, z) {
      noise ??= createNoise3D(random(seed * 13 + 5)); // its own stream: k.rand() keeps its sequence
      return noise(x, y, z);
    },
    /**
     * Moves every point of a closed kit shape, as Blender's deform modifiers do: bend, twist,
     * taper, sag, dent. warp(p) gets each point as [x, y, z] in the parent's frame and changes it
     * in place. The shape is first cut into triangles of about o.edge metres (default: its widest
     * side ÷ the style's facets) so it has points to move. o.smooth: smooth it first (k.smooth).
     */
    deform(part, warp, o = {}) {
      return remesh(part, o, (solid) => solid.warp(warp));
    },
    /**
     * Rounds every edge and corner of a closed kit shape by o.round metres (default a third of
     * its shortest side), as a bevel would, without swelling: the shape shrinks by r and grows
     * back by a ball of r. Anything thinner than 2r (a cone's tip, a thin fin) goes.
     */
    smooth(part, o = {}) {
      return remesh(part, { ...o, smooth: true });
    },
    /**
     * A branching wood grown from the base up, as one solid: a trunk `height` long and `radius`
     * thick at the foot that splits `o.levels` times (2) into `o.split` (3) branches each, leaving
     * at `o.spread` radians (0.6), each `o.shrink` (0.65) as long and `o.taper` (0.6) as thick as the
     * one it grows from. `o.lift` bends them up (+) or down (−) as they grow (0.15), `o.wobble`
     * crooks them (0.15), `o.lead` keeps a leader going straight up (a conifer, a poplar).
     * Returns { part, tips }: tips are the branch ends ({ at, dir, r }, in the parent's frame),
     * where the canopy goes. Thin branches get fewer sides; ~300–800 triangles for 2 levels.
     */
    branch(height, radius, role, o = {}) {
      const { levels = 2, split = 3, spread = 0.6, shrink = 0.65, taper = 0.6, lift = 0.15, wobble = 0.15, lead = false } = o;
      const up = new THREE.Vector3(0, 1, 0);
      const parts = [];
      const ends = [];
      // each piece turned on from the one before (not afresh from z), so their sides line up at the joint
      const segment = (p, turn, len, r0, r1, sides, back) => {
        const c = Manifold.cylinder(len + back, r0, r1, sides).translate([0, 0, -back]);
        const m = new THREE.Matrix4().compose(p, turn, new THREE.Vector3(1, 1, 1));
        parts.push(c.transform(m.elements));
        c.delete();
      };
      const grow = (p, dir, len, r, level, from) => {
        // the trunk at two thirds of the style's facets, each level two sides fewer, at least 4
        const sides = Math.max(4, Math.round(style.facets * 0.67) - 2 * level);
        const pieces = level < levels ? 2 : 1; // a bend in every branch but the twigs
        const end = r * (level < levels ? 0.8 : 0.45);
        let [q, d, rr] = [p.clone(), dir.clone(), r];
        let turn = new THREE.Quaternion().setFromUnitVectors(from.dir, d).multiply(from.turn);
        for (let s = 0; s < pieces; s++) {
          const was = d.clone();
          if (s) d.add(new THREE.Vector3(rand() - 0.5, rand() - 0.5, rand() - 0.5).multiplyScalar(2 * wobble)).addScaledVector(up, lift).normalize();
          if (s) turn = new THREE.Quaternion().setFromUnitVectors(was, d).multiply(turn);
          const r1 = r + ((end - r) * (s + 1)) / pieces;
          // each piece starts a little inside the one before, so bends and forks stay closed
          segment(q, turn, len / pieces, rr, r1, sides, level || s ? rr * 0.8 : 0);
          q = q.clone().addScaledVector(d, len / pieces);
          rr = r1;
        }
        if (level === levels) return ends.push({ at: q, dir: d, r: rr });
        // a direction square to d, to turn the children out from
        const side = new THREE.Vector3().crossVectors(d, Math.abs(d.y) < 0.9 ? up : new THREE.Vector3(1, 0, 0)).normalize();
        const around = rand() * Math.PI * 2;
        for (let i = 0; i < split; i++) {
          const leader = lead && i === 0;
          const axis = side.clone().applyAxisAngle(d, around + (i * Math.PI * 2) / split + (rand() - 0.5) * 0.6);
          const out = d.clone().applyAxisAngle(axis, leader ? 0 : spread * (0.8 + 0.4 * rand()));
          grow(q, out, len * (leader ? 0.85 : shrink) * (0.85 + 0.3 * rand()), rr * (leader ? 1 : taper), level + 1, { dir: d, turn });
        }
      };
      grow(new THREE.Vector3(), up.clone(), height, radius, 0, { dir: new THREE.Vector3(0, 0, 1), turn: new THREE.Quaternion() });
      const solid = Manifold.union(parts);
      for (const m of parts) m.delete();
      const part = put(toGeometry(lean(solid, radius * 0.05)), role, o);
      part.updateMatrix();
      const turnBy = new THREE.Matrix3().getNormalMatrix(part.matrix);
      const tips = ends.map(({ at, dir, r }) => ({ at: at.applyMatrix4(part.matrix).toArray(), dir: dir.applyMatrix3(turnBy).normalize().toArray(), r }));
      return { part, tips };
    },
    /**
     * The convex hull of points ([x, y, z]) and/or kit shapes (taken out of their parent), like
     * shrink-wrap over them: faceted rocks, crystals, gems, ice from 6–12 points, or one solid
     * spanning parts (two balls make a capsule). In the parent's frame; o places it as usual.
     */
    hull(items, role, o = {}) {
      const solids = [];
      const input = items.map((it) => {
        if (Array.isArray(it)) return it;
        const s = toSolid(it);
        it.removeFromParent();
        solids.push(s);
        return s;
      });
      const solid = Manifold.hull(input);
      for (const s of solids) s.delete();
      return put(toGeometry(solid), role, o);
    },
    carve(target, ...cutters) {
      let solid = toSolid(target);
      target.parent?.updateWorldMatrix(true, false);
      const frame = target.parent?.matrixWorld.clone().invert();
      for (const [i, c] of cutters.entries()) {
        // A rounded cutter carves fillets nobody sees into the wall, at ~200 triangles each: cut square.
        if (c.geometry instanceof RoundedBoxGeometry) {
          c.geometry.computeBoundingBox();
          const b = c.geometry.boundingBox;
          const size = b.getSize(new THREE.Vector3());
          const at = b.getCenter(new THREE.Vector3());
          c.geometry = new THREE.BoxGeometry(size.x, size.y, size.z).translate(at.x, at.y, at.z);
        }
        // in the target's frame, also when the cutter sits in a group of its own
        c.updateWorldMatrix(true, false);
        const cut = toSolid(c, frame ? frame.clone().multiply(c.matrixWorld) : undefined);
        const next = solid.subtract(cut);
        const gone = solid.volume() - next.volume();
        solid.delete();
        cut.delete();
        if (gone < 1e-7) throw new Error(`k.carve: cutter ${i + 1} ('${c.material.name}') cuts nothing out of the '${target.material.name}' part: it misses it`);
        solid = next;
        c.removeFromParent();
      }
      target.geometry = toGeometry(solid).applyMatrix4(target.matrix.clone().invert());
      return target;
    },
    /**
     * Shapes fused into one smooth solid, as if modelled in clay: canopies, rocks, mushrooms, snow,
     * creatures. Each shape is ['sphere', centre, r], ['ellipsoid', centre, [rx, ry, rz]],
     * ['capsule', end, end, r] or ['box', centre, [w, h, d], round], in the parent's frame (o.at
     * etc. then place the whole). o.blend: how far apart shapes melt together (metres, default
     * 0.08; 0 for a plain union). The mesh is as dense as the style's facets: clay in a smooth
     * style, chunky facets in a low-poly one (o.edge, an edge length in metres, to override).
     * o.lumpy: metres the surface dents in and out, for stone and earth (0.02–0.05; default 0).
     */
    fuse(shapes, role, o = {}) {
      const blend = o.blend ?? 0.08;
      const fields = shapes.map(([type, ...args]) => FIELDS[type](...args));
      const lumpy = o.lumpy ?? 0;
      const r2 = random(seed * 17 + ++lumps * 104729);
      const waves = Array.from({ length: 4 }, () => [new THREE.Vector3(r2() - 0.5, r2() - 0.5, r2() - 0.5).setLength(6 + r2() * 8), r2() * 6.3]);
      const sdf = ([x, y, z]) => {
        let d = fields[0](x, y, z);
        for (let i = 1; i < fields.length; i++) d = blend > 0 ? smin(d, fields[i](x, y, z), blend) : Math.min(d, fields[i](x, y, z));
        if (lumpy) d += (lumpy * waves.reduce((s, [f, ph]) => s + Math.sin(f.x * x + f.y * y + f.z * z + ph), 0)) / 4;
        return -d; // Manifold wants positive inside
      };
      const min = [Infinity, Infinity, Infinity];
      const max = [-Infinity, -Infinity, -Infinity];
      for (const [type, ...args] of shapes) {
        const [c, r] = REACH[type](...args);
        for (let i = 0; i < 3; i++) {
          min[i] = Math.min(min[i], c[i] - r[i] - blend);
          max[i] = Math.max(max[i], c[i] + r[i] + blend);
        }
      }
      const edge = o.edge ?? Math.max(...max.map((v, i) => v - min[i])) / style.facets;
      return put(toGeometry(lean(Manifold.levelSet(sdf, { min, max }, edge), o.simplify ?? edge * SIMPLIFY)), role, o);
    },
    /**
     * A fire `r` wide and `h` tall on its base: a tall glowing core (o.core, 'glow', which
     * `light: true` lights) with o.tongues (4) shorter tongues of flame leaning out round it,
     * flickering in the exported animation: each sways and stretches, the wave running up it.
     * ~150–250 triangles.
     */
    flame(r, h, role, o = {}) {
      const g = place(new THREE.Group(), o);
      const sides = Math.max(5, Math.round(style.facets * 0.6));
      const tongue = (rr, hh, part, at, rot, phase) => {
        const profile = [[0, 0], [rr * 0.8, hh * 0.12], [rr, hh * 0.28], [rr * 0.5, hh * 0.6], [rr * 0.15, hh * 0.85], [0, hh]];
        const geo = new THREE.LatheGeometry(profile.map(([x, y]) => new THREE.Vector2(x, y)), sides);
        loop(geo, ([, y]) => {
          const t = y / hh;
          return { amp: [rr * 0.5 * t * t, hh * 0.1 * t, rr * 0.35 * t * t], phase: phase + 3 * t };
        });
        put(geo, part, { at, rot, parent: g }).userData.waves = 8; // a flicker: eight to the loop
      };
      tongue(r * 0.6, h, o.core ?? 'glow', [0, 0, 0], [0, 0, 0], 0);
      const n = o.tongues ?? 4;
      for (let i = 0; i < n; i++) {
        const a = (i / n) * Math.PI * 2 + rand();
        // leaning out: turned about the axis square to the way it stands from the centre
        tongue(r * 0.55, h * (0.55 + 0.25 * rand()), role, [Math.cos(a) * r * 0.5, 0, -Math.sin(a) * r * 0.5], [0, a, -0.3], 1 + i * 1.7);
      }
      return g;
    },
    /**
     * Smoke rising from its base (a chimney's top, a fire): o.puffs (4) balls of o.r (0.07) m that
     * rise o.rise (0.6) m, swelling and then shrinking to nothing, one after another round the
     * exported loop. Role defaults to a light grey ('smoke' in the palette overrides it).
     */
    smoke(role = 'smoke', o = {}) {
      const g = place(new THREE.Group(), o);
      const { puffs = 4, r = 0.07, rise: height = 0.6 } = o;
      for (let i = 0; i < puffs; i++) {
        const m = this.blob(r * (0.8 + 0.4 * rand()), role, { detail: 1, parent: g });
        const rise = { height, phase: i / puffs, drift: [(rand() - 0.5) * 0.15, 0, (rand() - 0.5) * 0.15] };
        m.userData.rise = rise;
        // the still pose (what a file shows where nothing plays it): each puff where the loop starts it
        m.position.set(...risen(rise, rise.phase));
        m.scale.setScalar(swollen(rise.phase));
      }
      return g;
    },
    /**
     * A tuft of grass: o.blades (5) thin blades o.h (0.14) m tall leaning out from its base, one
     * mesh that sways in the wind in the exported animation (the sway runs across the tile by
     * where the tuft stands, so a field ripples). ~30 triangles.
     */
    tuft(role, o = {}) {
      const { blades = 5, h = 0.14 } = o;
      const at = o.at ?? [0, 0, 0];
      const parts = [];
      for (let i = 0; i < blades; i++) {
        const a = (i / blades) * Math.PI * 2 + rand();
        const hh = h * (0.7 + 0.6 * rand());
        parts.push(new THREE.ConeGeometry(0.022, hh, 3).translate(0, hh / 2, 0).scale(1, 1, 0.35).rotateZ(-(0.2 + 0.3 * rand())).rotateY(a).translate(Math.cos(a) * 0.015, 0, -Math.sin(a) * 0.015));
      }
      const geo = loop(mergeGeometries(parts), ([, y]) => ({ amp: [0.03 * (y / h) ** 2, 0, 0.012 * (y / h) ** 2], phase: 2 * Math.PI * (at[0] * 1.3 + at[2] * 0.7) }));
      const m = put(geo, role, o);
      m.userData.waves = 1;
      return m;
    },
    /**
     * Keep a part (or a group of them) a node of its own in the exported file, under this name, so
     * a game can move or hide it: a lid, a door, a wheel. It turns around its own origin: to hinge
     * it elsewhere, nest it in a group at the hinge and name the group.
     */
    part(name, part) {
      if (!/^[a-z0-9-]+$/.test(name)) throw new Error(`k.part '${name}': lowercase letters, digits, dashes`);
      part.name = name;
      part.userData.part = true;
      return part;
    },
    /**
     * A k.part() that also says how it moves (a lid, a door, a wheel, a crane): it turns about its own `axis` or, with
     * slide: true, moves along it. range: [min, max] from the pose it is built in, radians or
     * metres; none: it turns forever (a rotor, a wheel). Nest joints in each other: a chain follows.
     * Written on the file's node as `extras.joint` (Godot: `get_meta("extras").joint`).
     */
    joint(name, part, { axis = 'y', range = null, slide = false } = {}) {
      if (!['x', 'y', 'z'].includes(axis)) throw new Error(`k.joint '${name}': axis must be 'x', 'y' or 'z'`);
      if (range ? !(range.length === 2 && range.every(Number.isFinite) && range[0] <= 0 && range[1] >= 0) : slide)
        throw new Error(`k.joint '${name}': range must be [min, max] around 0, the built pose`);
      this.part(name, part).userData.joint = { axis, slide, range };
      return part;
    },
    /**
     * Mark a part that swings back and forth in the exported animation (flags, signs, a hanging
     * lantern): angle in radians either way, around its own axis ('x', 'y' or 'z') through its
     * origin. Pivot elsewhere: nest the part in a group at the pivot and swing the group.
     */
    swing(part, angle = 0.35, axis = 'y') {
      part.userData.swing = { angle, axis };
      return part;
    },
    /**
     * A 2D outline in the xy plane pushed out along z, centred on z. o.twist: degrees the far end
     * turns about the z axis (a twisted column, a screw); o.taper: the far end's scale, a number
     * or [x, y] (a tapering chimney, a horn; 0 meets in a point). Both turn and scale about the
     * outline's origin, so draw it around [0, 0]. o.round: metres every corner of the outline
     * rounds by, inside and out (a table top, a sign, a step; parts thinner than 2 × round go).
     * o.hull: the outline becomes the convex hull of its points (a slab or stone from a few
     * scattered points).
     */
    extrude(outline, depth, role, o = {}) {
      if (o.twist || o.taper !== undefined || o.round || o.hull) {
        // Manifold fills counter-clockwise outlines and cuts clockwise ones: wind them so
        const area = (pts) => pts.reduce((s, [x, y], i) => s + x * pts[(i + 1) % pts.length][1] - pts[(i + 1) % pts.length][0] * y, 0);
        const wind = (pts, ccw) => ((area(pts) > 0) === ccw ? pts : [...pts].reverse());
        let cs = new CrossSection([wind(outline, true), ...(o.holes ?? []).map((h) => wind(h, false))]);
        const swap = (next) => {
          cs.delete();
          cs = next;
        };
        if (o.hull) swap(cs.hull());
        // shrink and grow back rounds the outer corners; grow and shrink back the inner ones
        if (o.round) for (const d of [-o.round, o.round, o.round, -o.round]) swap(cs.offset(d, 'Round', 2, style.facets));
        // a slice every facet's worth of turn, so a twisted side stays a smooth spiral
        const steps = Math.ceil(Math.abs(o.twist ?? 0) / (360 / style.facets));
        const solid = cs.extrude(depth, steps, o.twist ?? 0, o.taper ?? 1, true);
        cs.delete();
        return put(toGeometry(solid), role, o);
      }
      const s = new THREE.Shape(outline.map(([x, y]) => new THREE.Vector2(x, y)));
      for (const hole of o.holes ?? []) s.holes.push(new THREE.Path(hole.map(([x, y]) => new THREE.Vector2(x, y))));
      const g = new THREE.ExtrudeGeometry(s, { depth, bevelEnabled: false }).translate(0, 0, -depth / 2);
      return put(g, role, o);
    },
  };
  return k;
}

/**
 * Which tile a water cell needs so the shore follows the land around it: [name, rotationY], or null
 * for a land cell. isWater(x, z) is the theme's own water test, true or false outside the map too.
 * shortcut: a one-cell-wide channel or a peninsula tip falls back to plain 'tile-water'; add
 * channel and tip tiles if a theme needs them.
 */
export function shoreAt(isWater, x, z) {
  if (!isWater(x, z)) return null;
  const corner = { '-x-z': 0, '-x+z': Math.PI / 2, '+x+z': Math.PI, '+x-z': -Math.PI / 2 };
  const land = [['-x', -1, 0], ['+x', 1, 0], ['-z', 0, -1], ['+z', 0, 1]].filter(([, dx, dz]) => !isWater(x + dx, z + dz)).map(([s]) => s);
  if (land.length === 1) return ['tile-shore', { '-z': 0, '-x': Math.PI / 2, '+z': Math.PI, '+x': -Math.PI / 2 }[land[0]]];
  if (land.length === 2 && land.join('') in corner) return ['tile-shore-outer', corner[land.join('')]];
  if (land.length === 0) {
    const diag = [['-x-z', -1, -1], ['-x+z', -1, 1], ['+x+z', 1, 1], ['+x-z', 1, -1]].filter(([, dx, dz]) => !isWater(x + dx, z + dz));
    if (diag.length === 1) return ['tile-shore-inner', corner[diag[0][0]]];
  }
  return ['tile-water', 0];
}

/**
 * The collider of something walked along its length (z): a bridge, a pier, a jetty. A deck at
 * `deck` metres, a ramp up to it from the ground at each end (an engine's player cannot climb a
 * step of more than a few centimetres) and, if `rails` > 0, a rail that tall along each side.
 * Use it as the asset's `collider`. Entries marked walk are floors: the studio walks on them.
 */
export function walkway({ width, length, deck, ramp = 0.4, rails = 0 }) {
  const t = 0.04; // thickness of the deck and the ramps
  const slope = Math.atan2(deck, ramp);
  const run = Math.hypot(ramp, deck);
  const list = [{ size: [width, t, length - 2 * ramp], at: [0, deck - t / 2, 0], walk: true }];
  for (const s of [-1, 1]) {
    // the ramp's top face runs from the deck's end down to the ground at the asset's end
    const mid = [0, deck / 2, s * (length / 2 - ramp / 2)];
    const n = [0, Math.cos(slope), s * Math.sin(slope)]; // its top face's normal
    list.push({ size: [width, t, run], at: mid.map((v, i) => v - (n[i] * t) / 2), rot: [s * slope, 0, 0], walk: true });
  }
  if (rails > 0) for (const s of [-1, 1]) list.push({ size: [0.06, rails, length], at: [s * (width / 2 + 0.03), rails / 2, 0] });
  return list;
}

/**
 * The collider of a low floor you step onto from any side: a landing pad, a stage, a dais. A deck
 * at `deck` metres over `width` × `depth` (ramps included) and a ramp down from each of its four
 * edges; the corners between ramps are left open (a step of `deck`, so keep it low).
 */
export function platform({ width, depth, deck, ramp = 0.4 }) {
  const list = walkway({ width: width - 2 * ramp, length: depth, deck, ramp });
  const t = list[0].size[1];
  const slope = Math.atan2(deck, ramp);
  for (const s of [-1, 1]) {
    // as walkway()'s ramps, turned to run along x
    const n = [s * Math.sin(slope), Math.cos(slope), 0];
    const mid = [s * (width / 2 - ramp / 2), deck / 2, 0];
    list.push({ size: [Math.hypot(ramp, deck), t, depth - 2 * ramp], at: mid.map((v, i) => v - (n[i] * t) / 2), rot: [0, 0, -s * slope], walk: true });
  }
  return list;
}

