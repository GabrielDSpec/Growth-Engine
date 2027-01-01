import React from 'react';
import { mix } from '../primitives';
import type { Wear } from '../stage/appearance';
import { COAT_EDGE, COAT_WHITE, type Creature } from '../stage/creature';
import type { Pt } from './pose';

const INK = '#17131A';

/** Mesmas partes do 3D, em traço: cabeça desenhada na escala de raio 13. `shift` acompanha o olhar. */
export const CreatureHead2D: React.FC<{ creature: Creature; wear: Wear; r: number; line: string; shift: number; shut: boolean; blink: boolean; lookX: number; mouthOpen: number; flat?: boolean }> = ({ creature: c, wear, r, line, shift, shut, blink, lookX, mouthOpen, flat }) => {
  const ink = { stroke: line, strokeWidth: 1.7 };
  const fur = flat ? line : c.fur;
  const pale = flat ? line : c.muzzle;
  const nose = flat ? line : mix(c.fur, INK, 0.8);
  const bot = c.head === 'angular_bot';
  const glasses = Boolean(wear.face.glasses);

  const ears = [-1, 1].map((s) => {
    if (c.ears === 'round_side') return <g key={s}><circle cx={s * 13.6} cy={-1} r={5.6} fill={fur} {...ink} /><circle cx={s * 14.2} cy={-1} r={3} fill={pale} /></g>;
    if (c.ears === 'round_top') return <g key={s}><circle cx={s * 9.6} cy={-11} r={5} fill={fur} {...ink} /><circle cx={s * 9.6} cy={-11} r={2.4} fill={pale} /></g>;
    if (c.ears === 'pointed') return <g key={s}><path d={`M${s * 3},-11 L${s * 13},-23 L${s * 12.5},-4 Z`} fill={fur} {...ink} /><path d={`M${s * 6.5},-11.5 L${s * 11.4},-18 L${s * 11},-8.5 Z`} fill={flat ? line : mix(c.muzzle, '#E27A8A', 0.45)} /></g>;
    if (c.ears === 'long_upright') return <g key={s} transform={`translate(${s * 5.5},-10) rotate(${s * 10})`}><ellipse cy={-11} rx={4.4} ry={13} fill={fur} {...ink} /><ellipse cy={-11} rx={2} ry={9.5} fill={flat ? line : '#E8A0A8'} /></g>;
    if (c.ears === 'antennae') return <g key={s}><path d={`M${s * 6},-12 L${s * 11},-22`} stroke={line} strokeWidth={1.8} /><circle cx={s * 11.4} cy={-23} r={3} fill={flat ? line : '#FF5A4E'} {...ink} /><rect x={s * 13 - 2} y={-4} width={4} height={8} fill={flat ? line : mix(c.fur, INK, 0.35)} {...ink} /></g>;
    return null;
  });

  const eyeY = c.head === 'primate' ? -2.2 : -3;
  const eyes = glasses ? (
    <g transform={`translate(${shift},${eyeY})`} stroke="#0E0E14" strokeWidth={1.6} fill="#0E0E14">
      {[-1, 1].map((s) => <rect key={s} x={s * 5.2 - 4.4} y={-3.2} width={8.8} height={6.6} rx={2} />)}
      <path d="M-1.2,-0.6 L1.2,-0.6 M-9.4,-0.8 L-12.4,-2 M9.4,-0.8 L12.4,-2" fill="none" />
      <path d="M-7.6,-1.4 L-5.4,-1.4 M2.8,-1.4 L5,-1.4" stroke="#8FA6C8" strokeWidth={1.1} fill="none" />
    </g>
  ) : shut || blink ? (
    <path transform={`translate(${shift},${eyeY})`} d="M-8,-0.8 Q-5,2.4 -2,-0.8 M2,-0.8 Q5,2.4 8,-0.8" stroke={INK} strokeWidth={2} fill="none" />
  ) : (
    <g transform={`translate(${shift + lookX},${eyeY})`} fill={INK}>
      {[-1, 1].map((s) => <g key={s}><ellipse cx={s * 5} cy={0} rx={1.9} ry={2.2} /><circle cx={s * 5 + 0.7} cy={-0.8} r={0.6} fill="#FFFFFF" /></g>)}
    </g>
  );

  const brows = wear.elder && !bot ? <path transform={`translate(${shift},${eyeY - 4.6})`} d="M-8,0.6 L-2.4,-0.8 M2.4,-0.8 L8,0.6" stroke={flat ? line : '#F0F0F3'} strokeWidth={2} fill="none" /> : null;
  const bandage = wear.bandage ? (
    <g transform="translate(0,-8.2) rotate(9)">
      <rect x={-13} y={-2.4} width={26} height={4.8} rx={2} fill="#F4F1E8" {...ink} strokeWidth={1.2} />
      <path d="M4,0 L9,0 M6.5,-2 L6.5,2" stroke="#C8322B" strokeWidth={1.6} fill="none" />
    </g>
  ) : null;

  if (bot) {
    return (
      <g transform={`scale(${r / 13})`}>
        {ears}
        <rect x={-13} y={-12.5} width={26} height={25} rx={4} fill={fur} {...ink} strokeWidth={2.2} />
        <rect x={-10.5 + shift * 0.5} y={-7.5} width={21} height={10} rx={2.5} fill="#152033" {...ink} />
        <g transform={`translate(${shift},-2.5)`} fill={flat ? line : c.muzzle} stroke="none">
          {[-1, 1].map((s) => (shut || blink ? <rect key={s} x={s * 5 - 2.8} y={-0.4} width={5.6} height={1.4} /> : <rect key={s} x={s * 5 - 2} y={-2} width={4} height={4} />))}
        </g>
        <path transform={`translate(${shift},7.4)`} d={mouthOpen > 0.08 ? `M-5,0 L5,0 L5,${1 + mouthOpen * 3.5} L-5,${1 + mouthOpen * 3.5} Z` : 'M-6,0 L6,0 M-3,-1.6 L-3,1.6 M0,-1.6 L0,1.6 M3,-1.6 L3,1.6'} stroke={line} strokeWidth={1.2} fill={INK} />
        {glasses ? eyes : null}
        {bandage}
      </g>
    );
  }

  const long = c.snout === 'long_snout';
  const nx = shift * (long ? 1.9 : 1.2);
  return (
    <g transform={`scale(${r / 13})`}>
      {ears}
      <circle r={13} fill={fur} {...ink} strokeWidth={2.2} />
      {c.head === 'primate' ? <path transform={`translate(${shift * 0.8},0)`} d="M0,-5 C2,-9.5 10.5,-8.5 10,-1.5 C13,5 7,12 0,12 C-7,12 -13,5 -10,-1.5 C-10.5,-8.5 -2,-9.5 0,-5 Z" fill={pale} /> : null}
      {c.snout === 'muzzle' ? <ellipse cx={nx} cy={5.6} rx={7.6} ry={5.6} fill={pale} stroke={flat ? 'none' : mix(c.muzzle, INK, 0.35)} strokeWidth={1} /> : null}
      {c.snout === 'short_snout' ? <ellipse cx={nx} cy={5} rx={6.8} ry={5.2} fill={pale} {...ink} strokeWidth={1.2} /> : null}
      {long ? <path d={`M${shift - 12},1 Q${shift - 5},2 ${nx - 3.4},10.5 Q${nx},14.5 ${nx + 3.4},10.5 Q${shift + 5},2 ${shift + 12},1 Q${shift + 10},11 ${shift},11.5 Q${shift - 10},11 ${shift - 12},1 Z`} fill={pale} {...ink} strokeWidth={1.2} /> : null}
      {eyes}
      {brows}
      {c.snout !== 'none' ? <ellipse cx={nx} cy={long ? 11 : 3} rx={2.8} ry={2} fill={nose} /> : null}
      {c.snout !== 'none' ? (mouthOpen > 0.08
        ? <path d={`M${nx - 3.4},${long ? 13.5 : 7} Q${nx},${(long ? 13.5 : 7) + mouthOpen * 6} ${nx + 3.4},${long ? 13.5 : 7} Z`} fill="#5B1A22" stroke={nose} strokeWidth={1} />
        : <path d={long ? `M${nx - 2.6},14.4 Q${nx},15.4 ${nx + 2.6},14.4` : `M${nx},4.6 L${nx},6.8 M${nx - 3.4},6.6 Q${nx},9.4 ${nx + 3.4},6.6`} stroke={nose} strokeWidth={1.1} fill="none" />
      ) : null}
      {bandage}
    </g>
  );
};

