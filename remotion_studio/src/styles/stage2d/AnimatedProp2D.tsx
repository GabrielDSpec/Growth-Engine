import React from 'react';
import { SvgText, hash, iconPath, mix, rectPath } from '../primitives';
import { DEFAULT_PORTAL, handle2D, HANDLE_ANGLE, LEAF_ANGLE } from '../stage/door';
import type { PropMotion } from '../stage/propMotion';
import type { DoorPortal } from '../../types';
import { BOOK_COVERS, Book2D } from './Creature2D';
import { Ink, usePen } from './Ink';
import { LottieMark, lottieForKind } from './LottieMark';

/** `[x, y, largura, altura, cor, raio]` em frações do objeto: x a partir do centro, y a partir do chão. */
type Slab2D = [x: number, y: number, w: number, h: number, color: string, r?: number];

const WOOD = '#A8713E';
const DARK = '#7A4B28';
const INK = '#23262E';

/** Corpo fixo de cada objeto; o que se mexe (fone, chuvisco, carretel, chama) vem por cima. */
const RECIPES: Record<string, Slab2D[]> = {
  payphone: [[-0.05, 0, 0.1, 0.6, '#8B95A3'], [-0.3, 0, 0.6, 0.04, '#4A505C'], [-0.5, 0.44, 1, 0.5, '#2B86D9', 0.06], [-0.42, 0.47, 0.84, 0.4, '#CFE9FA', 0.03], [-0.14, 0.5, 0.46, 0.32, '#C9D0D8', 0.03], [-0.06, 0.72, 0.3, 0.06, '#6BF0A2'],
    [-0.05, 0.62, 0.07, 0.05, INK], [0.06, 0.62, 0.07, 0.05, INK], [0.17, 0.62, 0.07, 0.05, INK], [-0.05, 0.55, 0.07, 0.05, INK], [0.06, 0.55, 0.07, 0.05, INK], [0.17, 0.55, 0.07, 0.05, INK], [-0.53, 0.88, 1.06, 0.12, '#1F6FB8', 0.04], [-0.36, 0.92, 0.72, 0.05, '#EAF8FF', 0.02]],
  vhs_tape: [[-0.5, 0, 1, 1, INK, 0.08], [-0.42, 0.62, 0.84, 0.28, '#F4EBD0', 0.03], [-0.34, 0.14, 0.68, 0.38, '#0F1014', 0.1]],
  tv: [[-0.5, 0, 1, 0.82, '#6B4A30', 0.08], [-0.44, 0.1, 0.68, 0.62, '#9CC4FF', 0.14], [0.31, 0.52, 0.12, 0.13, '#D9CDB4', 0.5], [0.31, 0.3, 0.12, 0.13, '#D9CDB4', 0.5], [-0.16, 0.82, 0.03, 0.18, '#8B95A3'], [0.08, 0.82, 0.03, 0.18, '#8B95A3']],
  tape_player: [[-0.5, 0, 1, 0.9, '#33363F', 0.1], [-0.28, 0.4, 0.56, 0.4, '#C9D0D8', 0.06], [-0.42, 0.12, 0.14, 0.16, '#D8362E'], [-0.2, 0.12, 0.14, 0.16, '#C9D0D8'], [0.02, 0.12, 0.14, 0.16, '#C9D0D8'], [0.24, 0.12, 0.14, 0.16, '#C9D0D8']],
  radio: [[-0.5, 0, 1, 0.9, '#8A4F2A', 0.16], [-0.42, 0.14, 0.5, 0.62, '#E3CFA0', 0.06], [0.14, 0.52, 0.28, 0.2, '#FFC873'], [0.18, 0.16, 0.2, 0.24, '#2B221C', 0.5]],
  flashlight: [[-0.5, 0.25, 0.64, 0.5, INK, 0.06], [0.14, 0, 0.3, 1, '#D9A928', 0.06], [0.44, 0.08, 0.06, 0.84, '#FFF6D0']],
  chair: [[-0.46, 0, 0.1, 1, DARK], [0.36, 0, 0.1, 0.46, DARK], [-0.5, 0.4, 1, 0.1, WOOD, 0.03], [-0.4, 0.62, 0.72, 0.1, WOOD], [-0.4, 0.84, 0.72, 0.12, WOOD], [0.26, 0.5, 0.08, 0.48, DARK]],
  table: [[-0.44, 0, 0.09, 0.92, DARK], [0.35, 0, 0.09, 0.92, DARK], [-0.5, 0.9, 1, 0.1, WOOD, 0.03]],
  suitcase: [[-0.16, 0.86, 0.32, 0.14, DARK, 0.05], [-0.5, 0, 1, 0.9, '#8A4B2C', 0.1], [-0.34, 0, 0.1, 0.9, '#5B2F1B'], [0.24, 0, 0.1, 0.9, '#5B2F1B'], [-0.35, 0.64, 0.12, 0.12, '#E9C24A'], [0.23, 0.64, 0.12, 0.12, '#E9C24A']],
  letter: [[-0.5, 0, 1, 1, '#F4EBD0', 0.05], [-0.09, 0.36, 0.18, 0.26, '#B3322C', 0.5]],
  photo: [[-0.5, 0, 1, 1, '#6B4527', 0.04], [-0.38, 0.1, 0.76, 0.8, '#D9CBAA'], [-0.14, 0.5, 0.28, 0.24, '#5A5048', 0.5], [-0.24, 0.12, 0.48, 0.34, '#5A5048', 0.16]],
  lamp: [[-0.36, 0, 0.72, 0.04, '#3A3E48', 0.02], [-0.05, 0, 0.1, 0.8, '#8B95A3'], [-0.44, 0.76, 0.88, 0.24, '#FFE2A8', 0.08]],
  mirror: [[-0.5, 0, 1, 1, DARK, 0.4], [-0.4, 0.05, 0.8, 0.9, '#B9D8E6', 0.36]],
  bed: [[-0.5, 0, 0.06, 1, DARK, 0.02], [-0.5, 0.16, 1, 0.24, DARK], [-0.46, 0.4, 0.94, 0.16, '#F1ECE4', 0.04], [-0.42, 0.5, 0.24, 0.16, '#FFFFFF', 0.06], [-0.12, 0.4, 0.6, 0.2, '#4E6FB0', 0.04]],
  crate: [[-0.5, 0, 1, 1, WOOD, 0.03], [-0.5, 0, 1, 0.13, DARK], [-0.5, 0.87, 1, 0.13, DARK], [-0.05, 0.13, 0.1, 0.74, DARK]],
  clock: [[-0.5, 0, 1, 1, DARK, 0.5]],
  fire: [[-0.5, 0, 1, 0.12, DARK, 0.06], [-0.34, 0.08, 0.68, 0.12, WOOD, 0.06]],
  comment_card: [[-0.5, 0, 1, 1, '#FFFFFF', 0.1], [-0.42, 0.72, 0.14, 0.18, '#2B86D9', 0.5]],
  test_tube: [[-0.34, 0, 0.68, 0.9, '#D6F0FA', 0.34], [-0.34, 0, 0.68, 0.48, '#3FD07A', 0.34], [-0.5, 0.86, 1, 0.06, '#9FC3D6'], [-0.3, 0.9, 0.6, 0.1, '#B0793F', 0.06]],
  lab_notebook: [[-0.5, 0, 1, 1, '#B3322C', 0.05], [-0.45, 0.07, 0.43, 0.86, '#FBF6E6'], [0.02, 0.07, 0.43, 0.86, '#FBF6E6'],
    [-0.4, 0.74, 0.33, 0.045, '#3B4E7A'], [-0.4, 0.58, 0.33, 0.045, '#3B4E7A'], [-0.4, 0.42, 0.33, 0.045, '#3B4E7A'], [-0.4, 0.26, 0.22, 0.045, '#3B4E7A'],
    [0.07, 0.74, 0.33, 0.045, '#3B4E7A'], [0.07, 0.58, 0.33, 0.045, '#3B4E7A'], [0.07, 0.42, 0.22, 0.045, '#3B4E7A'], [0.12, 0.14, 0.34, 0.09, '#2B86D9', 0.04]],
};

