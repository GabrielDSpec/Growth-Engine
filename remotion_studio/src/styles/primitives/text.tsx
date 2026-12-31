import React from 'react';
import { isHighlightMatch } from '../../components/SceneKit';
import type { Box } from '../types';
import { fontStack } from './fonts';
import { clamp01, easeOut } from './timing';
import { TipContext } from './WritingHand';

let ctx: CanvasRenderingContext2D | null = null;

export function measure(text: string, family: string, size: number): number {
  if (!ctx) ctx = document.createElement('canvas').getContext('2d');
  if (!ctx) return text.length * size * 0.55;
  ctx.font = `${size}px ${fontStack(family)}`;
  return ctx.measureText(text).width;
}

export interface FittedText {
  size: number;
  lines: string[][];
  lineHeight: number;
  width: number;
  height: number;
}

function wrap(words: string[], family: string, size: number, maxWidth: number): string[][] | null {
  const lines: string[][] = [[]];
  for (const word of words) {
    if (measure(word, family, size) > maxWidth) return null;
    const line = lines[lines.length - 1];
    if (line.length && measure([...line, word].join(' '), family, size) > maxWidth) lines.push([word]);
    else line.push(word);
  }
  return lines;
}

/** Maior corpo de letra em que o texto cabe na caixa, medido com a fonte real. */
export function fitText(text: string, family: string, maxWidth: number, maxHeight: number, maxSize: number, leading = 1.08): FittedText {
  const words = String(text || '').trim().split(/\s+/).filter(Boolean);
  for (let size = maxSize; ; size = Math.floor(size * 0.94)) {
    const lines = wrap(words, family, size, maxWidth);
    if ((lines && lines.length * size * leading <= maxHeight) || size <= 16) {
      const rows = lines || [words];
      return {
        size,
        lines: rows,
        lineHeight: size * leading,
        width: Math.max(0, ...rows.map((l) => measure(l.join(' '), family, size))),
        height: rows.length * size * leading,
      };
    }
  }
}

export interface SvgTextProps {
  text: string;
  box: Box;
  family: string;
  maxSize: number;
  color: string;
  align?: 'left' | 'center';
  valign?: 'top' | 'middle' | 'bottom';
  leading?: number;
  highlight?: string[];
  highlightColor?: string;
  /** Cor do marca-texto pintado atrás das palavras de destaque. */
  marker?: string;
  /** Quanto do marca-texto já foi passado: um valor só, ou por palavra. */
  markerProgress?: number | ((word: string) => number);
  /** Revela palavra a palavra de 0 a 1. */
  reveal?: number;
  stroke?: string;
  strokeWidth?: number;
}

export const SvgText: React.FC<SvgTextProps> = ({
  text, box, family, maxSize, color, align = 'left', valign = 'top', leading = 1.08, highlight, highlightColor,
  marker, markerProgress = 1, reveal = 1, stroke, strokeWidth = 0,
}) => {
  const fit = fitText(text, family, box.w, box.h, maxSize, leading);
  const y0 = box.y + (valign === 'top' ? 0 : valign === 'middle' ? (box.h - fit.height) / 2 : box.h - fit.height);
  const space = measure(' ', family, fit.size);
  // Destaques podem vir como expressão ("primeira semana"); a comparação é palavra a palavra.
  const marked = (highlight || []).flatMap((h) => h.split(/\s+/)).filter((w) => w.length > 2 || /\d/.test(w));
  const total = fit.lines.reduce((n, l) => n + l.length, 0);
  const tips = React.useContext(TipContext);
  let k = -1;
  return (
    <g fontFamily={fontStack(family)} fontSize={fit.size}>
      {fit.lines.map((words, li) => {
        const lw = measure(words.join(' '), family, fit.size);
        let x = align === 'center' ? box.x + (box.w - lw) / 2 : box.x;
        const base = y0 + li * fit.lineHeight + fit.size * 0.86;
        return words.map((word, wi) => {
          k += 1;
          const w = measure(word, family, fit.size);
          const wx = x;
          x += w + space;
          const hit = isHighlightMatch(word, marked);
          const t = easeOut(clamp01(reveal * (total + 2) - k) );
          const swipe = hit && marker ? clamp01(typeof markerProgress === 'function' ? markerProgress(word) : markerProgress) : 0;
          const writing = reveal * (total + 2) - k;
          if (tips && reveal < 1 && writing > 0 && writing <= 1) tips.push({ x: wx + w * writing, y: base - fit.size * (0.28 + 0.24 * Math.sin(writing * 19)) });
          return (
            <g key={`${li}-${wi}`} opacity={t}>
              {swipe > 0 ? (
                <path
                  d={`M${wx - fit.size * 0.1},${base - fit.size * 0.62} l${(w + fit.size * 0.2) * swipe},${-fit.size * 0.05} l${fit.size * 0.03},${fit.size * 0.78} l${-(w + fit.size * 0.2) * swipe},${fit.size * 0.05} z`}
                  fill={marker}
                />
              ) : null}
              <text
                x={wx}
                y={base + (1 - t) * fit.size * 0.25}
                fill={hit && highlightColor ? highlightColor : color}
                // Palavra sobre o marcador já tem fundo próprio: o contorno só borraria.
                stroke={swipe > 0 ? undefined : stroke}
                strokeWidth={strokeWidth}
                strokeLinejoin="round"
                paintOrder="stroke"
              >
                {word}
              </text>
            </g>
          );
        });
      })}
    </g>
  );
};

/** Número que conta até o valor final, mantendo prefixo, sufixo, sinal e casas decimais do roteiro. */
export function countUp(value: string, t: number): string {
  const match = String(value).match(/\d+(?:[.,]\d+)*/);
  if (!match || t >= 1) return String(value);
  const raw = match[0];
  const grouped = /^\d{1,3}(?:[.,]\d{3})+$/.test(raw);
  const decimals = grouped ? 0 : (raw.split(/[.,]/)[1] || '').length;
  const target = Number(grouped ? raw.replace(/[.,]/g, '') : raw.replace(',', '.'));
  if (!Number.isFinite(target)) return String(value);
  const cur = target * easeOut(t);
  const sep = raw.includes(',') ? ',' : '.';
  const shown = grouped
    ? Math.round(cur).toString().replace(/\B(?=(\d{3})+(?!\d))/g, sep)
    : cur.toFixed(decimals).replace('.', sep);
  return String(value).replace(raw, shown);
}
