import gsap from 'gsap';
import { useMemo } from 'react';
import { useCurrentFrame, useVideoConfig } from 'remotion';
import type { Beats } from '../types';

export const clamp01 = (v: number) => Math.min(1, Math.max(0, v));
export const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
export const easeOut = (t: number) => 1 - Math.pow(1 - clamp01(t), 3);
export const easeInOut = (t: number) => {
  const k = clamp01(t);
  return k * k * (3 - 2 * k);
};
/** Entrada com leve passada do ponto, usada nos elementos que "saltam". */
export const popOut = (t: number) => {
  const k = clamp01(t);
  if (k === 0) return 0;
  return 1 + 2.2 * Math.pow(k - 1, 3) + 1.2 * Math.pow(k - 1, 2);
};
export const progress = (t: number, from: number, to: number) => clamp01((t - from) / Math.max(1e-6, to - from));

/** Pseudoaleatório estável: o mesmo índice gera sempre o mesmo valor em qualquer máquina. */
export function hash(a: number, b = 0): number {
  const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
  return s - Math.floor(s);
}

/** Reduz o ritmo da animação (stop-motion, cinema antigo, pixel art) sem mudar o fps do vídeo. */
export function stepFrame(frame: number, fps: number, motionFps: number): number {
  if (!motionFps || motionFps >= fps) return frame;
  const step = fps / motionFps;
  return Math.floor(Math.floor(frame / step) * step);
}

/** Batidas: gancho, manchete, construção, ênfase, desfecho e saída, com entrada rápida mesmo em cenas longas. */
export function sceneBeats(frame: number, duration: number, fps: number): Beats {
  const s = frame / fps;
  const total = Math.max(0.5, duration / fps);
  const unit = Math.min(1, total / 4);
  const build = 0.55 * unit;
  const buildEnd = Math.max(build + 0.9 * unit, Math.min(total * 0.5, 3.2));
  return {
    hook: progress(s, 0, 0.3 * unit),
    title: progress(s, 0.08 * unit, 0.75 * unit),
    build: progress(s, build, buildEnd),
    emphasis: progress(s, buildEnd - 0.35 * unit, buildEnd + 0.35 * unit),
    payoff: progress(s, Math.min(total * 0.62, buildEnd + 0.4), Math.min(total * 0.62, buildEnd + 0.4) + 0.5 * unit),
    exit: progress(s, total - 0.22, total),
  };
}

/** Linha do tempo GSAP avaliada por quadro: nada roda em tempo real, então o render é idêntico em paralelo. */
export function useGsapFrame<T extends Record<string, number>>(
  initial: T,
  build: (timeline: gsap.core.Timeline, state: T) => void,
  deps: React.DependencyList = []
): T {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { timeline, state } = useMemo(() => {
    const target = { ...initial };
    const tl = gsap.timeline({ paused: true, defaults: { lazy: false } });
    build(tl, target);
    return { timeline: tl, state: target };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  timeline.seek(frame / fps, true);
  return { ...state };
}
