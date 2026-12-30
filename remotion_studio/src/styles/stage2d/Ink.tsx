import React from 'react';
import { Mark } from '../primitives';
import type { Skin } from './skins';

export interface Pen {
  skin: Skin;
  /** Troca de desenho do traço que ferve: muda em degraus, no ritmo do estilo. */
  take: number;
  /** Quanto do cenário já foi desenhado (0..1). */
  draw: number;
}

export const PenContext = React.createContext<Pen | null>(null);

export function usePen(): Pen {
  const pen = React.useContext(PenContext);
  if (!pen) throw new Error('Elemento de palco usado fora do Stage2DEngine.');
  return pen;
}

/** Forma do palco no traço do estilo: contorno limpo, Rough.js ou recorte sem linha. */
export const Ink: React.FC<{ d: string; fill?: string; stroke?: string; width?: number; seed?: number; opacity?: number; still?: boolean }> = ({
  d, fill = 'none', stroke, width, seed = 1, opacity = 1, still = false,
}) => {
  const { skin, take, draw } = usePen();
  const line = stroke ?? skin.line;
  const w = width ?? skin.stroke;
  if (skin.sketch) {
    return <Mark d={d} stroke={w ? line : 'none'} width={w || 1} fill={fill} fillStyle="solid" sketch={skin.sketch} seed={seed * 13 + (still ? 1 : take + 1)} progress={draw} opacity={opacity} />;
  }
  return <path d={d} fill={fill} stroke={w ? line : 'none'} strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" opacity={opacity} />;
};
