/**
 * Âncoras dos lugares por dados (`core/video_factory/places.json`): medida, posição nomeada e receita de peças.
 * A mesma receita é desenhada pelo 2D e pelo 3D; aqui só há contas puras.
 */
import type { StageAnchor } from '../../types';
import { DISTANCE } from './depth';

/** Forma da peça: caixa, disco virado para a câmera, cilindro em pé, cano deitado ou bola. */
export type PartShape = 'box' | 'disc' | 'cyl' | 'pipe' | 'ball';

/** `[x do centro, y da base, largura, altura, cor, forma, avanço para a câmera]`, em unidades de mundo. */
export type AnchorPart = [x: number, y: number, w: number, h: number, color: string, shape?: PartShape, z?: number];

export interface AnchorShape {
  w: number;
  h: number;
  d: number;
  /** Coisa pequena: fica em cima de um gabinete, nunca no chão. */
  stand?: boolean;
  parts: AnchorPart[];
}

/** Maior largura e altura de um blueprint preso à parede. */
const WALL_FIT = [1.0, 0.8];
/** Altura do gabinete das âncoras pequenas. */
export const ANCHOR_STAND = 0.8;
/** Estrado do salão: tudo que está atrás de `PODIUM_Z` fica em cima dele. */
export const PODIUM = 0.26;
export const PODIUM_Z = -2.5;

const INK = '#23262E';
const STEEL = '#8B98A8';
const WHITE = '#F5F8FA';
const WOOD = '#9A6436';
const DARK_WOOD = '#6B4527';
const GLASS = '#BFE6F5';
const BRASS = '#E0B04A';

const row = (n: number, draw: (i: number) => AnchorPart): AnchorPart[] => Array.from({ length: n }, (_, i) => draw(i));
const BOOKS = ['#C8474C', '#3F7FBF', '#E0B04A', '#4E8A5A', '#8A5AA8'];

const shape = (w: number, h: number, d: number, parts: AnchorPart[], stand?: boolean): AnchorShape => ({ w, h, d, parts, stand });

