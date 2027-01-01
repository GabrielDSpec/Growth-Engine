import * as THREE from 'three';
import { iconPath } from '../../primitives/icons';
import { mix } from '../../primitives/color';
import { hash } from '../../primitives/timing';
import { beardAt, type FaceLook } from '../../stage/appearance';

type RGBA = [number, number, number, number];
/** Cor do texel; `y` cresce para baixo, como num desenho. `null` = transparente. */
type Painter = (x: number, y: number) => string | null;

const rgba = (hex: string | null): RGBA => (hex ? [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).concat(255) as RGBA : [0, 0, 0, 0]);
const shade = (hex: string, k: number) => (k < 0 ? mix(hex, '#000000', -k) : mix(hex, '#FFFFFF', k));
/** Variação por texel: nenhum bloco fica com cor chapada. */
const grain = (hex: string, x: number, y: number, seed: number, amount = 0.16) => shade(hex, (hash(x + seed * 17, y + seed * 5) - 0.5) * 2 * amount);

// Memória de texturas já desenhadas: o conteúdo depende só da chave, então a ordem dos quadros não importa.
const cache = new Map<string, THREE.Texture>();

function paint(size: number, painter: Painter): THREE.DataTexture {
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y += 1) for (let x = 0; x < size; x += 1) data.set(rgba(painter(x, y)), ((size - 1 - y) * size + x) * 4);
  return new THREE.DataTexture(data, size, size);
}

function finish<T extends THREE.Texture>(tex: T, rx = 1, ry = 1): T {
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestMipmapLinearFilter;
  tex.generateMipmaps = true;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(rx, ry);
  tex.needsUpdate = true;
  return tex;
}

export function cached(key: string, make: () => THREE.Texture, rx = 1, ry = 1): THREE.Texture {
  const full = `${key}|${rx}|${ry}`;
  let tex = cache.get(full);
  if (!tex) {
    tex = finish(make(), rx, ry);
    cache.set(full, tex);
  }
  return tex;
}

const brick = (a: string, joint: string, w: number, h: number, seed: number): Painter => (x, y) => {
  const row = Math.floor(y / h);
  const sx = (x + (row % 2 ? w / 2 : 0)) % 16;
  return y % h === h - 1 || sx % w === w - 1 ? grain(joint, x, y, seed, 0.08) : grain(shade(a, (hash(row, Math.floor(sx / w) + seed) - 0.5) * 0.24), x, y, seed, 0.09);
};
const planks = (color: string, seed: number): Painter => (x, y) => {
  const row = Math.floor(y / 4);
  const seam = y % 4 === 3 || x === (row * 7 + 3) % 16;
  return seam ? shade(color, -0.38) : grain(shade(color, (hash(row, seed) - 0.5) * 0.16), Math.floor(x / 3), y, seed, 0.1);
};
const ore = (base: string, gem: string, seed: number): Painter => (x, y) => (hash(Math.floor(x / 2), Math.floor(y / 2) + seed) > 0.86 ? grain(gem, x, y, seed, 0.2) : grain(base, Math.floor(x / 2), y, seed, 0.16));

