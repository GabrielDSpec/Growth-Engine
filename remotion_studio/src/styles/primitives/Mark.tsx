import React, { useMemo } from 'react';
import { evolvePath, getLength, getPointAtLength, getSubpaths } from '@remotion/paths';
import rough from 'roughjs';
import { clamp01 } from './timing';
import { TipContext } from './WritingHand';

const generator = rough.generator();

export const rectPath = (x: number, y: number, w: number, h: number, r = 0) => {
  const k = Math.min(r, w / 2, h / 2);
  if (k <= 0) return `M${x},${y} L${x + w},${y} L${x + w},${y + h} L${x},${y + h} Z`;
  return `M${x + k},${y} L${x + w - k},${y} Q${x + w},${y} ${x + w},${y + k} L${x + w},${y + h - k} Q${x + w},${y + h} ${x + w - k},${y + h} L${x + k},${y + h} Q${x},${y + h} ${x},${y + h - k} L${x},${y + k} Q${x},${y} ${x + k},${y} Z`;
};
export const circlePath = (cx: number, cy: number, rx: number, ry = rx) => {
  const k = 0.5523;
  return `M${cx - rx},${cy} C${cx - rx},${cy - ry * k} ${cx - rx * k},${cy - ry} ${cx},${cy - ry} C${cx + rx * k},${cy - ry} ${cx + rx},${cy - ry * k} ${cx + rx},${cy} C${cx + rx},${cy + ry * k} ${cx + rx * k},${cy + ry} ${cx},${cy + ry} C${cx - rx * k},${cy + ry} ${cx - rx},${cy + ry * k} ${cx - rx},${cy} Z`;
};
export const linePath = (points: [number, number][]) => points.map(([x, y], i) => `${i ? 'L' : 'M'}${x},${y}`).join(' ');

export interface MarkProps {
  d: string;
  stroke?: string;
  fill?: string;
  width?: number;
  /** Quanto do traço já foi desenhado (0..1). */
  progress?: number;
  /** 0 = traço limpo; acima disso, irregularidade do Rough.js. */
  sketch?: number;
  seed?: number;
  fillStyle?: 'solid' | 'hachure' | 'cross-hatch' | 'zigzag';
  opacity?: number;
}

/** Traço único usado por todos os estilos: limpo ou à mão, sempre desenhado progressivamente. */
export const Mark: React.FC<MarkProps> = ({
  d, stroke = 'none', fill = 'none', width = 6, progress = 1, sketch = 0, seed = 1, fillStyle = 'hachure', opacity = 1,
}) => {
  const layers = useMemo(() => {
    const raw = sketch > 0
      ? generator.toPaths(
          generator.path(d, {
            roughness: sketch,
            bowing: sketch,
            seed: Math.max(1, Math.round(seed)),
            stroke,
            strokeWidth: width,
            fill: fill === 'none' ? undefined : fill,
            fillStyle,
            fillWeight: width * 0.7,
            hachureGap: width * 2.6,
          })
        )
      : [{ d, stroke, strokeWidth: width, fill }];
    return raw.map((layer) => {
      const hatch = layer.stroke !== stroke;
      const strokes = layer.stroke && layer.stroke !== 'none'
        ? getSubpaths(layer.d).map((sub) => ({ d: sub, length: hatch ? 1 : getLength(sub) }))
        : [];
      return { ...layer, hatch, strokes, total: strokes.reduce((n, s) => n + s.length, 0) || 1 };
    });
  }, [d, stroke, fill, width, sketch, seed, fillStyle]);

  const p = clamp01(progress);
  const tips = React.useContext(TipContext);
  if (p <= 0) return null;
  return (
    <g opacity={opacity} strokeLinecap="round" strokeLinejoin="round">
      {layers.map((layer, i) => {
        let start = 0;
        return (
          <g key={i}>
            {layer.fill && layer.fill !== 'none' ? <path d={layer.d} fill={layer.fill} opacity={clamp01(p * 2 - 0.6)} /> : null}
            {layer.strokes.map((s, k) => {
              const local = clamp01((p * layer.total - start) / s.length);
              start += s.length;
              if (local <= 0) return null;
              if (tips && local < 0.995 && p < 1 && !layer.hatch) {
                const at = getPointAtLength(s.d, s.length * local);
                tips.push({ x: at.x, y: at.y });
              }
              return (
                <path
                  key={k}
                  d={s.d}
                  fill="none"
                  stroke={layer.stroke}
                  strokeWidth={layer.strokeWidth}
                  {...(local < 1 && !layer.hatch ? evolvePath(local, s.d) : {})}
                />
              );
            })}
          </g>
        );
      })}
    </g>
  );
};