export const ANCHOR_SHAPES: Record<string, AnchorShape> = {
  lab_bench: shape(1.7, 1.25, 0.6, [
    [-0.74, 0, 0.12, 0.8, STEEL], [0.74, 0, 0.12, 0.8, STEEL], [0, 0.1, 1.4, 0.5, 'wall'], [0, 0.8, 1.7, 0.1, 'trim'],
    [-0.5, 0.9, 0.2, 0.24, GLASS, 'cyl', 0.05], [-0.5, 0.9, 0.18, 0.11, '#3FD07A', 'cyl', 0.08], [-0.2, 0.9, 0.14, 0.34, GLASS, 'cyl'], [-0.2, 0.9, 0.12, 0.14, 'accent', 'cyl', 0.03],
    [0.45, 0.9, 0.34, 0.2, '#C9D2DC'], [0.45, 1.1, 0.12, 0.12, '#FF6A5A', 'ball'],
  ]),
  microscope: shape(0.48, 0.62, 0.36, [
    [0, 0, 0.44, 0.08, INK], [-0.1, 0.08, 0.09, 0.42, STEEL], [0.02, 0.22, 0.3, 0.05, INK, 'box', 0.06], [0.04, 0.34, 0.13, 0.28, WHITE, 'cyl', 0.06],
    [0.04, 0.58, 0.16, 0.08, INK, 'cyl', 0.06], [-0.17, 0.26, 0.1, 0.1, 'accent', 'disc', 0.1],
  ], true),
  test_tube_rack: shape(0.64, 0.5, 0.26, [
    [0, 0, 0.64, 0.07, WOOD], [0, 0.26, 0.64, 0.05, WOOD, 'box', 0.06], [-0.3, 0, 0.05, 0.3, DARK_WOOD], [0.3, 0, 0.05, 0.3, DARK_WOOD],
    ...row(4, (i) => [-0.2 + i * 0.135, 0.07, 0.09, 0.42, GLASS, 'cyl']),
    ...row(4, (i) => [-0.2 + i * 0.135, 0.07, 0.08, 0.14 + (i % 3) * 0.07, ['#3FD07A', '#E8564E', '#4EA8FF', '#E0B04A'][i], 'cyl', 0.04]),
  ], true),
  beaker: shape(0.36, 0.44, 0.3, [[0, 0, 0.34, 0.42, GLASS, 'cyl'], [0, 0, 0.32, 0.2, '#3FD07A', 'cyl', 0.05], [0, 0.4, 0.38, 0.04, STEEL, 'cyl']], true),
  monitor: shape(0.82, 0.58, 0.1, [[0, 0, 0.82, 0.58, INK], [0, 0.05, 0.72, 0.48, '#12324A', 'box', 0.06], ...row(3, (i) => [-0.08, 0.14 + i * 0.12, 0.44 - i * 0.08, 0.035, '#5BE38A', 'box', 0.08]), [0.27, 0.34, 0.09, 0.09, 'accent', 'disc', 0.08]]),
  whiteboard: shape(1.2, 0.82, 0.06, [[0, 0, 1.2, 0.82, STEEL], [0, 0.05, 1.1, 0.72, WHITE, 'box', 0.04], [-0.22, 0.54, 0.5, 0.04, '#2B6FD9', 'box', 0.06], [-0.14, 0.4, 0.66, 0.04, INK, 'box', 0.06], [-0.27, 0.26, 0.4, 0.04, '#D8362E', 'box', 0.06], [0.34, 0.2, 0.24, 0.24, 'accent', 'disc', 0.06], [0, -0.05, 0.6, 0.05, STEEL, 'box', 0.08]]),
  porthole: shape(0.82, 0.82, 0.12, [
    [0, 0, 0.82, 0.82, 'trim', 'disc'], [0, 0.1, 0.62, 0.62, '#0E3A5C', 'disc', 0.05], [0.08, 0.28, 0.14, 0.14, '#4FA8D8', 'disc', 0.07], [-0.12, 0.46, 0.07, 0.07, '#8FD4F0', 'disc', 0.07], [-0.04, 0.54, 0.22, 0.04, '#6FC0E8', 'box', 0.07],
    ...[[0, 0.72], [0.36, 0.37], [0, 0.03], [-0.36, 0.37]].map(([x, y]): AnchorPart => [x, y, 0.07, 0.07, INK, 'disc', 0.08]),
  ]),
  pipe: shape(3.2, 0.44, 0.3, [
    [0, 0.22, 3.2, 0.16, 'trim', 'pipe'], [0, 0.02, 3.2, 0.1, '#B8683A', 'pipe', 0.06], ...row(4, (i) => [-1.2 + i * 0.8, 0.19, 0.1, 0.22, STEEL, 'box', 0.04]),
    [0.55, 0, 0.24, 0.24, '#D8362E', 'disc', 0.18], [0.55, 0.09, 0.06, 0.06, INK, 'disc', 0.2],
  ]),
  control_panel: shape(1.34, 1.24, 0.5, [
    [0, 0, 1.2, 0.72, 'trim'], [0, 0.72, 1.34, 0.5, '#2E3A48'], [-0.42, 0.88, 0.26, 0.26, WHITE, 'disc', 0.06], [-0.42, 0.98, 0.14, 0.03, '#D8362E', 'box', 0.08], [-0.08, 0.88, 0.26, 0.26, WHITE, 'disc', 0.06], [-0.08, 0.98, 0.03, 0.12, INK, 'box', 0.08],
    [0.35, 0.86, 0.42, 0.3, '#0F3A2C', 'box', 0.04], [0.35, 1.0, 0.3, 0.025, '#59F2A0', 'box', 0.07],
    ...row(6, (i) => [-0.45 + i * 0.18, 0.76, 0.08, 0.06, ['#FF5A4F', '#FFD24A', '#59F2A0'][i % 3], 'box', 0.08]),
    [-0.32, 0.18, 0.44, 0.36, '#3B4654', 'box', 0.04], [0.32, 0.18, 0.44, 0.36, '#3B4654', 'box', 0.04],
  ]),
  periscope: shape(0.5, 2.5, 0.3, [[0, 0, 0.34, 0.12, INK], [0, 0.1, 0.14, 2.4, STEEL, 'cyl'], [0, 1.02, 0.3, 0.26, 'trim', 'box', 0.08], [-0.24, 1.1, 0.24, 0.07, INK, 'pipe', 0.1], [0.24, 1.1, 0.24, 0.07, INK, 'pipe', 0.1], [0.04, 1.08, 0.12, 0.12, '#0E3A5C', 'disc', 0.2], [0, 1.9, 0.22, 0.1, 'accent', 'cyl']]),
  sonar: shape(0.84, 1.36, 0.4, [[0, 0, 0.6, 0.6, 'trim'], [0, 0.6, 0.84, 0.76, '#2E3A48'], [0, 0.66, 0.64, 0.64, '#0F3A2C', 'disc', 0.08], [0, 0.82, 0.32, 0.32, '#1C6A4C', 'disc', 0.1], [0.13, 0.97, 0.26, 0.025, '#59F2A0', 'box', 0.12], [-0.13, 1.14, 0.07, 0.07, '#CFFFE0', 'disc', 0.12]]),
  judge_bench: shape(2.1, 1.5, 0.7, [
    [0, 0, 1.9, 0.92, WOOD], [0, 0.92, 2.1, 0.14, DARK_WOOD, 'box', 0.04], [-0.55, 0.16, 0.5, 0.56, DARK_WOOD, 'box', 0.06], [0.55, 0.16, 0.5, 0.56, DARK_WOOD, 'box', 0.06], [0, 0.34, 0.24, 0.24, BRASS, 'disc', 0.1],
    [-0.5, 1.06, 0.12, 0.1, DARK_WOOD], [-0.5, 1.16, 0.32, 0.13, WOOD, 'pipe', 0.06], [0.45, 1.06, 0.4, 0.07, '#F4EBD0'], [0, 1.06, 0.46, 0.44, 'accent', 'box', -0.3],
  ]),
  lectern: shape(0.72, 1.2, 0.46, [[0, 0, 0.56, 0.08, DARK_WOOD], [0, 0.08, 0.36, 0.92, WOOD], [0, 1.0, 0.72, 0.14, DARK_WOOD, 'box', 0.08], [0, 0.44, 0.18, 0.18, 'accent', 'disc', 0.16], [0.1, 1.12, 0.3, 0.06, '#F4EBD0', 'box', 0.1]]),
  flag: shape(0.66, 2.2, 0.12, [[-0.26, 0, 0.24, 0.07, BRASS], [-0.26, 0, 0.05, 2.14, BRASS, 'cyl'], [0.06, 1.28, 0.58, 0.8, 'accent', 'box', 0.03], [0.06, 1.62, 0.58, 0.13, '#F4EBD0', 'box', 0.05], [-0.26, 2.12, 0.1, 0.1, BRASS, 'ball']]),
  scales: shape(0.6, 0.72, 0.3, [[0, 0, 0.3, 0.07, DARK_WOOD], [0, 0.07, 0.06, 0.55, BRASS, 'cyl'], [0, 0.6, 0.56, 0.04, BRASS], [-0.25, 0.36, 0.015, 0.24, BRASS], [0.25, 0.36, 0.015, 0.24, BRASS], [-0.25, 0.33, 0.22, 0.05, BRASS, 'cyl'], [0.25, 0.33, 0.22, 0.05, BRASS, 'cyl'], [0, 0.62, 0.1, 0.1, BRASS, 'ball']], true),
  column: shape(0.52, 2.9, 0.52, [[0, 0, 0.52, 0.18, 'trim'], [0, 0.18, 0.34, 2.54, '#E8E2D4', 'cyl'], [0, 2.72, 0.52, 0.18, 'trim'], [-0.08, 0.3, 0.03, 2.3, '#C9C0AE', 'box', 0.18], [0.08, 0.3, 0.03, 2.3, '#C9C0AE', 'box', 0.18]]),
  banner: shape(0.82, 1.15, 0.06, [[0, 1.07, 0.92, 0.07, BRASS, 'pipe'], [0, 0.18, 0.74, 0.9, 'accent'], [0, 0.46, 0.36, 0.36, '#F4EBD0', 'disc', 0.04], [0, 0.56, 0.16, 0.16, 'trim', 'disc', 0.06], [0, 0.18, 0.74, 0.08, BRASS, 'box', 0.03]]),
  bookshelf: shape(1.04, 2.05, 0.4, [
    [0, 0, 1.04, 2.05, DARK_WOOD], [0, 0.08, 0.9, 1.9, '#4A2F1C', 'box', 0.01],
    ...[0.1, 0.56, 1.02, 1.48].flatMap((y, r): AnchorPart[] => [[0, y - 0.04, 0.9, 0.05, WOOD, 'box', 0.26], ...row(7, (i) => [-0.36 + i * 0.12, y, 0.09, 0.26 + ((i * 3 + r) % 4) * 0.035, BOOKS[(i + r * 2) % BOOKS.length], 'box', 0.24])]),
  ]),
  desk: shape(1.5, 1.2, 0.7, [[-0.68, 0, 0.1, 0.76, DARK_WOOD], [0.44, 0, 0.5, 0.76, WOOD], [0, 0.76, 1.52, 0.09, DARK_WOOD], [0.44, 0.46, 0.3, 0.05, BRASS, 'box', 0.3], [-0.34, 0.85, 0.4, 0.05, '#F4EBD0'], [0.12, 0.85, 0.16, 0.18, 'accent', 'cyl'], [0.52, 0.85, 0.05, 0.3, INK], [0.46, 1.1, 0.24, 0.12, 'accent', 'box', 0.08]]),
  filing_cabinet: shape(0.62, 1.28, 0.5, [[0, 0, 0.62, 1.28, STEEL], ...row(3, (i) => [0, 0.07 + i * 0.4, 0.52, 0.34, '#A9B4C2', 'box', 0.24]), ...row(3, (i) => [0, 0.24 + i * 0.4, 0.2, 0.05, INK, 'box', 0.27])]),
  globe: shape(0.56, 0.72, 0.5, [[0, 0, 0.34, 0.07, DARK_WOOD], [0, 0.07, 0.06, 0.16, BRASS, 'cyl'], [0, 0.2, 0.52, 0.52, '#3F8FD0', 'ball'], [-0.09, 0.44, 0.2, 0.16, '#5FAE6B', 'disc', 0.24], [0.11, 0.3, 0.14, 0.12, '#5FAE6B', 'disc', 0.24]], true),
  blackboard: shape(1.75, 0.98, 0.06, [[0, 0, 1.75, 0.98, WOOD], [0, 0.07, 1.62, 0.84, '#25503C', 'box', 0.04], [-0.4, 0.66, 0.6, 0.035, WHITE, 'box', 0.06], [-0.26, 0.5, 0.88, 0.035, WHITE, 'box', 0.06], [-0.46, 0.34, 0.46, 0.035, '#FFE27A', 'box', 0.06], [0.5, 0.28, 0.34, 0.34, WHITE, 'disc', 0.05], [0.5, 0.31, 0.28, 0.28, '#25503C', 'disc', 0.07], [0.36, 0.02, 0.14, 0.05, WHITE, 'box', 0.1]]),
  stove: shape(0.9, 1.22, 0.6, [[0, 0, 0.9, 0.92, WHITE], [0, 0.92, 0.94, 0.08, INK], [0, 0.14, 0.66, 0.46, '#3A3F4A', 'box', 0.3], [0, 0.64, 0.6, 0.05, STEEL, 'box', 0.32], ...row(4, (i) => [-0.27 + i * 0.18, 0.76, 0.08, 0.08, INK, 'disc', 0.32]), [-0.2, 1.0, 0.34, 0.2, 'accent', 'cyl'], [-0.2, 1.2, 0.38, 0.04, INK, 'cyl']]),
  fridge: shape(0.82, 1.9, 0.66, [[0, 0, 0.82, 1.9, WHITE], [0, 1.24, 0.82, 0.03, STEEL, 'box', 0.34], [0.28, 0.6, 0.06, 0.5, STEEL, 'box', 0.36], [0.28, 1.36, 0.06, 0.34, STEEL, 'box', 0.36], [-0.14, 1.52, 0.18, 0.2, 'accent', 'box', 0.34]]),
  kitchen_sink: shape(1.02, 1.28, 0.6, [[0, 0, 1.0, 0.84, WOOD], [-0.24, 0.08, 0.4, 0.62, DARK_WOOD, 'box', 0.3], [0.24, 0.08, 0.4, 0.62, DARK_WOOD, 'box', 0.3], [0, 0.84, 1.04, 0.09, WHITE], [0, 0.93, 0.06, 0.32, STEEL, 'cyl'], [0.1, 1.2, 0.24, 0.06, STEEL, 'pipe']]),
  window: shape(1.02, 0.94, 0.08, [[0, 0, 1.02, 0.94, WHITE], [0, 0.07, 0.88, 0.8, '#4A62A8', 'box', 0.04], [0.2, 0.58, 0.17, 0.17, '#F5F1D8', 'disc', 0.06], [0, 0.07, 0.05, 0.8, WHITE, 'box', 0.08], [0, 0.45, 0.88, 0.05, WHITE, 'box', 0.08], [0, -0.06, 1.16, 0.07, 'trim', 'box', 0.1]]),
  bed: shape(1.6, 0.82, 0.9, [[-0.76, 0, 0.1, 0.82, DARK_WOOD], [0.76, 0, 0.1, 0.5, DARK_WOOD], [0, 0.14, 1.5, 0.22, WOOD], [0, 0.36, 1.46, 0.16, WHITE], [-0.5, 0.52, 0.38, 0.14, '#FFFFFF', 'box', 0.08], [0.24, 0.4, 0.94, 0.17, 'accent', 'box', 0.08]]),
  wardrobe: shape(0.92, 2.04, 0.56, [[0, 0, 0.92, 2.04, WOOD], [-0.22, 0.12, 0.4, 1.8, DARK_WOOD, 'box', 0.28], [0.22, 0.12, 0.4, 1.8, DARK_WOOD, 'box', 0.28], [-0.06, 0.95, 0.04, 0.2, BRASS, 'box', 0.32], [0.06, 0.95, 0.04, 0.2, BRASS, 'box', 0.32]]),
  ceiling_lamp: shape(0.8, 0.5, 0.8, [[0, 0.22, 0.03, 0.28, INK], [0, 0.08, 0.72, 0.16, 'trim', 'cyl'], [0, 0, 0.46, 0.09, '#FFF3B8', 'cyl', 0.04]]),
  bench: shape(1.4, 0.86, 0.5, [[-0.6, 0, 0.09, 0.42, INK], [0.6, 0, 0.09, 0.42, INK], [0, 0.42, 1.4, 0.09, WOOD], [0, 0.62, 1.4, 0.1, WOOD, 'box', -0.18], [0, 0.76, 1.4, 0.1, WOOD, 'box', -0.18], [-0.6, 0.42, 0.07, 0.42, INK, 'box', -0.2], [0.6, 0.42, 0.07, 0.42, INK, 'box', -0.2]]),
  bush: shape(0.92, 0.8, 0.6, [[-0.22, 0, 0.5, 0.5, '#4E8A4A', 'ball'], [0.22, 0, 0.48, 0.46, '#5FA055', 'ball', 0.06], [0, 0.24, 0.6, 0.56, '#5FA055', 'ball'], [0.14, 0.5, 0.09, 0.09, 'accent', 'disc', 0.34]]),
  lamp_post: shape(0.4, 2.45, 0.4, [[0, 0, 0.26, 0.16, INK], [0, 0.16, 0.08, 1.96, INK, 'cyl'], [0, 2.1, 0.32, 0.28, '#FFE7A0', 'box', 0.04], [0, 2.38, 0.4, 0.08, INK]]),
  barrel: shape(0.62, 0.86, 0.62, [[0, 0, 0.58, 0.86, WOOD, 'cyl'], [0, 0.16, 0.62, 0.07, INK, 'cyl'], [0, 0.62, 0.62, 0.07, INK, 'cyl']]),
  crate: shape(0.72, 0.72, 0.72, [[0, 0, 0.72, 0.72, WOOD], [0, 0, 0.72, 0.09, DARK_WOOD, 'box', 0.36], [0, 0.63, 0.72, 0.09, DARK_WOOD, 'box', 0.36], [0, 0.09, 0.1, 0.54, DARK_WOOD, 'box', 0.36]]),
};

