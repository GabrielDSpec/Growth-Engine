import React from 'react';
import { mix } from '../primitives';
import type { Wear } from '../stage/appearance';
import type { Pt } from './pose';

/** Cabelo que passa por trás da cabeça, na origem dela. */
export const HairBack2D: React.FC<{ r: number; hair: string; line: string; wear: Wear; side: number }> = ({ r, hair, line, wear, side }) => {
  const style = wear.hair;
  const ink = { fill: hair, stroke: line, strokeWidth: 1.6 };
  if (style === 'long') return <path d={`M${-r * 1.1},${-r * 0.2} Q${-r * 1.35},${r * 1.4} ${-r * 0.9},${r * 2.1} L${r * 0.9},${r * 2.1} Q${r * 1.35},${r * 1.4} ${r * 1.1},${-r * 0.2} Z`} {...ink} />;
  if (style === 'medium') return <path d={`M${-r * 1.12},${-r * 0.2} Q${-r * 1.3},${r * 0.9} ${-r * 0.85},${r * 1.05} L${r * 0.85},${r * 1.05} Q${r * 1.3},${r * 0.9} ${r * 1.12},${-r * 0.2} Z`} {...ink} />;
  if (style === 'ponytail') return <path d={`M${-side * r * 0.7},${-r * 0.7} Q${-side * r * 2},${-r * 0.5} ${-side * r * 1.6},${r * 1.2} Q${-side * r * 1.3},${r * 0.4} ${-side * r * 0.8},${r * 0.1} Z`} {...ink} />;
  if (style === 'bun') return <circle cx={-side * r * 0.35} cy={-r * 1.25} r={r * 0.45} {...ink} />;
  return null;
};

const CURLS: Pt[] = [[-0.95, -0.25], [-0.8, -0.75], [-0.35, -1.05], [0.2, -1.1], [0.7, -0.85], [0.97, -0.3]];

