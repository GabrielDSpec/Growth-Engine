import React from 'react';
import { clamp01, hash, linePath, mix, rectPath } from '../primitives';
import { Ink, usePen } from './Ink';
import type { Skin } from './skins';
import { Layer, type WorldProps } from './worldLayer';

/** Tom da noite de cada cenário. A mistura com a paleta mantém o estilo reconhecível e o traço escuro legível. */
const TONES: Record<string, { wall: string; back: string; floor: string }> = {
  nocturnal_alley: { wall: '#6E6A94', back: '#4A5488', floor: '#7A7C98' },
  retro_bedroom: { wall: '#9A917E', back: '#9A917E', floor: '#9C7454' },
  dim_corridor: { wall: '#7F9484', back: '#6E8578', floor: '#93A08C' },
};
const LAMP = '#FFC56E';
const polygonPath = (points: [number, number][]) => `${linePath(points)} Z`;

export const isPack2D = (id: string) => id in TONES;
export const packTones = (id: string, skin: Skin) => {
  const t = TONES[id];
  return { wall: mix(t.wall, skin.near, 0.18), back: mix(t.back, skin.sky, 0.14), floor: mix(t.floor, skin.ground, 0.18) };
};

/** Mancha de luz macia; o `id` precisa ser único no quadro. */
const Glow: React.FC<{ id: string; x: number; y: number; rx: number; ry: number; color: string; k: number }> = ({ id, x, y, rx, ry, color, k }) => (
  <>
    <radialGradient id={id}><stop offset="0" stopColor={color} stopOpacity={k} /><stop offset="1" stopColor={color} stopOpacity={0} /></radialGradient>
    <ellipse cx={x} cy={y} rx={rx} ry={ry} fill={`url(#${id})`} />
  </>
);

const Alley: React.FC<WorldProps> = ({ layout, ground, cam, sec }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const k = layout.vertical ? 1 : 0.85;
  const { wall, back, floor } = packTones('nocturnal_alley', skin);
  const base = ground - 40;
  const house = (x: number, w: number, h: number, seed: number, tone: string) => {
    const cols = Math.max(2, Math.round(w / (130 * k)));
    const panes = Array.from({ length: cols * 5 }, (_, i) => ({ lit: hash(i, seed) > 0.62, d: rectPath(x + (w * ((i % cols) + 0.24)) / cols, base - h + (50 + Math.floor(i / cols) * 170) * k, (w / cols) * 0.52, 96 * k) }));
    const some = (lit: boolean) => panes.filter((p) => p.lit === lit).map((p) => p.d).join(' ');
    return (
      <g>
        <Ink d={rectPath(x, base - h, w, h + 30)} fill={tone} seed={seed} still />
        <path d={some(true)} fill="#FFD27A" stroke={skin.line} strokeWidth={skin.stroke * 0.6} />
        <path d={some(false)} fill={mix(tone, '#10142C', 0.6)} stroke={skin.line} strokeWidth={skin.stroke * 0.6} />
      </g>
    );
  };
  const blink = hash(Math.floor(sec * 12), 7) > 0.93 ? 0.5 : 1;
  const left = W * 0.1;
  const right = W * 0.9;
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={back} />
      <Layer cam={cam} sec={sec} depth={0.35}>{[0, 1, 2, 3].map((i) => <g key={i}>{house(W * (-0.35 + i * 0.44), W * 0.42, (820 + hash(i, 2) * 260) * k, i + 11, mix(wall, back, 0.62))}</g>)}</Layer>
      <Layer cam={cam} sec={sec} depth={0.75}>
        {house(-W * 0.5, W * 0.66, 1500 * k, 21, mix(wall, '#A4553F', 0.4))}
        {house(W * 0.86, W * 0.66, 1500 * k, 22, wall)}
        <path d={Array.from({ length: 26 }, (_, i) => { const x = W * 0.16 + i * W * 0.028; return `M${x},${base - 330 * k} l${W * 0.028},${330 * k} M${x + W * 0.028},${base - 330 * k} l${-W * 0.028},${330 * k}`; }).join(' ')} stroke={mix(skin.line, back, 0.45)} strokeWidth={3} fill="none" />
        <Ink d={linePath([[W * 0.16, base - 330 * k], [W * 0.89, base - 330 * k]])} width={8} seed={23} still />
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <rect x={-W} y={base} width={W * 3} height={H} fill={floor} />
        <Ink d={linePath([[-W, base], [W * 2, base]])} seed={24} still />
        {[0.2, 0.62, 1.05].map((x, i) => <ellipse key={x} cx={W * x} cy={ground + (26 + i * 13) * k} rx={(120 + i * 22) * k} ry={13 * k} fill={mix(floor, i === 2 ? '#3FD8F0' : LAMP, 0.45)} opacity={0.8} />)}
        <path d={`M${left + 30 * k},${ground - 770 * k} L${left + 90 * k},${ground - 770 * k} L${left + 330 * k},${ground} L${left - 210 * k},${ground} Z`} fill={LAMP} opacity={0.2} />
        <Ink d={`M${left - 40 * k},${ground - 20} V${ground - 780 * k} h${90 * k}`} width={14 * k} seed={25} still />
        <path d={rectPath(left + 24 * k, ground - 784 * k, 74 * k, 18 * k, 6)} fill="#FFE9B8" stroke={skin.line} strokeWidth={4} />
        <Ink d={rectPath(left - 190 * k, ground - 210 * k, 240 * k, 180 * k, 6)} fill="#4F8763" seed={26} still />
        <Ink d={polygonPath([[left - 202 * k, ground - 210 * k], [left - 180 * k, ground - 244 * k], [left + 40 * k, ground - 244 * k], [left + 62 * k, ground - 210 * k]])} fill="#3D5D4C" seed={27} still />
        <Ink d={rectPath(right - 20 * k, ground - 470 * k, 200 * k, 450 * k, 8)} fill="#4C78AE" seed={28} still />
        <rect x={right + 6 * k} y={ground - 452 * k} width={150 * k} height={48 * k} rx={6} fill="#7DEBFF" opacity={blink} />
        <Ink d={rectPath(right + 26 * k, ground - 340 * k, 92 * k, 150 * k, 8)} fill="#C5CCD4" seed={29} still />
        <Ink d={`M${right + 44 * k},${ground - 318 * k} v${88 * k} q${-34 * k},${60 * k} ${8 * k},${70 * k}`} width={12 * k} seed={30} still />
        <Glow id="vf-phone" x={right + 70 * k} y={ground - 420 * k} rx={270 * k} ry={250 * k} color="#4FE3FF" k={0.36 * blink} />
      </Layer>
    </>
  );
};

