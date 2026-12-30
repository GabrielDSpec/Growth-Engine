import { clamp01 } from '../primitives/timing';
import type { StageView } from '../stage/useStage';
import type { V3 } from './kit';

/** Altura em unidades de mundo de um ator de escala 1; um bloco do estilo voxel mede 1. */
export const ACTOR_HEIGHT = 1.8;
const DISTANCE = 7.4;
const PITCH = 0.15;

/** Conversão entre os pixels do plano comum (o mesmo do 2D) e o mundo 3D. */
export interface Space {
  ppu: number;
  /** Pixel do palco para X do mundo; os atores andam em Z = 0. */
  X: (px: number) => number;
  /** X do mundo no centro da tela: em 16:9 a área dos atores não fica no meio. */
  screenX: number;
}

export function spaceOf(view: StageView, W: number): Space {
  const { geo } = view.plan;
  const middle = geo.x + geo.w / 2;
  const ppu = geo.actorH / ACTOR_HEIGHT;
  return { ppu, X: (px) => (px - middle) / ppu, screenX: (W / 2 - middle) / ppu };
}

export interface Lens {
  position: V3;
  target: V3;
  fov: number;
  /** Deslocamento da janela, em pixels: leva o alvo ao ponto da tela livre de painéis, manchete e legenda. */
  offset: [number, number];
}

/** Câmera 3D do quadro. O enquadramento vem de `stage/camera.ts`; aqui o zoom vira aproximação real e o susto vira tremor. */
export function lensOf(view: StageView, space: Space, W: number, H: number): Lens {
  const { cam, sec, plan, split, free, half } = view;
  const { X, ppu } = space;
  const height = split ? half : H;
  const vy = split ? plan.geo.ground - free : cam.vy;
  const x = X(cam.cx);
  const y = split ? 0 : (plan.geo.ground - cam.cy) / ppu;
  // Aproximações orbitam um pouco em volta do ator: é o que mostra que a cena tem profundidade.
  const close = clamp01((cam.zoom - 1) / 0.5);
  const yaw = split ? 0 : Math.sin(sec * 0.45) * 0.035 + close * 0.14 * Math.sin(sec * 0.6 + 0.8);
  const amp = cam.shake * 0.05;
  const shakeX = (Math.sin(sec * 41) + Math.sin(sec * 67 + 1.3)) * 0.5 * amp;
  const shakeY = (Math.sin(sec * 53 + 0.7) + Math.sin(sec * 37)) * 0.5 * amp;
  const d = DISTANCE / (split ? 1 : cam.zoom);
  const target: V3 = [x + shakeX, y + shakeY, 0];
  return {
    target,
    position: [target[0] + Math.sin(yaw) * Math.cos(PITCH) * d, target[1] + Math.sin(PITCH) * d, Math.cos(yaw) * Math.cos(PITCH) * d],
    fov: (Math.atan(height / (2 * ppu * DISTANCE)) * 360) / Math.PI,
    offset: [W / 2 - (split ? plan.geo.x + plan.geo.w / 2 : cam.vx), height / 2 - vy],
  };
}
