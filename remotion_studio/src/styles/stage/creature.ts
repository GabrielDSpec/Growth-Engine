import type { StageActorSpec } from '../../types';

// Mesmos ids de `core/video_factory/species.py`; um teste compara as listas.
export const BODY_PLANS = ['human_biped', 'animal_biped', 'robot_biped', 'quadruped', 'bird', 'tentacled', 'other'] as const;
export const SUPPORTED_PLANS = ['human_biped', 'animal_biped', 'robot_biped', 'quadruped'] as const;
export const SNOUTS = ['none', 'muzzle', 'short_snout', 'long_snout', 'broad'] as const;
export const EARS = ['human', 'round_side', 'round_top', 'pointed', 'long_upright', 'antennae', 'floppy', 'large_flat'] as const;
export const TAILS = ['none', 'long_curled', 'bushy', 'short_round', 'cat_long', 'wagging', 'tufted'] as const;
export const TAIL_SHAPES = ['none', 'flat', 'ringed'] as const;
export const FACE_MARKINGS = ['none', 'bandit_mask', 'eye_patches', 'buck_teeth'] as const;
/** Altura do bicho em pé em relação a um adulto; espelha `BIPED_SCALE` do Python. */
export const BIPED_SCALE: Record<string, number> = { tiny: 0.5, small: 0.68, medium: 0.82, large: 1, huge: 1.12 };
export const HEAD_SHAPES = ['human', 'primate', 'rounded', 'angular_bot'] as const;
export const TRAITS = ['blind', 'closed_eyes', 'dark_glasses', 'white_cane', 'injury', 'bandage', 'collar', 'anthropomorphic'] as const;
export const WARDROBE = ['lab_coat', 'suit', 'apron', 'casual'] as const;

export const COAT_WHITE = '#F7FAFF';
export const COAT_EDGE = '#2B3552';

/** Corpo que não é de gente: cabeça, focinho, orelhas e cauda montados pelas partes da ficha. */
export interface Creature {
  /** Falso = plano corporal sem rig: o boneco sai como marcador, nunca como gente. */
  supported: boolean;
  snout: string;
  ears: string;
  tail: string;
  head: string;
  fur: string;
  muzzle: string;
  girth: number;
  /** Só de alguns bichos: tromba, juba ou crina e chifres. */
  trunk: boolean;
  mane: string;
  horns: boolean;
  /** Perna reta com casco. */
  hoofed: boolean;
  /** `none` | `spotted` | `striped`, na cor `patternColor`. */
  pattern: string;
  patternColor: string;
  /** Bípede malhado (panda, guaxinim): as manchas vão nas orelhas e em volta dos olhos. */
  patched: boolean;
  tailShape: string;
  faceMarkings: string;
  /** Vazio = mesma cor da pelagem. */
  limb: string;
  ear: string;
}

const GIRTH: Record<string, number> = { slim: 0.9, average: 1, heavy: 1.24 };

export function creatureOf(spec: StageActorSpec): Creature | null {
  const plan = spec.body_plan || 'human_biped';
  if (plan === 'human_biped') return null;
  const parts = spec.parts || {};
  return {
    supported: (SUPPORTED_PLANS as readonly string[]).includes(plan),
    snout: parts.snout || 'none',
    ears: parts.ears || (plan === 'robot_biped' ? 'antennae' : 'round_top'),
    tail: parts.tail || 'none',
    head: parts.head_shape || (plan === 'robot_biped' ? 'angular_bot' : 'rounded'),
    fur: parts.fur_color || '#8A6A50',
    muzzle: parts.muzzle_color || '#E8D2B5',
    girth: GIRTH[parts.build || 'average'] || 1,
    trunk: parts.trunk === 'trunk',
    mane: parts.mane || 'none',
    horns: parts.horns === 'horns',
    hoofed: parts.feet === 'hoof',
    pattern: parts.pattern || 'none',
    patternColor: parts.pattern_color || '#2F2826',
    patched: plan === 'animal_biped' && parts.pattern === 'spotted',
    tailShape: parts.tail_shape || 'none',
    faceMarkings: parts.face_markings || 'none',
    limb: parts.limb_color || '',
    ear: parts.ear_color || '',
  };
}

/** Quanto orelhas, antenas e chifres passam do alto da cabeça, em unidades de uma cabeça de raio 13. */
const EAR_RISE: Record<string, number> = { long_upright: 21, antennae: 13, pointed: 10, large_flat: 5, round_top: 3 };
export function crownRise(spec: StageActorSpec): number {
  const c = creatureOf(spec);
  return c && c.supported ? Math.max(EAR_RISE[c.ears] || 0, c.horns ? 10 : 0, c.mane === 'crest' ? 6 : 0) : 0;
}
export const hasTrait = (spec: StageActorSpec, trait: string) => Boolean(spec.traits?.includes(trait));
export const wears = (spec: StageActorSpec, item: string) => Boolean(spec.wardrobe?.includes(item));
/** Cego ou de olhos fechados: as pálpebras nunca abrem, nem no susto. */
export const eyesShut = (spec: StageActorSpec) => hasTrait(spec, 'blind') || hasTrait(spec, 'closed_eyes');
/** Expressões que arregalam viram concentração em quem está de olhos fechados. */
export const calmMood = (mood: string, shut: boolean) => (shut && (mood === 'surprised' || mood === 'scared') ? 'thinking' : mood);

/** Manchas do tronco: `[posição da anca ao peito, altura em raios (+ = em cima), meio comprimento, meia altura]`. */
export const BODY_SPOTS: [k: number, up: number, rx: number, ry: number][] = [[0.12, 0.35, 0.62, 0.5], [0.52, -0.05, 0.5, 0.6], [0.88, 0.5, 0.46, 0.42], [0.44, 0.75, 0.38, 0.28]];
/** Listras: posição ao longo do tronco. */
export const BODY_STRIPES = [0.14, 0.34, 0.54, 0.74];