/** Coisas de mão com desenho próprio: na mão saem com forma, não como ícone numa bolinha. Medidas em unidades do ator. */
const HELD: Record<string, [w: number, h: number]> = {
  test_tube: [10, 28], lab_notebook: [26, 20], letter: [20, 14], photo: [15, 18], flashlight: [24, 10],
  vhs_tape: [22, 13], radio: [22, 20], tape_player: [22, 14], book: [20, 18], diary: [20, 18],
};

export const heldShape = (kind: string): boolean => kind in HELD;

export const HeldProp2D: React.FC<{ kind: string }> = ({ kind }) => {
  const { skin } = usePen();
  const [w, h] = HELD[kind];
  // Livro, caderno e diário: o objeto em perspectiva, seguro pelo terço de baixo.
  if (kind in BOOK_COVERS) return <g transform={`translate(0 ${-h * 0.6})`}><Book2D kind={kind} line={skin.line} w={w * 0.9} /></g>;
  // Desenhado em dobro e reduzido: o contorno fica fino na escala do boneco. A mão pega a um terço da altura.
  return <g transform={`translate(0 ${h * 0.34}) scale(0.5)`}><Slabs list={RECIPES[kind]} w={w * 2} h={h * 2} seed={71} /></g>;
};

const Slabs: React.FC<{ list: Slab2D[]; w: number; h: number; seed: number }> = ({ list, w, h, seed }) => (
  <>{list.map(([x, y, sw, sh, color, r = 0], i) => <Ink key={i} d={rectPath(x * w, -(y + sh) * h, sw * w, sh * h, Math.min(r * w, (sw * w) / 2, (sh * h) / 2))} fill={color} seed={seed + i} width={Math.max(2, Math.min(5, h * 0.02))} />)}</>
);