/** Franja, barba, óculos e chapéu, por cima do rosto. `faceX` acompanha para onde o ator olha. */
export const HeadGear2D: React.FC<{ r: number; hair: string; line: string; wear: Wear; faceX: number; side: number; skin: string; layer: 'under' | 'over' }> = ({ r, hair, line, wear, faceX, side, skin, layer }) => {
  const { hair: style, hat, hatColor, face } = wear;
  const ink = { stroke: line, strokeWidth: 1.6 };
  const k = r / 13;
  if (layer === 'under') {
    const beard = face.beardColor || hair;
    const jaw = `M${-r * 0.97},1 C${-r * 0.95},${r * 1.18} ${r * 0.95},${r * 1.18} ${r * 0.97},1 Q${r * 0.62},${r * 0.12} ${r * 0.4 + faceX * 0.4},${r * 0.24} L${-r * 0.4 + faceX * 0.4},${r * 0.24} Q${-r * 0.62},${r * 0.12} ${-r * 0.97},1 Z`;
    return (
      <>
        {face.beard === 'full_beard' ? <path d={jaw} fill={beard} {...ink} /> : null}
        {/* Clareira da boca: sem ela, lábio escuro some na barba escura. */}
        {face.beard === 'full_beard' ? <ellipse cx={faceX} cy={6.4 * k} rx={5.2 * k} ry={3 * k} fill={skin} /> : null}
        {face.beard === 'stubble' ? <path d={jaw} fill={beard} opacity={0.32} /> : null}
        {face.beard === 'goatee' ? <ellipse cx={faceX} cy={r * 0.74} rx={r * 0.3} ry={r * 0.34} fill={beard} {...ink} /> : null}
        {['mustache', 'handlebar', 'goatee'].includes(face.beard || '') ? (
          <g transform={`translate(${faceX},0) scale(${k})`}>
            <path d={face.beard === 'handlebar' ? 'M0,2.6 Q4.5,1.4 6.4,4 Q8.4,4.8 8.6,1.6 Q9.8,6.2 6,6 Q3,5.4 0,4.6 Q-3,5.4 -6,6 Q-9.8,6.2 -8.6,1.6 Q-8.4,4.8 -6.4,4 Q-4.5,1.4 0,2.6 Z' : 'M0,2.4 Q4,1.6 5.6,4.6 Q2.6,4.4 0,4.4 Q-2.6,4.4 -5.6,4.6 Q-4,1.6 0,2.4 Z'} fill={beard} stroke={line} strokeWidth={0.8} />
          </g>
        ) : null}
      </>
    );
  }
  const cap = `M${-r * 1.03},${-r * 0.05} C${-r * 1.08},${-r * 1.45} ${r * 1.08},${-r * 1.45} ${r * 1.03},${-r * 0.05} `;
  const fringe: Record<string, string> = {
    short: `C${r * 0.7},${-r * 0.7} ${-r * 0.3},${-r * 0.85} ${-r * 1.03},${-r * 0.05} Z`, buzz: `C${r * 0.7},${-r * 0.8} ${-r * 0.7},${-r * 0.8} ${-r * 1.03},${-r * 0.05} Z`,
    medium: `C${r * 0.8},${-r * 0.5} ${r * 0.1},${-r * 0.95} ${-r * 0.2},${-r * 0.62} Q${-r * 0.8},${-r * 0.5} ${-r * 1.03},${-r * 0.05} Z`,
  };
  const eyes = 4.8 * k;
  return (
    <>
      {style === 'curly' ? CURLS.filter((c) => !hat || c[1] > -0.5).map(([x, y], i) => <circle key={i} cx={x * r} cy={y * r} r={r * 0.42} fill={hair} {...ink} />) : null}
      {style && !['bald', 'curly'].includes(style) ? <path d={cap + (fringe[style] || fringe[style === 'long' ? 'medium' : 'short'])} fill={style === 'buzz' ? mix(hair, skin, 0.35) : hair} {...ink} /> : null}
      {face.glasses ? (
        <g transform={`translate(${faceX},${-1.2 * k})`} stroke={face.glasses === 'sunglasses' ? '#15151A' : line} strokeWidth={1.5} fill={face.glasses === 'sunglasses' ? '#15151A' : '#FFFFFF'} fillOpacity={face.glasses === 'sunglasses' ? 1 : 0.18}>
          {[-1, 1].map((d) => (face.glasses === 'round' ? <circle key={d} cx={d * eyes} cy={0} r={3.9 * k} /> : <rect key={d} x={d * eyes - 4 * k} y={-3.1 * k} width={8 * k} height={6.2 * k} rx={1.1} />))}
          <path d={`M${-1 * k},0 L${1 * k},0 M${-eyes - 3.9 * k},0 L${-r - faceX},${-k} M${eyes + 3.9 * k},0 L${r - faceX},${-k}`} />
        </g>
      ) : null}
      {hat === 'cap' ? <><path d={`M${-r * 1.08},${-r * 0.42} C${-r * 1.05},${-r * 1.6} ${r * 1.05},${-r * 1.6} ${r * 1.08},${-r * 0.42} Z`} fill={hatColor} {...ink} /><path d={`M${side * r * 0.2},${-r * 0.56} Q${side * r * 1.3},${-r * 0.75} ${side * r * 1.85},${-r * 0.36} L${side * r * 0.2},${-r * 0.36} Z`} fill={mix(hatColor, '#000000', 0.35)} {...ink} /></> : null}
      {hat === 'beanie' ? <><path d={`M${-r * 1.05},${-r * 0.5} C${-r * 1.05},${-r * 1.85} ${r * 1.05},${-r * 1.85} ${r * 1.05},${-r * 0.5} Z`} fill={hatColor} {...ink} /><rect x={-r * 1.14} y={-r * 0.72} width={r * 2.28} height={r * 0.36} rx={r * 0.14} fill={mix(hatColor, '#000000', 0.3)} {...ink} /></> : null}
      {hat === 'fedora' ? <><path d={`M${-r * 0.85},${-r * 0.55} L${-r * 0.72},${-r * 1.6} Q0,${-r * 1.35} ${r * 0.72},${-r * 1.6} L${r * 0.85},${-r * 0.55} Z`} fill={hatColor} {...ink} /><rect x={-r * 0.86} y={-r * 0.86} width={r * 1.72} height={r * 0.28} fill={mix(hatColor, '#000000', 0.4)} /><ellipse cy={-r * 0.52} rx={r * 1.62} ry={r * 0.22} fill={hatColor} {...ink} /></> : null}
    </>
  );
};

