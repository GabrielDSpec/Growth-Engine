import { DISTANCE } from '../stage/camera';
import type { StagePlan } from '../stage/timeline';

/** Perspectiva do palco chapado: quem está no fundo encolhe em volta dos pés e sobe no chão. */
export function depthTransform(plan: StagePlan, x: number, z: number): string | undefined {
  if (!z) return undefined;
  const k = DISTANCE / (DISTANCE - z);
  const { ground, actorH } = plan.geo;
  return `translate(${x} ${ground - (1 - k) * actorH * 0.55}) scale(${k}) translate(${-x} ${-ground})`;
}
