import * as THREE from 'three';
import { mix } from '../../primitives/color';
import { beardAt } from '../../stage/appearance';
import { lookKey, type FaceState } from './pixelAtlas';

// Texturas lisas dos estilos sem pixel, também desenhadas por código em `DataTexture`.
type Paint = (x: number, y: number) => [hex: string, alpha: number];

const cache = new Map<string, THREE.DataTexture>();
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const smooth = (edge: number, width: number, v: number) => Math.min(1, Math.max(0, (edge - v) / width + 0.5));

/** Desenha em coordenadas de -1 a 1 (y para baixo), com borda suave e filtro linear. */
function soft(key: string, size: number, paint: Paint, repeat?: [number, number]): THREE.DataTexture {
  const full = `${key}|${repeat || ''}`;
  let tex = cache.get(full);
  if (tex) return tex;
  const data = new Uint8Array(size * size * 4);
  for (let py = 0; py < size; py += 1) for (let px = 0; px < size; px += 1) {
    const [hex, alpha] = paint(((px + 0.5) / size) * 2 - 1, ((py + 0.5) / size) * 2 - 1);
    data.set([...rgb(hex), Math.round(alpha * 255)], ((size - 1 - py) * size + px) * 4);
  }
  tex = new THREE.DataTexture(data, size, size);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.generateMipmaps = true;
  if (repeat) {
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.repeat.set(...repeat);
  }
  tex.needsUpdate = true;
  cache.set(full, tex);
  return tex;
}

const blend = (a: string, b: string, t: number) => {
  const [x, y] = [rgb(a), rgb(b)];
  return `#${x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('')}`;
};

/** Pinos de brinquedo vistos de cima: luz de um lado, sombra do outro; multiplica a cor da peça. */
export const studs = (rx: number, ry: number) => soft('studs', 64, (x, y) => {
  const r = Math.hypot(x, y);
  if (r < 0.56) return [blend('#FFFFFF', '#E9E9E9', (y + 0.56) / 1.12), 1];
  if (r < 0.66) return [x + y > 0 ? '#A8A8A8' : '#FFFFFF', 1];
  const cast = smooth(0.7, 0.2, Math.hypot(x - 0.16, y - 0.16));
  return [blend(Math.max(Math.abs(x), Math.abs(y)) > 0.97 ? '#CFCFCF' : '#EFEFEF', '#B4B4B4', cast), 1];
}, [rx, ry]);

/** Quadriculado técnico do raio-X e do palco dividido. */
export const grid = (line: string, back: string, rx: number, ry: number) =>
  soft(`grid-${line}-${back}`, 64, (x, y) => [blend(back, line, smooth(0.05, 0.05, 1 - Math.max(Math.abs(x), Math.abs(y)))), 1], [rx, ry]);

/** Tábuas largas ou azulejos lisos; multiplica a cor do piso. */
export const seams = (kind: 'boards' | 'tiles', rx: number, ry: number) => soft(`seams-${kind}`, 64, (x, y) => {
  if (kind === 'tiles') return [Math.max(Math.abs(x), Math.abs(y)) > 0.94 ? '#C2CDD2' : '#FFFFFF', 1];
  const row = Math.floor((y + 1) * 2);
  const edge = Math.abs((((y + 1) * 2) % 1) - 0.5) > 0.46 || Math.abs(x - (row % 2 ? 0.4 : -0.5)) < 0.025;
  return [edge ? '#B9B0A6' : ['#FFFFFF', '#F1ECE4', '#F8F4EE', '#E9E2D8'][row] || '#FFFFFF', 1];
}, [rx, ry]);

/** Degradê do céu, contínuo. */
export const softSky = (stops: string[]) => soft(`sky-${stops.join()}`, 64, (_x, y) => {
  const k = ((y + 1) / 2) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(k));
  return [blend(stops[i], stops[i + 1], k - i), 1];
});

export const softHalo = (color: string) => soft(`halo-${color}`, 64, (x, y) => [blend('#000000', color, Math.max(0, 1 - Math.hypot(x, y)) ** 1.8), 1]);

/** Sombra de contato: núcleo escuro sob o pé e borda que some no chão. */
export const softShadow = () => soft('shadow', 64, (x, y) => ['#05060C', Math.max(0, 1 - Math.hypot(x, y)) ** 1.35 * 0.95]);

