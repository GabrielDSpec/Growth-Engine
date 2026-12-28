export interface ChartItem {
  label: string;
  value: number;
  max?: number;
  color?: string;
  unit?: string;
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
  [key: string]: unknown;
}

export type VideoProps = {
  title: string;
  channelName: string;
  dnaConfig: DnaConfig;
  audioSrc: string;
  scenes: SceneItem[];
  captions: CaptionCue[];
  brollMap: Record<string, string>;
  aspectRatio: '16:9' | '9:16';
  fps: number;
  durationInFrames: number;
};
