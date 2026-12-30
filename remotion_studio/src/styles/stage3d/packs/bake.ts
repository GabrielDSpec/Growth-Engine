import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import type { Mood3D } from '../worlds/shared';
import type { PackMeta, Placed } from './recipes';

export interface PackLight {
  role: string;
  at: THREE.Vector3;
}

export interface Baked {
  /** Um desenho por material: o cenário inteiro custa poucas chamadas. */
  groups: { role: string; geometry: THREE.BufferGeometry }[];
  lights: PackLight[];
}

/** Cor, força e alcance da luz que cada material aceso joga no cenário. */
export const LAMPS: Record<string, { color: string; k: number; range: number }> = {
  glowLamp: { color: '#FFB469', k: 2.1, range: 6.5 },
  glowNeon: { color: '#2FE0FF', k: 1, range: 4.2 },
  glowRed: { color: '#FF3148', k: 0.6, range: 2.6 },
  glowScreen: { color: '#8FC0FF', k: 1.25, range: 4.4 },
  glowTube: { color: '#E2F3CF', k: 1.35, range: 5.6 },
  glowExit: { color: '#35E07A', k: 1.2, range: 4.6 },
};
/** Maior aresta sem corte: sem vértices no meio, a parede não teria onde receber a luz. */
const MAX_EDGE = 1.15;

/** Corta triângulos grandes ao meio pela aresta mais longa. Os vértices vêm soltos, três a três. */
function subdivide(p: number[], n: number[], c: number[]): [number[], number[], number[]] {
  const out: [number[], number[], number[]] = [[], [], []];
  const stack: number[][] = [];
  for (let i = 0; i < p.length; i += 9) stack.push([...p.slice(i, i + 9), ...n.slice(i, i + 9), ...c.slice(i, i + 9)]);
  while (stack.length) {
    const t = stack.pop() as number[];
    const edge = (a: number, b: number) => Math.hypot(t[a * 3] - t[b * 3], t[a * 3 + 1] - t[b * 3 + 1], t[a * 3 + 2] - t[b * 3 + 2]);
    const sides = [edge(0, 1), edge(1, 2), edge(2, 0)];
    const long = sides.indexOf(Math.max(...sides));
    if (sides[long] <= MAX_EDGE) {
      [0, 1, 2].forEach((k) => out[k].push(...t.slice(k * 9, k * 9 + 9)));
      continue;
    }
    const [a, b, o] = [long, (long + 1) % 3, (long + 2) % 3];
    const corner = (i: number) => [0, 1, 2].map((k) => t.slice(k * 9 + i * 3, k * 9 + i * 3 + 3));
    const [A, B, O] = [corner(a), corner(b), corner(o)];
    const M = A.map((v, k) => v.map((x, j) => (x + B[k][j]) / 2));
    for (const tri of [[A, M, O], [M, B, O]]) stack.push([0, 1, 2].flatMap((k) => tri.flatMap((v) => v[k])));
  }
  return out;
}

/** O triângulo do vértice `i` olha para baixo. */
const facesDown = (normal: THREE.BufferAttribute | THREE.InterleavedBufferAttribute, i: number) => [0, 1, 2].every((k) => normal.getY(i - (i % 3) + k) < -0.5);

