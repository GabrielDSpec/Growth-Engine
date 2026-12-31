/**
 * A perspectiva do palco chapado num lugar só: ator, objeto de parede, porta e cenário 2D projetam por aqui, então quem
 * está na mesma profundidade pisa na mesma linha e encolhe na mesma proporção.
 */
import { ACTOR_HEIGHT } from './contract';
import type { PropPlan, StagePlan } from './timeline';

/** Distância da câmera 3D no plano aberto; o 2D usa a mesma para encolher o que está no fundo. */
export const DISTANCE = 7.4;
/** Quanto o chão sobe até o horizonte, em alturas de ator. */
const RISE = 0.55;
/** A porta desenhada é um pouco mais alta que o volume 3D: o ator para um passo à frente dela e não a alcança em altura. */
export const DOOR_2D_STRETCH = 1.06;

export function project2DDepth(geo: { ground: number; actorH: number }, z: number): { groundY: number; scale: number } {
  const scale = DISTANCE / (DISTANCE - z);
  return { groundY: geo.ground - (1 - scale) * geo.actorH * RISE, scale };
}

/** Caixa da porta já projetada, em pixels do palco: centro, soleira, largura e altura, e o vão por onde se passa. */
export function door2DBox(plan: StagePlan, door: PropPlan) {
  const ppu = plan.geo.actorH / ACTOR_HEIGHT;
  const z = door.wall?.z ?? door.shape.z;
  const { groundY, scale } = project2DDepth(plan.geo, z);
  const w = door.shape.w * ppu * scale;
  const h = door.shape.h * DOOR_2D_STRETCH * ppu * scale;
  const y = groundY - (door.wall?.y ?? 0) * ppu;
  return { x: door.x, y, w, h, z, scale, opening: { x: door.x - w * 0.38, y: y - h * 0.94, w: w * 0.76, h: h * 0.94 } };
}
