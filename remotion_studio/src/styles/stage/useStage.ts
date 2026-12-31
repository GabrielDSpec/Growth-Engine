import { heightOf } from './appearance';
import { useMemo } from 'react';
import { fitText, sceneData, type FittedText, type SceneData } from '../primitives';
import type { Box, EngineProps } from '../types';
import type { StageSpec } from '../../types';
import { cameraAt, type CameraRig, type CameraState } from './camera';
import { ACTOR_HEIGHT, HUD_FX } from './contract';
import { STAND_HEIGHT } from './props';

/** Quanto a cabeça desce em cada ação, em unidades do rig. */
const LOW_HEAD: Record<string, number> = { fall: 70, collapse: 60, kneel: 24, injured_crouch: 22 };
import { actorAt, deriveStage, findActor, resolveStage, type StageGeo, type StagePlan } from './timeline';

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
    const tallest = Math.max(1, ...spec.actors.map(heightOf));
    // O chuveiro fica acima da cabeça: o ator encolhe para ele caber abaixo da manchete.
    const height = split ? (half - 74) * 0.98 * (114 / crown) : Math.min(layout.vertical ? 640 : 560, (ground - free) * (wet ? 0.68 : 0.9 * (114 / crown)));
    const geo: StageGeo = { ...stage, ground: split ? free + half - 26 : ground, actorH: height / tallest, screen: layout.W, flat };
    return resolveStage(spec, geo, words, seconds, fps, lead);
  }, [spec, stage, words, seconds, fps, lead, split, free, half, ground, wet, crown, layout, flat]);

  const rig: CameraRig = {
    middle: plan.geo.x + plan.geo.w / 2,
    zone: { top: free, bottom: strip },
    maxZoom: Math.max(1, (ground - free) / (Math.max(...plan.actors.map((a) => a.u)) * Math.max(wet ? 140 : 114, crown))),
    depth: (at) => plan.actors.reduce((n, a) => n + actorAt(plan.actors, a, at).z, 0) / plan.actors.length,
    focus: (id, at) => {
      const object = findActor(plan, id) ? undefined : plan.props.find((p) => p.spec.id === id);
      if (object) {
        const base = object.wall?.y ?? (object.shape.stand ? STAND_HEIGHT : 0);
        const z = object.wall?.z ?? object.spec.z ?? object.shape.z;
        return { x: object.x, y: plan.geo.ground - (base + object.shape.h / 2) * (plan.geo.actorH / ACTOR_HEIGHT), z };
      }
      const actor = findActor(plan, id) || plan.actors[0];
      const st = actorAt(plan.actors, actor, at);
      const marked = plan.fx.some((f) => f.type === 'glowing_handprints' && f.start <= at + 0.4 && (!f.anchor || f.anchor === actor.spec.id));
      const low: Record<string, number> = { fall: 12, collapse: 30, kneel: 56, injured_crouch: 60 };
      const lift = low[st.seg.do] ?? (marked ? 62 : 76);
      return { x: st.x, y: plan.geo.ground - lift * actor.u, z: st.z };
    },
  };
  rig.screen = layout.W;
  if (!split) {
    rig.faces = (at) => plan.actors.map((actor) => {
      const st = actorAt(plan.actors, actor, at);
      return { id: actor.spec.id, x: st.x, top: plan.geo.ground - (100 - (LOW_HEAD[st.seg.do] || 0)) * actor.u, half: 13 * actor.u };
    });
  }
  return { ...bands, data, spec, plan, sec, cam: cameraAt(plan, rig, sec), split, half, wet };
}