/** Texturas 16×16 do atlas, desenhadas por código. */
export const TEXELS = {
  grass_top: (x, y) => grain('#6DB33F', x, y, 1, 0.2),
  grass_side: (x, y) => (y < 3 + Math.floor(hash(x, 3) * 3) ? grain('#6DB33F', x, y, 1, 0.2) : grain('#8A5A34', x, y, 2, 0.2)),
  dirt: (x, y) => grain('#8A5A34', x, y, 2, 0.22),
  path: (x, y) => grain('#B79A62', x, y, 3, 0.15),
  stone: (x, y) => grain('#8A8D91', Math.floor(x / 2), y, 4, 0.13),
  cobble: (x, y) => { const c = hash(Math.floor((x + (Math.floor(y / 4) % 2) * 2) / 4), Math.floor(y / 4) + 9); return (x + (Math.floor(y / 4) % 2) * 2) % 4 === 0 || y % 4 === 0 ? '#55585C' : grain(shade('#8A8D91', (c - 0.5) * 0.4), x, y, 5, 0.08); },
  deepslate: (x, y) => grain(y % 5 === 4 ? '#25272E' : '#3E414B', x, y, 6, 0.16),
  coal: ore('#5B5E66', '#17181C', 3),
  emerald: ore('#4A4D57', '#3BE07A', 8),
  planks: planks('#B98A4E', 7),
  dark_planks: planks('#6B4527', 8),
  log: (x, y) => grain(x % 4 === 0 ? '#4A3220' : '#6E4C2F', x, Math.floor(y / 3), 9, 0.14),
  log_top: (x, y) => (Math.floor(Math.max(Math.abs(x - 7.5), Math.abs(y - 7.5))) % 3 === 0 ? '#8A6238' : grain('#C09A62', x, y, 10, 0.08)),
  leaves: (x, y) => (hash(x, y + 40) > 0.8 ? '#1F5A25' : grain('#3F8F3A', x, y, 11, 0.26)),
  brick: brick('#A9503E', '#C9B8A8', 8, 4, 12),
  water: (x, y) => ((x + y * 2) % 9 < 2 ? '#7FC4F5' : grain('#3476D6', Math.floor(x / 2), y, 13, 0.12)),
  glass: (x, y) => (x === 0 || y === 0 || x === 15 || y === 15 ? '#D9F2FA' : (x + y) % 11 < 2 && x < 11 ? '#FFFFFF' : grain('#9AD3EC', x, y, 14, 0.05)),
  tile: (x, y) => (x % 8 === 0 || y % 8 === 0 ? '#8FB6C2' : grain('#E6F4F7', x, y, 15, 0.05)),
  sea_tile: (x, y) => (x % 8 === 0 || y % 8 === 0 ? '#2F6E77' : grain('#5FB3B3', x, y, 16, 0.14)),
  asphalt: (x, y) => grain('#3A3946', x, y, 17, 0.2),
  sidewalk: (x, y) => (x === 0 || y === 0 ? '#5A5568' : grain('#8E889C', x, y, 18, 0.09)),
  concrete: (x, y) => grain(y % 8 === 0 ? '#6F6A80' : '#8B86A0', x, Math.floor(y / 2), 19, 0.08),
  window: (x, y) => { const lit = hash(Math.floor(x / 4) + 3, Math.floor(y / 4) + 7) > 0.42; return x % 4 > 0 && y % 4 > 0 && y % 4 < 3 + 1 ? (lit ? grain('#FFD98A', x, y, 20, 0.12) : '#1B2036') : '#4A4666'; },
  /** Só as janelas acesas: mapa emissivo da mesma fachada. */
  window_glow: (x, y) => (x % 4 > 0 && y % 4 > 0 && hash(Math.floor(x / 4) + 3, Math.floor(y / 4) + 7) > 0.42 ? '#FFFFFF' : '#000000'),
  wallpaper: (x, y) => grain(x % 8 < 4 ? '#C9B79A' : '#BBA686', x, Math.floor(y / 2), 21, 0.05),
  shelf: (x, y) => (y % 8 === 7 || y % 8 === 0 ? '#6B4527' : grain(['#A33B32', '#3C6E8F', '#D8A93A', '#4F7F3E'][Math.floor(hash(Math.floor(x / 2), Math.floor(y / 8)) * 4)], x, y, 22, 0.1)),
  chest: (x, y) => (x === 0 || y === 0 || x === 15 || y === 15 || y === 5 ? '#3E2814' : x > 6 && x < 9 && y > 3 && y < 8 ? '#D8D8D0' : grain('#A56F2C', Math.floor(x / 3), y, 23, 0.1)),
  glowstone: (x, y) => (hash(Math.floor(x / 2), Math.floor(y / 2) + 5) > 0.55 ? grain('#FFE08A', x, y, 24, 0.1) : grain('#C98B3A', x, y, 25, 0.16)),
  torch: (x, y) => (y < 4 ? grain('#FFC23A', x, y, 26, 0.2) : grain('#8A5F34', x, y, 27, 0.18)),
  grid: (x, y) => (x === 0 || y === 0 ? '#2E7FA8' : grain('#081B2C', x, y, 28, 0.25)),
  stripes: (x, y) => ((x + y) % 8 < 4 ? '#FFD21F' : '#1B1B1F'),
  cloud: (x, y) => grain('#F2F7FC', Math.floor(x / 2), Math.floor(y / 2), 29, 0.05),
  sun: (x, y) => (Math.max(Math.abs(x - 7.5), Math.abs(y - 7.5)) > 6 ? '#FFE48A' : grain('#FFF6C8', x, y, 30, 0.04)),
  bone: (x, y) => grain('#DDF6FF', x, y, 31, 0.1),
  metal: (x, y) => grain(y < 3 ? '#E4EAEE' : '#B4BFC7', x, y, 32, 0.07),
  flower: (x, y) => { const d = Math.hypot(x - 7.5, y - 5); return d < 1.6 ? '#FFD93B' : d < 4.2 ? grain('#E8554E', x, y, 33, 0.12) : x > 6 && x < 9 && y > 7 ? '#3F8F3A' : null; },
  /** Mão espalmada: marca do abraço. */
  hand: (x, y) => { const finger = (cx: number, top: number) => Math.abs(x - cx) <= 0.6 && y >= top && y < 9; return finger(3, 3) || finger(6, 1) || finger(9, 1) || finger(12, 3) || (x >= 3 && x <= 12 && y >= 8 && y <= 13) || (x >= 12 && x <= 14 && y >= 8 && y <= 10) ? '#FFFFFF' : null; },
} satisfies Record<string, Painter>;

