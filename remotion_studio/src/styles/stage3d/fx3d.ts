import { clamp01, lerp } from '../primitives/timing';
import { aura, bounce, drops, dust } from '../stage/particles';
import type { Bit, V3 } from './kit';

// Partículas 3D: funções puras de (tempo, semente) que devolvem posições prontas para `Swarm`.

const TAU = Math.PI * 2;

/** Radiação que sobe em espiral em volta do corpo de altura `h`. */
export const auraBits = (sec: number, x: number, h: number, seed: number): Bit[] =>
  aura(24, sec, seed).map((q, i) => {
    const angle = (i / 24) * TAU + sec * 0.7;
    return { p: [x + q.x * h * 0.72, Math.max(0.05, h * 0.5 - q.y * h * 0.62), Math.sin(angle) * h * 0.4], s: h * 0.042 * q.r * Math.max(0.05, q.alpha), turn: sec * 2 + i };
  });

/** Poeira solta pelos pés de quem corre. */
export const dustBits = (sec: number, x: number, back: number, k: number, seed: number): Bit[] =>
  dust(12, sec, seed).map((q, i) => ({ p: [x + back * (6 + q.x) * k, 0.03 - q.y * k, ((i % 5) - 2) * 0.09], s: q.r * k * 2.1 * Math.max(0.05, q.alpha * 1.4), turn: i + sec }));

/** Gotas do chuveiro ao chão, esticadas pela queda. */
export const dropBits = (sec: number, x: number, top: number, spread: number, voxel: boolean): Bit[] =>
  drops(voxel ? 60 : 72, sec, 3).map((q, i) => ({
    p: [x + q.x * spread, lerp(top, 0.03, q.y), Math.sin(i * 2.4) * spread * (0.4 + q.y * 0.5) + 0.1],
    s: voxel ? 0.055 * q.r : ([0.018 * q.r, 0.09 + q.y * 0.08, 0.018 * q.r] as V3),
  }));

/** Respingos que saltam do piso. */
export const splashBits = (sec: number, x: number, spread: number): Bit[] =>
  Array.from({ length: 18 }, (_, i) => {
    const life = (sec * 2.4 + i * 0.37) % 1;
    const a = i * 2.4;
    const r = spread * (0.5 + life * 0.8);
    return { p: [x + Math.cos(a) * r, 0.03 + Math.sin(life * Math.PI) * 0.16, Math.sin(a) * r + 0.1], s: 0.04 * (1 - life) + 0.004 };
  });

/** Alfa: bolinhas que batem na pele em `x1` e voltam, perdendo força. */
export function alphaBits(sec: number, x0: number, x1: number, y: number, tall: number): { bits: Bit[]; hits: { p: V3; k: number }[] } {
  const list = bounce(11, sec, 11).map((q, i) => ({ q, p: [lerp(x0, x1, q.x), Math.max(0.06, y - q.y * tall * 0.55), 0.3 + ((i % 3) - 1) * 0.1] as V3 }));
  return {
    bits: list.map(({ q, p }, i) => ({ p, s: 0.115 * q.r * Math.max(0.05, q.alpha), turn: sec * 5 + i })),
    hits: list.filter(({ q }) => q.hit > 0).map(({ q, p }) => ({ p, k: q.hit })),
  };
}

/** Gama: onda que avança sem parar e atravessa o corpo. */
export const gammaBits = (sec: number, x0: number, x1: number, y: number, size: number): Bit[] => {
  const n = Math.min(150, Math.max(12, Math.round(Math.abs(x1 - x0) / (size * 0.95))));
  const dir = Math.sign(x1 - x0) || 1;
  return Array.from({ length: n }, (_, i) => {
    const x = lerp(x0, x1, i / (n - 1));
    return { p: [x, y + Math.sin(x * 13 - sec * 16 * dir) * 0.065, 0.12], s: size * (0.8 + 0.4 * clamp01(Math.sin(x * 3 - sec * 12 * dir))) };
  });
};