/** Objetos que só aparecem dentro do portal. */
const INSIDE: Record<string, Slab2D[]> = {
  control_panel: [[-0.5, 0, 1, 0.82, '#3A4252', 0.04], [-0.55, 0.82, 1.1, 0.18, '#525C70', 0.04], [-0.34, 0.87, 0.14, 0.08, '#FF5A4F'], [-0.07, 0.87, 0.14, 0.08, '#FFD24A'], [0.2, 0.87, 0.14, 0.08, '#59F2A0']],
  key: [[-0.3, 0, 0.6, 0.66, DARK, 0.04], [-0.3, 0.74, 0.22, 0.22, '#FFD24A', 0.5], [-0.12, 0.83, 0.42, 0.06, '#FFD24A'], [0.18, 0.76, 0.06, 0.08, '#FFD24A']],
};

/** O lugar do outro lado, recortado no vão da porta: parede, piso em perspectiva, um foco de luz e um objeto. */
const Portal2D: React.FC<{ w: number; h: number; portal?: DoorPortal; seed: number }> = ({ w, h, portal, seed }) => {
  const p = portal || DEFAULT_PORTAL;
  const [x, top, wide, tall] = [-0.38 * w, -0.94 * h, 0.76 * w, 0.94 * h];
  const [bx, by] = [wide * 0.2, -h * 0.3];
  const clip = `vf-portal-${seed}`;
  const kind = p.preview_prop || 'lamp';
  const list = INSIDE[kind] || RECIPES[kind] || RECIPES.crate;
  const [pw, ph] = [w * 0.36, h * (kind === 'lamp' ? 0.52 : 0.28)];
  const edge = mix(p.floor_color, '#000000', 0.45);
  return (
    <g>
      <clipPath id={clip}><rect x={x} y={top} width={wide} height={tall} /></clipPath>
      <g clipPath={`url(#${clip})`}>
        <rect x={x} y={top} width={wide} height={tall} fill={mix(p.wall_color, '#000000', 0.34)} />
        <rect x={x + bx} y={top + h * 0.1} width={wide - bx * 2} height={tall + by - h * 0.1} fill={p.wall_color} />
        <path d={`M${x},0 L${x + bx},${by} H${x + wide - bx} L${x + wide},0 Z`} fill={p.floor_color} />
        <path d={`M${x},0 L${x + bx},${by} V${top + h * 0.1} L${x},${top} M${x + wide},0 L${x + wide - bx},${by} V${top + h * 0.1} L${x + wide},${top} M${x + bx},${by} H${x + wide - bx} M${-w * 0.12},0 L${-w * 0.07},${by} M${w * 0.12},0 L${w * 0.07},${by}`} fill="none" stroke={edge} strokeWidth={2.5} />
        <rect x={w * 0.02} y={-h * 0.74} width={w * 0.14} height={h * 0.17} fill={p.light_color} />
        <circle cx={w * 0.09} cy={-h * 0.65} r={w * 0.3} fill={p.light_color} opacity={0.2} />
        <g transform={`translate(${w * 0.08} ${by * 0.55})`}><Slabs list={list} w={pw} h={ph} seed={seed + 90} /></g>
      </g>
    </g>
  );
};

