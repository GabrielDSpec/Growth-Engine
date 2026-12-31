import React from 'react';
import type { ChartPoint, MapFocus, SceneItem, StatCallout } from '../../types';
import type { Box, StyleDefinition } from '../types';
import { contrast, markColor, mix, readable } from './color';
import { numberFont } from './fonts';
import { AnimatedIcon2D } from './AnimatedIcon2D';
import { iconPath } from './icons';
import { linePath, Mark, rectPath } from './Mark';
import { countUp, fitText, measure, SvgText } from './text';
import { TipFrame } from './WritingHand';
import { clamp01, easeOut, hash, popOut, progress } from './timing';

export interface SceneData {
  headline: string;
  sub: string;
  metric: StatCallout | null;
  points: ChartPoint[];
  map: MapFocus | null;
  icon?: string;
  /** Movimento do ícone (`AnimatedIcon2D`). */
  motion?: string;
  callout: string;
  highlights: string[];
  /** Animação Lottie escolhida pelo `visual_asset_router` (alerta, gancho ou ícone animado). */
  lottie?: string;
  pose?: string;
  expression?: string;
  kind: 'map' | 'chart' | 'metric' | 'icon';
}

/** Lê `visual_elements` e aceita os campos antigos da cena, sem criar dado que não veio no roteiro. */
export function sceneData(scene: SceneItem): SceneData {
  const v = scene.visual_elements || {};
  const metric = v.metric?.value ? v.metric : scene.stat_callout?.value ? scene.stat_callout : null;
  const points = (v.chart_points?.length ? v.chart_points : scene.chart_data || [])
    .filter((p) => p && Number.isFinite(Number(p.value)))
    .slice(0, 6)
    .map((p) => ({ label: String(p.label || ''), value: Number(p.value), unit: p.unit || '' }));
  const map = v.map_focus?.label ? v.map_focus : null;
  return {
    headline: v.headline || scene.headline || '',
    sub: scene.subheadline && scene.subheadline !== v.callout ? scene.subheadline : '',
    metric,
    points,
    map,
    icon: v.icon,
    motion: v.icon_motion,
    callout: v.callout || '',
    lottie: v.alert_lottie || v.icon_lottie,
    highlights: v.highlight_words?.length ? v.highlight_words : scene.highlight_words || [],
    pose: v.character_pose,
    expression: v.expression,
    kind: map ? 'map' : points.length >= 2 ? 'chart' : metric ? 'metric' : 'icon',
  };
}

export interface Look {
  style: StyleDefinition;
  /** Cor que fica atrás do visual: define tinta e marcas legíveis. */
  on: string;
  sketch: number;
  stroke: number;
  seed: number;
}

const fmt = (n: number) => n.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
const withUnit = (p: ChartPoint, t: number) => {
  const digits = Number.isInteger(p.value) ? 0 : 1;
  const v = t >= 1 ? p.value : Number((p.value * t).toFixed(digits));
  const unit = p.unit || '';
  return `${fmt(v)}${unit && !/^[%°xX]/.test(unit) ? ' ' : ''}${unit}`;
};

const TIME_LABEL = /^(\d{4}|(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-zç]*\.?(\W\d{2,4})?|(dia|semana|m[eê]s|ano|hora|fase)\s*\d+|\d{1,2}h)$/i;
export const isSeries = (points: ChartPoint[]) => points.length >= 3 && points.every((p) => TIME_LABEL.test(p.label.trim()));

interface VisualProps {
  box: Box;
  look: Look;
  /** Construção do visual (0..1). */
  t: number;
  /** Batida de ênfase (0..1). */
  pulse: number;
  /** Ritmo de cada ponto do gráfico pela fala: quanto já cresceu e quanto está em destaque (0..1). */
  cue?: (i: number) => { grow: number; hot: number };
}