/** Cauda saindo do quadril para o lado de trás de quem olha. */
export const CreatureTail2D: React.FC<{ creature: Creature; hip: Pt; side: number; line: string; flat?: boolean }> = ({ creature: c, hip, side, line, flat }) => {
  const fur = flat ? line : c.fur;
  const shape: Record<string, { d: string; width: number }> = {
    long_curled: { d: 'M2,-1 C14,12 31,10 31,-6 C31,-19 16,-20 17,-10 C18,-4 25,-6 23,-10', width: 3.6 },
    cat_long: { d: 'M2,0 C16,8 27,0 23,-13 C20,-22 24,-28 29,-28', width: 3.6 },
  };
  const open = shape[c.tail];
  const at = `translate(${hip[0]},${hip[1]}) scale(${side},1)`;
  if (open) {
    return (
      <g transform={at}>
        <path d={open.d} stroke={line} strokeWidth={open.width + 2.4} />
        <path d={open.d} stroke={fur} strokeWidth={open.width} />
      </g>
    );
  }
  if (c.tail === 'bushy') {
    return (
      <g transform={at}>
        <path d="M3,1 C14,14 34,8 33,-20 C24,-14 10,-14 3,-3 Z" fill={fur} stroke={line} strokeWidth={1.7} />
        <path d="M33,-20 C28,-17 24,-15 22,-11 L26,-10 L26,-6 L32,-7 C33,-11 34,-15 33,-20 Z" fill={flat ? line : c.muzzle} stroke={line} strokeWidth={1.2} />
      </g>
    );
  }
  if (c.tail === 'short_round') return <g transform={at}><circle cx={11} cy={1} r={5.4} fill={flat ? line : mix(c.fur, c.muzzle, 0.35)} stroke={line} strokeWidth={1.7} /></g>;
  return null;
};