const Door2D: React.FC<{ w: number; h: number; open: number; handle: number; portal?: DoorPortal; open3?: boolean; seed: number }> = ({ w, h, open, handle, portal, open3, seed }) => {
  // A folha gira para dentro: a largura encolhe e o lado solto, mais longe, fica menor.
  const angle = open * LEAF_ANGLE;
  const leaf = 0.76 * w * Math.cos(angle);
  const shrink = Math.sin(angle) * h * 0.07;
  const left = -w * 0.38;
  const point = (kx: number, ky: number) => `${left + leaf * kx},${-h * 0.94 * ky + shrink * kx * (ky * 2 - 1)}`;
  const quad = (x0: number, y0: number, x1: number, y1: number) => `M${point(x0, y0)} L${point(x1, y0)} L${point(x1, y1)} L${point(x0, y1)} Z`;
  const [gripX, gripY] = handle2D(w, h, open);
  const bar = w * 0.17;
  return (
    <>
      <Slabs list={[[-0.5, 0, 1, 1, '#5B3A24', 0.02]]} w={w} h={h} seed={3} />
      {open3 ? <Portal2D w={w} h={h} portal={portal} seed={seed} /> : <rect x={-w * 0.38} y={-h * 0.94} width={w * 0.76} height={h * 0.94} fill="#05060A" />}
      {/* Luz que vaza pela soleira para o chão da frente. */}
      {open3 && open > 0.08 ? <path d={`M${-w * 0.38},0 H${w * 0.38} L${w * 0.85},${h * 0.2} H${-w * 0.85} Z`} fill={(portal || DEFAULT_PORTAL).light_color} opacity={0.34 * open} /> : null}
      <Ink d={quad(0, 0, 1, 1)} fill="#9A6436" seed={7} width={4} />
      <Ink d={quad(0.18, 0.56, 0.82, 0.9)} fill="#7A4B28" seed={8} width={3} />
      <Ink d={quad(0.18, 0.12, 0.82, 0.44)} fill="#7A4B28" seed={9} width={3} />
      {/* Espelho e alavanca: a ponta desce em torno do pino. */}
      <g transform={`translate(${gripX + bar * 0.6 * Math.cos(angle)} ${gripY})`}>
        <rect x={-w * 0.035} y={-h * 0.045} width={w * 0.07} height={h * 0.09} rx={w * 0.02} fill="#C9D0D8" stroke={INK} strokeWidth={2} />
        <g transform={`rotate(${(-handle * HANDLE_ANGLE * 180) / Math.PI})`}>
          <path d={`M0,0 H${-bar}`} stroke={INK} strokeWidth={h * 0.028} strokeLinecap="round" />
          <path d={`M0,0 H${-bar}`} stroke="#E9EEF4" strokeWidth={h * 0.016} strokeLinecap="round" />
        </g>
        <circle r={h * 0.012} fill="#8B95A3" />
      </g>
    </>
  );
};

