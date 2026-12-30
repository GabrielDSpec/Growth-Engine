import * as THREE from 'three';
import { hash } from '../../primitives/timing';
import { cached } from './pixelAtlas';

/** Fatores de cor (1 = cor do material) do texel; as texturas só sujam a superfície, quem dá a cor é o pacote. */
type Wear = (x: number, y: number) => [number, number, number];

const smooth = (t: number) => t * t * (3 - 2 * t);
/** Ruído suave que emenda nas bordas: `cells` manchas por repetição. */
function noise(u: number, v: number, cells: number, seed: number): number {
  const [x, y] = [u * cells, v * cells];
  const [i, j] = [Math.floor(x), Math.floor(y)];
  const at = (a: number, b: number) => hash(((a % cells) + cells) % cells + seed * 13, ((b % cells) + cells) % cells + seed * 7);
  const [fx, fy] = [smooth(x - i), smooth(y - j)];
  return (at(i, j) * (1 - fx) + at(i + 1, j) * fx) * (1 - fy) + (at(i, j + 1) * (1 - fx) + at(i + 1, j + 1) * fx) * fy;
}
const gray = (k: number): [number, number, number] => [k, k, k];
const grit = (x: number, y: number, seed: number, amount: number) => (hash(x + seed * 31, y + seed * 17) - 0.5) * 2 * amount;
/** Mancha: 0 fora, 1 no miolo. */
const blot = (value: number, from: number, to: number) => Math.min(1, Math.max(0, (value - from) / (to - from)));

const PAINT = {
  /** Asfalto com brita, remendo e rachaduras finas. */
  asphalt: (x, y, n) => {
    const [u, v] = [x / n, y / n];
    const crack = Math.abs(noise(u, v, 3, 3) + noise(u, v, 9, 4) * 0.22 - 0.6);
    const base = 0.86 + noise(u, v, 4, 1) * 0.16 + grit(x, y, 1, 0.09) + (hash(x + 5, y + 90) > 0.965 ? 0.16 : 0);
    return gray(crack < 0.012 ? base * 0.5 : base);
  },
  /** Concreto com manchas de umidade e escorridos. */
  concrete: (x, y, n) => {
    const [u, v] = [x / n, y / n];
    const wet = blot(noise(u, v, 3, 5) * 0.7 + noise(u, v, 11, 6) * 0.3, 0.52, 0.74);
    const drip = blot(noise(u, v * 0.0, 16, 7), 0.68, 0.9) * noise(u, v, 4, 8);
    const k = 1 - wet * 0.24 - drip * 0.18 + grit(x, y, 2, 0.05);
    return [k, k * (1 - wet * 0.03), k * (1 - wet * 0.09)];
  },
  /** Metal com ferrugem brotando em manchas e riscos claros. */
  metal: (x, y, n) => {
    const [u, v] = [x / n, y / n];
    const rust = blot(noise(u, v, 4, 9) * 0.65 + noise(u, v, 13, 10) * 0.35, 0.56, 0.7);
    const k = 1 + grit(Math.floor(x / 4), y, 3, 0.05) + (hash(Math.floor(x / 9), y + 40) > 0.975 ? 0.12 : 0) - rust * 0.18;
    return [k, k * (1 - rust * 0.3), k * (1 - rust * 0.5)];
  },
  brick: (x, y, n) => {
    const [h, w] = [n / 8, n / 4];
    const row = Math.floor(y / h);
    const sx = (x + (row % 2) * (w / 2)) % n;
    if (y % h < 1 || sx % w < 1) return gray(0.62 + grit(x, y, 4, 0.05));
    const soot = noise(x / n, y / n, 3, 11);
    return gray(0.84 + hash(Math.floor(sx / w), row + 60) * 0.22 - soot * 0.12 + grit(x, y, 5, 0.05));
  },
  /** Veios ao longo de X. */
  wood: (x, y, n) => gray(0.94 + (noise((x / n) * 0.5, y / n, 14, 12) - 0.5) * 0.3 + grit(Math.floor(x / 6), y, 6, 0.05)),
  wallpaper: (x, y, n) => {
    const [u, v] = [x / n, y / n];
    const stripe = x % (n / 4) < n / 8 ? 1 : 0.92;
    const [mx, my] = [(x % (n / 4)) - n / 16, (y % (n / 4)) - n / 8];
    const motif = Math.abs(mx) + Math.abs(my) < n / 26 ? 0.82 : 1;
    const damp = blot(noise(u, v, 3, 13), 0.6, 0.85) * 0.12;
    return [stripe * motif * (1 - damp), stripe * motif * (1 - damp), stripe * motif * (1 - damp * 1.6)];
  },
  /** Piso vinílico gasto: pintinhas e marcas de sola. */
  lino: (x, y, n) => gray(0.95 - blot(noise(x / n, y / n, 4, 14), 0.55, 0.9) * 0.16 + grit(x, y, 7, 0.045) - (hash(Math.floor(x / 3), Math.floor(y / 2) + 70) > 0.97 ? 0.14 : 0)),
} satisfies Record<string, (x: number, y: number, n: number) => ReturnType<Wear>>;

export type SurfaceName = keyof typeof PAINT;

/** Brilho 1 do pintor em um byte: sobra folga para texels mais claros que a cor do material. */
const WHITE = 232;

function make(size: number, painter: Wear): THREE.DataTexture {
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y += 1) {
    for (let x = 0; x < size; x += 1) data.set([...painter(x, y).map((k) => Math.min(255, Math.max(0, Math.round(k * WHITE)))), 255], ((size - 1 - y) * size + x) * 4);
  }
  return new THREE.DataTexture(data, size, size);
}

/** Superfície gasta de 64×64 ou 128×128, no tamanho das texturas de console. */
export const surface = (name: SurfaceName, size = 64) => cached(`surface-${name}-${size}`, () => make(size, (x, y) => PAINT[name](x, y, size)));

/** Chuvisco de TV fora do ar: linhas de varredura, barra clara que sobe e pontos soltos. `take` escolhe o desenho. */
export const tvStatic = (take: number) => cached(`static-${take}`, () => make(64, (x, y) => {
  const bar = (y + take * 11) % 64 < 10 ? 0.22 : 0;
  return gray((y % 2 ? 0.62 : 0.8) * (0.45 + hash(x + take * 101, y + take * 57) * 0.65) + bar);
}));
