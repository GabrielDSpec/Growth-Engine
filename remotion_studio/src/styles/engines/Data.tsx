import React from 'react';
import { makePie } from '@remotion/shapes';
import type { Box, EngineProps } from '../types';
import {
  ChartVisual, EdgeFilter, cueFrames, IconVisual, MapVisual, Mark, MetricVisual, SceneVisual, SvgText, center, clamp01, circlePath, easeOut, fitText, hash,
  iconPath, linePath, markColor, mix, progress, readable, rectPath, sceneData, splitContent,
} from '../primitives';
import { HologramCanvas, HologramLabels, holoView, type HoloProps } from './Hologram3D';

/** Dados e mapas: gráfico técnico, rota, camadas e painel holográfico. */
export const DataEngine: React.FC<EngineProps> = (props) => (['hud', 'holo'].includes(props.style.variant) ? <Hud {...props} /> : <Plain {...props} />);

const Plain: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, duration, beats, words }) => {
  const { W, H, vertical, content: c } = layout;
  const p = style.palette;
  const ink = readable(p.ink, p.bg);
  const data = sceneData(scene);
  const look = { style, on: p.bg, sketch: style.edge === 'chalk' ? 0.8 : 0, stroke: 7, seed: index * 7 + 1 };
  const fullMap = data.kind === 'map' && data.map;
  const { title, stage } = splitContent(layout, 0.25);
  const kicker = scene.chapter_title || data.sub;
  const fit = fitText(data.headline, style.fonts.heading, title.w, title.h - 70, vertical ? 84 : 92, 1.04);
  const ty = vertical ? title.y + 62 : title.y + (data.metric && data.points.length >= 2 ? 90 : (title.h - fit.height) / 2);
  const both = data.metric && data.points.length >= 2;
  const noteH = data.callout ? 90 : 0;
  const body: Box = { ...stage, h: stage.h - noteH };
  const metricBox: Box = vertical ? { ...body, h: body.h * 0.38 } : { x: title.x, y: ty + fit.height + 50, w: title.w, h: title.h - (ty - title.y) - fit.height - 60 };
  // Cada barra ou ponto cresce quando a fala chega nele e fica aceso por um instante.
  const starts = cueFrames(words, data.points.map((pt) => pt.label), duration, fps, 0.6, 0.6);
  const cue = (i: number) => {
    const since = (frame - starts[i]) / fps;
    return { grow: clamp01(since / 0.55), hot: since < 0 ? 0 : clamp01(since / 0.15) * clamp01(1 - (since - 0.8) / 0.5) };
  };
  const shown = starts.length ? starts[starts.length - 1] + 0.7 * fps : 0;
  const pulse = data.points.length >= 2 ? progress(frame, shown, shown + 0.6 * fps) : beats.emphasis;
  const percent = data.kind === 'metric' && data.metric ? Number((data.metric.value.match(/^\s*(\d+(?:[.,]\d+)?)\s*%\s*$/) || [])[1]?.replace(',', '.')) : NaN;
  const dots = percent >= 0 && percent <= 100;
  // Aproximação lenta: o visual chega ao tamanho cheio no fim da cena, sem passar da área segura.
  const push = 0.965 + 0.035 * clamp01(frame / Math.max(1, duration));
  const pm = center(body);
  const chartBox: Box = both && vertical ? { ...body, y: body.y + body.h * 0.42, h: body.h * 0.58 } : body;

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      {fullMap && data.map ? (
        <>
          <g transform={`translate(${W / 2} ${H * 0.45}) scale(${1.02 + beats.build * 0.06}) translate(${-W / 2} ${-H * 0.45})`}>
            <MapVisual map={data.map} box={{ x: 0, y: 0, w: W, h: H }} focus={body} look={look} t={beats.build} pulse={beats.emphasis} />
          </g>
          <rect x={title.x - 24} y={ty - 78} width={title.w + 48} height={fit.height + 110} rx={18} fill={p.surface} opacity={0.96} />
        </>
      ) : null}
      {kicker ? (
        <g opacity={beats.hook}>
          <rect x={title.x} y={ty - 50} width={26} height={26} fill={markColor(p, p.bg)} />
          <SvgText text={kicker} box={{ x: title.x + 42, y: ty - 54, w: title.w - 42, h: 40 }} family={style.fonts.body} maxSize={30} color={ink} />
        </g>
      ) : null}
      <SvgText text={data.headline} box={{ x: title.x, y: ty, w: title.w, h: title.h - 60 }} family={style.fonts.heading} maxSize={fit.size} color={fullMap ? readable(p.ink, p.surface) : ink} leading={1.04} highlight={data.highlights} highlightColor={readable(p.accent2, p.bg, 3)} reveal={beats.title} />
      {both && data.metric ? <MetricVisual metric={data.metric} align="left" box={metricBox} look={look} t={progress(beats.build, 0, 0.6)} pulse={beats.emphasis} /> : null}
      <g transform={`translate(${pm.x} ${pm.y}) scale(${push}) translate(${-pm.x} ${-pm.y})`}>
      {fullMap ? null : style.variant === 'layers' && data.kind === 'icon' ? (
        <Layers labels={data.highlights} icon={data.icon} box={body} t={beats.build} frame={frame} style={style} />
      ) : both ? (
        <ChartVisual points={data.points} box={chartBox} look={look} t={progress(beats.build, 0.2, 1)} pulse={pulse} cue={cue} />
      ) : data.kind === 'chart' ? (
        <ChartVisual points={data.points} box={body} look={look} t={beats.build} pulse={pulse} cue={cue} />
      ) : (
        <SceneVisual data={data} box={dots ? { ...body, h: body.h * 0.62 } : body} look={look} t={beats.build} pulse={beats.emphasis} />
      )}
      {dots ? <Dots percent={percent} box={{ x: body.x, y: body.y + body.h * 0.66, w: body.w, h: body.h * 0.3 }} t={beats.build} on={markColor(p, p.bg)} off={mix(p.bg, ink, 0.14)} /> : null}
      </g>
      {data.callout ? (
        <g opacity={beats.payoff}>
          {fullMap ? <rect x={stage.x - 20} y={c.y + c.h - 84} width={stage.w + 40} height={84} rx={14} fill={p.surface} /> : <line x1={stage.x} x2={stage.x + stage.w * easeOut(beats.payoff)} y1={c.y + c.h - 82} y2={c.y + c.h - 82} stroke={ink} strokeWidth={4} />}
          <SvgText text={data.callout} box={{ x: stage.x, y: c.y + c.h - 68, w: stage.w, h: 60 }} family={style.fonts.body} maxSize={38} color={fullMap ? readable(p.ink, p.surface) : ink} valign="middle" />
        </g>
      ) : null}
    </svg>
  );
};

