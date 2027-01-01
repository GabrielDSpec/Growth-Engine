export type LayoutVariant =
  | 'hero_text'
  | 'split_compare'
  | 'big_stat'
  | 'timeline_step'
  | 'dossier_card'
  | 'clean_broll';

export type SceneMood = 'tense' | 'calm' | 'urgent' | 'revelation';

export type SceneEnvironment =
  | 'street_night'
  | 'safehouse_living'
  | 'safehouse_kitchen'
  | 'corridor_panic'
  | 'auto';

export interface StatCallout {
  value: string;
  label: string;
}

export interface ChartItem {
  label: string;
  value: number;
  max?: number;
  color?: string;
  unit?: string;
}

export interface ChartPoint {
  label: string;
  value: number;
  unit?: string;
}

export interface MapFocus {
  label: string;
  origin?: string;
}

/** Disparo de um item do palco: segundos desde o início da cena, ou a palavra (texto ou índice) da fala. */
export interface StageCue {
  at?: number;
  at_word?: number | string;
}

/** Ficha de aparência: cada campo ausente segue o visual padrão do estilo. Ids em `styles/stage/appearance.ts`. */
export interface AppearanceSpec {
  skin_tone?: string;
  height_scale?: number;
  build?: string;
  hair_style?: string;
  hair_color?: string;
  facial_hair?: string;
  facial_hair_color?: string;
  eye_color?: string;
  eye_style?: string;
  glasses?: string;
  hat?: string;
  top?: string;
  top_color?: string;
  bottom?: string;
  bottom_color?: string;
  shoes_color?: string;
}

export interface StageActorSpec {
  id: string;
  /** Plano só de objeto: ocupa um lugar no palco sem boneco desenhado. */
  hidden?: boolean;
  appearance?: AppearanceSpec;
  /** Modelo do elenco (`assets/cast/...`), ligado por `core/video_factory/cast_manager.py`. */
  model_glb?: string;
  /** Ajuste de altura do modelo, em unidades de mundo. */
  y_offset?: number;
  /** Clipe do modelo ou da biblioteca para cada ação; o que faltar usa a pose do palco. */
  clip_map?: Record<string, string>;
  role?: string;
  rig?: string;
  /** 1 = adulto; 0,55 = personagem baixo. */
  scale?: number;
  color?: string;
  shirt_color?: string;
  glow_color?: string;
  /** Id de posição ou fração 0..1 da largura do palco. */
  start_at?: string | number;
  /** Profundidade inicial em unidades de mundo: 0 é a linha da frente, negativo vai para o fundo. */
  start_z?: number;
  facing?: string;
  expression?: string;
  prop_in_hand?: string;
  /** Ficha de personagem (`core/video_factory/species.py`). Ausente = gente, sem nada especial. */
  species?: string;
  body_plan?: 'human_biped' | 'animal_biped' | 'robot_biped' | 'quadruped' | 'bird' | 'tentacled' | 'other';
  parts?: {
    snout?: string; ears?: string; tail?: string; head_shape?: string; build?: string; fur_color?: string; muzzle_color?: string;
    /** Proporções do quadrúpede. */
    torso_ratio?: string; leg_length?: string; neck_length?: string; trunk?: string; mane?: string; horns?: string;
    /** `paw` ou `hoof`; malha da pelagem (`none` | `spotted` | `striped`) e a cor dela. */
    feet?: string; pattern?: string; pattern_color?: string;
    /** `flat` | `ringed`; `bandit_mask` | `eye_patches` | `buck_teeth`; cor de patas/braços e de orelhas. */
    tail_shape?: string; face_markings?: string; limb_color?: string; ear_color?: string;
  };
  /** Porte do bicho (quadrúpede ou bípede): `tiny` | `small` | `medium` | `large` | `huge`. */
  size_class?: string;
  age?: 'child' | 'adult' | 'elder';
  traits?: string[];
  wardrobe?: string[];
  /** Modelo do acervo para o objeto na mão, ligado antes do render. */
  hand_glb?: string;
  hand_size?: number[];
  hand_blueprint?: Blueprint;
  /** Fala em cena: só com `true` a boca acompanha as palavras; na narração off fica na expressão. */
  speaking?: boolean;
}

export interface StageActionSpec extends StageCue {
  actor: string;
  do: string;
  target?: string;
  /** Objeto de `props` que a ação usa ou mira. */
  target_prop?: string;
  to?: string | number;
  /** Profundidade de chegada, na mesma escala de `start_z`. */
  to_z?: number;
  duration_sec?: number;
}

export interface StageShotSpec extends StageCue {
  shot: string;
  target?: string;
  zoom?: number;
  shake?: number;
  /** De quem é o ombro em primeiro plano (`over_the_shoulder`) ou quem reage (`shot_reverse_shot`). */
  actor?: string;
  /** Corte seco, sem deslizar do plano anterior. */
  cut?: boolean;
  /** Câmera na mão: respiração leve. */
  handheld?: boolean;
}