const Reel: React.FC<{ x: number; y: number; r: number; spin: number }> = ({ x, y, r, spin }) => (
  <g transform={`translate(${x} ${y}) rotate(${spin})`}>
    <circle r={r} fill="#E8E8EE" stroke={INK} strokeWidth={Math.max(1.5, r * 0.18)} />
    {[0, 120, 240].map((turn) => <path key={turn} d={`M0,0 L0,${-r * 0.85}`} transform={`rotate(${turn})`} stroke={INK} strokeWidth={Math.max(1.5, r * 0.22)} />)}
  </g>
);

interface Parts {
  w: number;
  h: number;
  sec: number;
  motion: PropMotion;
}

/** Peças móveis desenhadas sobre o corpo. */
const MOVING: Record<string, React.FC<Parts>> = {
  payphone: ({ w, h, sec, motion }) => {
    const jump = motion.ringing ? Math.sin(sec * 58) * h * 0.012 : 0;
    return (
      <g transform={`translate(${jump} ${-Math.abs(jump)}) rotate(${motion.ringing ? Math.sin(sec * 47) * 6 : 0} ${-w * 0.28} ${-h * 0.67})`}>
        <Slabs list={[[-0.34, 0.55, 0.11, 0.24, INK, 0.05]]} w={w} h={h} seed={61} />
        <path d={`M${-w * 0.29},${-h * 0.55} q${-w * 0.02},${h * 0.09} ${w * 0.16},${h * 0.04}`} fill="none" stroke={INK} strokeWidth={4} />
      </g>
    );
  },
  tv: ({ w, h, sec, motion }) => {
    const take = motion.still ? 0 : Math.floor(sec * 15);
    return (
      <g>
        {Array.from({ length: 14 }, (_, i) => (
          <rect key={i} x={-w * 0.42 + hash(take, i) * w * 0.5} y={-h * (0.68 - hash(i, take + 1) * 0.54)} width={w * (0.04 + hash(i, take) * 0.12)} height={Math.max(2, h * 0.022)} fill={hash(take + i, 4) > 0.5 ? '#FFFFFF' : '#39506E'} opacity={0.75} />
        ))}
        <rect x={-w * 0.42} y={-h * 0.7} width={w * 0.64} height={h * 0.58} fill="#E6F1FF" opacity={0.12 * motion.light} />
      </g>
    );
  },
  lamp: ({ w, h, motion }) => (
    <path d={`M${-w * 0.44},${-h * 0.76} L${-w * 1.05},0 H${w * 1.05} L${w * 0.44},${-h * 0.76} Z`} fill="#FFD890" opacity={0.17 * motion.light} />
  ),
  vhs_tape: ({ w, h, motion }) => <>{[-1, 1].map((s) => <Reel key={s} x={s * w * 0.17} y={-h * 0.33} r={Math.min(w * 0.11, h * 0.16)} spin={motion.spin} />)}</>,
  tape_player: ({ w, h, motion }) => <>{[-1, 1].map((s) => <Reel key={s} x={s * w * 0.13} y={-h * 0.6} r={Math.min(w * 0.1, h * 0.15)} spin={motion.spin} />)}</>,
};

