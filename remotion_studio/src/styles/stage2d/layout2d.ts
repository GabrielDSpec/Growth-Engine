/** Onde cada peça do cenário desenhado cai, em pixels do palco: contas puras, lidas pelo desenho e pelos testes. */
import { ACTOR_HEIGHT } from '../stage/contract';
import { project2DDepth } from '../stage/depth';
import { placeDressing, type Dressing } from '../stage/doorway';
import { BACK_WALL_Z, LIGHTHOUSE_DOOR, LIGHTHOUSE_TOWER, PROP_SHAPES } from '../stage/props';
import type { StagePlan } from '../stage/timeline';

const ppuOf = (plan: StagePlan) => plan.geo.actorH / ACTOR_HEIGHT;

/** Farol no plano da porta: torre com a mesma perspectiva dela, sempre larga e alta o bastante para abrigá-la. */
export function lighthouse2D(plan: StagePlan) {
  const { groundY, scale } = project2DDepth(plan.geo, LIGHTHOUSE_DOOR.z);
  const unit = ppuOf(plan) * scale;
  return {
    x: plan.geo.screen / 2 + LIGHTHOUSE_DOOR.x * ppuOf(plan),
    base: groundY,
    unit,
    width: LIGHTHOUSE_TOWER.radius * 2 * unit,
    top: LIGHTHOUSE_TOWER.top * 2 * unit,
    height: LIGHTHOUSE_TOWER.bands * LIGHTHOUSE_TOWER.step * unit,
    doorWidth: PROP_SHAPES.door.w * unit,
    doorHeight: PROP_SHAPES.door.h * unit,
  };
}

/** Altura do pé-direito, em unidades de mundo. */
export const CEILING = 3.2;

/** Folga de cada lado do vão: a folha e quem a abre. */
const DOOR_ROOM = 0.75;

export interface RoomPiece {
  id: string;
  /** Centro e meia largura, em pixels do palco, já no plano da parede. */
  x: number;
  half: number;
  layer: Dressing['layer'];
}

/** Cômodo desenhado: a linha do chão da parede do fundo, os vãos das portas e o mobiliário que coube fora deles. */
export function room2D(plan: StagePlan, wet: boolean) {
  const ppu = ppuOf(plan);
  const { groundY, scale } = project2DDepth(plan.geo, BACK_WALL_Z);
  const unit = ppu * scale;
  const middle = plan.geo.screen / 2;
  const doors = plan.props.filter((p) => p.wall && p.spec.kind === 'door').map((p) => ({ x: p.x, w: p.shape.w * unit, h: p.shape.h * unit }));
  const own = plan.props.filter((p) => !(p.wall && p.spec.kind === 'door')).map((p) => ({ x: (p.x - middle) / ppu, half: (p.shape.w * scale) / 2, layer: p.wall ? 'wall' : 'floor' }));
  const half = middle / ppu;
  const items: [string, number, number, Dressing['layer']][] = plan.biome === 'hospital'
    ? [['window', -half * 0.62, 0.45, 'wall'], ['cross', half * 0.05, 0.22, 'wall'], ['bed', -half * 0.52, 0.66, 'floor']]
    : plan.biome === 'train'
    ? [['window', -half * 0.6, 0.45, 'wall'], ['window2', half * 0.1, 0.45, 'wall'], ['sofa', -half * 0.56, 0.62, 'floor']]
    : wet
    ? [['window', half * 0.55, 0.55, 'wall'], ['basin', -half * 0.6, 0.34, 'floor'], ['towel', -half * 0.1, 0.28, 'wall']]
    : [['window', -half * 0.62, 0.45, 'wall'], ['frames', half * 0.02, 0.36, 'wall'], ['sofa', -half * 0.56, 0.62, 'floor'], ['floorLamp', half * 0.84, 0.2, 'floor']];
  const dressing: Dressing[] = items.map(([id, x, wide, layer]) => ({ id, x, half: wide * scale, layer }));
  const at = placeDressing(dressing, doors.map((d) => ({ x: (d.x - middle) / ppu, w: d.w / ppu, h: d.h / ppu })), half, DOOR_ROOM * scale);
  const pieces: RoomPiece[] = dressing.flatMap((d) => {
    const x = at[d.id];
    // O objeto do roteiro tem prioridade: nada de duas luminárias, nem mobília em cima dele.
    if (x === null || (d.id === 'floorLamp' && plan.props.some((p) => p.spec.kind === 'lamp')) || own.some((o) => o.layer === d.layer && Math.abs(o.x - x) < o.half + d.half)) return [];
    return [{ id: d.id, x: middle + x * ppu, half: d.half * ppu, layer: d.layer }];
  });
  return { base: groundY, unit, ceiling: groundY - CEILING * unit, doors, pieces };
}