export type TexelName = keyof typeof TEXELS;

export const texel = (name: TexelName, rx = 1, ry = 1) => cached(name, () => paint(16, TEXELS[name]), rx, ry);

/** Tecido, couro ou pele de uma cor, com trama visível. */
export const cloth = (color: string, amount = 0.11) => cached(`cloth-${color}-${amount}`, () => paint(16, (x, y) => grain((x + y) % 4 === 0 ? shade(color, -amount * 0.6) : color, x, y, 40, amount)));

/** Camiseta do personagem em blocos: gola, barra e dobras. */
export const shirtFront = (color: string, skin: string, kind = '') => cached(`shirt-${color}-${skin}-${kind}`, () => paint(16, (x, y) => {
  const cx = Math.abs(x - 7.5);
  if ((kind === 'suit' || kind === 'jacket') && y < 14 && cx < (kind === 'suit' ? 3.2 - y * 0.28 : 2)) return kind === 'suit' && cx < 1 ? grain('#8E2A33', x, y, 50, 0.1) : grain(kind === 'suit' ? '#F4F2EC' : '#D9D4CA', x, y, 51, 0.05);
  if ((kind === 'suit' || kind === 'jacket') && y < 10 && cx < 5 - y * 0.25) return shade(color, -0.3);
  if (kind === 'shirt' && y > 2 && (cx < 1 || (x > 9 && x < 13 && y === 6))) return x === 8 && y % 3 === 0 ? '#F4F2EC' : shade(color, -0.22);
  if (kind === 'shirt' && y < 3 && cx < 4 && cx > 1.4) return shade(color, 0.4);
  if (kind === 'tank' && ((y < 5 && cx < 3) || (y < 3 && cx > 6))) return grain(skin, x, y, 41, 0.06);
  if (kind === 'hoodie' && y > 8 && y < 13 && cx < 5) return grain(shade(color, -0.2), x, y, 52, 0.08);
  if (kind === 'hoodie' && y > 1 && y < 6 && cx > 1 && cx < 2) return shade(color, 0.65);
  if (y < 2 && x > 5 && x < 10) return grain(skin, x, y, 41, 0.06);
  if (y === 2 && x > 4 && x < 11) return shade(color, -0.3);
  if (y > 14) return shade(color, -0.32);
  return grain(x === 0 || x === 15 ? shade(color, -0.16) : color, x, y, 42, 0.1);
}));

