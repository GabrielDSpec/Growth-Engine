import { mix, readable } from '../primitives/color';
import type { StyleDefinition } from '../types';

/** Como o estilo desenha o palco: a encenação é a mesma, muda só o traço, o preenchimento e a borda. */
export interface Skin {
  rig: 'stick' | 'flat' | 'silhouette';
  line: string;
  /** Espessura do contorno dos cenários, em pixels. */
  stroke: number;
  /** Irregularidade do Rough.js; 0 = traço limpo. */
  sketch: number;
  /** Desenhos por segundo do traço que "ferve"; 0 = traço parado. O tremor é feito nos pontos (`wobble.ts`), não em filtro. */
  boil: number;
  boilScale: number;
  filter: 'none' | 'paper' | 'pixel';
  /** Segundos em que o cenário é desenhado na entrada; 0 = já pronto. */
  drawIn: number;
  body: string;
  shirts: string[];
  pants: string;
  sky: string;
  ground: string;
  far: string;
  near: string;
  paper: string;
}

export function skinFor(style: StyleDefinition): Skin {
  const p = style.palette;
  const dark = readable('#101010', p.bg) !== '#101010';
  const line = dark ? '#15121F' : mix(p.ink, '#101010', 0.4);
  const base: Skin = {
    rig: 'flat', line, stroke: 4, sketch: 0, boil: 0, boilScale: 0, filter: 'none', drawIn: 0,
    body: '#F2C49B', shirts: [p.accent, p.accent2, mix(p.accent, p.accent2, 0.5), p.muted], pants: mix(p.accent2, '#101030', 0.55),
    sky: p.bg, ground: mix(p.muted, p.bg, 0.35), far: mix(p.bg, p.muted, 0.35), near: mix(p.bg, p.accent2, 0.45), paper: p.surface,
  };
  if (style.variant === 'silhouette') return { ...base, rig: 'silhouette', line: p.ink, body: p.ink, shirts: [p.ink, p.accent], pants: p.ink, ground: p.accent, near: mix(p.bg, p.accent, 0.55) };
  if (style.variant === 'pixel') return { ...base, filter: 'pixel', stroke: 8 };
  if (style.variant === 'stick') return { ...base, rig: 'stick', body: '#FFFFFF', stroke: 6, boil: 12, boilScale: 5, pants: line };
  if (style.engine === 'board') return { ...base, rig: 'stick', body: '#FFFFFF', stroke: 5, sketch: 1.1, boil: 6, drawIn: 0.9, pants: line, sky: p.bg, ground: mix(p.bg, p.muted, 0.25), far: mix(p.bg, p.muted, 0.3), near: mix(p.bg, p.accent2, 0.35) };
  if (style.engine === 'collage') return { ...base, filter: 'paper', stroke: 0, boil: 6, boilScale: 6 };
  return base;
}