/** `[x em fração da meia tela, z]` de cada posição nomeada; as peças de parede se espalham sozinhas. */
const SLOTS: Record<string, [fx: number, z: number]> = {
  back_wall: [0, -3.3], left_side: [-0.7, -2.8], right_side: [0.7, -2.8], center_table: [0.36, -2.35], wall_mount: [0, -3.6], ceiling: [0, -2.6],
};
const SPREAD: Record<number, number[]> = { 1: [0], 2: [-0.5, 0.5], 3: [-0.66, 0, 0.66] };
/** Base das peças de parede e teto do cômodo. */
export const WALL_MOUNT_Y = 2.02;
export const PLACE_CEILING = 3.35;

/** Miolo de uma peça de parede ou painel, desenhado sobre a face dela; só o que o Python decidiu. */
export function surfaceParts(detail: string | undefined, { w, h }: AnchorShape): AnchorPart[] {
  const W = w * 0.62;
  const H = h * 0.6;
  const y = h * 0.2;
  const dot = Math.min(W, H);
  if (detail === 'frame_art') {
    return [
      [0, y, W, H, '#BFE6F5', 'box', 0.09], [W * 0.22, y + H * 0.56, dot * 0.24, dot * 0.24, '#FFD24A', 'disc', 0.11],
      [-W * 0.16, y + H * 0.06, W * 0.5, H * 0.5, '#4E8A5A', 'disc', 0.12], [W * 0.18, y + H * 0.02, W * 0.44, H * 0.36, '#6FAE5B', 'disc', 0.13],
      [0, y, W, H * 0.14, '#3F6B45', 'box', 0.15],
    ];
  }
  if (detail === 'gauges') {
    const d = Math.min(W / 3.4, H * 0.7);
    return [-1, 0, 1].flatMap((i): AnchorPart[] => {
      const x = i * W * 0.34;
      return [
        [x, y + H * 0.2, d, d, '#F5F8FA', 'disc', 0.1], [x, y + H * 0.2 + d * 0.48, d * 0.08, d * 0.38, i ? '#23262E' : '#D8362E', 'box', 0.12],
        [x, y + H * 0.2 + d * 0.42, d * 0.16, d * 0.16, '#23262E', 'disc', 0.13],
      ];
    });
  }
  if (detail === 'window_panes') {
    return [
      [0, y, W, H, '#7FB4DC', 'box', 0.09], [-W * 0.24, y + H * 0.58, W * 0.24, H * 0.14, '#F5F8FA', 'box', 0.11],
      [0, y, W * 0.07, H, '#F5F8FA', 'box', 0.13], [0, y + H * 0.46, W, H * 0.08, '#F5F8FA', 'box', 0.13],
    ];
  }
  if (detail === 'stars') {
    const star = (x: number, up: number, k: number): AnchorPart => [x * W, y + H * up, dot * k, dot * k, '#FFF6C8', 'disc', 0.12];
    return [[0, y, W, H, '#0B1230', 'disc', 0.09], star(-0.24, 0.6, 0.09), star(0.18, 0.7, 0.06), star(0.04, 0.4, 0.05), star(0.25, 0.3, 0.1), star(-0.16, 0.22, 0.06), star(-0.02, 0.76, 0.05)];
  }
  return [];
}