/** Onde a animação Lottie entra: `[tamanho, x, y]`. Chama, mostrador e balão fazem parte do objeto; o resto fica ao lado. */
function lottiePlace(kind: string, w: number, h: number, side: number): [number, number, number] {
  if (kind === 'fire') return [Math.max(w, h) * 1.25, 0, -h * 0.66];
  if (kind === 'clock') return [Math.min(w, h) * 1.28, 0, -h * 0.5];
  if (kind === 'comment_card') return [Math.min(w, h) * 0.8, 0, -h * 0.34];
  const size = Math.max(120, w * 0.6);
  return [size, side * (w * 0.5 + size * 0.4), -h * 0.88];
}

/**
 * Objeto do roteiro no palco 2D: corpo no traço do estilo, peças móveis, ondas e a animação Lottie do tipo.
 * Desenha com a base em (0, 0); quem chama posiciona.
 */
export const AnimatedProp2D: React.FC<{ kind: string; w: number; h: number; sec: number; motion: PropMotion; side: number; glow?: string; seed: number; label?: string; font: string; portal?: DoorPortal; through?: boolean; sprite?: string | null }> = ({ kind, w, h, sec, motion, side, glow, seed, label, font, portal, through, sprite }) => {
  const { skin } = usePen();
  const known = RECIPES[kind];
  // O texto do balão toma o lugar dos pontinhos e da animação, que passariam por cima dele.
  const written = kind === 'comment_card' && Boolean(label);
  const Moving = written ? undefined : MOVING[kind];
  const lottie = written || motion.still || (kind === 'payphone' && !motion.ringing) ? undefined : lottieForKind(kind);
  const [size, lottieX, lottieY] = lottiePlace(kind, w, h, side);
  const icon = Math.min(w, h) * 0.6;
  const slide = (1 - motion.enter) * w * 1.6;
  return (
    <g transform={`translate(${motion.dx * w + slide} ${-motion.dy * h}) rotate(${motion.tilt}) scale(${motion.scale})`} opacity={Math.min(1, motion.enter * 2)}>
      {glow ? <circle cx={0} cy={-h * 0.72} r={Math.max(w, h * 0.4) * 0.8} fill={glow} opacity={Math.max(0, 0.17 * motion.light)} /> : null}
      {motion.waves.map((t, i) => <circle key={i} cx={0} cy={-h * 0.72} r={w * (0.5 + t * 0.85)} fill="none" stroke={glow || skin.line} strokeWidth={7 * (1 - t) + 1} opacity={(1 - t) * 0.9} />)}
      {kind === 'door' ? <Door2D w={w} h={h} open={motion.open} handle={motion.handle} portal={portal} open3={Boolean(through)} seed={seed} /> : sprite ? <image href={sprite} x={-w / 2} y={-h} width={w} height={h} preserveAspectRatio="xMidYMax meet" /> : known ? <Slabs list={known} w={w} h={h} seed={seed} /> : (
        <>
          <Slabs list={[[-0.5, 0, 1, 1, mix(skin.paper, WOOD, 0.35), 0.08]]} w={w} h={h} seed={seed} />
          <g transform={`translate(${-icon / 2} ${-h / 2 - icon / 2}) scale(${icon / 100})`} fill="none" strokeLinecap="round" strokeLinejoin="round"><path d={iconPath(kind)} stroke={INK} strokeWidth={7} /></g>
        </>
      )}
      {written ? (
        <>
          <path d={`M${-w * 0.22},${-h * 0.81} h${w * 0.4}`} stroke="#B8C0CC" strokeWidth={h * 0.06} strokeLinecap="round" />
          <SvgText text={label as string} box={{ x: -w * 0.44, y: -h * 0.66, w: w * 0.88, h: h * 0.6 }} family={font} maxSize={h * 0.2} color={INK} align="center" valign="middle" />
        </>
      ) : null}
      {Moving ? <Moving w={w} h={h} sec={sec} motion={motion} /> : null}
      {lottie ? <LottieMark id={lottie} x={lottieX} y={lottieY} size={size} sec={sec} /> : null}
    </g>
  );
};
