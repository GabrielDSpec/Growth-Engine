import type { StagePropSpec } from '../../types';

/** Objeto com desenho próprio no estúdio, em unidades de mundo (ator adulto = 1,8). */
export interface PropShape {
  w: number;
  h: number;
  d: number;
  /** Profundidade de repouso: atrás da linha dos atores, nunca na parede. */
  z: number;
  /** Coisa pequena: fica sobre um apoio, à altura da mão. */
  stand?: boolean;
  /** Cor da luz própria. */
  glow?: string;
}

// Mesmos ids de `core/video_factory/prop_names.py`; um teste compara as duas listas.
export const PROP_SHAPES: Record<string, PropShape> = {
  payphone: { w: 0.92, h: 2.15, d: 0.55, z: -0.72, glow: '#8FE6FF' },
  vhs_tape: { w: 0.44, h: 0.26, d: 0.12, z: -0.5, stand: true },
  tv: { w: 0.95, h: 0.8, d: 0.6, z: -0.75, stand: true, glow: '#8FC0FF' },
  tape_player: { w: 0.5, h: 0.32, d: 0.22, z: -0.5, stand: true },
  radio: { w: 0.56, h: 0.5, d: 0.26, z: -0.5, stand: true },
  door: { w: 1.1, h: 2.2, d: 0.2, z: -0.9 },
  flashlight: { w: 0.5, h: 0.2, d: 0.18, z: -0.45, stand: true, glow: '#FFF0B8' },
  chair: { w: 0.55, h: 1.02, d: 0.52, z: -0.6 },
  table: { w: 1.3, h: 0.8, d: 0.65, z: -0.72 },
  suitcase: { w: 0.8, h: 0.6, d: 0.36, z: -0.45 },
  letter: { w: 0.42, h: 0.3, d: 0.04, z: -0.5, stand: true },
  photo: { w: 0.36, h: 0.44, d: 0.05, z: -0.5, stand: true },
  lamp: { w: 0.46, h: 1.75, d: 0.46, z: -0.75, glow: '#FFD08A' },
  mirror: { w: 0.8, h: 1.75, d: 0.3, z: -0.75 },
  bed: { w: 1.7, h: 1.05, d: 1.2, z: -0.95 },
  crate: { w: 0.68, h: 0.68, d: 0.68, z: -0.6 },
  clock: { w: 0.5, h: 0.5, d: 0.12, z: -0.6, stand: true },
  fire: { w: 0.7, h: 0.7, d: 0.5, z: -0.6, glow: '#FF9A3C' },
  comment_card: { w: 0.9, h: 0.62, d: 0.06, z: -0.55, stand: true },
  test_tube: { w: 0.2, h: 0.56, d: 0.2, z: -0.5, stand: true },
  lab_notebook: { w: 0.6, h: 0.46, d: 0.28, z: -0.5, stand: true },
};

/** Objeto sem medida própria que vai para a mesa, e modelo chato que fica de pé para ser visto. */
const ON_TABLE: PropShape = { w: 0.5, h: 0.42, d: 0.3, z: -0.5, stand: true };

const flat = ([w, h, d]: number[]) => h < 0.35 * Math.max(w, d);

/**
 * Modelo do acervo (altura 1) dentro da caixa do objeto. O que vem deitado (caderno, bússola) é inclinado para a
 * câmera, senão some no quadro. Devolve escala, inclinação em X e quanto subir para não afundar no apoio.
 */
export function fitModel(size: number[], box: { w: number; h: number }): { scale: number; tilt: number; lift: number } {
  const [w, h, d] = size;
  const tilt = flat(size) ? 1.1 : 0;
  const scale = Math.min(box.w / (w / h), box.h / (Math.cos(tilt) + (d / h) * Math.sin(tilt)));
  return { scale, tilt, lift: (d / h / 2) * scale * Math.sin(tilt) };
}

/** Peças do cenário que sairiam repetidas quando a cena traz o próprio objeto. */
export const REPLACES: Record<string, string[]> = { payphone: ['payphone'], tv: ['tv-rack'], chair: ['chair'], bed: ['bed'] };

export const STAND_HEIGHT = 0.72;

/** Do que é feito o apoio das coisas pequenas: a mesinha de madeira só cabe onde há móvel de casa. */
export type SupportKind = 'wood' | 'metal' | 'ice' | 'stone';

export function supportOf(set?: { shell?: string; place?: string }, biome?: string): SupportKind {
  const place = set?.place || '';
  if (/gelo|gelad|glacia|geleira|iceberg|neve|polar|artic/.test(place)) return 'ice';
  if (set?.shell === 'hull_tunnel' || /espacial|orbital|nave|lunar|submarin/.test(place)) return 'metal';
  return biome === 'cave' || /caverna|gruta|masmorra/.test(place) ? 'stone' : 'wood';
}

/** Tampo, corpo e friso de cada apoio que não é a mesa de madeira. */
export const SUPPORT_COLORS: Record<Exclude<SupportKind, 'wood'>, [top: string, body: string, edge: string]> = {
  metal: ['#B7C3D4', '#5E6E86', '#5BE0C8'],
  ice: ['#E6F7FF', '#A9D8EC', '#7FC4E2'],
  stone: ['#A5A2AC', '#6F6C78', '#57545F'],
};

