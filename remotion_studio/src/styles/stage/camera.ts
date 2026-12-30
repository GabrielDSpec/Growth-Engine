import type { StageShotSpec } from '../../types';
import { clamp01, easeInOut, lerp } from '../primitives/timing';
import type { StagePlan, Timed } from './timeline';

export interface CameraState {
  /** Ponto do palco enquadrado e ponto da tela onde ele aparece. */
  cx: number;
  cy: number;
  vx: number;
  vy: number;
  zoom: number;
  shake: number;
}

export interface CameraRig {
  /** Centro horizontal da área livre para os atores. */
  middle: number;
  /** Faixa vertical livre da tela, entre os painéis e a legenda. */
  zone: { top: number; bottom: number };
  /** Maior zoom em que o ator mais alto ainda cabe abaixo dos painéis. */
  maxZoom: number;
  /** Ponto de interesse do alvo no instante; rosto, ou abdômen quando há marcas nele. */
  focus: (target: string | undefined, sec: number) => { x: number; y: number };
}

const ZOOM: Record<string, number> = { wide: 1, follow: 1.14, zoom_punch: 1.32, closeup: 1.85, pan: 1.16, split: 1 };
const BLEND: Record<string, number> = { zoom_punch: 0.16, closeup: 0.45 };

function shotState(plan: StagePlan, rig: CameraRig, shot: Timed<StageShotSpec>, sec: number): CameraState {
  const { geo } = plan;
  const t = Math.max(0, sec - shot.start);
  const { middle } = rig;
  const zoom = shot.zoom || ZOOM[shot.shot] || 1;
  // O chão fica parado na tela em planos abertos: o zoom cresce a partir dos pés.
  const grounded = (z: number, cx: number): CameraState => ({ cx, cy: geo.ground, vx: middle, vy: geo.ground, zoom: Math.min(z, rig.maxZoom), shake: shot.shake || 0 });
  if (shot.shot === 'follow') return grounded(zoom, rig.focus(shot.target, sec).x);
  if (shot.shot === 'pan') return grounded(zoom, lerp(middle - geo.w * 0.12, middle + geo.w * 0.12, easeInOut(t / Math.max(1.5, plan.duration - shot.start))));
  if (shot.shot === 'zoom_punch') {
    const kick = Math.exp(-t * 7) * Math.sin(t * 26) * 0.07;
    return { ...grounded(zoom + kick, lerp(middle, rig.focus(shot.target, sec).x, 0.6)), shake: (shot.shake ?? 0.35) * Math.exp(-t * 2.2) };
  }
  if (shot.shot === 'closeup') {
    const f = rig.focus(shot.target, sec);
    return { cx: f.x, cy: f.y, vx: middle, vy: (rig.zone.top + rig.zone.bottom) / 2, zoom: zoom * (1 + 0.012 * Math.min(t, 6)), shake: shot.shake || 0 };
  }
  // Aproximação lenta: nem o plano geral fica congelado.
  return grounded(zoom * (1 + 0.05 * clamp01(sec / Math.max(3, plan.duration))), middle);
}

/** Câmera do quadro: interpola do enquadramento anterior para o atual. */
export function cameraAt(plan: StagePlan, rig: CameraRig, sec: number): CameraState {
  const opening: Timed<StageShotSpec> = { shot: 'wide', start: 0 };
  const cues = plan.shots.length && plan.shots[0].start <= 0.05 ? plan.shots : [opening, ...plan.shots];
  const i = cues.reduce((best, cue, k) => (cue.start <= sec ? k : best), 0);
  const cur = shotState(plan, rig, cues[i], sec);
  const k = i ? easeInOut((sec - cues[i].start) / (BLEND[cues[i].shot] || 0.4)) : 1;
  if (k >= 1) return cur;
  const old = shotState(plan, rig, cues[i - 1], sec);
  const mixState = (key: keyof CameraState) => lerp(old[key], cur[key], k);
  return { cx: mixState('cx'), cy: mixState('cy'), vx: mixState('vx'), vy: mixState('vy'), zoom: mixState('zoom'), shake: mixState('shake') };
}

/** Transform SVG; `depth` 1 é o plano dos atores e valores menores ficam mais longe e se movem menos. */
export function cameraTransform(cam: CameraState, sec: number, depth = 1): string {
  const z = lerp(1, cam.zoom, depth);
  const amp = cam.shake * 16 * depth;
  const sx = (Math.sin(sec * 41) + Math.sin(sec * 67 + 1.3)) * 0.5 * amp;
  const sy = (Math.sin(sec * 53 + 0.7) + Math.sin(sec * 37)) * 0.5 * amp;
  const cx = lerp(cam.vx, cam.cx, depth);
  return `translate(${cam.vx + sx} ${lerp(cam.cy, cam.vy, depth) + sy}) scale(${z}) translate(${-cx} ${-cam.cy})`;
}