export const BarChart: React.FC<VisualProps & { points: ChartPoint[] }> = ({ points, box, look, t, pulse, cue }) => {
  const { palette: pal } = look.style;
  const fonts = { ...look.style.fonts, heading: numberFont(look.style.fonts.heading) };
  const ink = readable(pal.ink, look.on);
  const hot = markColor(pal, look.on);
  const cold = contrast(pal.muted, look.on) >= 1.6 ? pal.muted : mix(look.on, ink, 0.45);
  const top = Math.max(...points.map((p) => Math.abs(p.value)), 1e-6);
  const row = Math.min(box.h / points.length, 190);
  const y0 = box.y + (box.h - row * points.length) / 2;
  const label = Math.min(38, row * 0.27);
  const barH = Math.min(70, row * 0.4);
  const valueW = Math.max(...points.map((p) => measure(withUnit(p, 1), fonts.heading, barH * 0.8))) + 24;
  const maxW = Math.max(40, box.w - valueW);
  return (
    <g>
      {points.map((p, i) => {
        const beat = cue?.(i);
        const k = easeOut(beat ? beat.grow : progress(t, i * 0.12, i * 0.12 + 0.5));
        const y = y0 + i * row;
        const w = Math.max(6, (Math.abs(p.value) / top) * maxW * k);
        const best = Math.abs(p.value) === top;
        return (
          <g key={i} opacity={clamp01((beat ? progress(t, i * 0.08, i * 0.08 + 0.2) : k) * 4)}>
            {beat && best ? (
              <Mark
                d={`M${box.x + maxW * 0.7},${y + label * 0.3} C${box.x + maxW * 0.84},${y - label * 0.1} ${box.x + maxW * 0.93},${y + label * 0.3} ${box.x + maxW * 0.95},${y + label * 1.15} M${box.x + maxW * 0.95 - 18},${y + label * 1.15 - 16} L${box.x + maxW * 0.95},${y + label * 1.15} L${box.x + maxW * 0.95 + 14},${y + label * 1.15 - 20}`}
                stroke={readable(pal.accent2, look.on, 3)} width={5} progress={measure(p.label, fonts.body, label) < maxW * 0.66 ? pulse : 0}
              />
            ) : null}
            {beat ? <path d={rectPath(box.x, y + label * 1.4, maxW, barH, 4)} fill={mix(look.on, ink, 0.07)} /> : null}
            <SvgText text={p.label} box={{ x: box.x, y, w: box.w, h: label * 1.2 }} family={fonts.body} maxSize={label} color={ink} />
            <Mark
              d={rectPath(box.x, y + label * 1.4, w, barH, look.sketch ? 0 : 4)}
              fill={beat ? mix(best ? hot : cold, readable(pal.accent2, look.on, 2), beat.hot) : best ? hot : cold}
              stroke={look.sketch ? ink : 'none'}
              width={look.stroke * 0.8}
              sketch={look.sketch}
              seed={look.seed + i}
              fillStyle="hachure"
            />
            <text
              x={box.x + w + 16}
              y={y + label * 1.4 + barH * 0.78}
              fontFamily={`'VF ${fonts.heading}'`}
              fontSize={barH * 0.8 * (beat ? 1 + 0.1 * beat.hot : best ? 1 + 0.06 * Math.sin(pulse * Math.PI) : 1)}
              opacity={beat ? clamp01(k * 6) : 1}
              fill={ink}
            >
              {withUnit(p, k)}
            </text>
          </g>
        );
      })}
    </g>
  );
};

