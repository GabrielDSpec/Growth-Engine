import React from 'react';
import { noise2D } from '@remotion/noise';
import type { EngineProps } from '../types';
import {
  EdgeFilter, Grain, clamp01, contrast, lerp, Mark, SceneVisual, SvgText, circlePath, fitText, hash, inset, linePath, markColor, mix, readable, rectPath, sceneData, splitContent,
} from '../primitives';

/** Cinema e abstrato: atmosfera em movimento lento, cartela e o dado em destaque. */
export const CinemaEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, duration, beats, broll }) => {
  const { W, H, vertical } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const v = style.variant;
  const s = frame / fps;
  const seed = index * 5 + 1;
  const { title, stage } = splitContent(layout, 0.32);
  const panel = inset(stage, 0, 20);
  // Atmosfera colorida recebe painel opaco; cartelas já têm fundo liso para o texto.
  const plated = broll || v !== 'title_card';
  const ground = v === 'horizon' ? p.accent2 : p.bg;
  const ink = readable(p.ink, ground);
  const dark = ink === p.ink ? contrast('#FFFFFF', ground) > 4 : false;
  const fit = fitText(data.headline, style.fonts.heading, title.w, title.h - 20, vertical ? 94 : 96);
  const ty = title.y + (title.h - fit.height) / 2;
  const noteH = data.callout ? 90 : 0;
  const rim = { x: 44, y: 44, w: W - 88, h: H - 88 };

  // Câmera de cinema: avanço lento com desvio lateral; cada plano se move conforme a distância.
  const travel = clamp01(frame / Math.max(1, duration));
  const side = index % 2 ? -1 : 1;
  const plane = (depth: number) => `translate(${W / 2 + (travel - 0.5) * side * 90 * depth} ${H / 2}) scale(${1.03 + 0.08 * travel * depth}) translate(${-W / 2} ${-H / 2})`;
  // Com vídeo atrás, o véu deixa a imagem aparecer e o contorno da letra segura a leitura.
  const veil = broll ? 0.52 : 0.82;
  const halo = { stroke: ground, strokeWidth: 10 };

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      <defs>
        <EdgeFilter id="vf-soft" edge={style.edge} W={W} H={H} />
        <linearGradient id="vf-scrim" x1="0" y1="0" x2="0" y2="1">{[[0, 0], [0.14, veil], [0.86, veil], [1, 0]].map(([o, a]) => <stop key={o} offset={o} stopColor={ground} stopOpacity={a} />)}</linearGradient>
        <radialGradient id="vf-lens" cx="0.5" cy="0.46" r="0.75"><stop offset="0.5" stopColor="#000" stopOpacity={0} /><stop offset="1" stopColor="#000" stopOpacity={dark ? 0.55 : 0.16} /></radialGradient>
        <radialGradient id="vf-cloud"><stop offset="0" stopColor={p.surface} stopOpacity={0.45} /><stop offset="1" stopColor={p.surface} stopOpacity={0} /></radialGradient>
        <radialGradient id="vf-spot"><stop offset="0" stopColor={p.accent} stopOpacity={0.3} /><stop offset="1" stopColor={p.accent} stopOpacity={0} /></radialGradient>
      </defs>
      {!broll && v === 'horizon' ? (
        <g>
          <linearGradient id="vf-dusk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={p.accent2} /><stop offset="0.55" stopColor={p.muted} /><stop offset="1" stopColor={p.accent} /></linearGradient>
          <rect width={W} height={H} fill="url(#vf-dusk)" />
          <g transform={plane(0.15)}>
            <circle cx={W * 0.7} cy={H * 0.58 - s * 4} r={Math.min(W, H) * 0.42} fill="url(#vf-spot)" />
            <circle cx={W * 0.7} cy={H * 0.58 - s * 4} r={Math.min(W, H) * 0.12} fill={p.accent} />
          </g>
          {[0, 1, 2, 3, 4].map((i) => {
            const size = Math.min(W, H) * (0.16 + 0.12 * hash(i, 5));
            return <ellipse key={i} transform={plane(0.3 + i * 0.12)} cx={W * hash(i, seed) + s * (5 + i * 3) * side} cy={H * (0.06 + 0.1 * i)} rx={size * 1.9} ry={size * 0.34} fill="url(#vf-cloud)" />;
          })}
          <path transform={plane(0.8)} d={Array.from({ length: 6 }, (_, i) => { const x = W * (0.16 + 0.05 * i + 0.03 * hash(i, 2)) + s * 16; const y = H * (0.5 + 0.03 * hash(i, 7)); const f = 9 + 7 * Math.sin(s * 5 + i); return `M${x - 20},${y - f} Q${x - 8},${y - f} ${x},${y} Q${x + 8},${y - f} ${x + 20},${y - f}`; }).join(' ')} fill="none" stroke={mix(p.accent2, '#0B1620', 0.6)} strokeWidth={4} strokeLinecap="round" />
          {[0, 1, 2, 3].map((i) => (
            <path key={i} transform={plane(0.4 + i * 0.45)} fill={mix(p.accent2, '#0B1620', 0.15 + i * 0.22)} d={`${linePath(Array.from({ length: 25 }, (_, k) => [W * (k / 20 - 0.1), H * (0.62 + i * 0.1) + noise2D(`h${i}`, k * 0.22 + i * 3, seed) * H * 0.05] as [number, number]))} L${W * 1.1},${H * 1.1} L${-W * 0.1},${H * 1.1} Z`} />
          ))}
          <ellipse transform={plane(1.4)} cx={W * 0.4 + s * 8} cy={H * 0.86} rx={W * 0.8} ry={H * 0.07} fill="url(#vf-cloud)" />
        </g>
      ) : null}
      {!broll && v === 'blobs' ? (
        <g filter="url(#vf-soft)" opacity={style.edge === 'wash' ? 0.45 : 0.9}>
          {Array.from({ length: 9 }, (_, i) => {
            const depth = Math.floor(i / 3);
            const pace = 0.07 + depth * 0.05;
            return (
              <circle
                key={i} transform={plane(0.3 + depth * 0.7)} r={Math.min(W, H) * ([0.27, 0.17, 0.08][depth] + hash(i, seed) * 0.08)}
                cx={W * (0.5 + 0.6 * noise2D('bx', i * 3.1, s * pace + seed))} cy={H * (0.5 + 0.6 * noise2D('by', i * 3.1, s * pace + seed))}
                fill={mix([p.accent, p.accent2, p.muted][i % 3], p.bg, [0.35, 0.12, 0][depth])}
              />
            );
          })}
        </g>
      ) : null}
      {!broll && v === 'glass' ? (
        <g stroke={p.bg} strokeWidth={14} transform={`${plane(0.5)} rotate(${s * 0.8 * side} ${W / 2} ${H * 0.45})`}>
          {Array.from({ length: 7 }, (_, r) => Array.from({ length: 16 }, (_, i) => {
            const step = Math.max(W, H) * 0.15;
            const at = (a: number, d: number) => `${W / 2 + Math.cos((a / 16) * Math.PI * 2) * d},${H * 0.45 + Math.sin((a / 16) * Math.PI * 2) * d}`;
            const glow = 0.45 + 0.35 * Math.abs(Math.sin(s * 0.7 + hash(i, r) * 6));
            return <path key={`${r}-${i}`} d={`M${at(i, r * step)} L${at(i + 1, r * step)} L${at(i + 1, (r + 1) * step)} L${at(i, (r + 1) * step)} Z`} fill={[p.accent, p.accent2, p.muted][(i + r * 2) % 3]} fillOpacity={glow} />;
          }))}
        </g>
      ) : null}
      {!broll && v === 'flow' ? (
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
            return <path key={i} transform={plane(0.3 + (i % 3) * 0.7)} strokeWidth={2.5 + (i % 3) * 2} d={linePath(pts)} stroke={[p.accent, p.accent2, p.muted][i % 3]} opacity={0.55} />;
          })}
        </g>
      ) : null}
      {v === 'title_card' ? (
        <g>
          <ellipse cx={W * lerp(0.3, 0.7, side > 0 ? travel : 1 - travel)} cy={H * 0.42} rx={W * 0.7} ry={H * 0.42} fill="url(#vf-spot)" opacity={0.7} />
          <Mark d={rectPath(rim.x, rim.y, rim.w, rim.h)} stroke={p.accent} width={6} progress={beats.hook} />
          <Mark d={rectPath(rim.x + 20, rim.y + 20, rim.w - 40, rim.h - 40)} stroke={p.accent} width={2} progress={beats.hook} />
          {[[rim.x, rim.y], [rim.x + rim.w, rim.y], [rim.x, rim.y + rim.h], [rim.x + rim.w, rim.y + rim.h]].map(([x, y], i) => (
            <g key={i} fill={p.bg} stroke={p.accent} strokeWidth={4}><path d={circlePath(x, y, 34)} /><path d={circlePath(x, y, 16)} /></g>
          ))}
        </g>
      ) : null}

      <g transform={plane(2)}>
        {Array.from({ length: 16 }, (_, i) => {
          const far = hash(i, 11);
          return <circle key={i} cx={W * hash(i, seed + 20) + Math.sin(s * 0.5 + i) * 18} cy={(((H * hash(i, seed + 30) - s * (10 + 26 * far)) % H) + H) % H} r={2 + 7 * far * far} fill={v === 'horizon' ? p.surface : p.accent} opacity={0.14 + 0.3 * (1 - far)} />;
        })}
      </g>
      <rect width={W} height={H} fill="url(#vf-lens)" />

      {plated && vertical ? <rect x={0} y={title.y - 90} width={W} height={layout.caption.y + layout.caption.h - title.y + 240} fill="url(#vf-scrim)" opacity={beats.hook} /> : null}
      {plated && !vertical ? <rect x={0} y={0} width={W} height={H + 120} fill="url(#vf-scrim)" opacity={beats.hook} /> : null}
      <SvgText text={data.headline} box={{ ...title, y: ty, h: fit.height + 4 }} family={style.fonts.heading} maxSize={fit.size} color={ink} align="center" highlight={data.highlights} highlightColor={readable(markColor(p, ground), ground, 3)} reveal={beats.title} {...halo} />
      <SceneVisual data={data} box={{ x: panel.x + 24, y: panel.y + 30, w: panel.w - 48, h: panel.h - 60 - noteH }} t={beats.build} pulse={beats.emphasis} look={{ style, on: ground, sketch: 0, stroke: 6, seed }} />
      {data.callout ? <SvgText text={data.callout} box={{ x: panel.x + 24, y: panel.y + panel.h - 96, w: panel.w - 48, h: 74 }} family={style.fonts.body} maxSize={40} color={ink} align="center" valign="middle" reveal={beats.payoff} {...halo} /> : null}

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
