import React from 'react';
import { noise2D } from '@remotion/noise';
import type { EngineProps } from '../types';
import {
  EdgeFilter, Grain, Mark, SceneVisual, SvgText, circlePath, fitText, hash, inset, linePath, markColor, mix, readable, rectPath, sceneData, splitContent,
} from '../primitives';

/** Cinema e abstrato: atmosfera em movimento lento, cartela e o dado em destaque. */
export const CinemaEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, beats }) => {
  const { W, H, vertical } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const v = style.variant;
  const s = frame / fps;
  const seed = index * 5 + 1;
  const { title, stage } = splitContent(layout, 0.32);
  const panel = inset(stage, 0, 20);
  // Atmosfera colorida recebe painel opaco; cartelas já têm fundo liso para o texto.
  const plated = v !== 'title_card';
  const ground = v === 'horizon' ? p.accent2 : p.bg;
  const ink = readable(p.ink, ground);
  const fit = fitText(data.headline, style.fonts.heading, title.w, title.h - 20, vertical ? 94 : 96);
  const ty = title.y + (title.h - fit.height) / 2;
  const noteH = data.callout ? 90 : 0;
  const rim = { x: 44, y: 44, w: W - 88, h: H - 88 };

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      <defs><EdgeFilter id="vf-soft" edge={style.edge} W={W} H={H} /></defs>
      {v === 'horizon' ? (
        <g>
          <linearGradient id="vf-dusk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={p.accent2} /><stop offset="0.55" stopColor={p.muted} /><stop offset="1" stopColor={p.accent} /></linearGradient>
          <rect width={W} height={H} fill="url(#vf-dusk)" />
          <circle cx={W * 0.7} cy={H * 0.58 - s * 4} r={Math.min(W, H) * 0.12} fill={p.accent} />
          {[0, 1, 2, 3].map((i) => (
            <path key={i} fill={mix(p.accent2, '#0B1620', 0.15 + i * 0.22)} d={`${linePath(Array.from({ length: 25 }, (_, k) => [(W * k) / 24, H * (0.62 + i * 0.1) + noise2D(`h${i}`, k * 0.22 + s * 0.02 * (i + 1), seed) * H * 0.05] as [number, number]))} L${W},${H} L0,${H} Z`} />
          ))}
        </g>
      ) : null}
      {v === 'blobs' ? (
        <g filter="url(#vf-soft)" opacity={style.edge === 'wash' ? 0.45 : 0.9}>
          {[0, 1, 2, 3, 4].map((i) => (
            <circle key={i} cx={W * (0.5 + 0.55 * noise2D('bx', i * 3.1, s * 0.12 + seed))} cy={H * (0.5 + 0.55 * noise2D('by', i * 3.1, s * 0.12 + seed))} r={Math.min(W, H) * (0.2 + hash(i, seed) * 0.17)} fill={[p.accent, p.accent2, p.muted][i % 3]} />
          ))}
        </g>
      ) : null}
      {v === 'glass' ? (
        <g stroke={p.bg} strokeWidth={14}>
          {Array.from({ length: 5 }, (_, r) => Array.from({ length: 16 }, (_, i) => {
            const step = Math.max(W, H) * 0.15;
            const at = (a: number, d: number) => `${W / 2 + Math.cos((a / 16) * Math.PI * 2) * d},${H * 0.45 + Math.sin((a / 16) * Math.PI * 2) * d}`;
            const glow = 0.45 + 0.35 * Math.abs(Math.sin(s * 0.7 + hash(i, r) * 6));
            return <path key={`${r}-${i}`} d={`M${at(i, r * step)} L${at(i + 1, r * step)} L${at(i + 1, (r + 1) * step)} L${at(i, (r + 1) * step)} Z`} fill={[p.accent, p.accent2, p.muted][(i + r * 2) % 3]} fillOpacity={glow} />;
          }))}
        </g>
      ) : null}
      {v === 'flow' ? (
        <g fill="none" strokeWidth={4}>
          {Array.from({ length: 70 }, (_, i) => {
            const pts: [number, number][] = [];
            let x = hash(i, 1) * W;
            let y = hash(i, 2) * H;
            for (let k = 0; k < 26; k += 1) {
              pts.push([x, y]);
              const a = noise2D('flow', x * 0.0011, y * 0.0011 + s * 0.05) * Math.PI * 2;
              x += Math.cos(a) * 26;
              y += Math.sin(a) * 26;
            }
            return <path key={i} d={linePath(pts)} stroke={[p.accent, p.accent2, p.muted][i % 3]} opacity={0.55} />;
          })}
        </g>
      ) : null}
      {v === 'title_card' ? (
        <g>
          <Mark d={rectPath(rim.x, rim.y, rim.w, rim.h)} stroke={p.accent} width={6} progress={beats.hook} />
          <Mark d={rectPath(rim.x + 20, rim.y + 20, rim.w - 40, rim.h - 40)} stroke={p.accent} width={2} progress={beats.hook} />
          {[[rim.x, rim.y], [rim.x + rim.w, rim.y], [rim.x, rim.y + rim.h], [rim.x + rim.w, rim.y + rim.h]].map(([x, y], i) => (
            <g key={i} fill={p.bg} stroke={p.accent} strokeWidth={4}><path d={circlePath(x, y, 34)} /><path d={circlePath(x, y, 16)} /></g>
          ))}
        </g>
      ) : null}

      {plated ? <path d={rectPath(title.x - 30, ty - 26, title.w + 60, fit.height + 52, 14)} fill={ground} opacity={0.8 * beats.hook} /> : null}
      <SvgText text={data.headline} box={{ ...title, y: ty, h: fit.height + 4 }} family={style.fonts.heading} maxSize={fit.size} color={ink} align="center" highlight={data.highlights} highlightColor={readable(markColor(p, ground), ground, 3)} reveal={beats.title} />
      {plated ? <path d={rectPath(panel.x - 30, panel.y, panel.w + 60, panel.h, 14)} fill={ground} opacity={0.86 * beats.hook} /> : null}
      <SceneVisual data={data} box={{ x: panel.x + 24, y: panel.y + 30, w: panel.w - 48, h: panel.h - 60 - noteH }} t={beats.build} pulse={beats.emphasis} look={{ style, on: ground, sketch: 0, stroke: 6, seed }} />
      {data.callout ? <SvgText text={data.callout} box={{ x: panel.x + 24, y: panel.y + panel.h - 96, w: panel.w - 48, h: 74 }} family={style.fonts.body} maxSize={40} color={ink} align="center" valign="middle" reveal={beats.payoff} /> : null}

      {style.edge === 'film' || style.edge === 'grain' ? <Grain id="vf-film-grain" W={W} H={H} opacity={style.edge === 'film' ? 0.5 : 0.22} seed={Math.floor(frame / 2) % 24} /> : null}
      {style.edge === 'film' ? (
        <g stroke={p.ink}>
          {[0, 1, 2].map((i) => <line key={i} x1={hash(Math.floor(frame / 4), i) * W} x2={hash(Math.floor(frame / 4), i) * W + 4} y1={0} y2={H} strokeWidth={2} opacity={0.22} />)}
          <rect width={W} height={H} fill={p.ink} stroke="none" opacity={0.05 * hash(frame, 9)} />
        </g>
      ) : null}
    </svg>
  );
};
