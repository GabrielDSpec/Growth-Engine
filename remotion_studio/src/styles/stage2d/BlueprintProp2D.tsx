import React from 'react';
import type { Blueprint } from '../../types';
import { outlines } from '../stage/blueprint';
import { usePen } from './Ink';

/** Blueprint em SVG limpo: só as peças, no traço do estilo, sem moldura nem crachá. Base em (0, 0); `unit` = pixels por unidade. */
export const BlueprintProp2D: React.FC<{ data: Blueprint; unit: number; line?: string; weight?: number }> = ({ data, unit, line, weight }) => {
  const { skin } = usePen();
  const stroke = weight ?? Math.max(1.6, unit * 0.014);
  return (
    <g stroke={line || skin.line} strokeWidth={stroke} strokeLinejoin="round">
      {outlines(data).map(({ rings, color }, i) => (
        <path key={i} fill={color} fillRule="evenodd" d={rings.map((ring) => `M${ring.map(([x, y]) => `${(x * unit).toFixed(1)},${(-y * unit).toFixed(1)}`).join(' L')} Z`).join(' ')} />
      ))}
    </g>
  );
};