export const LineChart: React.FC<VisualProps & { points: ChartPoint[] }> = ({ points, box, look, t, pulse, cue }) => {
  const { palette: pal } = look.style;
  const fonts = { ...look.style.fonts, heading: numberFont(look.style.fonts.heading) };
  const ink = readable(pal.ink, look.on);
  const hot = contrast(pal.accent2, look.on) >= 2 ? pal.accent2 : markColor(pal, look.on);
  const grid = mix(look.on, ink, 0.2);
  const lo = Math.min(0, ...points.map((p) => p.value));
  const hi = Math.max(...points.map((p) => p.value), lo + 1e-6);
  const plot = { x: box.x + 24, y: box.y + 80, w: box.w - 100, h: box.h - 150 };
  const at = (p: ChartPoint, i: number): [number, number] => [
    plot.x + (plot.w * i) / (points.length - 1),
    plot.y + plot.h - ((p.value - lo) / (hi - lo)) * plot.h,
  ];
  const pts = points.map(at);
  // Com a fala no comando, a linha avança um trecho por ponto citado.
  const spoken = cue ? points.slice(1).reduce((sum, _, i) => sum + easeOut(cue(i + 1).grow), 0) : 0;
  const k = cue ? (spoken / (points.length - 1)) * clamp01(cue(0).grow * 4) : easeOut(t);
  const head = cue && cue(0).grow <= 0 ? -1 : k * (points.length - 1);
  return (
    <g>
      {[0, 0.25, 0.5, 0.75, 1].map((g) => (
        <Mark key={g} d={linePath([[plot.x, plot.y + plot.h * g], [plot.x + plot.w, plot.y + plot.h * g]])} stroke={grid} width={g === 1 ? 4 : 2} sketch={look.sketch * 0.6} seed={look.seed + g * 8 + 1} progress={progress(t, 0, 0.3)} />
      ))}
      <clipPath id="vf-line-clip">
        <rect x={plot.x - 20} y={0} width={(plot.w + 20) * k} height={4000} />
      </clipPath>
      <path d={`${linePath(pts)} L${plot.x + plot.w},${plot.y + plot.h} L${plot.x},${plot.y + plot.h} Z`} fill={hot} opacity={0.14} clipPath="url(#vf-line-clip)" />
      {cue && k > 0 && k < 1 ? <line x1={plot.x + plot.w * k} x2={plot.x + plot.w * k} y1={plot.y} y2={plot.y + plot.h} stroke={hot} strokeWidth={3} strokeDasharray="4 10" opacity={0.7} /> : null}
      <Mark d={linePath(pts)} stroke={hot} width={look.stroke * 1.5} sketch={look.sketch} seed={look.seed} progress={k} />
      {points.map((p, i) => {
        const on = clamp01((head - i) * 3 + 1);
        const last = i === points.length - 1;
        const lit = cue ? cue(i).hot : 0;
        const x = pts[i][0];
        const labelText = withUnit(p, 1);
        const w = measure(labelText, fonts.heading, last ? 54 : 34);
        return (
          <g key={i} opacity={on}>
            <circle cx={x} cy={pts[i][1]} r={(last ? 14 + 6 * Math.sin(pulse * Math.PI) : 9 + 9 * lit) * popOut(on)} fill={last ? hot : look.on} stroke={hot} strokeWidth={5} />
            <text x={Math.min(x - w / 2, box.x + box.w - w)} y={pts[i][1] - 28} fontFamily={`'VF ${fonts.heading}'`} fontSize={last ? 54 : 34} fill={ink}>
              {labelText}
            </text>
            <text x={x} y={plot.y + plot.h + 48} textAnchor="middle" fontFamily={`'VF ${fonts.body}'`} fontSize={30} fill={ink}>
              {p.label}
            </text>
          </g>
        );
      })}
    </g>
  );
};

export const ChartVisual: React.FC<VisualProps & { points: ChartPoint[] }> = (props) =>
  isSeries(props.points) ? <LineChart {...props} /> : <BarChart {...props} />;

