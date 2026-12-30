import React from 'react';
import { Composition, Still, type CalculateMetadataFunction } from 'remotion';
import { CollageStorytelling } from './compositions/CollageStorytelling';
import { DataUiExplainer } from './compositions/DataUiExplainer';
import { DnaMotion2D } from './compositions/DnaMotion2D';
import { DocMapTimeline } from './compositions/DocMapTimeline';
import { KineticShorts } from './compositions/KineticShorts';
import { ProjectZomboid3D } from './compositions/ProjectZomboid3D';
import { ThumbnailStill } from './compositions/ThumbnailStill';
import { UniversalStyleVideo } from './compositions/UniversalStyleVideo';
import type { ThumbnailStillProps, VideoProps } from './types';

const defaultProps: VideoProps = {
  title: 'Sobrevivência Urbana: Os 3 Erros Fatais',
  channelName: 'Fábrica Growth Engine',
  dnaConfig: {
    paleta_cores: {
      primaria: '#101614',
      secundaria: '#1B2521',
      destaque: '#B7F34D',
      fundo: '#0B0F0E',
      texto: '#F4F7F5',
    },
    tipografia: {
      estilo: 'Plus Jakarta Sans, Segoe UI, sans-serif',
      peso: '800',
      caixa_alta: false,
      posicao_padrao: 'bottom',
    },
    ritmo: {
      gancho_5s_estilo: 'impacto_rapido',
      transicao_padrao: 'slide',
    },
  },
  audioSrc: '',
  aspectRatio: '16:9',
  videoFormat: 'long_16_9',
  fps: 30,
  durationInFrames: 150,
  brollMap: {},
  scenes: [
    {
      id: 'cena_1',
      narration: 'Na primeira noite, um único alarme atrai toda a vizinhança.',
      visual_type: 'hook',
      headline: 'ERRO #1: SUBESTIMAR O RAIO DE SOM',
      subheadline: 'Cada disparo ecoa por dezenas de blocos',
      moodles: ['panic', 'bleeding'],
      camera_preset: 'zoom_in',
      start_frame: 0,
      duration_frames: 75,
    },
    {
      id: 'cena_2',
      narration: 'Compare o alcance acústico antes de escolher sua arma.',
      visual_type: 'chart',
      headline: 'RAIO DE SOM POR AÇÃO (TILES)',
      subheadline: 'Dados táticos de sobrevivência',
      moodles: ['infected', 'exhausted'],
      camera_preset: 'orbit',
      chart_data: [
        { label: 'Passo Furtivo', value: 8, max: 100, color: '#4ADE80', unit: 't' },
        { label: 'Alarme Carro', value: 65, max: 100, color: '#F59E0B', unit: 't' },
        { label: 'Espingarda', value: 98, max: 100, color: '#EF4444', unit: 't' },
      ],
      start_frame: 75,
      duration_frames: 75,
    },
  ],
  captions: [
    {
      text: 'Na primeira noite, um único alarme atrai toda a vizinhança.',
      start_frame: 0,
      end_frame: 74,
    },
    {
      text: 'Compare o alcance acústico antes de escolher sua arma.',
      start_frame: 75,
      end_frame: 149,
    },
  ],
};

const defaultThumbProps: ThumbnailStillProps = {
  headline: 'OS 3 ERROS FATAIS NA NOITE',
  subBadge: 'GUIA TÁTICO',
  channelName: 'Fábrica Growth Engine',
  bgFrameSrc: '',
  moodles: ['panic'],
  videoFormat: 'long_16_9',
};

function computeDimensions(aspectRatio?: '16:9' | '9:16', videoFormat?: 'long_16_9' | 'short_9_16') {
  const isVertical = videoFormat === 'short_9_16' || aspectRatio === '9:16';
  return isVertical ? { width: 1080, height: 1920 } : { width: 1920, height: 1080 };
}

const calculateVideoMetadata: CalculateMetadataFunction<VideoProps> = ({ props }) => {
  const dims = computeDimensions(props.aspectRatio, props.videoFormat);
  return {
    width: dims.width,
    height: dims.height,
    fps: props.fps || 30,
    durationInFrames: Math.max(30, Math.round(props.durationInFrames || 150)),
  };
};

const calculateThumbMetadata: CalculateMetadataFunction<ThumbnailStillProps> = ({ props }) => {
  const isVertical = props.videoFormat === 'short_9_16';
  return {
    width: isVertical ? 1080 : 1280,
    height: isVertical ? 1920 : 720,
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="DnaMotion2D"
        component={DnaMotion2D}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1920}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={calculateVideoMetadata}
      />
      <Composition
        id="ProjectZomboid3D"
        component={ProjectZomboid3D}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1920}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={calculateVideoMetadata}
      />
      <Composition
        id="KineticShorts"
        component={KineticShorts}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1080}
        height={1920}
        defaultProps={{ ...defaultProps, aspectRatio: '9:16', videoFormat: 'short_9_16' }}
        calculateMetadata={calculateVideoMetadata}
      />
      <Composition
        id="DocMapTimeline"
        component={DocMapTimeline}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1920}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={calculateVideoMetadata}
      />
      <Composition
        id="DataUiExplainer"
        component={DataUiExplainer}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1920}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={calculateVideoMetadata}
      />
      <Composition
        id="CollageStorytelling"
        component={CollageStorytelling}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1920}
        height={1080}
        defaultProps={defaultProps}
        calculateMetadata={calculateVideoMetadata}
      />
      <Composition
        id="UniversalStyleVideo"
        component={UniversalStyleVideo}
        durationInFrames={defaultProps.durationInFrames}
        fps={defaultProps.fps}
        width={1080}
        height={1920}
        defaultProps={{ ...defaultProps, aspectRatio: '9:16', videoFormat: 'short_9_16', styleId: 'vox' }}
        calculateMetadata={calculateVideoMetadata}
      />
      <Still
        id="ThumbnailStill"
        component={ThumbnailStill}
        width={1280}
        height={720}
        defaultProps={defaultThumbProps}
        calculateMetadata={calculateThumbMetadata}
      />
    </>
  );
};