/** Área do miolo na face da peça, para a imagem gerada ocupar o lugar do desenho. */
export function surfaceRect(detail: string | undefined, { w, h }: AnchorShape): { w: number; h: number; y: number; round: boolean } {
  return { w: w * 0.62, h: h * 0.6, y: h * 0.2, round: detail === 'stars' };
}

/** Peças do miolo que continuam por cima da imagem: os caixilhos da vidraça. */
export const surfaceFrame = (detail: string | undefined, parts: AnchorPart[]): AnchorPart[] => (detail === 'window_panes' ? parts.slice(-2) : []);

export interface PlacedAnchor {
  /** Redução aplicada ao blueprint para caber no lugar. */
  fit: number;
  /** Miolo desenhado na face da peça. */
  detail: AnchorPart[];
  anchor: StageAnchor;
  shape: AnchorShape;
  /** Centro em fração da meia tela: o mesmo ponto da tela no 2D e no 3D. */
  fx: number;
  /** Base, em unidades de mundo. */
  y: number;
  z: number;
}

/** Faixa de porta na tela: centro e meia largura, em frações da meia tela. */
export interface ScreenZone {
  fx: number;
  half: number;
}

const depthScale = (z: number) => DISTANCE / (DISTANCE - z);

/** Faixa central da parede, atrás das cabeças no plano aberto: peça de parede sai dela. */
export const HEAD_CLEARANCE: ScreenZone = { fx: 0, half: 0.24 };

