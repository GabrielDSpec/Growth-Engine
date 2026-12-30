import { STAGE_VFX, type StageVfx } from './contract';

/** Sem `stage.vfx`, o cenário sugere o clima; `vfx: []` desliga. */
export const VFX_BY_WORLD: Record<string, StageVfx[]> = {
  nocturnal_alley: ['fog_wisps'], dark_reveal: ['fog_wisps'], dim_corridor: ['dust_motes'], retro_bedroom: ['dust_motes'],
};

export function vfxOf(spec: { world: string; vfx?: string | string[] }): StageVfx[] {
  if (spec.vfx === undefined) return VFX_BY_WORLD[spec.world] || [];
  return [spec.vfx].flat().filter((v): v is StageVfx => (STAGE_VFX as readonly string[]).includes(v)).slice(0, 3);
}

export interface VfxBit {
  p: [number, number, number];
  s: number | [number, number, number];
  turn?: number;
}

export interface VfxArea {
  /** Centro e largura visível, em unidades de mundo. */
  x: number;
  w: number;
  /** De onde saem faíscas, fumaça e fogo. */
  spark: [number, number, number];
  floor: [number, number, number];
}

/** Quantidade fixa por efeito: a malha instanciada não é recriada entre quadros. */
export const VFX_COUNT: Record<StageVfx, number> = { rain: 150, fog_wisps: 7, sparks: 36, smoke: 20, fire_glow: 28, dust_motes: 60, snow: 110 };

/** Sorteio fixo de 0 a 1: a mesma partícula é a mesma em todos os quadros. */
const roll = (i: number, salt: number) => {
  const v = Math.sin(i * 127.1 + salt * 311.7) * 43758.5453;
  return v - Math.floor(v);
};
const wrap = (v: number, size: number) => ((v % size) + size) % size;

/** Posição e tamanho de cada partícula no instante `sec`. */
export function vfxBits(kind: StageVfx, sec: number, area: VfxArea): VfxBit[] {
  const { x, w, spark, floor } = area;
  return Array.from({ length: VFX_COUNT[kind] }, (_, i): VfxBit => {
    const a = roll(i, 1);
    const b = roll(i, 2);
    const c = roll(i, 3);
    const d = roll(i, 4);
    const across = x + (a - 0.5) * w * 1.25;
    switch (kind) {
      case 'rain': {
        const fall = wrap(c * 4 - sec * (5.5 + d * 2), 4);
        return { p: [across - fall * 0.08, fall, -2.6 + b * 3.8], s: [0.012, 0.2 + d * 0.16, 0.012] };
      }
      case 'snow': {
        const fall = wrap(c * 3.6 - sec * (0.35 + d * 0.3), 3.6);
        return { p: [across + Math.sin(sec * 1.1 + a * 9) * 0.14, fall, -2.4 + b * 3.4], s: 0.025 + d * 0.03 };
      }
      case 'dust_motes':
        return { p: [across + Math.sin(sec * 0.35 + b * 9) * 0.22, 0.25 + c * 2.3 + Math.sin(sec * 0.55 + a * 7) * 0.12, -1.8 + b * 2.6], s: 0.012 + d * 0.016 };
      case 'sparks': {
        const life = 0.55 + d * 0.4;
        const age = wrap(sec + c * life, life);
        const speed = 0.7 + b * 1.3;
        const angle = (a - 0.5) * Math.PI * 1.5;
        return {
          p: [spark[0] + Math.sin(angle) * speed * age, Math.max(0.04, spark[1] + Math.cos(angle) * speed * age - 3.2 * age * age), spark[2] + (b - 0.5) * age],
          s: 0.055 * (1 - age / life) + 0.008, turn: a * 6 + sec * 9,
        };
      }
      case 'smoke': {
        const age = wrap(sec + c * 3.2, 3.2);
        return { p: [floor[0] + (a - 0.5) * 0.3 + Math.sin(age * 1.6 + b * 6) * 0.16 * age, floor[1] + age * 0.55, floor[2] + (b - 0.5) * 0.3], s: (0.1 + age * 0.14) * Math.min(1, (3.2 - age) * 2), turn: a * 6 + age };
      }
      case 'fire_glow': {
        const age = wrap(sec + c * 1.3, 1.3);
        return { p: [floor[0] + (a - 0.5) * 0.55 * (1 - age / 2) + Math.sin(sec * 7 + i) * 0.03, floor[1] + age * (0.6 + d * 0.5), floor[2] + (b - 0.5) * 0.25], s: 0.07 * (1 - age / 1.3) + 0.008, turn: sec * 4 + i };
      }
      default: {
        // Névoa: poucas manchas largas que atravessam devagar, rente ao chão.
        const slide = wrap(a * w * 1.6 + sec * (0.12 + d * 0.16) * (i % 2 ? 1 : -1), w * 1.6) - w * 0.8;
        return { p: [x + slide, 0.2 + c * 0.55 + Math.sin(sec * 0.5 + i) * 0.06, -2 + b * 2.6], s: [2 + d * 1.6, 0.55 + c * 0.5, 1] };
      }
    }
  });
}
