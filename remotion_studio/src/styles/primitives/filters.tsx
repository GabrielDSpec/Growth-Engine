// Filtros derivados do kit MIT de deenukhan/animation-styles (ver THIRD_PARTY_NOTICES.md).
import React from 'react';

/**
 * Render sem placa de vídeo (SwANGLE/SwiftShader): filtro de ruído e sombra sobre a tela inteira custam de 0,5 a 2 s por quadro.
 * Vem de `props.lowFx`; com GPU nada muda.
 */
export const LowFxContext = React.createContext(false);

const region = (W: number, H: number) => ({ filterUnits: 'userSpaceOnUse' as const, x: 0, y: 0, width: W, height: H });

interface EdgeSpec {
  freq: number;
  scale: number;
  octaves: number;
}

const EDGES: Record<string, EdgeSpec> = {
  torn: { freq: 0.035, scale: 12, octaves: 3 },
  rough: { freq: 0.02, scale: 5, octaves: 2 },
  boil: { freq: 0.018, scale: 8, octaves: 2 },
  chalk: { freq: 0.6, scale: 5, octaves: 2 },
  misprint: { freq: 0.05, scale: 4, octaves: 2 },
  goo: { freq: 0.006, scale: 26, octaves: 1 },
  wash: { freq: 0.012, scale: 34, octaves: 3 },
};

/** Filtro de borda do estilo; `seed` muda ao longo do tempo só onde o traço deve "respirar". */
export const EdgeFilter: React.FC<{ id: string; edge: string; seed?: number; W: number; H: number; shadow?: boolean; tight?: boolean }> = ({
  id, edge, seed = 3, W, H, shadow = false, tight = false,
}) => {
  const spec = EDGES[edge];
  const low = React.useContext(LowFxContext);
  if (low && edge !== 'pixel' && edge !== 'glow') {
    return <filter id={id} {...region(W, H)}><feOffset /></filter>;
  }
  if (edge === 'pixel') {
    return (
      <filter id={id} {...region(W, H)}>
        <feFlood x="4" y="4" width="2" height="2" />
        <feComposite width="10" height="10" />
        <feTile result="grid" />
        <feComposite in="SourceGraphic" in2="grid" operator="in" />
        <feMorphology operator="dilate" radius="5" />
      </filter>
    );
  }
  if (edge === 'glow') {
    return (
      <filter id={id} {...region(W, H)}>
        <feGaussianBlur in="SourceGraphic" stdDeviation="7" result="b" />
        <feMerge>
          <feMergeNode in="b" />
          <feMergeNode in="SourceGraphic" />
        </feMerge>
      </filter>
    );
  }
  return (
    <filter id={id} {...(tight ? { x: '-8%', y: '-8%', width: '116%', height: '120%' } : region(W, H))}>
      {spec ? (
        <>
          <feTurbulence type="fractalNoise" baseFrequency={spec.freq} numOctaves={spec.octaves} seed={seed} result="n" />
          <feDisplacementMap in="SourceGraphic" in2="n" scale={spec.scale} xChannelSelector="R" yChannelSelector="G" result="d" />
        </>
      ) : (
        <feOffset in="SourceGraphic" result="d" />
      )}
      {shadow ? <feDropShadow in="d" dx={6} dy={11} stdDeviation={7} floodColor="#1d1208" floodOpacity={0.42} /> : null}
    </filter>
  );
};

/** Grão de papel ou de película, em multiplicação sobre o fundo. */
export const Grain: React.FC<{ id: string; W: number; H: number; opacity: number; freq?: number; seed?: number }> = ({
  id, W, H, opacity, freq = 0.8, seed = 7,
}) => (React.useContext(LowFxContext) ? null : (
  <>
    <filter id={id} {...region(W, H)}>
      <feTurbulence type="fractalNoise" baseFrequency={freq} numOctaves={3} seed={seed} />
      <feColorMatrix values="0 0 0 0 0.2  0 0 0 0 0.16  0 0 0 0 0.12  0 0 0 0.9 -0.32" />
    </filter>
    <rect width={W} height={H} filter={`url(#${id})`} opacity={opacity} />
  </>
));

export const Halftone: React.FC<{ id: string; color: string; size?: number; radius?: number }> = ({ id, color, size = 14, radius = 3.6 }) => (
  <pattern id={id} width={size} height={size} patternUnits="userSpaceOnUse" patternTransform="rotate(35)">
    <circle cx={size / 2} cy={size / 2} r={radius} fill={color} />
  </pattern>
);