/** Calça com cinto no alto e sapato embaixo. */
export const legSkin = (color: string, skin = '', shoes = '#2A2A30') => cached(`leg-${color}-${skin}-${shoes}`, () => paint(16, (x, y) => (y > 12 ? grain(shoes, x, y, 43, 0.15) : skin && y > 6 ? grain(skin, x, y, 46, 0.08) : grain(y % 6 === 5 ? shade(color, -0.12) : color, x, y, 44, 0.1))));

/** Braço em blocos: manga até a metade, pele abaixo. */
/** `cuff` = linha em que a manga termina (0 = regata, 7 = curta, 13 = comprida). */
export const armSkin = (sleeve: string, skin: string, cuff = 7) => cached(`arm-${sleeve}-${skin}-${cuff}`, () => paint(16, (x, y) => (y < cuff ? grain(y === cuff - 1 ? shade(sleeve, -0.25) : sleeve, x, y, 45, 0.1) : grain(skin, x, y, 46, 0.08))));

const SIDE_LENGTH: Record<string, number> = { bald: -4, buzz: 4, short: 6, medium: 11, long: 16, curly: 9, bun: 7, ponytail: 7 };

export const hairSide = (hair: string, skin: string, style = 'short') => cached(`hair-${hair}-${skin}-${style}`, () => paint(16, (x, y) => (y < (SIDE_LENGTH[style] ?? 6) + Math.floor(hash(x, 8) * 3) ? grain(hair, x, y, 47, 0.18) : grain(skin, x, y, 48, 0.07))));

export interface FaceState {
  mood: string;
  blink: boolean;
  /** Abertura da boca (0..1) de quem fala em cena; `null` = só a expressão. */
  jaw: number | null;
  /** Olhos, barba e óculos da ficha do personagem. */
  look?: FaceLook;
}

export const lookKey = (l?: FaceLook) => (l ? [l.eye, l.eyeStyle, l.beard, l.beardColor, l.glasses, l.skin].join() : '');
const faceKey = (f: FaceState) => `${f.mood}-${f.blink}-${f.jaw === null ? 'x' : Math.round(f.jaw * 3)}-${lookKey(f.look)}`;

