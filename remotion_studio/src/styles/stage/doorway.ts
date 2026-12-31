/**
 * Vão das portas nos cômodos: a parede é aberta em volta delas e o mobiliário sai da frente.
 * Coordenadas em unidades de mundo, com X a partir do centro da tela (o mesmo dos cenários).
 */
import { ACTOR_HEIGHT } from './contract';
import type { StagePlan } from './timeline';

/** Meia largura da faixa da parede que fica livre em volta da porta. */
export const DOOR_CLEAR = 1.55;
/** Quanto um móvel deslocado pode entrar na parede lateral, que o esconde. */
const TUCK = 0.55;

export interface DoorZone {
  x: number;
  w: number;
  h: number;
}

export function doorZones(plan: StagePlan): DoorZone[] {
  const ppu = plan.geo.actorH / ACTOR_HEIGHT;
  return plan.props.filter((p) => p.wall && p.spec.kind === 'door').map((p) => ({ x: (p.x - plan.geo.screen / 2) / ppu, w: p.shape.w, h: p.shape.h }));
}

export interface Dressing {
  id: string;
  x: number;
  /** Meia largura. */
  half: number;
  layer: 'wall' | 'floor';
  /** Peça presa à grade de blocos: não desliza, só some. */
  fixed?: boolean;
}

/** Posição final de cada peça; nulo = não entra na cena. Sem porta, tudo fica onde estava. */
export function placeDressing(items: Dressing[], zones: DoorZone[], room: number, clear = DOOR_CLEAR): Record<string, number | null> {
  const out: Record<string, number | null> = {};
  const taken: (Dressing & { moved: boolean })[] = [];
  const free = (item: Dressing, x: number) => zones.every((z) => Math.abs(x - z.x) >= clear + item.half - 1e-6);
  const clash = (item: Dressing, x: number, moved: boolean) => taken.some((t) => (moved || t.moved) && t.layer === item.layer && Math.abs(t.x - x) < t.half + item.half - 1e-6);
  for (const item of items) {
    let x: number | null = item.x;
    let moved = false;
    if (zones.length && !(free(item, x) && !clash(item, x, false))) {
      moved = true;
      const spots = item.fixed ? [] : zones.flatMap((z) => [z.x - clear - item.half, z.x + clear + item.half]);
      x = spots.filter((c) => Math.abs(c) + item.half <= room + TUCK && free(item, c) && !clash(item, c, true)).sort((a, b) => Math.abs(a - item.x) - Math.abs(b - item.x))[0] ?? null;
    }
    out[item.id] = x;
    if (x !== null) taken.push({ ...item, x, moved });
  }
  return out;
}

/** Trechos de `from` a `to` que sobram depois de abrir os vãos. */
export function wallSpans(from: number, to: number, zones: DoorZone[]): [number, number][] {
  let spans: [number, number][] = [[from, to]];
  for (const { x, w } of zones) {
    const [a, b] = [x - w / 2 + 0.02, x + w / 2 - 0.02];
    spans = spans.flatMap(([l, r]): [number, number][] => (b <= l || a >= r ? [[l, r]] : [[l, a], [b, r]]));
  }
  return spans.filter(([l, r]) => r - l > 0.01);
}

const piece = (id: string, x: number, half: number, layer: Dressing['layer'], fixed?: boolean): Dressing => ({ id, x, half, layer, fixed });

/** Mobiliário de cada cômodo, em ordem de prioridade; `half` é a meia largura do cômodo. */
export const ROOMS: Record<'voxel' | 'street' | 'set', (half: number, wet: boolean) => Dressing[]> = {
  voxel: (h, wet) => [
    piece('window', h - 1.5, 1, 'wall', true),
    piece('shelfLeft', -h, 0.5, 'floor', true),
    piece('shelfRight', h, 0.5, 'floor', true),
    ...(wet ? [] : [piece('chest', h - 1.1, 0.42, 'floor')]),
  ],
  street: (h, wet) => [
    piece('window', h * 0.42, 0.75, 'wall'),
    ...(wet
      ? [piece('basin', -h * 0.55, 0.43, 'floor'), piece('tub', h * 0.62, 0.75, 'floor'), piece('towel', -h * 0.08, 0.4, 'wall'), piece('bottles', h * 0.36 + 0.16, 0.21, 'floor')]
      : [piece('sofa', -h * 0.55, 0.85, 'floor'), piece('clock', -h * 0.12, 0.3, 'wall'), piece('picture', -h * 0.55, 0.48, 'wall'), piece('shelf', h * 0.8, 0.4, 'floor')]),
  ],
  set: (w, wet) => [
    piece('window', w * 0.4, 1.03, 'wall'),
    ...(wet
      ? [piece('basin', -w * 0.62, 0.48, 'floor'), piece('tub', w * 0.56, 0.85, 'floor'), piece('towel', -w * 0.08, 0.4, 'wall'), piece('bottles', w * 0.36 + 0.16, 0.21, 'floor')]
      : [piece('sofa', -w * 0.5, 1.08, 'floor'), piece('clock', w * 0.84, 0.3, 'wall'), piece('frames', -w * 0.5, 0.75, 'wall'), piece('shelf', w * 0.82, 0.43, 'floor'), piece('floorLamp', w * 0.12, 0.34, 'floor')]),
  ],
};
