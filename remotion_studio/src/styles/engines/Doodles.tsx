import React from 'react';
import type { Box, StylePalette } from '../types';
import { Mark, TipFrame, circlePath, hash, linePath, progress, rectPath } from '../primitives';

type Tone = 'ink' | 'accent' | 'accent2' | 'muted';
/** Traço numa malha de 880×620, com o visual da cena no meio (440, 280). */
type Stroke = [d: string, line?: Tone, fill?: Tone];

const ground: Stroke = ['M10,566 C180,552 300,578 440,564 S720,556 870,570', 'ink'];
const sun = (x: number, y: number): Stroke[] => [[circlePath(x, y, 38), 'accent', 'accent'], [Array.from({ length: 8 }, (_, i) => { const a = (i / 8) * Math.PI * 2; return `M${x + Math.cos(a) * 54},${y + Math.sin(a) * 54} L${x + Math.cos(a) * 76},${y + Math.sin(a) * 76}`; }).join(' '), 'accent']];
const cloud = (x: number, y: number, s = 1): Stroke => [`M${x},${y} c${-34 * s},${-4 * s} ${-30 * s},${-44 * s} ${6 * s},${-40 * s} c${8 * s},${-34 * s} ${62 * s},${-34 * s} ${68 * s},${-2 * s} c${40 * s},${-8 * s} ${46 * s},${42 * s} ${10 * s},${42 * s} Z`, 'ink'];
const tree = (x: number, y: number, s = 1): Stroke[] => [[`M${x - 7 * s},${y} L${x - 5 * s},${y - 80 * s} M${x + 9 * s},${y} L${x + 6 * s},${y - 80 * s}`, 'ink'], [circlePath(x, y - 128 * s, 50 * s, 56 * s), 'accent2', 'accent2']];
const buddy = (x: number, y: number, up = 0): Stroke[] => [[circlePath(x, y - 142, 25), 'ink'], [`M${x},${y - 116} L${x},${y - 56} L${x - 24},${y} M${x},${y - 56} L${x + 24},${y}`, 'ink'], [`M${x - 38},${y - (up ? 142 : 68)} L${x},${y - 100} L${x + 40},${y - (up ? 146 : 80)}`, 'ink']];
const coins = (x: number, y: number, n: number): Stroke[] => [[Array.from({ length: n }, (_, i) => circlePath(x, y - 12 - i * 22, 46, 14)).join(' '), 'ink'], [circlePath(x, y - 12 - (n - 1) * 22, 46, 14), 'accent', 'accent']];

/** Cenário rabiscado em volta do ícone: escolhido pelo assunto do roteiro, desenhado traço a traço. */
const SCENES: { icons: string[]; art: Stroke[] }[] = [
  { icons: ['person', 'heart', 'home'], art: [ground, ['M30,564 L30,430 L118,356 L206,430 L206,564', 'ink'], [rectPath(96, 480, 46, 84), 'accent', 'accent'], ...tree(800, 566, 1.15), ...buddy(700, 566, 1), ...sun(110, 120), cloud(700, 130)] },
  { icons: ['money', 'chart', 'rocket', 'star'], art: [ground, ...coins(90, 562, 3), ...coins(200, 562, 5), [linePath([[650, 540], [704, 470], [752, 500], [846, 372]]), 'accent'], ['M806,376 L848,370 L846,412', 'accent'], [`${rectPath(660, 548, 40, 16)} ${rectPath(724, 516, 40, 48)} ${rectPath(790, 460, 44, 104)}`, 'ink', 'accent2'], cloud(80, 160), ...sun(790, 120)] },
  { icons: ['clock', 'brain', 'idea', 'book', 'question'], art: [ground, ...buddy(100, 566), [`M44,330 c-34,-4 -30,-50 8,-46 c8,-38 74,-38 80,-2 c44,-8 50,50 10,48 Z M96,352 l0,1 M100,378 l0,1`, 'ink'], ['M88,318 L88,300 C70,286 118,274 110,298', 'accent'], [`${rectPath(704, 512, 130, 26)} ${rectPath(716, 484, 112, 26)} ${rectPath(700, 540, 140, 26)}`, 'ink', 'accent2'], ['M640,110 l22,34 M700,86 l8,40 M764,104 l-14,38', 'accent'], cloud(120, 140, 0.9)] },
  { icons: ['alert', 'fire', 'lock'], art: [ground, ['M50,566 L96,430 L142,566 Z', 'accent', 'accent'], ['M76,490 L116,490 M62,530 L130,530', 'ink'], [`${rectPath(660, 470, 190, 40)} M684,512 L684,566 M826,512 L826,566`, 'ink'], ['M690,510 L716,470 M740,510 L766,470 M790,510 L816,470', 'accent'], ['M120,150 L160,190 M100,240 L156,250 M760,150 L716,190 M786,240 L726,250', 'accent'], ...buddy(218, 566, 1)] },
  { icons: ['gear', 'tool', 'target', 'phone', 'check', 'globe'], art: [ground, [`${circlePath(100, 460, 44)} ${circlePath(100, 460, 16)}`, 'ink'], [Array.from({ length: 8 }, (_, i) => { const a = (i / 8) * Math.PI * 2; return `M${100 + Math.cos(a) * 46},${460 + Math.sin(a) * 46} L${100 + Math.cos(a) * 64},${460 + Math.sin(a) * 64}`; }).join(' '), 'ink'], ['M170,470 C250,540 300,520 330,440', 'accent'], ['M306,452 L332,436 L340,468', 'accent'], ['M560,440 C600,530 650,520 700,470', 'accent2'], ['M676,474 L704,466 L704,496', 'accent2'], [`${rectPath(720, 380, 120, 90, 12)} M752,498 L810,498 M780,470 L780,498`, 'ink'], [linePath([[740, 446], [764, 420], [784, 434], [820, 398]]), 'accent'], cloud(90, 150)] },
];

/** Rabiscos de apoio ao lado de números, gráficos e mapas: setas, estrelas e riscos de atenção. */
const ACCENTS: Stroke[] = [['M20,20 l30,34 M74,2 l10,44 M2,82 l44,8', 'accent'], ['M860,18 l-28,36 M806,0 l-8,44 M878,82 l-44,8', 'accent']];

export const Doodles: React.FC<{ icon?: string; accents?: boolean; box: Box; t: number; palette: StylePalette; ink: string; width: number; sketch: number; seed: number }> = ({ icon, accents = false, box, t, palette, ink, width, sketch, seed }) => {
  const art = accents ? ACCENTS : (SCENES.find((s) => s.icons.includes(icon || 'idea')) || SCENES[2]).art;
  const k = Math.min(box.w / 880, box.h / 620);
  const tone = (name?: Tone) => (!name ? 'none' : name === 'ink' ? ink : palette[name]);
  return (
    <TipFrame x={box.x + (box.w - 880 * k) / 2} y={box.y + (box.h - 620 * k) / 2} k={k}>
      {art.map(([d, line = 'ink', fill], i) => (
        <Mark key={i} d={d} stroke={tone(line)} fill={tone(fill)} fillStyle="hachure" width={width / k} sketch={sketch} seed={seed + i * 7 + Math.round(hash(i, seed) * 5)} progress={progress(t, i / art.length, (i + 1) / art.length)} />
      ))}
    </TipFrame>
  );
};