/** Jaleco aberto até o meio da coxa: duas abas brancas contornadas, com a camisa aparecendo no meio. */
export const LabCoat2D: React.FC<{ hip: Pt; neck: Pt; w: number }> = ({ hip, neck, w }) => {
  const at = (t: number): [number, number] => [neck[0] + (hip[0] - neck[0]) * t, neck[1] + (hip[1] - neck[1]) * t];
  const [tx, ty] = at(0.08);
  const [mx, my] = at(0.55);
  return (
    <g stroke={COAT_EDGE} strokeWidth={1.5}>
      {[-1, 1].map((s) => (
        <g key={s}>
          <path d={`M${tx + s * 2.4},${ty - 1} L${tx + s * (w + 1.6)},${ty + 2.4} L${hip[0] + s * (w + 2.6)},${hip[1] + 13} L${hip[0] + s * 1.6},${hip[1] + 13.6} L${mx + s * 2.2},${my} Z`} fill={COAT_WHITE} />
          <path d={`M${tx + s * 2.4},${ty - 1} L${tx + s * 6.4},${ty + 3.4} L${mx + s * 2.2},${my}`} fill={COAT_WHITE} strokeWidth={1.1} />
          <path d={`M${hip[0] + s * 4},${hip[1] + 4} l${s * 4},0`} strokeWidth={1.1} />
        </g>
      ))}
      {[0.66, 0.82, 0.98].map((t) => <circle key={t} cx={at(t)[0] + 3.6} cy={at(t)[1]} r={0.9} fill={COAT_EDGE} stroke="none" />)}
    </g>
  );
};

export const Apron2D: React.FC<{ hip: Pt; neck: Pt; w: number; line: string }> = ({ hip, neck, w, line }) => {
  const y = neck[1] + (hip[1] - neck[1]) * 0.3;
  return <path d={`M${hip[0] - w * 0.4},${y} L${hip[0] + w * 0.4},${y} L${hip[0] + w * 0.75},${hip[1] + 12} L${hip[0] - w * 0.75},${hip[1] + 12} Z`} fill="#C4512F" stroke={line} strokeWidth={1.4} />;
};

/** Bengala branca da mão até o chão, ponta vermelha. */
export const Cane2D: React.FC<{ hand: Pt; side: number; line: string }> = ({ hand, side, line }) => {
  const tip: Pt = [hand[0] + side * 13, 0];
  const red: Pt = [hand[0] + (tip[0] - hand[0]) * 0.8, hand[1] * 0.2];
  return (
    <g>
      <path d={`M${hand} L${tip}`} stroke={line} strokeWidth={4} />
      <path d={`M${hand} L${red}`} stroke="#FFFFFF" strokeWidth={2.2} />
      <path d={`M${red} L${tip}`} stroke="#D8362E" strokeWidth={2.2} />
    </g>
  );
};

/** Plano corporal sem rig: um marcador explícito no lugar do boneco, nunca uma pessoa. */
export const Unsupported2D: React.FC<{ line: string }> = ({ line }) => (
  <g>
    <rect x={-17} y={-58} width={34} height={56} rx={4} fill="#E5E7EB" stroke={line} strokeWidth={2} strokeDasharray="5 3" />
    <path d="M-8,-40 Q-8,-49 0,-49 Q8,-49 8,-41 Q8,-36 0,-32 L0,-25" stroke={line} strokeWidth={3.4} fill="none" />
    <circle cx={0} cy={-15} r={2.4} fill={line} />
  </g>
);