/** Cem pontos: a parte citada no roteiro acende em ordem, junto da contagem do número. */
const Dots: React.FC<{ percent: number; box: Box; t: number; on: string; off: string }> = ({ percent, box, t, on, off }) => {
  const step = Math.min(box.w / 20, box.h / 5);
  const x0 = box.x + (box.w - step * 20) / 2;
  const lit = percent * easeOut(t);
  return (
    <g>
      {Array.from({ length: 100 }, (_, i) => {
        const [col, row] = [Math.floor(i / 5), i % 5];
        const k = clamp01(lit - i);
        return <circle key={i} cx={x0 + step * (col + 0.5)} cy={box.y + step * (row + 0.5)} r={step * (0.3 + 0.06 * k)} fill={mix(off, on, k)} opacity={clamp01(t * 6 - col * 0.1)} />;
      })}
    </g>
  );
};

const Layers: React.FC<{ labels: string[]; icon?: string; box: Box; t: number; frame: number; style: EngineProps['style'] }> = ({ labels, icon, box, t, frame, style }) => {
  const p = style.palette;
  const n = Math.max(3, Math.min(5, labels.length));
  const m = center(box);
  const w = Math.min(box.w * 0.34, 330);
  const gap = Math.min(box.h * 0.17, 130) * easeOut(t);
  return (
    <g>
      {Array.from({ length: n }, (_, k) => {
        const i = n - 1 - k;
        const y = m.y + (i - (n - 1) / 2) * gap + Math.sin(frame / 30 + i) * 4;
        const cx = m.x - box.w * 0.14;
        const label = labels[i];
        const k2 = progress(t, 0.4 + i * 0.1, 0.7 + i * 0.1);
        return (
          <g key={i}>
            <path d={`M${cx},${y - w * 0.36} L${cx + w},${y} L${cx},${y + w * 0.36} L${cx - w},${y} Z`} fill={mix(p.surface, i ? p.accent2 : p.accent, 0.25 + 0.4 * (1 - i / n))} stroke={i ? p.accent2 : p.accent} strokeWidth={4} opacity={0.93} />
            {i === 0 ? <g transform={`translate(${cx},${y}) scale(2 1.1) translate(-50,-50)`} opacity={t}><path d={iconPath(icon)} fill="none" stroke={p.ink} strokeWidth={4} /></g> : null}
            {label ? (
              <g opacity={k2}>
                <Mark d={linePath([[cx + w, y], [cx + w + 50, y]])} stroke={p.ink} width={3} progress={k2} />
                <SvgText text={label} box={{ x: cx + w + 62, y: y - 30, w: Math.max(90, box.x + box.w - cx - w - 62), h: 60 }} family={style.fonts.body} maxSize={34} color={p.ink} valign="middle" />
              </g>
            ) : null}
          </g>
        );
      })}
    </g>
  );
};

