import React from 'react';
import type { Box, EngineProps } from '../types';
import {
  Mark, SvgText, clamp01, cueFrames, easeInOut, easeOut, fitText, iconPath, lerp, mix, numberFont, popOut, progress, rectPath, type SceneData,
} from '../primitives';

interface Node {
  label: string;
  note: string;
  icon?: string;
  big?: boolean;
}

const STEP = 210;
const PILL_H = 124;

/** Nós do diagrama na ordem da fala: o dado principal, os destaques e o fechamento. */
export function mindNodes(data: SceneData): Node[] {
  const notes: Node[] = data.points.map((pt) => ({ label: pt.label, note: `${pt.value.toLocaleString('pt-BR')}${pt.unit && !/^[%°x]/i.test(pt.unit) ? ' ' : ''}${pt.unit || ''}` }));
  const lead: Node[] = data.metric ? [{ label: data.metric.value, note: '', big: true }, { label: data.metric.label, note: '' }] : notes.length ? [] : [{ label: '', note: '', icon: data.icon }];
  const middle: Node[] = notes.length ? notes : data.highlights.slice(0, 4).map((label) => ({ label, note: '' }));
  return [...lead, ...middle, ...(data.callout ? [{ label: data.callout, note: '' }] : [])].filter((n) => n.label || n.icon).slice(0, 6);
}

/**
 * Diagrama percorrido pela câmera: cada nó entra quando a fala chega nele, a linha corre até ele
 * e, no fim, o plano abre e mostra o conjunto. Fica recortado abaixo da manchete, dentro da área segura.
 */