export interface StageFxSpec extends StageCue {
  type: string;
  anchor?: string;
  label?: string;
  value_from?: number;
  value_to?: number;
}

/** Objeto com lugar no palco: atores andam até ele e o usam (`target_prop`). */
/** O que se vê atrás de uma porta aberta: o lugar da cena seguinte. */
export interface DoorPortal {
  target_world: string;
  target_biome?: string;
  wall_color: string;
  floor_color: string;
  light_color: string;
  preview_prop?: string;
}

export interface BlueprintPart {
  shape: 'box' | 'cylinder' | 'sphere' | 'cone' | 'capsule' | 'torus';
  /** Centro, tamanho (antes do giro) e giro em graus, em unidades de mundo. */
  at: number[];
  size: number[];
  turn: number[];
  color: string;
}

/** Objeto inédito já validado por `core/video_factory/blueprint.py`; base em y = 0, centrado em x e z. */
export interface Blueprint {
  label?: string;
  size_class: 'tiny' | 'handheld' | 'tabletop' | 'furniture';
  socket: 'hand' | 'mouth' | 'table' | 'wall' | 'floor';
  grip_point: number[];
  size: number[];
  parts: BlueprintPart[];
}

export interface StagePropSpec {
  /** Imagem recortada para prop 2D sem desenho próprio. */
  sprite?: string;
  blueprint?: Blueprint;
  portal?: DoorPortal;
  /** Objeto principal da história: nunca fica atrás de um ator nem pequeno demais para ver. */
  focus?: boolean;
  id: string;
  kind: string;
  /** Id de posição ou fração 0..1 da largura do palco. */
  x: string | number;
  /** Profundidade em unidades de mundo; negativo = atrás dos atores. */
  z?: number;
  /** Modelo local e suas medidas em metros, ligados por `core/video_factory/asset_resolver.py`. */
  glb?: string;
  size?: [number, number, number];
  /** Onde o objeto se apoia: mesa, parede ou chão (`hand` vira `prop_in_hand` no contrato). */
  socket?: 'hand' | 'table' | 'wall' | 'floor';
  /** Camada que o resolver escolheu: `native`, `polyfork`, `icon`... */
  source?: string;
  /** Estado animado; ausente = repouso. */
  anim?: 'idle' | 'ringing' | 'flickering' | 'opening' | 'spinning' | 'pulsing' | 'swaying';
  /** `static` desliga a animação; ausente = o contexto decide. */
  asset_mode?: 'animated' | 'static';
  /** Texto escrito no objeto (balão de comentário), já saneado pelo contrato. */
  label?: string;
}

/** Cenário gerado sob demanda: imagem local em `assets/worlds_cache/` e as cores que casam com ela. */
export interface StageBackdrop {
  image: string;
  floor_color?: string;
  ambient_color?: string;
  fog_color?: string;
  prompt?: string;
}

/** Palco da cena, já validado por `core/video_factory/stage_contract.py`. */
export interface StageSetPiece {
  id: string;
  kind: string;
  x: number;
  y?: number;
  z: number;
  scale?: number;
  rot_y?: number;
  glb?: string;
}

export interface StageAnchor {
  id: string;
  kind: string;
  /** `back_wall` | `left_side` | `right_side` | `center_table` | `wall_mount` | `ceiling`. */
  slot: string;
  source?: string;
  glb?: string;
  size?: number[];
  blueprint?: Blueprint;
  /** Conteúdo desenhado na superfície de um item de parede. */
  surface_detail?: string;
  /** Imagem gerada para a superfície; sem ela vale o `surface_detail` desenhado. */
  texture?: string;
}

export interface StageSet3D {
  /** Ausente nos lugares por dados que não reaproveitam um bioma. */
  biome?: string;
  /** Lugar por dados (`core/video_factory/places.json`): casca, luz, paleta e âncoras. */
  place?: string;
  shell?: string;
  lighting?: string;
  palette?: { wall: string; floor: string; ceiling: string; accent: string; trim: string };
  anchors?: StageAnchor[];
  time?: string;
  ground_color?: string;
  water_color?: string;
  sky_top?: string;
  sky_bottom?: string;
  fog_color?: string;
  accent_light?: string;
  pieces?: StageSetPiece[];
}

export interface StageSpec {
  world: string;
  actors: StageActorSpec[];
  actions: StageActionSpec[];
  camera: StageShotSpec[];
  fx: StageFxSpec[];
  props?: StagePropSpec[];
  backdrop?: StageBackdrop;
  /** A cena continua a anterior: a câmera entra acompanhando, sem voltar ao plano de abertura. */
  continuous?: boolean;
  /** Cenário em geometria, só no palco 3D. */
  set_3d?: StageSet3D;
  /** Partículas do palco 3D; ausente = deduzidas do cenário, [] = nenhuma. */
  vfx?: string | string[];
  /** Atraso da legenda e da manchete, para a imagem revelar antes do texto. */
  caption_delay_sec?: number;
}

