import React from 'react';
import { AbsoluteFill, Img, Loop, OffthreadVideo } from 'remotion';
import type { SceneItem, VideoProps } from '../../types';
import type { EngineProps, StageLayout, StyleDefinition } from '../types';
import { readable } from './color';
import { inset } from './layout';
import { rectPath } from './Mark';
import { fitText, SvgText } from './text';
import { clamp01, progress } from './timing';
import { SceneVisual, sceneData } from './visuals';

const NIGHT = '#05070F';

export interface BrollClip {
  src: string;
  /** Duração do clipe em quadros do vídeo; sem ela o clipe toca uma vez e segura o último quadro. */
  frames?: number;
}

/** Clipe da cena: o marcado em `broll_tag`, o gerado para ela ou, na abertura, o `hook`. Sem clipe, `null`. */
export function brollFor(scene: SceneItem, index: number, { brollMap, brollFramesMap, brollMode }: Pick<VideoProps, 'brollMap' | 'brollFramesMap' | 'brollMode'>): BrollClip | null {
  const keys = [scene.broll_tag || '', `scene_${scene.id}`, ...(index === 0 && brollMode === 'hook' ? ['hook'] : [])];
  const key = keys.find((k) => k && brollMap?.[k]);
  return key ? { src: brollMap[key], frames: brollFramesMap?.[key] } : null;
}

/** Movimento de câmera sobre imagem parada: alterna aproximar, afastar e deslocar para os lados. */
export interface Motion {
  /** 0 no começo da cena, 1 no fim. */
  t: number;
  index: number;
}

export function kenBurns({ t, index }: Motion): string {
  const at = clamp01(t);
  const move = index % 4;
  const scale = move === 1 ? 1.18 - 0.12 * at : move === 0 ? 1.04 + 0.12 * at : 1.14;
  const pan = move === 2 ? 5 - 10 * at : move === 3 ? 10 * at - 5 : 0;
  return `scale(${scale.toFixed(4)}) translateX(${pan.toFixed(3)}%)`;
}

/**
 * Vídeo (ou imagem) da cena, mudo e em ciclo pelo relógio da composição: o mesmo quadro sai igual em qualquer máquina.
 * O degradê cobre só as faixas da manchete e da legenda; `full` é a cena só de vídeo, com letra branca no alto.
 */
export const BrollLayer: React.FC<{ clip: BrollClip; style: StyleDefinition; layout: StageLayout; veil: number; full?: boolean; motion?: Motion }> = ({ clip, style, layout, veil, full = false, motion }) => {
  const { W, H, content, caption } = layout;
  const cover: React.CSSProperties = { width: '100%', height: '100%', objectFit: 'cover', filter: 'contrast(1.06) saturate(1.05)' };
  const still = /\.(jpe?g|png|webp)$/i.test(clip.src.split('?')[0]);
  const video = still ? <Img src={clip.src} style={motion ? { ...cover, transform: kenBurns(motion) } : cover} /> : <OffthreadVideo src={clip.src} muted style={cover} />;
  // Legenda sem placa usa a tinta do estilo, então a faixa dela precisa da cor de fundo do estilo.
  const top = full ? NIGHT : style.palette.bg;
  const low = full && !['minimal', 'serif'].includes(style.caption) ? NIGHT : style.palette.bg;
  const stops: [number, number, string][] = [
    [0, veil * 0.8, top], [content.y / H, veil, top], [(content.y + content.h * 0.24) / H, veil * 0.6, top], [(content.y + content.h * 0.42) / H, 0, top],
    [(caption.y - 150) / H, 0, low], [(caption.y + 10) / H, veil, low], [1, veil, low],
  ];
  return (
    <AbsoluteFill>
      {!still && clip.frames && clip.frames > 1 ? <Loop durationInFrames={clip.frames} layout="none">{video}</Loop> : video}
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
        <defs>
          <linearGradient id="vf-broll-veil" x1="0" y1="0" x2="0" y2="1">{stops.map(([o, a, color]) => <stop key={o} offset={o} stopColor={color} stopOpacity={a} />)}</linearGradient>
          <radialGradient id="vf-broll-lens" cx="0.5" cy="0.5" r="0.75"><stop offset="0.55" stopColor="#000" stopOpacity={0} /><stop offset="1" stopColor="#000" stopOpacity={0.45} /></radialGradient>
        </defs>
        <rect width={W} height={H} fill="url(#vf-broll-lens)" />
        <rect width={W} height={H} fill="url(#vf-broll-veil)" />
      </svg>
    </AbsoluteFill>
  );
};

/** Cena em tela cheia com o clipe: só manchete, dado citado e tarja por cima, dentro da área segura. */
export const BrollScene: React.FC<EngineProps & { clip: BrollClip; motion?: Motion }> = ({ clip, scene, index, style, layout, beats, motion }) => {
  const { W, H, vertical, content: c } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const title = { x: c.x, y: c.y + 10, w: c.w, h: vertical ? 250 : 170 };
  const fit = fitText(data.headline, style.fonts.heading, title.w, title.h, vertical ? 96 : 92);
  const facts = data.kind === 'chart' || data.kind === 'metric';
  const note = data.callout ? fitText(data.callout, style.fonts.body, c.w - 90, 60, 46) : null;
  const noteY = c.y + c.h - 100;
  const panelH = c.h * 0.42;
  const panel = { x: vertical ? c.x : c.x + c.w * 0.3, y: noteY - (note ? 24 : -90) - panelH, w: vertical ? c.w : c.w * 0.4, h: panelH };
  return (
    <AbsoluteFill>
      <BrollLayer clip={clip} style={style} layout={layout} veil={motion ? 0.35 : 0.62} full motion={motion} />
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
        <SvgText
          text={data.headline} box={{ ...title, h: fit.height + 4 }} family={style.fonts.heading} maxSize={fit.size} color="#FFFFFF" align="center"
          highlight={data.highlights} highlightColor="#FFD21F" reveal={beats.title} stroke={NIGHT} strokeWidth={fit.size * 0.16}
        />
        {facts ? (
          <g opacity={clamp01(progress(beats.build, 0, 0.3))}>
            <path d={rectPath(panel.x, panel.y, panel.w, panel.h, 28)} fill={p.surface} opacity={0.92} />
            <SceneVisual data={data} box={inset(panel, 40, 26)} t={beats.build} pulse={beats.emphasis} look={{ style, on: p.surface, sketch: 0, stroke: 8, seed: index * 11 + 2 }} />
          </g>
        ) : null}
        {note ? (
          <g opacity={beats.payoff}>
            <path d={rectPath(c.x + (c.w - note.width) / 2 - 34, noteY, note.width + 68, note.height + 28, 18)} fill={p.accent} />
            <SvgText text={data.callout} box={{ x: c.x + 45, y: noteY + 14, w: c.w - 90, h: note.height + 2 }} family={style.fonts.body} maxSize={note.size} color={readable(p.ink, p.accent)} align="center" />
          </g>
        ) : null}
      </svg>
    </AbsoluteFill>
  );
};