/** Junta as peças por material e grava a iluminação nos vértices, como os jogos de console faziam. */
export function bakePack(scenes: Map<string, THREE.Object3D>, meta: PackMeta, placed: Placed[], mood: Mood3D): Baked {
  const parts = new Map<string, { p: number[]; n: number[]; c: number[] }>();
  const lights: PackLight[] = [];
  const v = new THREE.Vector3();
  for (const item of placed) {
    const scene = scenes.get(item.file);
    if (!scene) continue;
    const lit = Boolean(meta.assets.find((a) => a.name === item.file.replace(/-\d+$/, '') || a.name === item.file)?.light);
    const place = new THREE.Matrix4().compose(new THREE.Vector3(item.x, item.y, item.z), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), item.rot), new THREE.Vector3(item.sx, 1, 1));
    scene.updateMatrixWorld(true);
    scene.traverse((node) => {
      const mesh = node as THREE.Mesh;
      if (!mesh.isMesh) return;
      const material = mesh.material as THREE.MeshStandardMaterial;
      const role = material.name;
      const g = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry;
      const matrix = new THREE.Matrix4().multiplyMatrices(place, mesh.matrixWorld);
      const normal = new THREE.Matrix3().getNormalMatrix(matrix);
      const [pos, nor, col] = [g.getAttribute('position'), g.getAttribute('normal'), g.getAttribute('color')];
      const bin = parts.get(role) || { p: [], n: [], c: [] };
      parts.set(role, bin);
      const box = new THREE.Box3();
      for (let i = 0; i < pos.count; i += 1) {
        // O teto só existe visto de baixo: a câmera alta enxerga o cômodo por cima dele.
        if (role === 'ceiling' && !facesDown(nor, i)) continue;
        v.fromBufferAttribute(pos, i).applyMatrix4(matrix);
        box.expandByPoint(v);
        bin.p.push(v.x, v.y, v.z);
        v.fromBufferAttribute(nor, i).applyMatrix3(normal).normalize();
        bin.n.push(v.x, v.y, v.z);
        const glow = role.startsWith('glow');
        const base = material.color;
        bin.c.push(base.r * (glow || !col ? 1 : col.getX(i)), base.g * (glow || !col ? 1 : col.getY(i)), base.b * (glow || !col ? 1 : col.getZ(i)));
      }
      if (lit && LAMPS[role]) lights.push({ role, at: box.getCenter(new THREE.Vector3()) });
    });
  }

  const [sky, ground, k] = mood.ambient;
  const up = new THREE.Color(sky).multiplyScalar(k);
  const down = new THREE.Color(ground).multiplyScalar(k);
  const sun = new THREE.Color(mood.sun[0]).multiplyScalar(mood.sun[1]);
  const sunAt = new THREE.Vector3(mood.sun[2], mood.sun[3], mood.sun[4]).normalize();
  const lamps = lights.map((l) => ({ at: l.at, range: LAMPS[l.role].range, color: new THREE.Color(LAMPS[l.role].color).multiplyScalar(LAMPS[l.role].k) }));

  const groups = [...parts.entries()].sort(([a], [b]) => (a < b ? -1 : 1)).map(([role, raw]) => {
    const glow = role.startsWith('glow');
    const [p, n, c] = glow ? [raw.p, raw.n, raw.c] : subdivide(raw.p, raw.n, raw.c);
    const uv: number[] = [];
    for (let i = 0; i < p.length; i += 3) {
      const [x, y, z, nx, ny, nz] = [p[i], p[i + 1], p[i + 2], n[i], n[i + 1], n[i + 2]];
      // Textura projetada pela face: um metro de cenário é uma repetição.
      const [ax, ay, az] = [Math.abs(nx), Math.abs(ny), Math.abs(nz)];
      if (ay >= ax && ay >= az) uv.push(x, z);
      else if (ax >= az) uv.push(z, y);
      else uv.push(x, y);
      if (glow) continue;
      const t = ny * 0.5 + 0.5;
      const s = Math.max(0, nx * sunAt.x + ny * sunAt.y + nz * sunAt.z);
      const light = [0, 1, 2].map((ch) => {
        const key = (['r', 'g', 'b'] as const)[ch];
        return down[key] + (up[key] - down[key]) * t + sun[key] * s;
      });
      for (const lamp of lamps) {
        const [dx, dy, dz] = [lamp.at.x - x, lamp.at.y - y, lamp.at.z - z];
        const d = Math.hypot(dx, dy, dz) || 1e-3;
        if (d >= lamp.range) continue;
        const face = 0.3 + 0.7 * Math.max(0, (nx * dx + ny * dy + nz * dz) / d);
        const fade = (1 - (d / lamp.range) ** 2) ** 2 * face;
        light[0] += lamp.color.r * fade;
        light[1] += lamp.color.g * fade;
        light[2] += lamp.color.b * fade;
      }
      for (let ch = 0; ch < 3; ch += 1) c[i + ch] = Math.min(1.4, c[i + ch] * light[ch]);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
    geometry.setAttribute('color', new THREE.Float32BufferAttribute(c, 3));
    geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    return { role, geometry: mergeGeometries([geometry]) };
  });
  return { groups, lights };
}