/** Frente do crânio, para o raio-X. */
export const softSkull = () => soft('skull', 64, (x, y) => {
  const socket = Math.min(Math.hypot((Math.abs(x) - 0.34) / 0.24, (y + 0.05) / 0.26), Math.hypot(x / 0.1, (y - 0.32) / 0.13));
  const teeth = Math.abs(y - 0.66) < 0.1 && Math.abs(x) < 0.4 && Math.abs(((x + 2) * 6) % 1) < 0.22;
  return [socket < 1 || teeth ? '#04121F' : '#FFFFFF', 1];
});

/** Mão espalmada de borda lisa. */
export const softHand = () => soft('hand', 64, (x, y) => {
  const seg = (x0: number, y0: number, x1: number, y1: number, r: number) => {
    const t = Math.min(1, Math.max(0, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / ((x1 - x0) ** 2 + (y1 - y0) ** 2)));
    return Math.hypot(x - x0 - (x1 - x0) * t, y - y0 - (y1 - y0) * t) - r;
  };
  const d = Math.min(Math.hypot(x, (y - 0.38) * 0.95) - 0.42, seg(-0.3, 0.2, -0.5, -0.5, 0.11), seg(-0.1, 0.1, -0.16, -0.76, 0.12), seg(0.12, 0.1, 0.18, -0.74, 0.12), seg(0.3, 0.2, 0.5, -0.46, 0.11), seg(0.3, 0.5, 0.78, 0.14, 0.12));
  return ['#FFFFFF', smooth(0, 0.05, d)];
});

/** Desenho do rosto de cada família de personagem; medidas na escala de -1 a 1 da casca do rosto. */
export interface FaceStyle {
  id: string;
  /** `dot` = olho preto com brilho; `iris` = olho branco com íris colorida. */
  eye: 'dot' | 'iris';
  gap: number;
  rx: number;
  ry: number;
  iris: string;
  brow: number;
  lip: string;
  blush?: string;
}

