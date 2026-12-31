import { project2DDepth } from '../stage/depth';
import type { StagePlan } from '../stage/timeline';

/** Perspectiva do palco chapado: quem está no fundo encolhe em volta dos pés e sobe no chão. */
export function depthTransform(plan: StagePlan, x: number, z: number): string | undefined {
  if (!z) return undefined;
  const { groundY, scale } = project2DDepth(plan.geo, z);
  return `translate(${x} ${groundY}) scale(${scale}) translate(${-x} ${-plan.geo.ground})`;
}