/** Gola, lapela, botões, bolso e saia sobre o tronco. `w` = meia largura. */
export const TorsoWear2D: React.FC<{ hip: Pt; neck: Pt; w: number; top: string; pants: string; skin: string; line: string; wear: Wear; bare: boolean }> = ({ hip, neck, w, top, pants, skin, line, wear, bare }) => {
  const at = (t: number, x: number): Pt => [neck[0] + (hip[0] - neck[0]) * t + x * w, neck[1] + (hip[1] - neck[1]) * t];
  const deep = mix(top, '#000000', 0.28);
  const poly = (...pts: Pt[]) => `M${pts.join(' L')} Z`;
  const kind = bare ? '' : wear.top;
  return (
    <g strokeWidth={1.2} stroke={line}>
      {kind === 'suit' ? <><path d={poly(at(0.04, -0.45), at(0.04, 0.45), at(0.6, 0))} fill="#F4F2EC" /><path d={poly(at(0.05, -0.12), at(0.05, 0.12), at(0.5, 0.1), at(0.56, 0), at(0.5, -0.1))} fill="#8E2A33" strokeWidth={0.7} /></> : null}
      {kind === 'jacket' ? <path d={poly(at(0.04, -0.4), at(0.04, 0.4), at(0.98, 0.22), at(0.98, -0.22))} fill="#D9D4CA" /> : null}
      {kind === 'suit' || kind === 'jacket' ? [-1, 1].map((d) => <path key={d} d={poly(at(0.03, d * 0.42), at(0.08, d * 0.8), at(0.4, d * 0.6), at(0.62, d * 0.05))} fill={deep} strokeWidth={0.9} />) : null}
      {kind === 'shirt' ? <><path d={`M${at(0.1, 0)} L${at(0.96, 0)}`} /><path d={`${poly(at(0.02, 0), at(0.02, 0.5), at(0.2, 0.36))} ${poly(at(0.02, 0), at(0.02, -0.5), at(0.2, -0.36))}`} fill={mix(top, '#FFFFFF', 0.4)} />{[0.35, 0.55, 0.75].map((t) => <circle key={t} cx={at(t, 0)[0]} cy={at(t, 0)[1]} r={0.7} fill="#F4F2EC" />)}</> : null}
      {kind === 'hoodie' ? <><path d={poly(at(0.62, -0.5), at(0.62, 0.5), at(0.9, 0.62), at(0.9, -0.62))} fill={deep} /><path d={`M${at(0.04, -0.6)} Q${at(0.22, 0)} ${at(0.04, 0.6)}`} strokeWidth={2.6} stroke={deep} /><path d={`M${at(0.14, -0.2)} L${at(0.42, -0.24)} M${at(0.14, 0.2)} L${at(0.42, 0.24)}`} stroke={mix(top, '#FFFFFF', 0.7)} /></> : null}
      {kind === 'tank' ? <path d={`M${at(-0.02, -0.45)} Q${at(0.4, 0)} ${at(-0.02, 0.45)} Z`} fill={skin} /> : null}
      {wear.bottom === 'skirt' ? <path d={`M${hip[0] - w * 0.8},${hip[1] - 2} L${hip[0] - w * 1.45},${hip[1] + 19} Q${hip[0]},${hip[1] + 23} ${hip[0] + w * 1.45},${hip[1] + 19} L${hip[0] + w * 0.8},${hip[1] - 2} Z`} fill={pants} strokeWidth={1.8} /> : null}
    </g>
  );
};
