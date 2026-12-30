import React from 'react';

export interface Tip {
  x: number;
  y: number;
}

/**
 * Pontas dos traços em andamento. A lista nasce vazia a cada quadro, quem desenha acrescenta a sua ponta
 * e a mão, montada por último, lê: nada passa de um quadro para o outro.
 */
export const TipContext = React.createContext<{ push(tip: Tip): unknown } | null>(null);

/** Desenho deslocado e escalado que continua informando a ponta do traço em coordenadas da tela. */
export const TipFrame: React.FC<{ x: number; y: number; k: number; children: React.ReactNode }> = ({ x, y, k, children }) => {
  const parent = React.useContext(TipContext);
  const local = parent ? { push: (tip: Tip) => parent.push({ x: x + tip.x * k, y: y + tip.y * k }) } : null;
  return <TipContext.Provider value={local}><g transform={`translate(${x} ${y}) scale(${k})`}>{children}</g></TipContext.Provider>;
};

/** Mão com canetão na ponta do traço que está sendo desenhado; some quando nada está sendo traçado. */
export const WritingHand: React.FC<{ tips: Tip[]; color: string; scale?: number; maxY: number }> = ({ tips, color, scale = 1, maxY }) => {
  const tip = tips[0];
  if (!tip || tip.y > maxY) return null;
  const line = { stroke: '#2B1B14', strokeWidth: 5, strokeLinejoin: 'round' as const, strokeLinecap: 'round' as const };
  return (
    <g transform={`translate(${tip.x} ${tip.y}) scale(${scale})`}>
      <path d="M70,96 C150,150 230,250 300,420 L420,360 C360,220 280,120 170,40 Z" fill="#1d1208" opacity={0.12} transform="translate(16 20)" />
      {/* Punho e manga, que saem pela direita. */}
      <path d="M150,118 C200,170 240,236 268,300 L372,244 C338,176 288,112 226,62 Z" fill="#E9B48C" {...line} />
      <path d="M246,286 L382,214 L452,352 L312,424 Z" fill="#33507A" {...line} />
      <path d="M246,286 L382,214 L394,238 L258,310 Z" fill="#F4F6F8" {...line} />
      {/* Canetão entre os dedos. */}
      <g transform="rotate(-38)">
        <path d="M0,0 L-9,-24 L9,-24 Z" fill={color} {...line} strokeWidth={3} />
        <rect x={-14} y={-52} width={28} height={30} rx={4} fill="#E8EBEF" {...line} />
        <rect x={-18} y={-208} width={36} height={158} rx={9} fill="#F9FAFB" {...line} />
        <rect x={-18} y={-208} width={36} height={44} rx={9} fill={color} {...line} />
      </g>
      {/* Dedos fechados sobre o canetão. */}
      <path d="M60,28 C48,46 58,68 82,72 C96,104 124,128 160,130 C206,132 240,104 236,62 C232,24 196,-18 150,-30 C128,-36 112,-22 118,-4 C94,-20 70,-14 72,6 C62,8 56,18 60,28 Z" fill="#F2C49B" {...line} />
      <path d="M118,-4 C132,6 146,20 152,36 M72,6 C92,12 112,28 122,48 M60,28 C78,30 96,44 104,62" fill="none" {...line} strokeWidth={4} />
    </g>
  );
};
