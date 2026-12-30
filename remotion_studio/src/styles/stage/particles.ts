import { clamp01, easeOut, hash, lerp } from '../primitives/timing';

// Toda partícula é função pura de (tempo, semente): qualquer quadro pode ser renderizado sozinho.
export interface Particle {
  x: number;
  y: number;
  r: number;
  alpha: number;
}

const fract = (v: number) => v - Math.floor(v);

/** Aura que sobe em volta do corpo; coordenadas relativas ao centro, em unidades do raio. */
export function aura(n: number, sec: number, seed: number): Particle[] {
  return Array.from({ length: n }, (_, i) => {
    const life = fract(sec * (0.35 + hash(i, seed) * 0.3) + hash(i, seed + 1));
    const angle = hash(i, seed + 2) * Math.PI * 2 + sec * (hash(i, seed + 3) - 0.5);
    const reach = 0.55 + life * 0.6;
    return { x: Math.cos(angle) * reach * 0.8, y: Math.sin(angle) * reach - life * 0.35, r: lerp(1, 0.3, life) * (0.6 + hash(i, seed + 4)), alpha: Math.sin(life * Math.PI) };
  });
}

/** Poeira que sai do chão para trás e assenta; em unidades do ator. */
export function dust(n: number, sec: number, seed: number): Particle[] {
  return Array.from({ length: n }, (_, i) => {
    const life = fract(sec * 1.3 + hash(i, seed));
    return { x: (hash(i, seed + 1) - 0.35) * 34 * easeOut(life), y: -hash(i, seed + 2) * 16 * Math.sin(life * Math.PI * 0.8), r: 1.4 + life * 4 * hash(i, seed + 3), alpha: (1 - life) * 0.65 };
  });
}

/** Gotas de 0 (chuveiro) a 1 (chão), com espalhamento lateral de -1 a 1. */
export function drops(n: number, sec: number, seed: number): Particle[] {
  return Array.from({ length: n }, (_, i) => {
    const life = fract(sec * (1.5 + hash(i, seed) * 0.5) + hash(i, seed + 1));
    return { x: (hash(i, seed + 2) * 2 - 1) * (0.35 + life * 0.65), y: life * life * 0.55 + life * 0.45, r: 0.7 + hash(i, seed + 3) * 0.6, alpha: 0.9 };
  });
}

/** Partículas alfa: vão de 0 a 1 (barreira), quicam e voltam perdendo força. `hit` marca a batida. */
export function bounce(n: number, sec: number, seed: number): (Particle & { hit: number })[] {
  return Array.from({ length: n }, (_, i) => {
    const life = fract(sec * 0.75 + i / n);
    const lane = hash(i, seed) * 2 - 1;
    if (life < 0.5) return { x: life * 2, y: lane * 0.75 * (life * 2), r: 1, alpha: clamp01(life * 8), hit: 0 };
    const back = (life - 0.5) * 2;
    return { x: 1 - easeOut(back) * (0.45 + hash(i, seed + 1) * 0.2), y: lane * 0.75 + (lane || 1) * back * 0.7 + back * back * 0.5, r: lerp(1, 0.6, back), alpha: 1 - back, hit: clamp01(1 - back * 4) };
  });
}

/** Onda gama: caminho senoidal que avança sem parar entre dois pontos. */
export function wavePath(x0: number, x1: number, y: number, amp: number, length: number, sec: number): string {
  const steps = Math.max(8, Math.round(Math.abs(x1 - x0) / (length / 10)));
  return Array.from({ length: steps + 1 }, (_, i) => {
    const x = lerp(x0, x1, i / steps);
    return `${i ? 'L' : 'M'}${x.toFixed(1)},${(y + Math.sin((x / length) * Math.PI * 2 - sec * 16) * amp).toFixed(1)}`;
  }).join(' ');
}

/** Tremor estável em torno de zero (-1..1), para ponteiros e sustos. */
export const jitter = (sec: number, seed: number) => (Math.sin(sec * 47 + seed * 5.1) + Math.sin(sec * 71 + seed * 2.3) + Math.sin(sec * 29 + seed)) / 3;
