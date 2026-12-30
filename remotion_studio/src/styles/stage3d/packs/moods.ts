import { mix } from '../../primitives/color';
import type { Mood3D } from '../worlds/shared';

/** Diagramas e raio-X precisam da cor de origem para serem lidos. */
const CLEAN = ['xray_dark', 'split_diagram'];

/** Noite de cada cenário. A luz das lâmpadas é assada no cenário; isto ilumina os atores e dá o tom do ar. */
const BASE: Record<string, Mood3D> = {
  nocturnal_alley: { sky: ['#070B1C', '#101A38', '#22315C', '#3B4A78'], fog: ['#17213F', 6, 26], ambient: ['#8FA6E0', '#4A4666', 1.2], sun: ['#FFC78A', 1.15, -3, 5, 5] },
  retro_bedroom: { sky: ['#0B1024', '#131A34', '#1B2342'], fog: ['#141A30', 9, 30], ambient: ['#8E9BD0', '#6A4A40', 0.52], sun: ['#FFD2A0', 0.32, -4, 5, 5] },
  dim_corridor: { sky: ['#0B100F', '#101816', '#18211E'], fog: ['#141D1A', 5, 21], ambient: ['#A9BFAE', '#4A5046', 0.55], sun: ['#E9F5D8', 0.3, 0.5, 6, 4] },
};

/** Ar de cada console: o de 32 bits é frio e fechado; o de 128 bits, âmbar e esverdeado. */
const AIR: Record<string, { tint: string; k: number; near: number; far: number }> = {
  ps1: { tint: '#1A2430', k: 0.45, near: 0.6, far: 0.72 },
  ps2: { tint: '#4A4420', k: 0.42, near: 0.85, far: 0.95 },
};

/** As lâmpadas são assadas só no cenário: os atores recebem a mesma claridade por este ganho. */
export const ACTOR_GAIN: Record<string, number> = { nocturnal_alley: 2.1, retro_bedroom: 3.8, dim_corridor: 3.8 };

export const packMood = (world: string, style: string): Mood3D => airMood(BASE[world], world, style);

/** Clima do cenário com o ar do console por cima. */
export function airMood(mood: Mood3D, world: string, style: string): Mood3D {
  const air = AIR[style];
  if (!air || CLEAN.includes(world)) return mood;
  const [color, near, far] = mood.fog;
  return {
    sky: mood.sky.map((c) => mix(c, air.tint, air.k)), fog: [mix(color, air.tint, air.k), near * air.near, far * air.far],
    ambient: [mix(mood.ambient[0], air.tint, air.k * 0.35), mix(mood.ambient[1], air.tint, air.k * 0.35), mood.ambient[2]], sun: mood.sun,
  };
}
