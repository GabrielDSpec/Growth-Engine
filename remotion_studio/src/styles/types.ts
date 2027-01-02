import type { SceneItem } from '../types';

export type FamilyId =
  | 'editorial_collage'
  | 'board_lineart'
  | 'character_2d'
  | 'data_maps_hud'
  | 'webgl_3d'
  | 'cinema_abstract';

export type EngineId = 'collage' | 'board' | 'character' | 'data' | 'webgl' | 'cinema' | 'stage2d' | 'stage3d';

export interface StylePalette {
  bg: string;
  surface: string;
  ink: string;
  accent: string;
  accent2: string;
  muted: string;
}

export interface StyleDefinition {
  id: string;
  nome: string;
  family: FamilyId;
  engine: EngineId;
  variant: string;
  pilot: boolean;
  descricao: string;
  palette: StylePalette;
  fonts: { heading: string; body: string };
  texture: string;
  edge: string;
  transition: string;
  motion_fps: number;
  caption: string;
  source: string;
  /** Cada cena traz uma imagem gerada (`comfy_sfw`). */
  image_source?: string;
  /** A imagem ocupa a tela inteira, com a câmera em movimento. */
  full_frame?: boolean;
  /** Palco das cenas com `visual_elements.stage` quando o motor do estilo é outro: `true` = 2D. */
  stage?: boolean | EngineId;
}

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface StageLayout {
  W: number;
  H: number;
  vertical: boolean;
  /** Área que nenhuma interface de Shorts/Reels/TikTok cobre. */
  safe: Box;
  /** Parte da área segura reservada ao desenho e à manchete. */
  content: Box;
  /** Faixa da área segura reservada à legenda. */
  caption: Box;
}

/** Progresso (0..1) das 6 batidas de uma cena. */
export interface Beats {
  hook: number;
  title: number;
  build: number;
  emphasis: number;
  payoff: number;
  exit: number;
}

/** Palavra falada em quadros da cena, na mesma contagem de `EngineProps.frame`. */
export interface SceneWord {
  word: string;
  start: number;
  end: number;
}

export interface EngineProps {
  scene: SceneItem;
  index: number;
  style: StyleDefinition;
  layout: StageLayout;
  /** Quadro dentro da cena, já no ritmo (`motion_fps`) do estilo. */
  frame: number;
  duration: number;
  fps: number;
  beats: Beats;
  words: SceneWord[];
  /** Quadro em que a cena realmente começa: 0, ou o adiantamento da cena de abertura. */
  lead: number;
  /** Há vídeo atrás da cena: o motor não pinta o próprio fundo. */
  broll?: boolean;
}