const Hud: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, beats }) => {
  const { W, H, vertical, content: c } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const s = frame / fps;
  const { title, stage } = splitContent(layout, 0.27);
  const look = { style, on: p.bg, sketch: 0, stroke: 6, seed: index * 7 + 1 };
  const fit = fitText(data.headline, style.fonts.heading, title.w - 60, title.h - 110, vertical ? 70 : 72, 1.12);
  const ty = vertical ? title.y + 84 : title.y + (title.h - fit.height) / 2;
  const noteH = data.callout ? 100 : 0;
  const box: Box = { x: stage.x + 30, y: stage.y + 40, w: stage.w - 60, h: stage.h - 70 - noteH };
  // O holograma troca o desenho plano por uma projeção em Three.js; moldura e textos continuam aqui, nítidos.
  const holo: HoloProps | null = style.variant === 'holo' ? { data, style, layout, box, s: s + index * 1.7, t: beats.build, pulse: beats.emphasis } : null;
  const m = holo ? holoView(holo).m : center(box);
  const R = holo ? holoView(holo).ppu * 0.98 : Math.min(box.w, box.h) * 0.46;
  const percent = data.kind === 'metric' && data.metric ? Number((data.metric.value.match(/^\s*(\d+(?:[.,]\d+)?)\s*%/) || [])[1]?.replace(',', '.')) : NaN;
  const corner = (b: Box, k: number) => {
    const L = 60 * k;
    return `M${b.x},${b.y + L} V${b.y} H${b.x + L} M${b.x + b.w - L},${b.y} H${b.x + b.w} V${b.y + L} M${b.x + b.w},${b.y + b.h - L} V${b.y + b.h} H${b.x + b.w - L} M${b.x + L},${b.y + b.h} H${b.x} V${b.y + b.h - L}`;
  };
  const kicker = scene.chapter_title || data.sub;
  const lens = style.edge !== 'glow';
  const number = data.metric ? <MetricVisual metric={data.metric} box={holo ? { x: m.x - R * 0.8, y: m.y - R * 0.62, w: R * 1.6, h: R * 1.4 } : { x: m.x - R * 0.72, y: m.y - R * 0.6, w: R * 1.44, h: R * 1.2 }} look={look} t={beats.build} pulse={beats.emphasis} /> : null;
  return (
    <>
    {holo ? <HologramCanvas {...holo} /> : null}
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
      <defs><EdgeFilter id="vf-glow" edge="glow" W={W} H={H} /></defs>
      {holo ? null : <rect x={stage.x} y={stage.y + 10} width={stage.w} height={(stage.h - 10) * beats.hook} fill={p.bg} opacity={0.72} />}
      <g filter={lens ? undefined : 'url(#vf-glow)'}>
        <path d={corner({ x: stage.x, y: stage.y + 10, w: stage.w, h: stage.h - 10 }, beats.hook)} stroke={p.accent} strokeWidth={5} fill="none" />
        <Mark d={linePath([[title.x, ty + fit.height + 22], [title.x + title.w * 0.7, ty + fit.height + 22], [title.x + title.w * 0.74, ty + fit.height + 6], [title.x + title.w, ty + fit.height + 6]])} stroke={p.accent} width={3} progress={beats.title} />
        <SvgText text={data.headline} box={{ x: title.x, y: ty, w: title.w - 60, h: title.h - 110 }} family={style.fonts.heading} maxSize={fit.size} leading={1.12} color={p.ink} highlight={data.highlights} highlightColor={p.accent} reveal={beats.title} />
        {!holo && (data.kind === 'icon' || data.kind === 'metric') ? (
          <g>
            <g opacity={0.5 * beats.hook} stroke={p.accent} fill="none" strokeWidth={2.5}>
              {data.kind === 'icon' ? (
                <>
                  <circle cx={m.x} cy={m.y} r={R} />
                  {[0, 1, 2, 3].map((i) => <ellipse key={i} cx={m.x} cy={m.y} rx={Math.abs(Math.sin(s * 0.5 + (i * Math.PI) / 4)) * R} ry={R} />)}
                  {[-0.6, -0.2, 0.2, 0.6].map((v) => <ellipse key={v} cx={m.x} cy={m.y + v * R} rx={R * Math.sqrt(1 - v * v)} ry={R * 0.13} />)}
                </>
              ) : null}
            </g>
            <circle cx={m.x} cy={m.y} r={R * 1.08} fill="none" stroke={p.muted} strokeWidth={data.kind === 'metric' ? 22 : 5} strokeDasharray="6 14" transform={`rotate(${s * 9} ${m.x} ${m.y})`} />
          </g>
        ) : null}
        {!holo && Number.isFinite(percent) ? (
          <g transform={`translate(${m.x - R * 1.08},${m.y - R * 1.08})`}>
            <mask id="vf-ring"><rect x={-20} y={-20} width={R * 2.4} height={R * 2.4} fill="#fff" /><circle cx={R * 1.08} cy={R * 1.08} r={R * 0.98} fill="#000" /></mask>
            <path mask="url(#vf-ring)" d={makePie({ radius: R * 1.08, progress: Math.max(0.001, clamp01(percent / 100) * easeOut(beats.build)) }).path} fill={p.accent} />
          </g>
        ) : null}
        {holo ? <HologramLabels {...holo} number={number} /> : data.kind === 'metric' && number ? (
          number
        ) : data.kind === 'icon' ? (
          <IconVisual icon={data.icon} box={{ x: m.x - R * 0.7, y: m.y - R * 0.7, w: R * 1.4, h: R * 1.4 }} look={look} t={beats.build} pulse={beats.emphasis} />
        ) : (
          <SceneVisual data={data} box={box} look={look} t={beats.build} pulse={beats.emphasis} />
        )}
        <path d={circlePath(stage.x + stage.w - 40, stage.y + 46, 8)} fill={p.accent2} opacity={0.4 + 0.6 * Math.abs(Math.sin(s * 3))} />
        {Array.from({ length: 14 }, (_, i) => <rect key={i} x={stage.x + 24 + i * 12} y={stage.y + 34} width={6} height={8 + 22 * Math.abs(Math.sin(s * 2.2 + hash(i) * 6))} fill={p.accent} opacity={0.55} />)}
      </g>
      {kicker ? (
        <g opacity={beats.hook}>
          <path d={rectPath(title.x, ty - 66, fitText(kicker, style.fonts.body, title.w - 40, 34, 28).width + 36, 46)} fill={p.accent} />
          <SvgText text={kicker} box={{ x: title.x + 18, y: ty - 59, w: title.w - 40, h: 36 }} family={style.fonts.body} maxSize={28} color={readable(p.bg, p.accent)} />
        </g>
      ) : null}
      {data.callout ? (
        <g opacity={beats.payoff}>
          <path d={rectPath(stage.x + 26, c.y + c.h - 108, stage.w - 52, 86)} fill={mix(p.bg, p.accent2, 0.16)} stroke={p.accent2} strokeWidth={3} />
          <SvgText text={data.callout} box={{ x: stage.x + 50, y: c.y + c.h - 102, w: stage.w - 100, h: 74 }} family={style.fonts.body} maxSize={36} color={readable(p.ink, p.bg)} align="center" valign="middle" />
        </g>
      ) : null}
    </svg>
    </>
  );
};