export const MindMap: React.FC<Pick<EngineProps, 'style' | 'frame' | 'fps' | 'duration' | 'words'> & { nodes: Node[]; box: Box; ink: string; W: number }> = ({ nodes, box, ink, W, style, frame, fps, duration, words }) => {
  const p = style.palette;
  const n = nodes.length;
  const at = cueFrames(words, nodes.map((node) => node.label), duration, fps, 0.55, 0.58);
  const heading = numberFont(style.fonts.heading);
  const line = mix(p.bg, ink, 0.62);

  // Posições em zigue-zague em torno de x = 0; o nó da vez fica no centro da janela.
  const spots = nodes.map((node, i) => ({ x: n === 1 ? 0 : (i % 2 ? 1 : -1) * 80, y: i * STEP + (nodes[0].icon || nodes[0].big ? (i ? 60 : 0) : 0), h: node.icon ? 250 : node.big ? 210 : PILL_H }));
  const top = spots[0].y - spots[0].h / 2;
  const bottom = spots[n - 1].y + spots[n - 1].h / 2;
  const wide = 760;
  const near = Math.min(1.1, box.w / 780);
  const all = Math.min(1.1, box.w / wide, (box.h - 110) / (bottom - top));

  let x = spots[0].x * 0.6;
  let y = spots[0].y;
  spots.forEach((s, i) => {
    if (!i) return;
    const k = easeInOut(progress(frame, at[i] - 0.25 * fps, at[i] + 0.35 * fps));
    x = lerp(x, s.x * 0.6, k);
    y = lerp(y, s.y, k);
  });
  const leave = Math.max(at[n - 1] + 0.6 * fps, duration * 0.6);
  const open = easeInOut(progress(frame, leave, leave + 0.6 * fps));
  // Deriva lenta: a câmera nunca para de respirar entre um nó e outro.
  const drift = Math.sin(frame / fps / 1.7) * 6;
  const zoom = lerp(n === 1 ? 1.1 : near, all, open) * (1 + 0.012 * Math.sin(frame / fps / 2.3));
  const cx = lerp(x + drift, 0, open);
  const cy = lerp(y, (top + bottom) / 2, open);
  const m = { x: box.x + box.w / 2, y: box.y + box.h / 2 };
  const last = at.reduce((best, a, i) => (frame >= a - 0.1 * fps ? i : best), 0);

  return (
    <g>
      <defs>
        <linearGradient id="vf-mind-fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#000" /><stop offset="0.07" stopColor="#fff" /><stop offset="0.93" stopColor="#fff" /><stop offset="1" stopColor="#000" /></linearGradient>
        <mask id="vf-mind" maskUnits="userSpaceOnUse" x={0} y={box.y} width={W} height={box.h}><rect x={0} y={box.y} width={W} height={box.h} fill="url(#vf-mind-fade)" /></mask>
      </defs>
      <g mask="url(#vf-mind)">
        <g transform={`translate(${m.x} ${m.y}) scale(${zoom}) translate(${-cx} ${-cy})`}>
          {spots.slice(1).map((s, i) => {
            const a = spots[i];
            const [y0, y1] = [a.y + a.h / 2, s.y - s.h / 2];
            const k = easeOut(progress(frame, at[i + 1] - 0.4 * fps, at[i + 1] + 0.1 * fps));
            return (
              <g key={i}>
                <Mark d={`M${a.x},${y0} C${a.x},${y0 + (y1 - y0) * 0.6} ${s.x},${y1 - (y1 - y0) * 0.6} ${s.x},${y1}`} stroke={line} width={5} progress={k} />
                <circle cx={s.x} cy={y1} r={9 * popOut(progress(k, 0.85, 1))} fill={ink} />
              </g>
            );
          })}
          {nodes.map((node, i) => {
            const s = spots[i];
            const k = easeOut(progress(frame, at[i] - 0.15 * fps, at[i] + 0.4 * fps));
            if (k <= 0) return null;
            const hot = i === last ? 1 - open * (i === n - 1 ? 0 : 1) : 0;
            const seen = i === last ? 1 : lerp(0.5, 1, open);
            if (node.icon) {
              return (
                <g key={i} opacity={seen} transform={`translate(${s.x} ${s.y}) scale(${2.1 * (0.85 + 0.15 * k)}) translate(-50 -50)`}>
                  <circle cx={50} cy={50} r={57} fill="none" stroke={line} strokeWidth={1.6} strokeDasharray="3 5" transform={`rotate(${frame / fps * 8} 50 50)`} />
                  <Mark d={iconPath(node.icon)} stroke={ink} width={3.4} progress={progress(frame, at[i] - 0.15 * fps, at[i] + 0.8 * fps)} />
                </g>
              );
            }
            if (node.big) {
              return <g key={i} opacity={seen * k}><SvgText text={node.label} box={{ x: s.x - 330, y: s.y - 100, w: 660, h: 200 }} family={heading} maxSize={210} color={ink} align="center" valign="middle" leading={1} /></g>;
            }
            const noteW = node.note ? fitText(node.note, heading, 260, 60, 50).width + 50 : 0;
            const fit = fitText(node.label, style.fonts.body, 450 - noteW, PILL_H - 28, 48);
            const w = Math.max(280, fit.width + noteW + 110);
            const fill = mix(p.bg, ink, hot > 0.5 ? 1 : 0.07);
            const color = hot > 0.5 ? p.bg : ink;
            return (
              <g key={i} opacity={seen}>
                <Mark d={rectPath(s.x - w / 2, s.y - PILL_H / 2, w, PILL_H, PILL_H / 2)} stroke={ink} fill={fill} width={3.5} progress={k} />
                <g opacity={clamp01(k * 4 - 3)}>
                  <SvgText text={node.label} box={{ x: s.x - w / 2 + 55, y: s.y - PILL_H / 2 + 14, w: w - 110 - noteW + 2, h: PILL_H - 28 }} family={style.fonts.body} maxSize={fit.size} color={color} valign="middle" align={noteW ? 'left' : 'center'} />
                  {node.note ? <text x={s.x + w / 2 - 55} y={s.y + 17} textAnchor="end" fontSize={50} fontFamily={`'VF ${heading}'`} fill={color}>{node.note}</text> : null}
                </g>
              </g>
            );
          })}
        </g>
      </g>
    </g>
  );
};
