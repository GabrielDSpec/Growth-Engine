import React from 'react';
import type { CaptionCue } from '../../types';
import type { StageLayout, StyleDefinition } from '../types';
import { contrast, readable } from './color';
import { fontStack } from './fonts';
import { rectPath } from './Mark';
import { fitText, measure } from './text';

const CHUNK = 6;

/** Trecho curto da legenda no quadro atual, com a palavra falada; divide falas longas em blocos legíveis. */
export function activeCaption(captions: CaptionCue[], frame: number): { words: string[]; active: number } | null {
  const cue = captions.find((c) => frame >= c.start_frame && frame <= c.end_frame);
  if (!cue) return null;
  const words = cue.words?.length ? cue.words.map((w) => w.word) : cue.text.split(/\s+/).filter(Boolean);
  if (!words.length) return null;
  let active = 0;
  if (cue.words?.length) {
    cue.words.forEach((w, i) => {
      if (frame >= w.start_frame) active = i;
    });
  } else {
    const t = (frame - cue.start_frame) / Math.max(1, cue.end_frame - cue.start_frame + 1);
    active = Math.min(words.length - 1, Math.floor(t * words.length));
  }
  // Blocos de tamanho parecido evitam que sobre uma palavra sozinha no fim da fala.
  const size = Math.ceil(words.length / Math.ceil(words.length / CHUNK));
  const start = Math.floor(active / size) * size;
  return { words: words.slice(start, start + size), active: active - start };
}

export const StyleCaptions: React.FC<{ captions: CaptionCue[]; frame: number; style: StyleDefinition; layout: StageLayout }> = ({
  captions, frame, style, layout,
}) => {
  const cur = activeCaption(captions, frame);
  if (!cur) return null;
  const { palette: p, caption: mode, fonts } = style;
  const box = layout.caption;
  const family = mode === 'outline' ? fonts.heading : fonts.body;
  const upper = mode === 'label' || mode === 'outline';
  const words = cur.words.map((w) => (upper ? w.toUpperCase() : w));
  const boxed = mode === 'label' || mode === 'dialog' || mode === 'mono' || mode === 'hand';
  const fit = fitText(words.join(' '), family, box.w - 80, box.h - 40, layout.vertical ? 62 : 54, 1.16);
  const plate = mode === 'dialog' || mode === 'mono' ? p.surface : mode === 'hand' ? p.bg : p.ink;
  const ground = boxed ? plate : p.bg;
  const base = mode === 'outline' ? '#FFFFFF' : readable(mode === 'label' ? p.surface : p.ink, ground);
  const hotBase = mode === 'outline' ? '#141414' : ground;
  const hot = [p.accent, p.accent2].find((c) => contrast(c, hotBase) >= 4 && contrast(c, base) >= 1.15) || base;
  const w = fit.width + 64;
  const h = fit.height + 32;
  const cx = box.x + box.w / 2;
  const y = box.y + (box.h - h) / 2;
  const space = measure(' ', family, fit.size);
  let k = -1;
  return (
    <svg width={layout.W} height={layout.H} viewBox={`0 0 ${layout.W} ${layout.H}`} style={{ position: 'absolute', inset: 0 }}>
      {boxed ? <path d={rectPath(cx - w / 2, y, w, h, mode === 'hand' ? 18 : 2)} fill={plate} opacity={mode === 'hand' ? 0.88 : 0.96} stroke={mode === 'dialog' || mode === 'mono' ? p.accent : 'none'} strokeWidth={mode === 'dialog' ? 8 : 2} /> : null}
      <g fontFamily={fontStack(family)} fontSize={fit.size}>
        {fit.lines.map((line, li) => {
          let x = cx - measure(line.join(' '), family, fit.size) / 2;
          return line.map((word, wi) => {
            k += 1;
            const at = x;
            x += measure(word, family, fit.size) + space;
            const on = k === cur.active;
            return (
              <text
                key={`${li}-${wi}`} x={at} y={y + 16 + li * fit.lineHeight + fit.size * 0.92} fill={on ? hot : base}
                opacity={mode === 'minimal' && !on ? 0.5 : 1}
                {...(mode === 'outline' || !boxed
                  ? { stroke: mode === 'outline' ? '#141414' : contrast(p.bg, base) >= 4.5 ? p.bg : readable(p.bg, base), strokeWidth: fit.size * (mode === 'outline' ? 0.24 : 0.16), strokeLinejoin: 'round' as const, paintOrder: 'stroke' }
                  : {})}
              >
                {word}
              </text>
            );
          });
        })}
      </g>
    </svg>
  );
};
