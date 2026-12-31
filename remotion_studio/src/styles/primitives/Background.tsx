import React from 'react';
import { makeStar } from '@remotion/shapes';
import type { StageLayout, StyleDefinition } from '../types';
import { mix } from './color';
import { Grain, Halftone, LowFxContext } from './filters';
import { hash } from './timing';

const Lines: React.FC<{ step: number; color: string; width: number; W: number; H: number; vertical?: boolean; horizontal?: boolean }> = ({
  step, color, width, W, H, vertical = true, horizontal = true,
}) => (
  <g stroke={color} strokeWidth={width}>
    {vertical ? Array.from({ length: Math.ceil(W / step) }, (_, i) => <line key={`v${i}`} x1={i * step} x2={i * step} y1={0} y2={H} />) : null}
    {horizontal ? Array.from({ length: Math.ceil(H / step) }, (_, i) => <line key={`h${i}`} y1={i * step} y2={i * step} x1={0} x2={W} />) : null}
  </g>
);

const Rays: React.FC<{ color: string; W: number; H: number; cy: number; turn: number; n?: number }> = ({ color, W, H, cy, turn, n = 18 }) => {
  const R = W + H;
  return (
    <g transform={`translate(${W / 2},${cy}) rotate(${turn})`} fill={color}>
      {Array.from({ length: n }, (_, i) => {
        const a = (i / n) * Math.PI * 2;
        const b = a + Math.PI / n;
        return <path key={i} d={`M0,0 L${Math.cos(a) * R},${Math.sin(a) * R} L${Math.cos(b) * R},${Math.sin(b) * R} Z`} />;
      })}
    </g>
  );
};

