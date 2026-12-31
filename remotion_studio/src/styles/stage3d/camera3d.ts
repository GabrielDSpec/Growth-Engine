import { clamp01 } from '../primitives/timing';
import { ACTOR_HEIGHT, DISTANCE, handheldAt } from '../stage/camera';
import { actorAt, findActor } from '../stage/timeline';
import type { StageView } from '../stage/useStage';
import type { V3 } from './kit';

export { ACTOR_HEIGHT };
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
  /** Inclinação lateral, em radianos. */
  roll: number;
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
  const yaw = split ? 0 : cam.yaw + cam.sway * (Math.sin(sec * 0.45) * 0.035 + close * 0.14 * Math.sin(sec * 0.6 + 0.8));
  const pitch = split ? PITCH : cam.pitch;
  const hand = handheldAt(sec, split ? 0 : cam.hand);
  const amp = cam.shake * 0.05;
  const shakeX = (Math.sin(sec * 41) + Math.sin(sec * 67 + 1.3)) * 0.5 * amp;
  const shakeY = (Math.sin(sec * 53 + 0.7) + Math.sin(sec * 37)) * 0.5 * amp;
  const d = DISTANCE / (split ? 1 : cam.zoom);
  const cz = split ? 0 : cam.cz || 0;
  const target: V3 = [x + shakeX + hand.x, y + shakeY + hand.y, cz];
  return {
    target,
    position: [target[0] + Math.sin(yaw) * Math.cos(pitch) * d, target[1] + Math.sin(pitch) * d, cz + Math.cos(yaw) * Math.cos(pitch) * d],
    roll: split ? 0 : cam.roll + hand.roll,
    fov: (Math.atan(height / (2 * ppu * DISTANCE)) * 360) / Math.PI,
    offset: [W / 2 - (split ? plan.geo.x + plan.geo.w / 2 : cam.vx), height / 2 - vy],
  };
}

/** Lugar e giro de um ator durante um plano que o reposiciona, no lugar dos da encenação. */
export interface Blocking {
  x: number;
  z: number;
  yaw: number;
}

/**
 * Plano sobre o ombro: quem está de costas vem para perto da lente, no canto do quadro, e o outro se vira para ele.
 * É o truque de marcação do cinema: o cenário continua visto de frente e nenhuma parede entra na câmera.
 */
export function blockingOf(view: StageView, space: Space, lens: Lens, W: number): Record<string, Blocking> {
  const { cam, plan, sec } = view;
  const back = findActor(plan, cam.over);
  const seen = findActor(plan, cam.facing);
  if (!back || !seen || view.split) return {};
  const x = (id: typeof back) => space.X(actorAt(plan.actors, id, sec).x);
  // Fica do lado em que já estava; com painel numa lateral, do lado livre dela.
  const side = Math.abs(cam.vx - W / 2) > 40 ? Math.sign(cam.vx - W / 2) * -1 : Math.sign(x(back) - x(seen)) || -1;
  const near = 2.3;
  const edge = ((side < 0 ? cam.vx : W - cam.vx) / (space.ppu * DISTANCE)) * near;
  const [cx, , cz] = lens.position;
  const look = Math.atan2(cx - lens.target[0], cz - lens.target[2]);
  const lateral = side * (edge + 0.02);
  return {
    [back.spec.id]: { x: cx - Math.sin(look) * near + Math.cos(look) * lateral, z: cz - Math.cos(look) * near - Math.sin(look) * lateral, yaw: Math.PI - side * 0.42 },
    [seen.spec.id]: { x: x(seen) - side * (edge > 0.7 ? 0.3 : 0.17), z: actorAt(plan.actors, seen, sec).z, yaw: side * 0.36 },
  };
}