/** Dados que o roteiro entrega à composição universal; nada aqui é inventado pelo render. */
export interface VisualElements {
  headline?: string;
  metric?: StatCallout | null;
  chart_points?: ChartPoint[];
  map_focus?: MapFocus | null;
  character_pose?: string;
  expression?: string;
  icon?: string;
  /** Movimento do ícone editorial, decidido pelo roteador de assets. */
  icon_motion?: string;
  callout?: string;
  highlight_words?: string[];
  stage?: StageSpec;
  /** Desenhos na malha 100×100 dos ícones fora do vocabulário fixo, por nome. */
  icon_paths?: Record<string, string>;
  /** Decididos por `core/video_factory/visual_asset_router.py`. */
  alert_lottie?: string;
  icon_lottie?: string;
}

export interface SceneItem {
  id: string;
  narration: string;
  visual_type: string;
  headline: string;
  subheadline?: string;
  moodles?: string[];
  chart_data?: ChartItem[];
  camera_preset?: string;
  broll_tag?: string;
  layout_variant?: LayoutVariant;
  scene_mood?: SceneMood;
  environment?: SceneEnvironment;
  highlight_words?: string[];
  stat_callout?: StatCallout | null;
  chapter_title?: string;
  visual_elements?: VisualElements;
  start_frame: number;
  duration_frames: number;
}

export interface CaptionWord {
  word: string;
  start_frame: number;
  end_frame: number;
}

export interface CaptionCue {
  text: string;
  start_frame: number;
  end_frame: number;
  words?: CaptionWord[];
}

export interface DnaPalette {
  primaria?: string;
  secundaria?: string;
  destaque?: string;
  fundo?: string;
  texto?: string;
}

export interface DnaTypography {
  estilo?: string;
  peso?: string;
  caixa_alta?: boolean;
  posicao_padrao?: string;
}

export interface DnaRhythm {
  gancho_5s_estilo?: string;
  transicao_padrao?: string;
  densidade_visual?: string;
  movimento_camera?: string;
}

export interface DnaConfig {
  paleta_cores?: DnaPalette;
  tipografia?: DnaTypography;
  ritmo?: DnaRhythm;
  visual_preset?: string;
  [key: string]: unknown;
}

export interface ShaderParams {
  mode: string;
  grain: number;
  vignette: number;
  chromaticAberration: number;
  scanlines: number;
  crtCurvature: number;
  dithering: number;
  colorQuantize: number;
  bloom: number;
  halftone: number;
  selectiveRed: number;
  spotlight: number;
  temperature: number;
  tealOrange?: number;
  nightVision?: number;
  letterbox?: number;
  cctvHud?: number;
}

export interface VisualPresetPalette {
  bg: string;
  surface: string;
  primary: string;
  accent: string;
  text: string;
  fog: string;
}

export interface VisualPresetTypography {
  headingFont: string;
  bodyFont: string;
  captionStyle: string;
}

export interface VisualPresetMotion {
  posterizeFps: number;
  cameraShake: number;
  cutGlitchFrames: number;
}

export interface VisualPresetConfig {
  id: string;
  name: string;
  description: string;
  recommended_template: string;
  palette: VisualPresetPalette;
  typography: VisualPresetTypography;
  motion: VisualPresetMotion;
  shader: ShaderParams;
}

export interface SfxEvent {
  id: string;
  category: string;
  src: string;
  fromFrame: number;
  durationInFrames: number;
  volume: number;
  loop?: boolean;
}

export type VideoFormat = 'long_16_9' | 'short_9_16';

export type VideoProps = {
  title: string;
  channelName: string;
  dnaConfig: DnaConfig;
  audioSrc: string;
  scenes: SceneItem[];
  captions: CaptionCue[];
  brollMap: Record<string, string>;
  /** Duração de cada clipe de `brollMap` em quadros do vídeo, para o ciclo. */
  brollFramesMap?: Record<string, number>;
  /** `hook`: a primeira cena pode usar o clipe `hook` do mapa. */
  brollMode?: string;
  /** Render sem GPU: os efeitos de ruído e sombra em tela cheia ficam desligados. */
  lowFx?: boolean;
  aspectRatio: '16:9' | '9:16';
  videoFormat?: VideoFormat;
  fps: number;
  durationInFrames: number;
  visualPreset?: VisualPresetConfig;
  sfxEvents?: SfxEvent[];
  sceneVideoMap?: Record<string, string>;
  sceneClipFramesMap?: Record<string, number>;
  sceneNoLoopMap?: Record<string, boolean>;
  models3d?: Record<string, string>;
  cleanBackgroundOnly?: boolean;
  styleId?: string;
  familyId?: string;
  showSafeArea?: boolean;
};

export type ThumbnailStillProps = {
  headline: string;
  subBadge?: string;
  channelName?: string;
  bgFrameSrc?: string;
  visualPreset?: VisualPresetConfig;
  moodles?: string[];
  videoFormat?: VideoFormat;
};