export function softFace(style: FaceStyle, hair: string, face: FaceState): THREE.DataTexture {
  const { mood, blink, jaw, look } = face;
  const iris = look?.eye || style.iris;
  const shape = look?.eyeStyle === 'narrow' ? 0.62 : look?.eyeStyle === 'wide' ? 1.24 : 1;
  const open = jaw === null ? -1 : Math.round(jaw * 4) / 4;
  return soft(`face-${style.id}-${style.iris}-${hair}-${mood}-${blink}-${open}-${lookKey(look)}`, 128, (x, y) => {
    const ink = '#1A1420';
    const ax = Math.abs(x);
    const layers: [string, number][] = [];
    const put = (color: string, distance: number) => layers.push([color, smooth(0, 0.035, distance)]);
    const line = (x0: number, y0: number, x1: number, y1: number, r: number, px = x, py = y) => {
      const t = Math.min(1, Math.max(0, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / Math.max(1e-6, (x1 - x0) ** 2 + (y1 - y0) ** 2)));
      return Math.hypot(px - x0 - (x1 - x0) * t, py - y0 - (y1 - y0) * t) - r;
    };
    const oval = (cx: number, cy: number, rx: number, ry: number, px = x) => (Math.hypot((px - cx) / rx, (y - cy) / ry) - 1) * Math.min(rx, ry);
    const wide = mood === 'surprised' || mood === 'scared';
    const ey = -0.14;
    const ry = style.ry * shape * (wide ? 1.22 : mood === 'happy' ? 0.94 : 1);
    if (style.blush && ['happy', 'neutral', 'thinking', 'surprised'].includes(mood)) layers.push([style.blush, 0.5 * smooth(0, 0.3, oval(style.gap + 0.16, 0.3, 0.2, 0.13, ax))]);
    if (look?.beard) {
      // Quatro amostras por pixel amaciam o contorno da barba.
      const cover = [[-1, -1], [1, -1], [-1, 1], [1, 1]].reduce((n, [a, b]) => n + beardAt(look.beard, x + a * 0.012, y + b * 0.012, 0.5) / 4, 0);
      // O rosto é recortado, sem meio-tom: a barba rala já entra misturada com a pele.
      const thin = look.beard === 'stubble';
      if (cover) layers.push([thin ? mix(look.skin || hair, look.beardColor || hair, 0.34) : look.beardColor || hair, thin ? Math.min(1, cover / 0.38) : cover]);
    }
    if (blink) put(ink, line(style.gap - style.rx, ey, style.gap + style.rx, ey, 0.035, ax));
    else if (style.eye === 'dot') {
      put(look?.eye ? mix(look.eye, ink, 0.35) : ink, oval(style.gap, ey, style.rx, ry, ax));
      if (look?.eye) put(ink, oval(style.gap, ey, style.rx * 0.5, ry * 0.5, ax));
      put('#FFFFFF', Math.hypot(x - Math.sign(x) * style.gap + style.rx * 0.3, y - ey + ry * 0.42) - style.rx * 0.3);
    } else {
      put(ink, oval(style.gap, ey - 0.012, style.rx + 0.045, ry + 0.045, ax));
      const white = oval(style.gap, ey, style.rx, ry, ax);
      put('#FFFFFF', white);
      const pupil = wide ? 0.62 : 0.8;
      const inside = (d: number) => Math.max(d, white);
      put(iris, inside(Math.hypot(ax - style.gap + 0.01, y - ey - 0.02) - style.rx * pupil));
      put(ink, inside(Math.hypot(ax - style.gap + 0.01, y - ey - 0.02) - style.rx * pupil * 0.55));
      put('#FFFFFF', Math.hypot(x - Math.sign(x) * style.gap + style.rx * 0.28, y - ey + ry * 0.34) - style.rx * 0.22);
    }
    // [altura por dentro, altura por fora] de cada sobrancelha.
    const tilt = ({ angry: [0.1, -0.1], sad: [-0.12, 0.06], scared: [-0.14, 0.02], surprised: [-0.1, -0.1], happy: [-0.04, -0.02] } as Record<string, number[]>)[mood] || [0, 0];
    const by = ey - style.ry - 0.15 - (mood === 'thinking' && x > 0 ? 0.13 : 0);
    put(hair, line(style.gap - style.rx * 0.95, by + tilt[0], style.gap + style.rx * 1.05, by + tilt[1], style.brow, ax));

    const my = 0.5;
    const teeth = '#FFFFFF';
    const inner = '#5A1420';
    if (open > 0.1) {
      const h = 0.06 + open * 0.2;
      put(style.lip, oval(0, my, 0.27, h + 0.035));
      put(inner, oval(0, my, 0.235, h));
      put('#E0626C', Math.max(oval(0, my + h * 0.75, 0.16, h * 0.6), oval(0, my, 0.235, h)));
    } else if (mood === 'surprised') {
      put(style.lip, oval(0, my + 0.05, 0.17, 0.225));
      put(inner, oval(0, my + 0.05, 0.13, 0.185));
    } else if (mood === 'scared') {
      put(ink, Math.max(ax - 0.32, Math.abs(y - my - 0.03) - 0.13));
      put(teeth, Math.max(ax - 0.285, Math.abs(y - my - 0.03) - 0.095));
      put(ink, Math.max(ax - 0.3, Math.abs(y - my - 0.03) - 0.012));
    } else if (mood === 'happy') {
      const top = y - my + 0.1;
      const bowl = Math.hypot(x / 0.36, (y - my + 0.1) / 0.3) - 1;
      put(style.lip, Math.max(-top - 0.035, bowl * 0.3 - 0.035));
      put(inner, Math.max(-top, bowl * 0.3));
      put(teeth, Math.max(-top, top - 0.09, bowl * 0.3));
    } else {
      const bend = ({ sad: x * x * 1.5 - 0.06, angry: x * x * 0.9 - 0.03, thinking: -x * 0.22 } as Record<string, number>)[mood] ?? -x * x * 0.7 + 0.02;
      put(style.lip, Math.max(Math.abs(y - my - bend) - 0.038, ax - 0.24));
    }
    let color = ink;
    let alpha = 0;
    for (const [c, a] of layers) {
      if (a <= 0) continue;
      const total = a + alpha * (1 - a);
      color = alpha > 0 ? blend(color, c, a / total) : c;
      alpha = total;
    }
    return [color, alpha];
  });
}
