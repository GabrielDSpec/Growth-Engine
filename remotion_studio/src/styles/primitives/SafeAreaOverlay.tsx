import React from 'react';
import type { Box, StageLayout } from '../types';

/** Gabarito de depuração (`showSafeArea`): zonas cobertas pela interface e caixas de conteúdo e legenda. */
export const SafeAreaOverlay: React.FC<{ layout: StageLayout }> = ({ layout }) => {
  const { W, H, safe, content, caption } = layout;
  const frame = (b: Box, color: string, label: string) => (
    <g>
      <rect x={b.x} y={b.y} width={b.w} height={b.h} fill="none" stroke={color} strokeWidth={4} strokeDasharray="18 12" />
      <text x={b.x + 10} y={b.y + 30} fontSize={26} fontFamily="sans-serif" fill={color}>{label}</text>
    </g>
  );
  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
      <path fillRule="evenodd" fill="#ff0033" opacity={0.25} d={`M0,0 H${W} V${H} H0 Z M${safe.x},${safe.y} V${safe.y + safe.h} H${safe.x + safe.w} V${safe.y} Z`} />
      {frame(content, '#00c853', 'conteúdo')}
      {frame(caption, '#2979ff', 'legenda')}
    </svg>
  );
};