/**
 * Posição das peças de parede fora da faixa das cabeças. Nenhuma é descartada: sem espaço, ela encosta na borda e
 * sobra o menor encontro possível.
 */
export function headClearanceZone(fx: number, half: number, index: number, taken: { fx: number; half: number }[]): number {
  if (Math.abs(fx - HEAD_CLEARANCE.fx) >= HEAD_CLEARANCE.half + half) return fx;
  const out = Math.min(HEAD_CLEARANCE.half + half, Math.max(0, 1.02 - half));
  const side = Math.sign(fx) || (index % 2 ? -1 : 1);
  const spots = [side * out, -side * out];
  const crowd = (x: number) => taken.reduce((n, t) => n + Math.max(0, t.half + half - Math.abs(t.fx - x)), 0);
  return crowd(spots[1]) < crowd(spots[0]) - 1e-6 ? spots[1] : spots[0];
}

/**
 * Onde cada âncora fica. `half0` é a meia tela em unidades de mundo na linha dos atores. Âncora no vão de uma porta
 * desliza para o lado dela; sem espaço, sai. `skip` são objetos que a cena já traz.
 */
export function placeAnchors(anchors: StageAnchor[], half0: number, doors: ScreenZone[], shell: string, skip: string[] = []): PlacedAnchor[] {
  const mounted = anchors.filter((a) => a.slot === 'wall_mount');
  const out: PlacedAnchor[] = [];
  const hanging: { fx: number; half: number }[] = [];
  for (const anchor of anchors) {
    // Móvel de lugar gerado: as medidas vêm do próprio blueprint.
    // Peça de parede fica do tamanho de um quadro, seja qual for a classe que veio.
    const [bw, bh, bd] = anchor.blueprint?.size || [];
    const fit = anchor.slot === 'wall_mount' && anchor.blueprint ? Math.min(1, WALL_FIT[0] / bw, WALL_FIT[1] / bh) : 1;
    const found = ANCHOR_SHAPES[anchor.kind] || (anchor.blueprint ? shape(bw * fit, bh * fit, bd * fit, [], bh < 0.7) : undefined);
    const slot = SLOTS[anchor.slot];
    if (!found || !slot || skip.includes(anchor.kind)) continue;
    const z = slot[1];
    const half = (found.w * depthScale(z)) / 2 / half0;
    const wall = anchor.slot === 'wall_mount';
    const hung = anchor.slot === 'ceiling';
    let fx = wall ? (SPREAD[mounted.length] || SPREAD[3])[mounted.indexOf(anchor) % 3] : slot[0];
    // Peça de canto não passa da borda da tela; o cano do teto atravessa de propósito.
    if (!hung) fx = Math.sign(fx) * Math.min(Math.abs(fx), Math.max(0, 1.02 - half));
    if (wall) fx = headClearanceZone(fx, half, mounted.indexOf(anchor), hanging);
    if (!hung) {
      const blocked = (x: number) => doors.some((d) => Math.abs(x - d.fx) < d.half + half - 1e-6);
      if (blocked(fx)) {
        const spots = doors.flatMap((d) => [d.fx - d.half - half, d.fx + d.half + half]).filter((x) => Math.abs(x) + half <= 1.06 && !blocked(x));
        if (!spots.length) continue;
        fx = spots.sort((a, b) => Math.abs(a - fx) - Math.abs(b - fx))[0];
      }
    }
    const raised = shell === 'hall_podium' && z <= PODIUM_Z ? PODIUM : 0;
    const y = wall ? WALL_MOUNT_Y : hung ? PLACE_CEILING - found.h : raised;
    if (wall) hanging.push({ fx, half });
    out.push({ anchor, shape: found, fx, y, z, fit, detail: surfaceParts(anchor.surface_detail, found) });
  }
  // Do fundo para a frente: o 2D pinta nesta ordem.
  return out.sort((a, b) => a.z - b.z);
}

export const paintOf = (color: string, palette: Record<string, string>): string => palette[color] || color;
