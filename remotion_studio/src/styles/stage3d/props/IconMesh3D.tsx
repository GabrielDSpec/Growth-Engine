import React, { useMemo } from 'react';
import * as THREE from 'three';
import { SVGLoader } from 'three/examples/jsm/loaders/SVGLoader.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { iconPath } from '../../primitives/icons';
import { Mat, useLook } from '../kit';

/** Meia largura do traço, na malha 100×100 dos ícones. */
const STROKE = 5.5;

interface Solid {
  /** Traços em relevo. */
  relief: THREE.BufferGeometry;
  /** Miolo dos contornos fechados, mais fino, atrás do relevo. */
  body: THREE.BufferGeometry | null;
}

const made = new Map<string, Solid | null>();

/** Contornos do caminho, com Y para cima e sem pontos colados. */
function outlines(d: string): { points: THREE.Vector2[]; closed: boolean }[] {
  const parsed = new SVGLoader().parse(`<svg xmlns="http://www.w3.org/2000/svg"><path d="${d.replace(/"/g, '')}"/></svg>`);
  return parsed.paths.flatMap((path) => path.subPaths.map((sub) => {
    const points: THREE.Vector2[] = [];
    for (const p of sub.getPoints(6)) {
      const q = new THREE.Vector2(p.x, 100 - p.y);
      if (!points.length || points[points.length - 1].distanceTo(q) > 2.5) points.push(q);
    }
    const closed = points.length > 3 && (sub.autoClose || points[0].distanceTo(points[points.length - 1]) < 4);
    return { points, closed };
  })).filter((o) => o.points.length);
}

/** Traço de um ponto a outro, com as pontas redondas. */
function capsule(a: THREE.Vector2, b: THREE.Vector2): THREE.Shape {
  const angle = Math.atan2(b.y - a.y, b.x - a.x);
  const shape = new THREE.Shape();
  shape.absarc(a.x, a.y, STROKE, angle + Math.PI / 2, angle + Math.PI * 1.5, false);
  shape.absarc(b.x, b.y, STROKE, angle - Math.PI / 2, angle + Math.PI / 2, false);
  return shape;
}

const extrude = (shapes: THREE.Shape[], depth: number, bevel: boolean) => shapes.map(
  (shape) => new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: bevel, bevelThickness: 2.4, bevelSize: 1.6, bevelSegments: 1, curveSegments: 3 }),
);

/** O desenho vira peça: centrada em X e Z, base em y = 0, maior lado igual a 1. */
function build(d: string, bevel: boolean): Solid | null {
  const lines = outlines(d);
  const strokes = lines.flatMap(({ points, closed }) => {
    const path = closed ? [...points, points[0]] : points.length > 1 ? points : [points[0], points[0].clone().addScalar(0.1)];
    return path.slice(1).map((p, i) => capsule(path[i], p));
  });
  if (!strokes.length) return null;
  const relief = mergeGeometries(extrude(strokes, 16, bevel));
  const fills = extrude(lines.filter((o) => o.closed).map((o) => new THREE.Shape(o.points)), 7, false);
  const body = fills.length ? mergeGeometries(fills) : null;
  if (!relief) return null;
  relief.computeBoundingBox();
  const box = relief.boundingBox as THREE.Box3;
  const k = 1 / Math.max(1, box.max.x - box.min.x, box.max.y - box.min.y);
  const [x, y] = [-(box.min.x + box.max.x) / 2, -box.min.y];
  relief.translate(x, y, -8).scale(k, k, k);
  body?.translate(x, y, -3.5).scale(k, k, k);
  return { relief, body };
}

export function iconSolid(d: string, bevel: boolean): Solid | null {
  const key = `${bevel}|${d}`;
  if (!made.has(key)) made.set(key, build(d, bevel));
  return made.get(key) || null;
}

/** Objeto sem receita própria: o ícone dele em volume de verdade, com frente, laterais e verso. */
export const IconMesh3D: React.FC<{ kind: string; w: number; h: number; d?: number; body?: string; relief?: string }> = ({ kind, w, h, d, body = '#9A6B3C', relief = '#F2D68F' }) => {
  const { finish, kind: rig } = useLook();
  const path = iconPath(kind);
  const flat = rig === 'voxel' || finish === 'texel' || finish === 'facet';
  const solid = useMemo(() => iconSolid(path, !flat), [path, flat]);
  if (!solid) return null;
  const size = Math.min(w, h);
  const scale: [number, number, number] = [size, size, d ? Math.max(size, d * 3) : size];
  return (
    <group scale={scale}>
      <mesh geometry={solid.relief}><Mat color={relief} /></mesh>
      {solid.body ? <mesh geometry={solid.body}><Mat color={body} side={THREE.DoubleSide} /></mesh> : null}
    </group>
  );
};