const Bedroom: React.FC<WorldProps> = ({ layout, ground, cam, sec }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const k = layout.vertical ? 1 : 0.85;
  const { wall, floor } = packTones('retro_bedroom', skin);
  const base = ground - 50;
  const flick = 0.75 + 0.25 * hash(Math.floor(sec * 12), 3);
  const wood = '#9A6238';
  const [wx, wy, ww, wh] = [W * 0.66, base - 640 * k, 290 * k, 330 * k];
  const tv = W * 0.5;
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={wall} />
      <Layer cam={cam} sec={sec} depth={0.75}>
        <path d={Array.from({ length: 34 }, (_, i) => rectPath((i - 11) * 96 * k, -H * 0.4, 44 * k, H * 0.4 + base)).join(' ')} fill="#FFFFFF" opacity={0.07} />
        <Ink d={rectPath(W * 0.05, base - 560 * k, 250 * k, 570 * k)} fill={wood} seed={31} still />
        <path d={`${rectPath(W * 0.05 + 36 * k, base - 520 * k, 178 * k, 200 * k)} ${rectPath(W * 0.05 + 36 * k, base - 280 * k, 178 * k, 220 * k)}`} fill="none" stroke={mix(wood, '#000000', 0.4)} strokeWidth={5} />
        <circle cx={W * 0.05 + 226 * k} cy={base - 270 * k} r={10 * k} fill="#E5BE5A" stroke={skin.line} strokeWidth={3} />
        <Ink d={rectPath(wx, wy, ww, wh)} fill="#1C2A5A" seed={32} still />
        <circle cx={wx + ww * 0.74} cy={wy + wh * 0.62} r={24 * k} fill="#F4EFCF" />
        <path d={rectPath(wx + 20 * k, wy + wh * 0.62, 62 * k, wh * 0.38) + rectPath(wx + 104 * k, wy + wh * 0.5, 70 * k, wh * 0.5)} fill="#0E1636" />
        <Ink d={linePath([[wx + ww / 2, wy], [wx + ww / 2, wy + wh]])} seed={33} still />
        {Array.from({ length: 6 }, (_, i) => <rect key={i} x={wx - 8} y={wy + i * 25 * k} width={ww + 16} height={16 * k} fill="#E2D8BC" stroke={skin.line} strokeWidth={2.5} />)}
        <Ink d={rectPath(tv - 90 * k, base - 760 * k, 180 * k, 230 * k)} fill="#3B3A78" seed={34} still />
        <circle cx={tv} cy={base - 670 * k} r={46 * k} fill="#F0B44A" />
        <Ink d={rectPath(tv - 220 * k, base - 130 * k, 440 * k, 134 * k)} fill={wood} seed={35} still />
        <Ink d={rectPath(tv - 150 * k, base - 372 * k, 300 * k, 240 * k, 18)} fill="#5B564E" seed={36} still />
        <Ink d={`M${tv - 10 * k},${base - 372 * k} l${-70 * k},${-110 * k} M${tv + 10 * k},${base - 372 * k} l${70 * k},${-110 * k}`} width={5} seed={37} still />
        <rect x={tv - 128 * k} y={base - 350 * k} width={206 * k} height={196 * k} rx={24 * k} fill="#CDE8FF" opacity={flick} />
        <Glow id="vf-tv" x={tv} y={base - 250 * k} rx={430 * k} ry={350 * k} color="#9CCBFF" k={0.42 * flick} />
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <rect x={-W} y={base} width={W * 3} height={H} fill={floor} />
        <Ink d={linePath([[-W, base], [W * 2, base]])} seed={38} still />
        <rect x={-W} y={base - 22} width={W * 3} height={22} fill={mix(wall, '#FFFFFF', 0.35)} />
        <ellipse cx={W * 0.5} cy={ground + 12} rx={W * 0.38} ry={38} fill="#A8434A" />
        <ellipse cx={W * 0.5} cy={ground + 12} rx={W * 0.32} ry={29} fill="none" stroke="#E2B669" strokeWidth={6} />
        <Ink d={rectPath(W * 0.93, ground - 170 * k, 520 * k, 150 * k, 20)} fill="#B53F48" seed={39} still />
        <Ink d={rectPath(W * 0.95, ground - 214 * k, 170 * k, 70 * k, 24)} fill="#EFE3C8" seed={40} still />
        <Ink d={rectPath(-160 * k, ground - 270 * k, 250 * k, 26 * k)} fill={wood} seed={41} still />
        <Ink d={linePath([[64 * k, ground - 244 * k], [64 * k, ground - 20]])} width={14} seed={42} still />
        <Ink d={`M${20 * k},${ground - 272 * k} v${-90 * k} l${44 * k},${-50 * k}`} width={9} seed={43} still />
        <Ink d={polygonPath([[44 * k, ground - 440 * k], [100 * k, ground - 408 * k], [104 * k, ground - 352 * k], [22 * k, ground - 398 * k]])} fill="#4F9A74" seed={44} still />
        <Glow id="vf-desk" x={60 * k} y={ground - 330 * k} rx={260 * k} ry={230 * k} color={LAMP} k={0.55} />
      </Layer>
    </>
  );
};

