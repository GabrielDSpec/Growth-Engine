// What an exported file is made of: an asset is built from dozens of small parts, but an engine
// draws each mesh on its own, so the still ones are joined, one mesh per material.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

/**
 * Joins the still meshes of one material, in place. What moves stays apart: animated nodes, and
 * k.part()s, each with its own joined meshes inside; morphing parts that move alike (the tufts of a
 * tile) are joined too. keepParts: joins nothing. Either way every mesh gets a name of its own, its
 * material's: wood, wood-2, …
 * → the clip to export: without the tracks of the morphing parts joined into another.
 */
export function mergeParts(obj, clip, keepParts = false) {
  const moving = new Set(clip?.tracks.map((t) => t.name.split('.')[0]));
  const apart = (o) => o === obj || o.userData.part || moving.has(o.name);
  if (!keepParts) {
    obj.updateMatrixWorld(true);
    clip = mergeMorphs(obj, clip, apart);
    const joined = new Map();
    const still = [];
    obj.traverse((m) => {
      if (!m.isMesh || apart(m) || m.geometry.morphAttributes.position) return;
      let home = m.parent;
      while (!apart(home)) home = home.parent;
      const to = home.matrixWorld.clone().invert().multiply(m.matrixWorld);
      if (to.determinant() < 0) return; // mirrored: baking it in would turn its faces inside out
      const key = [home.uuid, m.material.uuid, Boolean(m.geometry.index), ...Object.keys(m.geometry.attributes).sort()].join();
      if (!joined.has(key)) joined.set(key, { home, material: m.material, geometries: [] });
      joined.get(key).geometries.push(m.geometry.clone().applyMatrix4(to));
      still.push(m);
    });
    for (const m of still) {
      // a joined mesh may still carry a part: its place is kept, its shape is not
      if (m.children.length) m.parent.add(placeOf(m).add(...m.children));
      m.removeFromParent();
    }
    for (const { home, material, geometries } of joined.values()) home.add(new THREE.Mesh(mergeGeometries(geometries), material));
    const prune = (o) => {
      for (const c of [...o.children]) prune(c);
      if (!o.children.length && !apart(o) && !o.isMesh && !o.isLight) o.removeFromParent();
    };
    prune(obj);
  }
  const names = new Set();
  obj.traverse((o) => {
    if (o.userData.part && names.has(o.name)) throw new Error(`${obj.name}: two parts named '${o.name}'`);
    if (o.name) names.add(o.name);
  });
  obj.traverse((m) => {
    delete m.userData.part; // not for the file's extras
    if (!m.isMesh || m.name) return;
    for (let i = 1; !m.name; i++) {
      const name = i === 1 ? m.material.name : `${m.material.name}-${i}`;
      if (!names.has(name)) names.add((m.name = name));
    }
  });
  return clip;
}

/**
 * Joins the morphing meshes of one material that play the same weights: an engine cannot instance a
 * morphing mesh, so each tuft of each tile would be a draw call. Each one's phase is in its targets,
 * so one pair of weights moves them all as before. clip is shared between exports: not changed.
 */
function mergeMorphs(obj, clip, apart) {
  const tracks = new Map(); // node name → its tracks
  for (const t of clip?.tracks ?? []) {
    const [node] = t.name.split('.');
    tracks.set(node, [...(tracks.get(node) ?? []), t]);
  }
  const alike = new Map();
  obj.traverse((m) => {
    const own = tracks.get(m.name);
    if (!m.isMesh || !m.geometry.morphAttributes.position || m.userData.part || m.children.length || !own?.every((t) => t.name.includes('.morphTargetInfluences'))) return;
    let home = m.parent;
    while (!apart(home)) home = home.parent;
    const to = home.matrixWorld.clone().invert().multiply(m.matrixWorld);
    if (to.determinant() < 0) return; // mirrored, as above
    const weights = own.map((t) => [t.name.slice(m.name.length), ...t.times, ...t.values]);
    const key = [home.uuid, m.material.uuid, Boolean(m.geometry.index), m.geometry.morphTargetsRelative, ...Object.keys(m.geometry.attributes).sort(), ...weights].join();
    if (!alike.has(key)) alike.set(key, []);
    alike.get(key).push({ m, home, to });
  });
  const gone = new Set();
  for (const group of alike.values()) {
    if (group.length < 2) continue;
    const [{ m: first, home }] = group;
    const geometry = mergeGeometries(group.map(({ m, to }) => moved(m.geometry, to)));
    geometry.morphTargetsRelative = first.geometry.morphTargetsRelative; // mergeGeometries drops it
    const joined = new THREE.Mesh(geometry, first.material);
    joined.name = first.name; // its tracks now play the whole group
    joined.morphTargetInfluences = [...first.morphTargetInfluences];
    for (const { m } of group) {
      if (m !== first) gone.add(m.name);
      m.removeFromParent();
    }
    home.add(joined);
  }
  return gone.size ? new THREE.AnimationClip(clip.name, clip.duration, clip.tracks.filter((t) => !gone.has(t.name.split('.')[0]))) : clip;
}

/** A copy of g placed by `to`, its morph targets (offsets, which applyMatrix4 leaves alone) turned with it. */
function moved(g, to) {
  const out = g.clone().applyMatrix4(to);
  const linear = new THREE.Matrix3().setFromMatrix4(to);
  // the normals' matrix without its size: a part scaled evenly keeps its normals' offsets
  const turn = new THREE.Matrix3().getNormalMatrix(to).multiplyScalar(Math.cbrt(to.determinant()));
  for (const a of out.morphAttributes.position) a.applyMatrix3(linear);
  for (const a of out.morphAttributes.normal ?? []) a.applyMatrix3(turn);
  return out;
}

function placeOf(m) {
  const g = new THREE.Group();
  g.applyMatrix4(m.matrix);
  return g;
}

/** A GLTFExporter plugin: leaves out what three writes and glTF does not ask for. */
export class Trim {
  constructor(writer) {
    this.writer = writer;
    this.name = 'trim';
  }
  afterParse() {
    const { json, extensionsUsed } = this.writer;
    // bounds are required on positions and animation times only. Dropped from what is known to be
    // something else: a hull collider's mesh is written after this runs, so its positions are not listed yet
    const unbounded = new Set();
    for (const { primitives } of json.meshes ?? [])
      for (const p of primitives) {
        unbounded.add(p.indices);
        for (const attributes of [p.attributes, ...(p.targets ?? [])])
          for (const [k, i] of Object.entries(attributes)) if (k !== 'POSITION') unbounded.add(i);
      }
    for (const a of json.animations ?? []) for (const s of a.samplers) unbounded.add(s.output);
    json.accessors?.forEach((a, i) => {
      if (unbounded.has(i)) for (const k of ['min', 'max']) delete a[k];
    });
    const strength = 'KHR_materials_emissive_strength';
    let used = false;
    for (const m of json.materials ?? []) {
      if (m.extensions?.[strength]?.emissiveStrength !== 0) used ||= Boolean(m.extensions?.[strength]);
      else if (delete m.extensions[strength] && !Object.keys(m.extensions).length) delete m.extensions;
    }
    if (!used) delete extensionsUsed[strength];
  }
}