/** Fundo contínuo do vídeo: a textura é declarada no registro e nunca depende do conteúdo. */
export const Background: React.FC<{ style: StyleDefinition; layout: StageLayout; frame: number; fps: number }> = ({ style, layout, frame, fps }) => {
  const { W, H } = layout;
  const p = style.palette;
  const low = React.useContext(LowFxContext);
  const s = frame / fps;
  const soft = mix(p.bg, p.muted, 0.35);
  let art: React.ReactNode = null;
  switch (style.texture) {
    case 'map_paper':
      art = (
        <g>
          <g stroke={mix(p.bg, p.muted, 0.45)} fill="none" transform={`translate(${-s * 5},${-s * 3})`}>
            {Array.from({ length: 16 }, (_, i) => (
              <path key={i} strokeWidth={i % 4 ? 3 : 8} d={`M-100,${i * H * 0.09 - 100} C${W * 0.3},${i * H * 0.09 - 160 + hash(i) * 130} ${W * 0.6},${i * H * 0.09 + hash(i, 2) * 150} ${W + 400},${i * H * 0.09 - 200}`} />
            ))}
            {Array.from({ length: 9 }, (_, i) => <path key={`v${i}`} strokeWidth={4} d={`M${i * W * 0.17},-100 L${i * W * 0.17 + 190},${H + 200}`} />)}
          </g>
          <Grain id="vf-bg-grain" W={W} H={H} opacity={0.42} />
        </g>
      );
      break;
    case 'paper':
    case 'sepia':
      art = <Grain id="vf-bg-grain" W={W} H={H} opacity={style.texture === 'sepia' ? 0.6 : 0.38} />;
      break;
    case 'dots':
      art = (<><Halftone id="vf-bg-dots" color={mix(p.bg, '#000000', 0.12)} size={46} radius={7} /><rect width={W} height={H} fill="url(#vf-bg-dots)" /></>);
      break;
    case 'sunburst':
      art = <Rays color={mix(p.bg, p.accent, 0.22)} W={W} H={H} cy={H * 0.55} turn={s * 2} />;
      break;
    case 'deco':
      art = (
        <g fill="none" stroke={mix(p.bg, p.accent, 0.35)} strokeWidth={3}>
          {Array.from({ length: 13 }, (_, i) => <circle key={i} cx={W / 2} cy={H * 1.02} r={(i + 1) * W * 0.13} />)}
          <g opacity={0.35}><Rays color={mix(p.bg, p.accent, 0.3)} W={W} H={H} cy={H * 1.02} turn={0} n={30} /></g>
        </g>
      );
      break;
    case 'memphis':
      art = (
        <g>
          {Array.from({ length: 34 }, (_, i) => {
            const c = [p.accent, p.accent2, p.muted, p.surface][i % 4];
            const x = hash(i, 1) * W;
            const y = hash(i, 2) * H;
            const turn = hash(i, 3) * 360 + s * 8;
            return (
              <g key={i} transform={`translate(${x},${y}) rotate(${turn})`} opacity={0.75}>
                {i % 3 === 0 ? <path d="M-40,0 l20,-20 l20,20 l20,-20 l20,20" fill="none" stroke={c} strokeWidth={9} /> : i % 3 === 1 ? <circle r={17} fill="none" stroke={c} strokeWidth={9} /> : <rect x={-15} y={-15} width={30} height={30} fill={c} />}
              </g>
            );
          })}
        </g>
      );
      break;
    case 'whiteboard':
      art = (
        <g>
          <linearGradient id="vf-bg-shine" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#ffffff" />
            <stop offset="0.5" stopColor={p.bg} />
            <stop offset="1" stopColor={mix(p.bg, '#8795a1', 0.22)} />
          </linearGradient>
          <rect width={W} height={H} fill="url(#vf-bg-shine)" />
          <path d={`M${W * 0.1},${H * 0.2} q200,-60 420,10 M${W * 0.5},${H * 0.8} q180,40 330,-20`} stroke={p.muted} strokeWidth={60} opacity={0.05} fill="none" strokeLinecap="round" />
        </g>
      );
      break;
    case 'chalk':
      art = <Grain id="vf-bg-grain" W={W} H={H} opacity={0.5} freq={0.014} />;
      break;
    case 'lined':
      art = (<><Lines step={66} color={mix(p.bg, p.muted, 0.55)} width={2} W={W} H={H} vertical={false} /><line x1={64} x2={64} y1={0} y2={H} stroke={p.accent} strokeWidth={3} opacity={0.55} /></>);
      break;
    case 'grid':
    case 'grid_faint':
    case 'pcb': {
      const k = style.texture === 'grid' ? 0.35 : 0.22;
      art = (
        <g>
          <Lines step={54} color={mix(p.bg, p.muted, k)} width={1.5} W={W} H={H} />
          <Lines step={270} color={mix(p.bg, p.muted, k + 0.15)} width={3} W={W} H={H} />
          {style.texture === 'pcb'
            ? Array.from({ length: 22 }, (_, i) => {
                const x = Math.round(hash(i, 1) * 20) * 54;
                const y = Math.round(hash(i, 2) * 34) * 54;
                return <g key={i} stroke={p.muted} strokeWidth={7} fill="none" opacity={0.7}><path d={`M${x},${y} l108,0 l54,54 l0,162`} /><circle cx={x} cy={y} r={11} /></g>;
              })
            : null}
        </g>
      );
      break;
    }
    case 'hatch':
      art = (<g stroke={soft} strokeWidth={2} opacity={0.5}>{Array.from({ length: Math.ceil((W + H) / 16) }, (_, i) => <line key={i} x1={i * 16 - H} y1={H} x2={i * 16} y2={0} />)}</g>);
      break;
    case 'wash':
      art = (
        <g>
          <filter id="vf-bg-wash" filterUnits="userSpaceOnUse" x={0} y={0} width={W} height={H}>
            <feTurbulence type="fractalNoise" baseFrequency={0.006} numOctaves={4} seed={5} result="n" />
            <feDisplacementMap in="SourceGraphic" in2="n" scale={160} />
            <feGaussianBlur stdDeviation={10} />
          </filter>
          <g filter={low ? undefined : 'url(#vf-bg-wash)'} opacity={low ? 0.16 : 0.3}><circle cx={W * 0.2} cy={H * 0.2} r={W * 0.34} fill={p.accent} /><circle cx={W * 0.86} cy={H * 0.78} r={W * 0.36} fill={p.accent2} /></g>
          <Grain id="vf-bg-grain" W={W} H={H} opacity={0.25} />
        </g>
      );
      break;
    case 'sky':
    case 'flat':
      art = (
        <g>
          <linearGradient id="vf-bg-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={p.bg} /><stop offset="1" stopColor={mix(p.bg, '#ffffff', 0.6)} /></linearGradient>
          <rect width={W} height={H} fill="url(#vf-bg-sky)" />
          {[0, 1, 2, 3].map((i) => {
            const x = ((hash(i, 5) * W + s * (10 + i * 5)) % (W + 400)) - 200;
            const y = H * (0.05 + 0.1 * i);
            return <g key={i} fill="#ffffff" opacity={0.7} transform={`translate(${x},${y}) scale(${0.8 + hash(i) * 0.7})`}><ellipse rx={100} ry={32} /><circle cx={-34} cy={-22} r={42} /><circle cx={26} cy={-32} r={52} /></g>;
          })}
        </g>
      );
      break;
    case 'space':
      art = (
        <g>
          {Array.from({ length: 110 }, (_, i) => <circle key={i} cx={hash(i, 1) * W} cy={hash(i, 2) * H} r={1.5 + hash(i, 3) * 4} fill="#fff" opacity={0.35 + 0.5 * Math.abs(Math.sin(s + i))} />)}
          <circle cx={W * 0.86} cy={H * 0.16} r={W * 0.16} fill={p.surface} /><circle cx={W * 0.82} cy={H * 0.145} r={W * 0.04} fill={mix(p.surface, p.muted, 0.4)} />
        </g>
      );
      break;
    case 'sunset':
      art = (
        <g>
          <linearGradient id="vf-bg-sun" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={p.accent2} /><stop offset="0.55" stopColor={p.bg} /><stop offset="1" stopColor={p.surface} /></linearGradient>
          <rect width={W} height={H} fill="url(#vf-bg-sun)" />
          <circle cx={W * 0.5} cy={H * 0.55} r={Math.min(W, H) * 0.3} fill={p.surface} opacity={0.85} />
          {[0, 1, 2, 3, 4].map((i) => <rect key={i} x={0} y={H * (0.56 + i * 0.035)} width={W} height={7 + i * 5} fill={p.bg} />)}
        </g>
      );
      break;
    case 'screen':
      art = (<><radialGradient id="vf-bg-screen"><stop offset="0" stopColor={p.surface} /><stop offset="0.65" stopColor={p.bg} /><stop offset="1" stopColor={mix(p.bg, p.accent, 0.85)} /></radialGradient><rect x={-W * 0.2} y={-H * 0.1} width={W * 1.4} height={H * 1.2} fill="url(#vf-bg-screen)" /></>);
      break;
    case 'waves':
      art = (
        <g fill="none" stroke={mix(p.bg, p.accent2, 0.6)} strokeWidth={5}>
          <circle cx={W * 0.76} cy={H * 0.17} r={Math.min(W, H) * 0.13} fill={p.accent} stroke="none" opacity={0.85} />
          {Array.from({ length: 7 }, (_, r) => Array.from({ length: Math.ceil(W / 140) + 2 }, (_, i) => {
            const x = i * 140 - (r % 2) * 70 - ((s * 12) % 140);
            return [66, 46, 26].map((q) => <path key={`${r}-${i}-${q}`} d={`M${x - q},${H * 0.8 + r * 52} a${q},${q} 0 0 1 ${2 * q},0`} />);
          }))}
          <Grain id="vf-bg-grain" W={W} H={H} opacity={0.35} />
        </g>
      );
      break;
    case 'pixel':
      art = (
        <g shapeRendering="crispEdges">
          {Array.from({ length: 60 }, (_, i) => <rect key={i} x={Math.floor(hash(i, 1) * (W / 12)) * 12} y={Math.floor(hash(i, 2) * (H / 18)) * 12} width={12} height={12} fill={p.ink} opacity={(i + Math.floor(s * 2)) % 5 ? 0.65 : 0.2} />)}
          {Array.from({ length: Math.ceil(W / 60) }, (_, i) => { const h = Math.floor(4 + hash(i, 7) * 14) * 24; return <rect key={`m${i}`} x={i * 60} y={H * 0.8 - h} width={60} height={h + H} fill={p.surface} />; })}
        </g>
      );
      break;
    case 'studio':
      art = (<><radialGradient id="vf-bg-studio"><stop offset="0" stopColor={mix(p.bg, p.muted, 0.35)} /><stop offset="1" stopColor={p.bg} /></radialGradient><rect x={-W * 0.2} width={W * 1.4} height={H} fill="url(#vf-bg-studio)" /></>);
      break;
    case 'hud': {
      const hy = H * 0.62;
      const shift = (s * 0.35) % 1;
      art = (
        <g stroke={p.accent} fill="none">
          <g opacity={0.1}><Lines step={90} color={p.accent} width={1.5} W={W} H={hy} /></g>
          <g opacity={0.42} strokeWidth={2.5}>
            {Array.from({ length: 25 }, (_, i) => <line key={i} x1={W / 2 + (i - 12) * W * 0.045} y1={hy} x2={W / 2 + (i - 12) * W * 0.36} y2={H} />)}
            {Array.from({ length: 12 }, (_, i) => { const y = hy + (H - hy) * Math.pow((i + shift) / 12, 2.1); return <line key={`h${i}`} x1={0} x2={W} y1={y} y2={y} />; })}
          </g>
        </g>
      );
      break;
    }
    case 'lens': {
      const r = Math.min(W * 0.62, H * 0.56);
      const star = makeStar({ innerRadius: 16, outerRadius: 34, points: 7 }).path;
      art = (
        <g>
          <radialGradient id="vf-bg-lens"><stop offset="0" stopColor={mix(p.surface, p.accent, 0.4)} /><stop offset="0.85" stopColor={p.surface} /><stop offset="1" stopColor={p.bg} /></radialGradient>
          <circle cx={W / 2} cy={H * 0.48} r={r} fill="url(#vf-bg-lens)" />
          {Array.from({ length: 22 }, (_, i) => {
            const a = hash(i, 1) * 6.28 + s * 0.05;
            const d = Math.sqrt(hash(i, 2)) * r * 0.9;
            const at = `translate(${W / 2 + Math.cos(a) * d},${H * 0.48 + Math.sin(a) * d}) rotate(${i * 40 + s * 10})`;
            return i % 3 ? <ellipse key={i} transform={at} rx={26} ry={13} fill={p.accent2} opacity={0.2} /> : <path key={i} transform={at} d={star} fill={p.accent} opacity={0.2} />;
          })}
        </g>
      );
      break;
    }
    default:
      art = null;
  }
  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
      <rect width={W} height={H} fill={p.bg} />
      {art}
    </svg>
  );
};