/** Rosto 16×16 do personagem em blocos. */
export function blockFace(skin: string, hair: string, face: FaceState, style = 'short'): THREE.Texture {
  return cached(`face16-${skin}-${hair}-${style}-${faceKey(face)}`, () => {
    const px = new Map<string, string>();
    const set = (color: string, ...cells: [number, number][]) => cells.forEach(([x, y]) => px.set(`${x},${y}`, color));
    const row = (color: string, y: number, from: number, to: number) => { for (let x = from; x <= to; x += 1) set(color, [x, y]); };
    const { mood, blink, jaw, look } = face;
    const iris = look?.eye || '#2B3FA8';
    const narrow = look?.eyeStyle === 'narrow';
    const beard = look?.beardColor || hair;
    const dark = shade(hair, -0.3);
    const wide = mood === 'surprised' || mood === 'scared' || look?.eyeStyle === 'wide';
    if (mood === 'skull') {
      for (let y = 5; y < 10; y += 1) { row('#04121F', y, 2, 5); row('#04121F', y, 10, 13); }
      row('#04121F', 10, 7, 8);
      for (let x = 3; x < 13; x += 1) row(x % 2 ? '#04121F' : '#DDF6FF', 13, x, x);
    } else {
      if (look?.beard) {
        for (let y = 7; y < 16; y += 1) for (let x = 0; x < 16; x += 1) {
          const k = beardAt(look.beard, (x - 7.5) / 7.5, (y - 7.5) / 7.5, 0.6);
          if (k) set(k < 1 ? mix(skin, beard, 0.32) : grain(beard, x, y, 53, 0.16), [x, y]);
        }
      }
      if (blink) { row(shade(skin, -0.45), 8, 3, 5); row(shade(skin, -0.45), 8, 10, 12); } else {
        for (let y = wide ? 6 : narrow ? 8 : 7; y <= (wide ? 9 : 8); y += 1) { row('#FFFFFF', y, 2, 5); row('#FFFFFF', y, 10, 13); }
        for (const y of narrow && !wide ? [8] : [7, 8]) { row(iris, y, 4, wide ? 4 : 5); row(iris, y, wide ? 11 : 10, 11); }
      }
      const brow: Record<string, number[]> = { angry: [4, 5, 6], sad: [6, 5, 4], scared: [5, 4, 3], surprised: [4, 3, 4], thinking: [5, 5, 5], happy: [5, 4, 5], neutral: [5, 5, 5] };
      (brow[mood] || brow.neutral).forEach((y, i) => { set(dark, [3 + i, y], [12 - i, mood === 'thinking' ? y - 1 : y]); });
      const lip = '#7A2E2A';
      const open = '#4A1216';
      if (jaw !== null && jaw > 0.1) {
        const rows = 1 + Math.round(jaw * 2);
        for (let i = 0; i < rows; i += 1) row(i === rows - 1 && rows > 2 ? '#D8606A' : open, 11 + i, 5, 10);
      } else if (mood === 'happy') { set(lip, [4, 10], [11, 10]); row(lip, 11, 4, 11); row('#FFFFFF', 12, 5, 10); row(lip, 13, 6, 9); }
      else if (mood === 'sad') { row(lip, 12, 6, 9); set(lip, [5, 13], [10, 13]); }
      else if (mood === 'angry') { row(lip, 11, 5, 10); for (let x = 5; x < 11; x += 1) set(x % 2 ? '#FFFFFF' : lip, [x, 12]); }
      else if (mood === 'surprised') { for (const y of [11, 12, 13]) row(open, y, 6, 9); }
      else if (mood === 'scared') { for (let x = 4; x < 12; x += 1) set(x % 2 ? '#FFFFFF' : open, [x, 12], [x, 13]); row(open, 11, 5, 10); }
      else if (mood === 'thinking') { row(lip, 12, 7, 10); set(lip, [11, 11]); }
      else row(lip, 12, 5, 10);
      if (look?.glasses === 'sunglasses') { for (const y of [6, 7, 8, 9]) { row('#15151A', y, 1, 6); row('#15151A', y, 9, 14); } row('#15151A', 6, 0, 15); set('#5A6070', [2, 7], [10, 7]); }
      else if (look?.glasses) {
        const rim = '#2A2320';
        for (const [a, b] of [[1, 6], [9, 14]]) { row(rim, 5, a, b); row(rim, 10, a, b); for (let y = 6; y < 10; y += 1) set(rim, [a, y], [b, y]); if (look.glasses === 'round') [[a, 5], [b, 5], [a, 10], [b, 10]].forEach(([x, y]) => px.delete(`${x},${y}`)); }
        row(rim, 7, 7, 8); set(rim, [0, 7], [15, 7]);
      }
    }
    return paint(16, (x, y) => px.get(`${x},${y}`) || (mood !== 'skull' && style !== 'bald' && y < (style === 'buzz' ? 2 : 3) + Math.floor(hash(x, 6) * 1.9) || (mood !== 'skull' && (style === 'long' && (x === 0 || x === 15) || style === 'bun' && (x === 0 || x === 15) && y < 12)) ? grain(hair, x, y, 47, 0.18) : grain(skin, x, y, 48, 0.07)));
  });
}