/** Corredor em perspectiva de um ponto: tudo é uma fração `t` entre a boca do corredor e a porta do fundo. */
const Corridor: React.FC<WorldProps> = ({ layout, ground, cam, sec }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const { wall, back, floor } = packTones('dim_corridor', skin);
  const k = layout.vertical ? 1 : 0.85;
  const [cx, cy] = [W * 0.5, ground - 330 * k];
  const near = { x: Math.max(W * 0.72, 700 * k), up: 1150 * k, down: 560 * k };
  const far = { x: 170 * k, up: 190 * k, down: 270 * k };
  const at = (side: number, v: number, t: number): [number, number] => {
    const s = t * t * (3 - 2 * t) * 0.5 + t * 0.5;
    return [cx + side * (near.x + (far.x - near.x) * s), cy + (v < 0 ? v * (near.up + (far.up - near.up) * s) : v * (near.down + (far.down - near.down) * s))];
  };
  const flick = hash(Math.floor(sec * 1.3), 5) > 0.72 && hash(Math.floor(sec * 12), 9) > 0.45 ? 0.45 : 1;
  const door = (side: number, a: number, b: number, seed: number) => <Ink d={polygonPath([at(side, 1, a), at(side, -0.32, a), at(side, -0.32, b), at(side, 1, b)])} fill={mix('#5E7C86', wall, 0.25)} seed={seed} still />;
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={wall} />
      <Layer cam={cam} sec={sec} depth={0.8}>
        <path d={polygonPath([at(-1, -1, 0), at(1, -1, 0), at(1, -1, 1), at(-1, -1, 1)])} fill={mix(wall, '#10201A', 0.3)} />
        <path d={polygonPath([at(-1, 0.42, 0), at(-1, 1, 0), at(-1, 1, 1), at(-1, 0.42, 1)])} fill={mix(wall, '#2F5B49', 0.45)} />
        <path d={polygonPath([at(1, 0.42, 0), at(1, 1, 0), at(1, 1, 1), at(1, 0.42, 1)])} fill={mix(wall, '#2F5B49', 0.45)} />
        <path d={`${polygonPath([at(-1, 1, 0), at(1, 1, 0), at(1, 1, 1), at(-1, 1, 1)])}`} fill={floor} />
        <path d={[...[-0.6, -0.2, 0.2, 0.6].map((s) => linePath([at(s, 1, 0), at(s, 1, 1)])), ...[0.2, 0.42, 0.6, 0.75, 0.88].map((t) => linePath([at(-1, 1, t), at(1, 1, t)]))].join(' ')} stroke={mix(floor, '#20332A', 0.45)} strokeWidth={4} fill="none" />
        <Ink d={polygonPath([at(-1, -1, 1), at(1, -1, 1), at(1, 1, 1), at(-1, 1, 1)])} fill={back} seed={51} still />
        <Ink d={[[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([s, v]) => linePath([at(s, v, 0), at(s, v, 1)])).join(' ')} seed={52} still />
        <Ink d={rectPath(cx - 104 * k, cy - 70 * k, 208 * k, 340 * k)} fill="#56707A" seed={53} still />
        <Ink d={linePath([[cx, cy - 70 * k], [cx, cy + 270 * k]])} seed={54} still />
        <rect x={cx - 62 * k} y={cy - 142 * k} width={124 * k} height={42 * k} rx={5} fill="#3BE07E" stroke={skin.line} strokeWidth={4} />
        <path d={`M${cx - 30 * k},${cy - 121 * k} h${56 * k} m${-18 * k},${-13 * k} l${18 * k},${13 * k} l${-18 * k},${13 * k}`} stroke="#F4FFF6" strokeWidth={7} fill="none" />
        {door(-1, 0.26, 0.5, 55)}{door(-1, 0.7, 0.85, 56)}{door(1, 0.36, 0.58, 57)}{door(1, 0.74, 0.88, 58)}
        <Ink d={linePath([at(-0.86, -1, 0), at(-0.86, -1, 1)])} width={16} seed={59} still />
        <Ink d={linePath([at(0.84, -1, 0), at(0.84, -1, 1)])} width={12} seed={60} still />
        <path d={linePath([at(0.84, -1, 0), at(0.84, -1, 1)])} stroke="#B4493A" strokeWidth={7} fill="none" />
        {[[0.1, 0.34], [0.52, 0.68], [0.8, 0.9]].map(([a, b], i) => (
          <path key={a} d={polygonPath([at(-0.13, -0.97, a), at(0.13, -0.97, a), at(0.13, -0.97, b), at(-0.13, -0.97, b)])} fill="#F3FFE2" stroke={skin.line} strokeWidth={4} opacity={i ? 1 : 0.55 + 0.45 * flick} />
        ))}
        <Glow id="vf-tube" x={cx} y={cy - 380 * k} rx={W * 0.6} ry={420 * k} color="#EFFFD8" k={0.36 * flick} />
        <Glow id="vf-exit" x={cx} y={cy - 110 * k} rx={230 * k} ry={190 * k} color="#4CF08F" k={clamp01(0.34)} />
      </Layer>
    </>
  );
};

export const PACK_WORLDS_2D: Record<string, React.FC<WorldProps>> = { nocturnal_alley: Alley, retro_bedroom: Bedroom, dim_corridor: Corridor };
