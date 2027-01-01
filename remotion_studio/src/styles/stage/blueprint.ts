/**
 * Blueprint de objeto inédito (`core/video_factory/blueprint.py`) em contas puras: a silhueta de frente de cada peça,
 * para o 2D pintar e os testes medirem. Unidades de mundo, base em y = 0.
 */
import type { Blueprint, BlueprintPart } from '../../types';

export type Point = [x: number, y: number];

export interface Outline {
  /** Contorno externo e, no anel, o furo. */
  rings: Point[][];
  color: string;
  depth: number;
}

type V = [number, number, number];

const ring = (n: number, rx: number, rz: number, y: number): V[] => Array.from({ length: n }, (_, i) => [Math.cos((i / n) * Math.PI * 2) * rx, y, Math.sin((i / n) * Math.PI * 2) * rz]);

/** Vértices de uma peça, no seu próprio eixo. */
function cloud({ shape, size: [w, h, d] }: BlueprintPart): V[] {
  const [x, y, z] = [w / 2, h / 2, d / 2];
  if (shape === 'box') return [-x, x].flatMap((a) => [-y, y].flatMap((b) => [-z, z].map((c): V => [a, b, c])));
  if (shape === 'cylinder') return [...ring(16, x, z, -y), ...ring(16, x, z, y)];
  if (shape === 'cone') return [...ring(16, x, z, -y), [0, y, 0]];
  const dome = (centre: number, ry: number): V[] => [-1, -0.7, -0.35, 0, 0.35, 0.7, 1].flatMap((k) => {
    const r = Math.sqrt(1 - k * k);
    return ring(14, x * r, z * r, centre + k * ry);
  });
  if (shape === 'sphere') return dome(0, y);
  const cap = Math.min(x, y);
  return [...dome(y - cap, cap), ...dome(cap - y, cap)];
}

function turned([x, y, z]: V, [a, b, c]: V): V {
  const rad = Math.PI / 180;
  // Ordem XYZ do three.js: o vetor gira primeiro em Z, depois em Y e por último em X.
  [x, y] = [x * Math.cos(c * rad) - y * Math.sin(c * rad), x * Math.sin(c * rad) + y * Math.cos(c * rad)];
  [x, z] = [x * Math.cos(b * rad) + z * Math.sin(b * rad), z * Math.cos(b * rad) - x * Math.sin(b * rad)];
  [y, z] = [y * Math.cos(a * rad) - z * Math.sin(a * rad), y * Math.sin(a * rad) + z * Math.cos(a * rad)];
  return [x, y, z];
}

/** Casca convexa (cadeia monótona) dos pontos projetados. */
export function hull(points: Point[]): Point[] {
  const sorted = [...points].sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const cross = (o: Point, a: Point, b: Point) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const half = (list: Point[]) => {
    const out: Point[] = [];
    for (const p of list) {
      while (out.length > 1 && cross(out[out.length - 2], out[out.length - 1], p) <= 1e-12) out.pop();
      out.push(p);
    }
    return out.slice(0, -1);
  };
  return [...half(sorted), ...half([...sorted].reverse())];
}

function ringsOf(part: BlueprintPart): Point[][] {
  const place = (list: V[]) => list.map((v) => turned(v, part.turn as V)).map(([x, y]): Point => [x + part.at[0], y + part.at[1]]);
  if (part.shape !== 'torus') return [hull(place(cloud(part)))];
  const [w, h, d] = part.size;
  const tube = Math.min(d, w / 3, h / 3);
  const outer = hull(place(ring(24, w / 2, h / 2, 0).map(([x, , z]): V => [x, z, 0])));
  const inner = hull(place(ring(24, w / 2 - tube, h / 2 - tube, 0).map(([x, , z]): V => [x, z, 0])));
  return [outer, inner];
}

/** Silhuetas de frente, do fundo para a frente. */
export function outlines(data: Blueprint): Outline[] {
  // A frente de cada peça conta depois do giro: um cilindro deitado é fino em z, não largo.
  const front = (part: BlueprintPart) => part.at[2] + Math.max(...cloud(part).map((v) => turned(v, part.turn as V)[2]));
  return data.parts.map((part) => ({ rings: ringsOf(part), color: part.color, depth: front(part) })).sort((a, b) => a.depth - b.depth);
}