/** Rosto transparente 48×48 para a cabeça low-poly. */
export function polyFace(hair: string, face: FaceState): THREE.Texture {
  return cached(`face48-${hair}-${faceKey(face)}`, () => {
    const { mood, blink, jaw, look } = face;
    const wide = mood === 'surprised' || mood === 'scared' || look?.eyeStyle === 'wide';
    const line = '#1D1220';
    const near = (x: number, y: number, x0: number, y0: number, x1: number, y1: number, r: number) => {
      const t = Math.min(1, Math.max(0, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / Math.max(1e-6, (x1 - x0) ** 2 + (y1 - y0) ** 2)));
      return Math.hypot(x - lerpN(x0, x1, t), y - lerpN(y0, y1, t)) < r;
    };
    // [altura por fora, altura por dentro] de cada sobrancelha.
    const brow = ({ angry: [-22, -13], sad: [-13, -20], scared: [-15, -23], surprised: [-23, -23], thinking: [-17, -17], happy: [-19, -20] } as Record<string, number[]>)[mood] || [-17, -17];
    const beard = look?.beardColor || hair;
    const ink = (px: number, py: number) => {
      const x = px - 23.5;
      const y = py - 23.5;
      const ax = Math.abs(x);
      if (mood === 'skull') {
        if (Math.hypot(ax - 9, y + 4) < 6.5 || (ax < 2.4 && y > 4 && y < 9)) return '#04121F';
        return y > 12 && y < 20 && ax < 12 && px % 4 < 1 ? '#04121F' : null;
      }
      if (blink ? near(ax, y, 5, -5, 14, -5, 1.4) : false) return line;
      if (!blink) {
        const ry = wide ? 8 : look?.eyeStyle === 'narrow' ? 3.6 : 5.6;
        const e = Math.hypot((ax - 10) / 6.4, (y + 5) / ry);
        const pupil = Math.hypot(ax - 9.4, y + 5);
        if (e < 1.05 && pupil < (wide ? 2.4 : 3.3)) return look?.eye && pupil > 1.5 ? look.eye : line;
        if (e < 1) return '#FFFFFF';
        if (e < 1.26) return line;
      }
      if (near(ax, y + (mood === 'thinking' && x > 0 ? 4 : 0), 5, brow[1], 15, brow[0], 1.9)) return hair;
      const my = 13;
      if (jaw !== null && jaw > 0.1) {
        const e = Math.hypot(x / 7.5, (y - my) / (1.5 + jaw * 6));
        return e < 0.75 ? (y > my + jaw * 3 ? '#D8606A' : '#4A1216') : e < 1.1 ? line : null;
      }
      if (mood === 'surprised') { const e = Math.hypot(x / 5.4, (y - my - 1) / 7); return e < 0.75 ? '#4A1216' : e < 1.1 ? line : null; }
      if (mood === 'scared') return ax < 9.5 && Math.abs(y - my) < 4 ? (Math.abs(y - my) > 2.8 || px % 5 === 0 || ax > 8.4 ? line : '#FFFFFF') : null;
      if (mood === 'happy') { const smile = my + 5 - (x * x) / 18; return ax < 10 && y < smile + 1.5 && y > my - 1.5 ? (y > smile - 0.6 || y < my ? line : '#FFFFFF') : null; }
      const curve = mood === 'sad' ? (x * x) / 20 - 2 : mood === 'angry' ? (x * x) / 34 - 1 : mood === 'thinking' ? -x * 0.22 : 0;
      return ax < 8 && Math.abs(y - my - curve) < 1.5 ? line : null;
    };
    return paint(48, (px, py) => {
      const color = ink(px, py);
      if (color || !look?.beard || mood === 'skull') return color;
      const k = beardAt(look.beard, (px - 23.5) / 24, (py - 23.5) / 24, 0.54);
      // Barba por fazer em pontilhado: a textura não tem meio-tom.
      return k === 1 || (k > 0 && (px + py * 2) % 3 === 0) ? grain(beard, px, py, 54, 0.14) : null;
    });
  });
}

