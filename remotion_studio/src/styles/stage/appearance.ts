import type { StageActorSpec } from '../../types';
import { mix } from '../primitives/color';
import { BIPED_SCALE, COAT_WHITE, creatureOf, eyesShut, hasTrait, wears, type Creature } from './creature';

// Mesmos ids de `core/video_factory/appearance.py`; um teste compara as listas.
export const BUILDS = ['slim', 'average', 'athletic', 'heavy'] as const;
export const HAIR_STYLES = ['bald', 'buzz', 'short', 'medium', 'long', 'curly', 'bun', 'ponytail'] as const;
export const FACIAL_HAIR = ['none', 'stubble', 'goatee', 'full_beard', 'mustache', 'handlebar'] as const;
export const EYE_STYLES = ['normal', 'narrow', 'wide'] as const;
export const GLASSES = ['none', 'round', 'square', 'sunglasses'] as const;
export const HATS = ['none', 'cap', 'beanie', 'fedora'] as const;
export const TOPS = ['tshirt', 'hoodie', 'jacket', 'suit', 'shirt', 'tank'] as const;
export const BOTTOMS = ['jeans', 'trousers', 'shorts', 'skirt'] as const;

/** O que o desenho do rosto precisa saber da ficha. */
export interface FaceLook {
  eye?: string;
  eyeStyle?: string;
  beard?: string;
  beardColor?: string;
  glasses?: string;
  /** Pele por baixo da barba rala. */
  skin?: string;
  /** Olhos sempre fechados (cego ou de olhos fechados). */
  closed?: boolean;
}

/** Corpo e roupa já resolvidos; campo ausente = visual próprio do estilo. */
export interface Wear {
  /** Largura do corpo e dos ombros em relação ao padrão. */
  girth: number;
  shoulders: number;
  top?: string;
  bottom?: string;
  shoes?: string;
  hair?: string;
  hat?: string;
  hatColor: string;
  face: FaceLook;
  /** Corpo que não é de gente. */
  creature?: Creature;
  coat?: boolean;
  /** Cor da camisa que aparece na abertura do jaleco. */
  coatShirt?: string;
  apron?: boolean;
  cane?: boolean;
  bandage?: boolean;
  elder?: boolean;
  closed?: boolean;
}

export interface Outfit {
  skin: string;
  shirt: string;
  pants: string;
  hair: string;
  wear?: Wear;
}

const GIRTH: Record<string, [girth: number, shoulders: number]> = { slim: [0.88, 0.95], average: [1, 1], athletic: [1.05, 1.12], heavy: [1.24, 1.04] };
const HAT_COLORS: Record<string, string> = { cap: '#2B3A67', beanie: '#7A2F3A', fedora: '#4A3B30' };
const SLEEVES: Record<string, 'none' | 'short' | 'long'> = { tshirt: 'short', tank: 'none', hoodie: 'long', jacket: 'long', suit: 'long', shirt: 'long' };
const TROUSERS: Record<string, string> = { jeans: '#3E5C8A', trousers: '#3A3A46', shorts: '#7A6B4E', skirt: '#5A3F63' };

export const heightOf = (spec: StageActorSpec) => (spec.scale || 1) * (spec.appearance?.height_scale || 1)
  * (spec.body_plan === 'animal_biped' ? BIPED_SCALE[spec.size_class || ''] || 1 : 1);

/** Aplica a ficha por cima das cores padrão do estilo; sem ficha, devolve o padrão intocado. */
export function dress(spec: StageActorSpec, base: Omit<Outfit, 'wear'>): Outfit {
  return sheet(spec, basic(spec, base));
}