/** Peças de arquitetura: ficam presas a uma parede, nunca soltas no meio do piso. */
export const WALL_PROPS = ['door', 'control_panel', 'mirror', 'clock'];
/** Móveis de chão: saem do caminho quando os atores andam em profundidade. */
export const FLOOR_PROPS = ['bed', 'table', 'chair', 'crate'];
/** Face da parede do fundo onde as peças encostam. */
export const BACK_WALL_Z = -3.65;
/** Entrada do farol (`stage3d/CustomSet3D.tsx`): X a partir do centro da tela e Z da face da torre. */
export const LIGHTHOUSE_DOOR = { x: 0.9, z: -5 };
/** Torre do farol: raios da base e do topo, faixas de alvenaria e altura do centro da lanterna. */
export const LIGHTHOUSE_TOWER = { radius: 1.7, top: 0.98, bands: 8, step: 1.08, lantern: 9.2 };
/** Distância, em profundidade, a que o ator para diante do objeto. */
export const APPROACH_GAP = 0.65;

export interface WallMount {
  /** X em unidades de mundo a partir do centro da tela; sem valor, vale o lugar do roteiro. */
  x?: number;
  z: number;
  /** Altura da base da peça. */
  y: number;
}

/** Onde a peça de arquitetura se prende neste lugar; nulo para objeto solto e nos palcos de diagrama. */
export function wallMount(kind: string, world: string, biome?: string): WallMount | null {
  if (!WALL_PROPS.includes(kind) || world === 'split_diagram' || world === 'xray_dark') return null;
  if (biome === 'coast_lighthouse') {
    const { x, z } = LIGHTHOUSE_DOOR;
    if (kind === 'door') return { x, z, y: 0 };
    // Fora do vão, a torre redonda já recuou: a peça acompanha a alvenaria.
    return kind === 'clock' ? { x, z: z - 0.3, y: 3 } : { x: x + 1.15, z: z - 0.35, y: 0 };
  }
  return { z: BACK_WALL_Z, y: kind === 'clock' ? 1.7 : 0 };
}

/** Medidas finais do objeto: do desenho do estúdio ou do modelo baixado, contidas no que cabe entre os atores. */
/** Menor lado maior e menor lado menor, em unidades de mundo, do objeto principal da história. */
export const FOCUS_SIZE = [0.58, 0.3];

export function shapeOf(spec: StagePropSpec): PropShape {
  const shape = fitted(spec);
  if (!spec.focus) return shape;
  // O objeto de que a história fala tem de ser visto: cresce até o mínimo, sem virar móvel.
  const k = Math.min(2.5, Math.max(1, FOCUS_SIZE[0] / Math.max(shape.w, shape.h), FOCUS_SIZE[1] / Math.min(shape.w, shape.h)));
  return { ...shape, w: shape.w * k, h: shape.h * k, d: shape.d * k };
}

function fitted(spec: StagePropSpec): PropShape {
  const shape = freeShape(spec);
  // O encaixe do roteiro manda no apoio: sobre a mesa, o objeto cabe na mesa.
  if (spec.socket === 'table' && !shape.stand) {
    const k = Math.min(1, 0.5 / shape.h, 0.6 / shape.w);
    return { ...shape, w: shape.w * k, h: shape.h * k, d: shape.d * k, z: -0.5, stand: true };
  }
  return spec.socket === 'floor' ? { ...shape, stand: false } : shape;
}

function freeShape(spec: StagePropSpec): PropShape {
  if (spec.blueprint) {
    const [w, h, d] = spec.blueprint.size;
    const stand = h < 0.6 && w < 0.75 && spec.blueprint.socket !== 'floor';
    return { w, h, d, z: stand ? -0.5 : -0.4 - Math.min(0.6, d / 2), stand };
  }
  // Com texto, o balão cresce o bastante para ser lido no celular.
  if (spec.kind === 'comment_card' && spec.label) return { ...PROP_SHAPES.comment_card, w: 1.25, h: 0.86 };
  const known = PROP_SHAPES[spec.kind];
  const size = spec.size;
  if (!size) return known || (spec.socket === 'table' ? ON_TABLE : PROP_SHAPES.crate);
  // O modelo se ajusta à caixa do desenho (`fitModel`); medir a caixa pelo modelo chato a deixaria enorme.
  if (known?.stand && spec.source === 'polyfork') return known;
  // Peça comprida vira de lado para a câmera (bicicleta, carro).
  const [w, h, d] = size[2] > size[0] * 1.3 ? [size[2], size[1], size[0]] : size;
  if (known) return { ...known, w: Math.min(1.7, (w * known.h) / h), d: Math.min(1.2, (d * known.h) / h) };
  const biggest = Math.max(w, h, d);
  const k = Math.min(2.3 / h, 1.9 / w, biggest < 0.45 ? 0.45 / biggest : Infinity, 1.15);
  const small = h * k < 0.6 && w * k < 0.75;
  if (small && spec.source === 'polyfork' && flat(size)) return ON_TABLE;
  return { w: w * k, h: h * k, d: d * k, z: small ? -0.5 : -0.4 - Math.min(0.6, (d * k) / 2), stand: small };
}

/** O modelo comprido em Z é girado um quarto de volta. */
export const sideways = (spec: StagePropSpec) => Boolean(spec.size && spec.size[2] > spec.size[0] * 1.3);