export const MetricVisual: React.FC<VisualProps & { metric: StatCallout; align?: 'left' | 'center' }> = ({
  metric, box, look, t, pulse, align = 'center',
}) => {
  const { palette: pal } = look.style;
  const fonts = { ...look.style.fonts, heading: numberFont(look.style.fonts.heading) };
  const ink = readable(pal.ink, look.on);
  const hot = markColor(pal, look.on);
  const numBox = { ...box, h: box.h * 0.6 };
  // O corpo é medido com o valor final para o número não mudar de tamanho enquanto conta.
  const fit = fitText(metric.value, fonts.heading, numBox.w * 0.9, numBox.h, 330, 1);
  const shown = countUp(metric.value, t);
  const cx = align === 'center' ? box.x + box.w / 2 : box.x;
  const base = numBox.y + numBox.h * 0.5 + fit.size * 0.36;
  const x0 = align === 'center' ? cx - fit.width / 2 : cx;
  return (
    <g opacity={clamp01(t * 5)}>
      <text x={cx} y={base} textAnchor={align === 'center' ? 'middle' : 'start'} fontFamily={`'VF ${fonts.heading}'`} fontSize={fit.size * (1 + 0.05 * Math.sin(pulse * Math.PI))} fill={ink}>
        {fit.lines.length > 1 ? null : shown}
      </text>
      {fit.lines.length > 1 ? <SvgText text={shown} box={numBox} family={fonts.heading} maxSize={fit.size} color={ink} align={align} valign="middle" leading={1} /> : null}
      <Mark
        d={`M${x0},${base + fit.size * 0.16} Q${x0 + fit.width / 2},${base + fit.size * 0.09} ${x0 + fit.width},${base + fit.size * 0.15}`}
        stroke={hot} width={look.stroke * 2} sketch={look.sketch} seed={look.seed} progress={pulse}
      />
      <SvgText
        text={metric.label} box={{ x: box.x, y: numBox.y + numBox.h + 30, w: box.w, h: box.h * 0.4 - 30 }}
        family={fonts.body} maxSize={56} color={ink} align={align} reveal={progress(t, 0.3, 0.9)}
      />
    </g>
  );
};

export const IconVisual: React.FC<VisualProps & { icon?: string; motion?: string }> = ({ icon, motion, box, look, t, pulse }) => {
  const { palette: pal } = look.style;
  const size = Math.min(box.w, box.h, 560) * 0.82;
  const s = size / 100;
  const k = s * (1 + 0.05 * Math.sin(pulse * Math.PI));
  return (
    <TipFrame x={box.x + box.w / 2 - 50 * k} y={box.y + box.h / 2 - 50 * k} k={k}>
      <circle cx={50} cy={50} r={54 * easeOut(t)} fill={markColor(pal, look.on)} opacity={0.16} />
      <AnimatedIcon2D d={iconPath(icon)} motion={motion} t={t} stroke={readable(pal.ink, look.on)} accent={markColor(pal, look.on)} width={(look.stroke * 1.9) / s} sketch={(look.sketch * 1.2) / s} seed={look.seed} />
    </TipFrame>
  );
};