/** Espécie, traços, idade e figurino por cima da ficha de aparência; sem nada disso, ela passa intocada. */
function sheet(spec: StageActorSpec, outfit: Outfit): Outfit {
  const creature = creatureOf(spec);
  const coat = wears(spec, 'lab_coat');
  const suit = wears(spec, 'suit');
  const apron = wears(spec, 'apron');
  const elder = spec.age === 'elder';
  const shut = eyesShut(spec);
  const shades = hasTrait(spec, 'dark_glasses');
  const cane = hasTrait(spec, 'white_cane');
  const bandage = hasTrait(spec, 'bandage') || hasTrait(spec, 'injury');
  if (!creature && !coat && !suit && !apron && !elder && !shut && !shades && !cane && !bandage) return outfit;
  const old = outfit.wear || { girth: 1, shoulders: 1, hatColor: '#333333', face: { skin: outfit.skin } };
  const clothed = coat || suit || apron;
  let { skin, shirt, pants, hair } = outfit;
  const wear: Wear = { ...old, face: { ...old.face, closed: shut, ...(shades ? { glasses: 'sunglasses' } : {}) }, coat, apron, cane, bandage, elder, closed: shut };
  if (elder) hair = '#C9CCD3';
  if (creature) {
    // Mãos, antebraços e pernas na cor das patas, quando a espécie tem uma.
    skin = creature.limb || creature.fur;
    hair = creature.fur;
    if (!clothed) {
      shirt = creature.fur;
      pants = creature.limb || mix(creature.fur, '#000000', 0.12);
    }
    Object.assign(wear, { creature, girth: creature.girth, shoulders: 1, hair: 'bald', hat: undefined, shoes: mix(creature.fur, '#000000', 0.45), top: undefined, bottom: undefined });
    wear.face = { ...wear.face, beard: undefined, skin };
  }
  if (suit) {
    shirt = spec.appearance?.top_color || '#2B2F3A';
    wear.top = 'suit';
  }
  if (coat) {
    wear.coatShirt = spec.appearance?.top_color && spec.appearance.top_color.toUpperCase() !== COAT_WHITE ? spec.appearance.top_color : '#3F7FBF';
    shirt = COAT_WHITE;
    wear.top = 'shirt';
    // Calça escura: o jaleco branco contrasta com o que está embaixo e com a parede.
    pants = spec.appearance?.bottom_color || '#2F3650';
  }
  return { skin, shirt, pants, hair, wear };
}

function basic(spec: StageActorSpec, base: Omit<Outfit, 'wear'>): Outfit {
  const a = spec.appearance;
  const skin = a?.skin_tone || spec.color || base.skin;
  const shirt = a?.top_color || spec.shirt_color || base.shirt;
  if (!a) return { ...base, skin, shirt };
  const hair = a.hair_color || base.hair;
  const [girth, shoulders] = GIRTH[a.build || 'average'] || GIRTH.average;
  return {
    skin, shirt, hair,
    pants: a.bottom_color || (a.bottom && TROUSERS[a.bottom]) || base.pants,
    wear: {
      girth, shoulders, top: a.top, bottom: a.bottom, shoes: a.shoes_color, hair: a.hair_style, hat: a.hat === 'none' ? undefined : a.hat, hatColor: HAT_COLORS[a.hat || ''] || '#333333',
      face: { eye: a.eye_color, eyeStyle: a.eye_style, beard: a.facial_hair === 'none' ? undefined : a.facial_hair, beardColor: a.facial_hair_color || hair, glasses: a.glasses === 'none' ? undefined : a.glasses, skin },
    },
  };
}

/** Cor de cada trecho de braço e perna conforme a manga e a barra; `long` = a roupa padrão do estilo cobre o antebraço. */
export function fabrics(o: { skin: string; top: string; pants: string; wear?: Wear; bare?: boolean }, long = false) {
  const { skin, top, pants, wear, bare } = o;
  const sleeve = wear?.top ? SLEEVES[wear.top] : long ? 'long' : 'short';
  const bottom = wear?.bottom;
  return {
    upper: bare || sleeve === 'none' ? skin : (!wear?.top && wear?.creature?.limb) || top,
    fore: !bare && sleeve === 'long' ? top : skin,
    thigh: bottom === 'skirt' ? skin : pants,
    shin: bottom === 'skirt' || bottom === 'shorts' ? skin : pants,
    shoes: wear?.shoes,
  };
}

/** Quanto a barba cobre um ponto do rosto (-1 a 1, y para baixo, boca em `my`): 0, 1 ou sombra parcial. */
export function beardAt(kind: string | undefined, x: number, y: number, my: number): number {
  if (!kind) return 0;
  const ax = Math.abs(x);
  const mustache = ax < 0.38 && Math.abs(y - my + 0.17 - ax * 0.12) < 0.085 - ax * 0.1;
  if (kind === 'mustache') return mustache ? 1 : 0;
  if (kind === 'handlebar') {
    const tip = ax > 0.3 && ax < 0.58 && Math.abs(y - my + 0.08 - Math.sin((ax - 0.3) * 11) * 0.09) < 0.05;
    return mustache || tip ? 1 : 0;
  }
  const mouth = Math.hypot(ax / 0.34, (y - my) / 0.12) < 1;
  if (kind === 'goatee') return !mouth && (mustache || Math.hypot(ax / 0.36, (y - my - 0.2) / 0.34) < 1) && y > my - 0.26 ? 1 : 0;
  const jaw = !mouth && (y > my - 0.25 + Math.max(0, 0.62 - ax) * 0.1 || (ax > 0.8 && y > -0.2));
  return jaw ? (kind === 'stubble' ? 0.38 : 1) : 0;
}