const lerpN = (a: number, b: number, t: number) => a + (b - a) * t;

/** Trifólio de radiação sobre amarelo. */
export const hazardFace = (size = 16) => cached(`hazard-${size}`, () => paint(size, (px, py) => {
  const c = (size - 1) / 2;
  const x = (px - c) / c;
  const y = (py - c) / c;
  const r = Math.hypot(x, y);
  const sector = ((Math.atan2(-x, -y) + Math.PI * 2 + Math.PI / 6) % ((Math.PI * 2) / 3)) < Math.PI / 3;
  if (r < 0.16 || (r > 0.28 && r < 0.78 && sector)) return '#1B1B1F';
  return grain(Math.max(Math.abs(x), Math.abs(y)) > 0.94 ? '#B08E10' : '#FFD21F', px, py, 49, 0.1);
}));

/** Brilho radial para halos aditivos. */
export const haloTexture = (color: string, size = 32) => cached(`halo-${color}-${size}`, () => {
  const c = (size - 1) / 2;
  return paint(size, (x, y) => mix('#000000', color, Math.max(0, 1 - Math.hypot(x - c, y - c) / c) ** 1.7));
});

/** Degradê vertical do céu, em faixas. */
export const skyTexture = (stops: string[]) => cached(`sky-${stops.join()}`, () => paint(64, (_x, y) => {
  const k = (y / 63) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(k));
  return mix(stops[i], stops[i + 1], k - i);
}));

/** Ícone do roteiro em baixa resolução, para o objeto na mão. */
/** Frente do balão de comentário: avatar e o texto quebrado em linhas. Fonte do sistema, igual em qualquer aba. */
export const labelTexture = (text: string, ratio: number) => cached(`label-${ratio.toFixed(2)}-${text}`, () => {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = Math.round(512 / ratio);
  const g = canvas.getContext('2d') as CanvasRenderingContext2D;
  const [w, h] = [canvas.width, canvas.height];
  g.fillStyle = '#FFFFFF';
  g.fillRect(0, 0, w, h);
  g.fillStyle = '#2B86D9';
  g.beginPath();
  g.arc(w * 0.13, h * 0.18, h * 0.1, 0, Math.PI * 2);
  g.fill();
  g.fillStyle = '#B8C0CC';
  g.fillRect(w * 0.24, h * 0.155, w * 0.4, h * 0.05);
  const wrap = (size: number) => {
    g.font = `bold ${size}px Arial, sans-serif`;
    return text.split(' ').reduce<string[]>((lines, word) => {
      const last = lines.length ? `${lines[lines.length - 1]} ${word}` : word;
      if (lines.length && g.measureText(last).width <= w * 0.9) lines[lines.length - 1] = last;
      else lines.push(word);
      return lines;
    }, []);
  };
  let size = Math.round(h * 0.2);
  let lines = wrap(size);
  while (size > 16 && (lines.length * size * 1.18 > h * 0.6 || lines.some((l) => g.measureText(l).width > w * 0.9))) lines = wrap(--size);
  g.fillStyle = '#23262E';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  lines.forEach((line, i) => g.fillText(line, w / 2, h * 0.64 + (i - (lines.length - 1) / 2) * size * 1.18));
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
});

export const iconTexture = (name: string, size: number, paper: string, ink: string) => cached(`icon-${name}-${size}-${paper}-${ink}`, () => {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d');
  if (ctx) {
    ctx.fillStyle = paper;
    ctx.fillRect(0, 0, size, size);
    ctx.scale(size / 128, size / 128);
    ctx.translate(14, 14);
    ctx.strokeStyle = ink;
    ctx.lineWidth = 11;
    ctx.stroke(new Path2D(iconPath(name)));
  }
  return new THREE.CanvasTexture(canvas);
});