/** Mapa ilustrativo (sem geografia real): terreno, vias, rota e o local citado no roteiro. */
export const MapVisual: React.FC<VisualProps & { map: MapFocus; focus?: Box }> = ({ map, box, look, t, pulse, focus }) => {
  const { palette: pal, fonts } = look.style;
  const land = mix(look.on, pal.muted, 0.3);
  const road = mix(look.on, readable(pal.ink, look.on), 0.28);
  const route = contrast(pal.accent2, land) >= 2 ? pal.accent2 : markColor(pal, land);
  const px = (u: number) => box.x + box.w * u;
  const py = (v: number) => box.y + box.h * v;
  // Num mapa de tela cheia, `focus` mantém rota, alfinete e rótulos dentro da área segura.
  const area = focus || box;
  const ax = (u: number) => area.x + area.w * u;
  const ay = (v: number) => area.y + area.h * v;
  const from: [number, number] = [ax(0.18), ay(0.8)];
  const to: [number, number] = [ax(0.64), ay(0.42)];
  const r = Math.min(area.w, area.h);
  const drop = popOut(progress(t, 0.6, 0.85));
  const size = 44;
  const fit = fitText(map.label, fonts.heading, area.w * 0.6, 120, size);
  const lx = Math.min(Math.max(to[0] - fit.width / 2, area.x + 28), area.x + area.w - fit.width - 28);
  return (
    <g>
      <clipPath id="vf-map-clip">
        <rect x={box.x} y={box.y} width={box.w} height={box.h} rx={focus ? 0 : 6} />
      </clipPath>
      <g clipPath="url(#vf-map-clip)">
        <rect x={box.x} y={box.y} width={box.w} height={box.h} fill={land} />
        {Array.from({ length: 26 }, (_, i) => (
          <rect key={i} x={px(hash(i, look.seed)) - 40} y={py(hash(i, look.seed + 9)) - 30} width={r * (0.08 + 0.12 * hash(i, 3))} height={r * (0.06 + 0.1 * hash(i, 4))} fill={mix(land, look.on, 0.55)} transform={`rotate(-14 ${px(0.5)} ${py(0.5)})`} />
        ))}
        <path d={`M${px(-0.05)},${py(0.2)} C${px(0.3)},${py(0.1)} ${px(0.35)},${py(0.7)} ${px(0.7)},${py(0.75)} S${px(1)},${py(0.9)} ${px(1.1)},${py(0.8)}`} fill="none" stroke={mix(pal.accent2, look.on, 0.7)} strokeWidth={r * 0.07} />
        {[0.12, 0.42, 0.72, 1.02].map((v, i) => (
          <path key={v} d={`M${px(-0.1)},${py(v)} L${px(1.1)},${py(v - 0.26)} M${px(v)},${py(-0.1)} L${px(v + 0.18)},${py(1.1)}`} stroke={road} strokeWidth={i % 2 ? 5 : 10} fill="none" />
        ))}
        <Mark d={`M${from[0]},${from[1]} C${ax(0.3)},${ay(0.45)} ${ax(0.45)},${ay(0.8)} ${to[0]},${to[1]}`} stroke={route} width={look.stroke * 2} sketch={look.sketch} seed={look.seed} progress={easeOut(progress(t, 0.05, 0.7))} />
        <circle cx={from[0]} cy={from[1]} r={16} fill={look.on} stroke={route} strokeWidth={8} />
        <circle cx={to[0]} cy={to[1]} r={r * 0.17 * pulse} fill="none" stroke={route} strokeWidth={6} opacity={1 - pulse * 0.6} />
      </g>
      {map.origin ? <SvgText text={map.origin} box={{ x: from[0] - 60, y: from[1] + 28, w: area.w * 0.6, h: 44 }} family={fonts.body} maxSize={32} color={readable(pal.ink, land)} /> : null}
      <g transform={`translate(${to[0]},${to[1] - (1 - drop) * 120}) scale(${r * 0.0021})`} opacity={clamp01(drop * 3)}>
        <path d="M0,0 C-12,-32 -38,-46 -38,-78 C-38,-102 -20,-118 0,-118 C20,-118 38,-102 38,-78 C38,-46 12,-32 0,0 Z" fill={route} />
        <circle cy={-78} r={15} fill={look.on} />
      </g>
      <g opacity={progress(t, 0.8, 1)}>
        <rect x={lx - 20} y={to[1] + 26} width={fit.width + 40} height={fit.height + 24} fill={pal.accent} />
        <SvgText text={map.label} box={{ x: lx, y: to[1] + 38, w: fit.width + 2, h: fit.height + 2 }} family={fonts.heading} maxSize={fit.size} color={readable(pal.ink, pal.accent)} />
      </g>
    </g>
  );
};

/** Visual principal da cena, escolhido pelos dados que o roteiro trouxe. */
export const SceneVisual: React.FC<VisualProps & { data: SceneData }> = ({ data, ...props }) => {
  if (data.kind === 'map' && data.map) return <MapVisual {...props} map={data.map} />;
  if (data.kind === 'chart') return <ChartVisual {...props} points={data.points} />;
  if (data.kind === 'metric' && data.metric) return <MetricVisual {...props} metric={data.metric} />;
  return <IconVisual {...props} icon={data.icon} motion={data.motion} />;
};

