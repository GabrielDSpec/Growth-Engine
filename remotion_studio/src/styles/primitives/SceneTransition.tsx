import React from 'react';
import { AbsoluteFill } from 'remotion';
import { FLASH_MAX } from '../stage/transition';
import { easeOut, hash, popOut, progress } from './timing';

/** Entrada da cena sobre o fundo contínuo: nunca passa por quadro preto. */
export const SceneTransition: React.FC<{ kind: string; frame: number; fps: number; W: number; H: number; first: boolean; color: string; children: React.ReactNode }> = ({
  kind, frame, fps, W, H, first, color, children,
}) => {
  const raw = first ? 1 : progress(frame, 0, fps * 0.3);
  const t = easeOut(raw);
  const css: React.CSSProperties = {};
  if (raw < 1) {
    if (kind === 'slide') css.transform = `translateX(${(1 - t) * W}px)`;
    else if (kind === 'whip') Object.assign(css, { transform: `translateX(${(1 - t) * W * 1.2}px)`, filter: `blur(${(1 - t) * 14}px)` });
    else if (kind === 'pop') css.transform = `scale(${0.7 + 0.3 * popOut(raw)})`;
    else if (kind === 'fade') css.opacity = 0.15 + 0.85 * t;
    else if (kind === 'wipe') css.clipPath = `inset(0 ${(1 - t) * 100}% 0 0)`;
    else if (kind === 'iris') css.clipPath = `circle(${t * Math.hypot(W, H) * 0.52}px at 50% 46%)`;
    else if (kind === 'pixel') css.clipPath = `inset(0 0 ${Math.floor((1 - t) * 10) * 10}% 0)`;
    else if (kind === 'glitch') css.transform = `translate(${(hash(frame, 1) - 0.5) * 70 * (1 - t)}px, ${(hash(frame, 2) - 0.5) * 24 * (1 - t)}px) skewX(${(hash(frame, 3) - 0.5) * 8 * (1 - t)}deg)`;
  }
  return (
    <AbsoluteFill style={css}>
      {children}
      {kind === 'flash' && raw < 1 ? <AbsoluteFill style={{ backgroundColor: color, opacity: (1 - t) * FLASH_MAX }} /> : null}
    </AbsoluteFill>
  );
};
