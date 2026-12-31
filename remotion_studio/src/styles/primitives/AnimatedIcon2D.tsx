import React from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import { Mark } from './Mark';
import { clamp01 } from './timing';

/** Mesmos ids de `ICON_MOTIONS` em `core/video_factory/visual_asset_router.py`. */
export const ICON_MOTIONS = ['radar', 'fly', 'charge', 'glow', 'ring', 'tick', 'draw', 'static'] as const;
export type IconMotion = (typeof ICON_MOTIONS)[number];

interface Props {
  /** Desenho na malha 100×100. */
  d: string;
  motion?: string;
  /** Progresso do traço, 0..1. */
  t: number;
  stroke: string;
  accent: string;
  width: number;
  sketch: number;
  seed: number;
}

/** Ícone desenhado e depois animado pelo quadro atual: o mesmo quadro sai igual em qualquer render. */
export const AnimatedIcon2D: React.FC<Props> = ({ d, motion = 'draw', t, stroke, accent, width, sketch, seed }) => {
  const { fps } = useVideoConfig();
  const sec = useCurrentFrame() / fps;
  // O movimento só entra quando o traço está quase pronto.
  const k = motion === 'static' ? 0 : clamp01((t - 0.7) / 0.3);
  const cycle = (speed: number, shift = 0) => (sec * speed + shift) % 1;
  const wave = (speed: number) => Math.sin(sec * speed);

  let move = '';
  let behind: React.ReactNode = null;
  if (motion === 'radar') {
    behind = [0, 1 / 3, 2 / 3].map((shift) => {
      const u = cycle(0.6, shift);
      return <circle key={shift} cx={50} cy={50} r={34 + u * 34} fill="none" stroke={accent} strokeWidth={4 * (1 - u) + 1} opacity={(1 - u) * 0.8 * k} />;
    });
  } else if (motion === 'fly') {
    const glide = wave(1.8) * 6 * k;
    move = `translate(${glide} ${-glide})`;
    behind = [0, 1, 2].map((i) => {
      const u = cycle(1.1, i / 3);
      return <path key={i} d={`M${22 - u * 26 + i * 9},${62 + u * 26 + i * 9} l-13,13`} stroke={accent} strokeWidth={5} strokeLinecap="round" opacity={(1 - u) * 0.85 * k} />;
    });
  } else if (motion === 'charge') {
    const level = Math.floor(cycle(0.5) * 4);
    const pulse = 1 + 0.05 * wave(5) * k;
    move = `translate(50 50) scale(${pulse}) translate(-50 -50)`;
    behind = [0, 1, 2].map((i) => <rect key={i} x={24 + i * 15} y={38} width={11} height={24} rx={3} fill={accent} opacity={(i < level ? 0.85 : 0.12) * k} />);
  } else if (motion === 'glow') {
    behind = (
      <g transform={`rotate(${sec * 18} 50 50)`} opacity={(0.55 + 0.35 * wave(3)) * k}>
        {Array.from({ length: 10 }, (_, i) => <path key={i} d="M50,-8 L50,-20" transform={`rotate(${i * 36} 50 50)`} stroke={accent} strokeWidth={5} strokeLinecap="round" />)}
      </g>
    );
  } else if (motion === 'ring') {
    const burst = cycle(0.7) < 0.55 ? 1 : 0;
    move = `rotate(${wave(46) * 5 * burst * k} 50 50)`;
    behind = [-1, 1].map((side) => [0, 1].map((i) => (
      <path key={`${side}${i}`} d={`M${50 + side * (50 + i * 11)},30 q${side * 12},20 0,40`} fill="none" stroke={accent} strokeWidth={4} strokeLinecap="round" opacity={burst * (i ? 0.45 : 0.85) * k} />
    )));
  } else if (motion === 'tick') {
    const beat = cycle(1);
    move = `rotate(${(Math.floor(sec) % 2 ? -1 : 1) * 7 * Math.exp(-beat * 7) * k} 50 50)`;
  } else if (motion === 'draw') {
    move = `translate(0 ${wave(1.6) * 3.5 * k})`;
  }
  return (
    <g>
      {behind}
      <g transform={move || undefined}>
        <Mark d={d} stroke={stroke} width={width} sketch={sketch} seed={seed} progress={t} />
      </g>
    </g>
  );
};
