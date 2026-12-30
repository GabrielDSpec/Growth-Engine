import * as THREE from 'three';

/** An asset's triangles and size, and the engine rule it breaks, if any: `broken` says which. */
export function check(asset, obj) {
  // precise: measure the vertices, not the box around each rotated part's box (that overstates by up to √2).
  const b = new THREE.Box3().setFromObject(obj, true);
  const eps = 0.011;
  let broken = null;
  if (asset.kind === 'tile') {
    if (Math.abs(b.min.x + 0.5) > eps || Math.abs(b.max.x - 0.5) > eps || Math.abs(b.min.z + 0.5) > eps || Math.abs(b.max.z - 0.5) > eps)
      broken = `a tile must span exactly -0.5..0.5 on x and z (got ${b.min.x.toFixed(3)}..${b.max.x.toFixed(3)}, ${b.min.z.toFixed(3)}..${b.max.z.toFixed(3)})`;
  } else {
    const base = asset.base ?? 0; // floating assets sit their hull below the water surface
    if (Math.abs(b.min.y - base) > 0.03) broken = `base must sit at y = ${base} (got ${b.min.y.toFixed(3)})`;
    const [fw, fd] = asset.footprint;
    if (b.max.x - b.min.x > fw + 0.25 || b.max.z - b.min.z > fd + 0.25)
      broken = `${(b.max.x - b.min.x).toFixed(2)}×${(b.max.z - b.min.z).toFixed(2)} spills past its ${fw}×${fd} footprint (allowed: up to 0.25 m more in total on each axis)`;
  }
  let tris = 0;
  obj.traverse((m) => {
    if (m.isMesh) tris += (m.geometry.index ? m.geometry.index.count : m.geometry.attributes.position.count) / 3;
  });
  return { tris, size: b.getSize(new THREE.Vector3()), broken };
}
