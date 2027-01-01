import { heightOf } from './appearance';
import { fitCast, quadShape } from './quadruped';
import { useMemo } from 'react';
import { fitText, sceneData, type FittedText, type SceneData } from '../primitives';
import type { Box, EngineProps } from '../types';
import type { StageSpec } from '../../types';
import { cameraAt, type CameraState } from './camera';
import { rigFor } from './rig';
import { HUD_FX } from './contract';
import { shotTimes, titleBand, type TitleGuard } from './headline';

import { deriveStage, resolveStage, type StageGeo, type StagePlan } from './timeline';

const HUD_HEIGHT: Record<string, number> = { bar_graph: 300, geiger_dial: 290, stopwatch: 230, visual: 330 };

/** Faixas da tela, de cima para baixo: manchete, tarja, painéis, atores e legenda. Tudo em pixels fixos. */
export interface StageBands {
  title: Box;
  fit: FittedText;
  banner: Box;
  bannerText: string;
  panels: string[];
  panelBoxes: Box[];
  /** Topo da área livre dos atores, linha do chão e fim do palco (a legenda começa abaixo). */
  free: number;
  ground: number;
  strip: number;
}

export interface StageView extends StageBands {
  data: SceneData;
  spec: StageSpec;
  plan: StagePlan;
  sec: number;
  cam: CameraState;
  split: boolean;
  /** Altura de cada metade do palco dividido. */
  half: number;
  wet: boolean;
  /** Faixa da manchete e câmeras do plano; ausente sem manchete ou com o palco dividido. */
  guard?: TitleGuard;
}

function bandsFor(spec: StageSpec, data: SceneData, authored: boolean, { style, layout }: EngineProps): StageBands & { stage: { x: number; w: number } } {
  const { vertical, content: c } = layout;
  const title: Box = { x: c.x + 10, y: c.y, w: c.w - 20, h: vertical ? 150 : 96 };
  const fit = fitText(data.headline, style.fonts.heading, title.w, title.h, vertical ? 74 : 72);
  const titleEnd = data.headline ? c.y + fit.height : c.y;
  const bannerText = spec.fx.find((f) => f.type === 'alert_banner')?.label || data.callout;
  const banner: Box = { x: c.x, y: titleEnd + 16, w: vertical ? c.w : Math.min(c.w, 1100), h: 84 };
  if (!vertical) banner.x = c.x + (c.w - banner.w) / 2;
  const top = (bannerText ? banner.y + banner.h : titleEnd) + 18;
  const panels: string[] = [...new Set(spec.fx.map((f) => f.type).filter((t) => (HUD_FX as string[]).includes(t)))];
  if (!panels.length && (data.kind !== 'icon' || !authored)) panels.push('visual');
  const ground = vertical ? c.y + c.h - 16 : c.y + c.h - 26;
  const strip = ground + (vertical ? 44 : 34);
  const n = panels.length;
  const gap = 16;
  if (vertical) {
    const h = n ? Math.max(...panels.map((t) => HUD_HEIGHT[t])) : 0;
    const panelBoxes = panels.map((_, i) => ({ x: c.x + (i * (c.w + gap)) / n, y: top, w: (c.w - gap * (n - 1)) / n, h }));
    return { title, fit, banner, bannerText, panels, panelBoxes, free: top + (h ? h + gap : 0), ground, strip, stage: { x: c.x, w: c.w } };
  }
  // Em 16:9 o painel ocupa uma lateral: a oposta à saída de cena, para ninguém passar por trás dele.
  const exits = [...spec.actions.map((a) => a.to), ...spec.actors.map((a) => a.start_at)];
  const right = exits.includes('off_right');
  const left = exits.includes('off_left');
  const onLeft = right && !left;
  // Com saídas dos dois lados, o painel desce até o chão e cobre a passagem inteira.
  const room = right && left ? strip - top : Math.min(ground - top - 20, 400 * n);
  const x = onLeft ? c.x : c.x + c.w * 0.6;
  const panelBoxes = panels.map((_, i) => ({ x, y: top + (i * (room + gap)) / n, w: c.w * 0.4, h: (room - gap * (n - 1)) / n }));
  const w = n ? c.w * 0.58 : c.w;
  return { title, fit, banner, bannerText, panels, panelBoxes, free: top, ground, strip, stage: { x: n && onLeft ? c.x + c.w - w : c.x, w } };
}

/**
 * Tudo que um motor de palco precisa no quadro: roteiro resolvido, faixas da tela e câmera.
 * `crown` é a altura reservada por ator, em unidades: acima de 100 sobra espaço para o que flutua na cabeça.
 */
export function useStage(props: EngineProps, crown = 114, flat = false): StageView {
  const { scene, index, style, layout, frame, duration, fps, words, lead } = props;
  const data = sceneData(scene);
  const seconds = duration / fps;
  const sec = Math.max(0, (frame - lead) / fps);
  const authored = scene.visual_elements?.stage;
  const spec = useMemo(() => authored || deriveStage(scene, index, seconds), [authored, scene, index, seconds]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const { stage, ...bands } = useMemo(() => bandsFor(spec, data, Boolean(authored), props), [spec, scene, style, layout]);
  const { free, ground, strip } = bands;
  const split = spec.world === 'split_diagram';
  const half = (strip - free) / 2;
  const wet = spec.actions.some((a) => a.do === 'shower');

  const plan = useMemo(() => {
    const tallest = Math.max(1, ...spec.actors.map((a) => heightOf(a) * ((quadShape(a)?.height || 100) / 100)));
    // O chuveiro fica acima da cabeça: o ator encolhe para ele caber abaixo da manchete.
    const height = split ? (half - 74) * 0.98 * (114 / crown) : Math.min(layout.vertical ? 640 : 560, (ground - free) * (wet ? 0.68 : 0.9 * (114 / crown)));
    const actorH = fitCast(spec.actors.map((a) => ({ spec: a, scale: heightOf(a) })), stage.w, height / tallest);
    const geo: StageGeo = { ...stage, ground: split ? free + half - 26 : ground, actorH, screen: layout.W, flat };
    return resolveStage(spec, geo, words, seconds, fps, lead);
  }, [spec, stage, words, seconds, fps, lead, split, free, half, ground, wet, crown, layout, flat]);

  const rig = rigFor(plan, { free, strip, ground, split, wet, crown, screen: layout.W });
  const times = data.headline && !split ? shotTimes(plan.shots, plan.duration, sec) : [];
  const shot = times.join();
  const guard = useMemo(
    () => (times.length ? { band: titleBand(bands.title, bands.fit), times, cams: times.map((at) => cameraAt(plan, rig, at)) } : undefined),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [plan, shot]
  );
  return { ...bands, data, spec, plan, sec, cam: cameraAt(plan, rig, sec), split, half, wet, guard };
}
