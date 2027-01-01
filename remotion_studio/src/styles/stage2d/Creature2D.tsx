import React from 'react';
import { mix } from '../primitives';
import type { Wear } from '../stage/appearance';
import { BODY_SPOTS, BODY_STRIPES, COAT_EDGE, COAT_WHITE, type Creature } from '../stage/creature';
import { mouthOffset, mouthScale, type QuadPose, type QuadShape } from '../stage/quadruped';
import { quadSkeleton } from '../stage3d/skeleton3d';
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

  const earFur = !flat && (c.ear || (c.patched ? c.patternColor : '')) || fur;
  const tinted = Boolean(c.ear) || c.patched;
  const ears = [-1, 1].map((s) => {
    if (c.ears === 'round_side') return <g key={s}><circle cx={s * 13.6} cy={-1} r={5.6} fill={earFur} {...ink} /><circle cx={s * 14.2} cy={-1} r={3} fill={tinted ? earFur : pale} /></g>;
    if (c.ears === 'round_top') return <g key={s}><circle cx={s * 9.6} cy={-11} r={5} fill={earFur} {...ink} /><circle cx={s * 9.6} cy={-11} r={2.4} fill={tinted ? earFur : pale} /></g>;
    if (c.ears === 'pointed') return <g key={s}><path d={`M${s * 3},-11 L${s * 13},-23 L${s * 12.5},-4 Z`} fill={earFur} {...ink} /><path d={`M${s * 6.5},-11.5 L${s * 11.4},-18 L${s * 11},-8.5 Z`} fill={flat ? line : mix(c.muzzle, '#E27A8A', 0.45)} /></g>;
    if (c.ears === 'long_upright') return <g key={s} transform={`translate(${s * 5.5},-10) rotate(${s * 10})`}><ellipse cy={-11} rx={4.4} ry={13} fill={fur} {...ink} /><ellipse cy={-11} rx={2} ry={9.5} fill={flat ? line : '#E8A0A8'} /></g>;
    if (c.ears === 'floppy') return <path key={s} d={`M${s * 7},-11 C${s * 18},-14 ${s * 21},2 ${s * 16},10 C${s * 12},12 ${s * 10},2 ${s * 9},-5 Z`} fill={flat ? line : mix(c.fur, INK, 0.28)} {...ink} />;
    if (c.ears === 'large_flat') return <g key={s}><path d={`M${s * 8},-10 C${s * 24},-22 ${s * 32},-2 ${s * 24},11 C${s * 18},19 ${s * 10},10 ${s * 9},4 Z`} fill={fur} {...ink} /><path d={`M${s * 13},-7 C${s * 22},-13 ${s * 26},0 ${s * 21},8 C${s * 17},11 ${s * 13},6 ${s * 13},-7 Z`} fill={pale} /></g>;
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
  const broad = c.snout === 'broad';
  const nx = shift * (long ? 1.9 : 1.2);
  return (
    <g transform={`scale(${r / 13})`}>
      {c.mane === 'ruff' ? <path d={Array.from({ length: 14 }, (_, i) => { const a = (i / 14) * Math.PI * 2; const b = ((i + 0.5) / 14) * Math.PI * 2; return `${i ? 'L' : 'M'}${Math.cos(a) * 20},${Math.sin(a) * 20 + 1} L${Math.cos(b) * 16.5},${Math.sin(b) * 16.5 + 1}`; }).join(' ') + ' Z'} fill={flat ? line : mix(c.fur, INK, 0.35)} {...ink} /> : null}
      {c.horns ? [-1, 1].map((s) => <path key={s} d={`M${s * 5},-11 Q${s * 14},-14 ${s * 14},-23 Q${s * 9},-18 ${s * 2.5},-12.5 Z`} fill={flat ? line : '#EFE3C4'} {...ink} />) : null}
      {ears}
      <circle r={13} fill={fur} {...ink} strokeWidth={2.2} />
      {c.pattern === 'spotted' && !flat ? <path data-pattern="spot" d="M-12.6,-3 C-13,-9 -7,-12.6 -2.5,-11 C-3,-6 0,-3 -2,1 C-6,4 -11.5,2 -12.6,-3 Z" fill={c.patternColor} /> : null}
      {c.patched && !flat ? <path d="M12.6,-3 C13,-9 7,-12.6 2.5,-11 C3,-6 0,-3 2,1 C6,4 11.5,2 12.6,-3 Z" fill={c.patternColor} /> : null}
      {!flat && (c.faceMarkings === 'eye_patches' || c.faceMarkings === 'bandit_mask') ? [-1, 1].map((s) => (
        <g key={s} transform={`translate(${shift},${eyeY})`}>
          {c.faceMarkings === 'eye_patches'
            ? <ellipse cx={s * 5.4} cy={0.6} rx={4} ry={5.2} transform={`rotate(${s * -30} ${s * 5.4} 0.6)`} fill={c.patternColor} />
            : <path d={`M${s * 0.6},-1.6 Q${s * 6},-6.4 ${s * 12.2},-2.4 Q${s * 11},4.6 ${s * 5},3.8 Q${s * 1.6},3 ${s * 0.6},-1.6 Z`} fill={c.patternColor} />}
          <circle cx={s * 5} cy={0} r={2.9} fill="#F4F2EC" />
        </g>
      )) : null}
      {c.head === 'primate' ? <path transform={`translate(${shift * 0.8},0)`} d="M0,-5 C2,-9.5 10.5,-8.5 10,-1.5 C13,5 7,12 0,12 C-7,12 -13,5 -10,-1.5 C-10.5,-8.5 -2,-9.5 0,-5 Z" fill={pale} /> : null}
      {c.snout === 'muzzle' ? <ellipse cx={nx} cy={5.6} rx={7.6} ry={5.6} fill={pale} stroke={flat ? 'none' : mix(c.muzzle, INK, 0.35)} strokeWidth={1} /> : null}
      {c.snout === 'short_snout' ? <ellipse cx={nx} cy={5} rx={6.8} ry={5.2} fill={pale} {...ink} strokeWidth={1.2} /> : null}
      {long ? <path d={`M${shift - 12},1 Q${shift - 5},2 ${nx - 3.4},10.5 Q${nx},14.5 ${nx + 3.4},10.5 Q${shift + 5},2 ${shift + 12},1 Q${shift + 10},11 ${shift},11.5 Q${shift - 10},11 ${shift - 12},1 Z`} fill={pale} {...ink} strokeWidth={1.2} /> : null}
      {broad ? (
        <g>
          <ellipse cx={nx} cy={7.6} rx={9.4} ry={6.8} fill={pale} {...ink} strokeWidth={1.3} />
          {[-1, 1].map((s) => <ellipse key={s} cx={nx + s * 3.4} cy={6.4} rx={1.4} ry={2} fill={nose} />)}
          <path d={mouthOpen > 0.08 ? `M${nx - 3.5},10.5 Q${nx},${10.5 + mouthOpen * 5} ${nx + 3.5},10.5 Z` : `M${nx - 3.5},11 Q${nx},12.4 ${nx + 3.5},11`} stroke={nose} strokeWidth={1.1} fill={mouthOpen > 0.08 ? '#5B1A22' : 'none'} />
        </g>
      ) : null}
      {c.mane === 'crest' ? <path d="M-5,-12 L-3,-19 L0,-13.5 L3,-19.5 L5,-12 Q0,-8 -5,-12 Z" fill={flat ? line : mix(c.fur, INK, 0.65)} {...ink} /> : null}
      {eyes}
      {brows}
      {c.trunk ? (
        <g>
          {[-1, 1].map((s) => <path key={s} d={`M${shift + s * 5},5 Q${shift + s * 8},13 ${shift + s * 12},14`} stroke={flat ? line : '#F6F0DC'} strokeWidth={2.2} fill="none" />)}
          <path d={`M${shift},1 C${shift},13 ${shift * 1.5},19 ${nx * 2 + 5},21`} stroke={line} strokeWidth={8.4} fill="none" />
          <path d={`M${shift},1 C${shift},13 ${shift * 1.5},19 ${nx * 2 + 5},21`} stroke={fur} strokeWidth={5.6} fill="none" />
        </g>
      ) : null}
      {c.snout !== 'none' && !broad ? <ellipse cx={nx} cy={long ? 11 : 3} rx={2.8} ry={2} fill={nose} /> : null}
      {c.snout !== 'none' && !broad ? (mouthOpen > 0.08
        ? <path d={`M${nx - 3.4},${long ? 13.5 : 7} Q${nx},${(long ? 13.5 : 7) + mouthOpen * 6} ${nx + 3.4},${long ? 13.5 : 7} Z`} fill="#5B1A22" stroke={nose} strokeWidth={1} />
        : <path d={long ? `M${nx - 2.6},14.4 Q${nx},15.4 ${nx + 2.6},14.4` : `M${nx},4.6 L${nx},6.8 M${nx - 3.4},6.6 Q${nx},9.4 ${nx + 3.4},6.6`} stroke={nose} strokeWidth={1.1} fill="none" />
      ) : null}
      {c.faceMarkings === 'buck_teeth' && !flat ? (
        <g data-layer="dentes" fill="#FFF6DA" stroke={line} strokeWidth={0.9}>
          {[-2.3, 0].map((x) => <rect key={x} x={nx + x} y={8.4} width={2.3} height={4.6} rx={0.5} />)}
        </g>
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
  const open = shape[c.tail === 'wagging' || c.tail === 'tufted' ? 'cat_long' : c.tail];
  const at = `translate(${hip[0]},${hip[1]}) scale(${side},1)`;
  if (c.tailShape === 'flat') {
    const dark = flat ? line : c.limb || mix(c.fur, INK, 0.35);
    return (
      <g data-tail="flat" transform={at}>
        <path d="M2,0 Q10,3 15,8" stroke={fur} strokeWidth={5} />
        <g transform="translate(23,10) rotate(28)">
          <ellipse rx={12.5} ry={7.5} fill={dark} stroke={line} strokeWidth={1.7} />
          {flat ? null : <path d="M-8,-4 L6,5 M-4,-6 L9,3 M-8,4 L6,-5 M-4,6 L9,-3" stroke={mix(dark, '#FFFFFF', 0.22)} strokeWidth={0.8} />}
        </g>
      </g>
    );
  }
  if (c.tailShape === 'ringed') {
    const d = 'M3,0 C16,10 31,4 30,-18';
    return (
      <g data-tail="ringed" transform={at}>
        <path d={d} stroke={line} strokeWidth={12.4} />
        <path d={d} stroke={fur} strokeWidth={10} />
        <path d={d} stroke={flat ? line : c.patternColor} strokeWidth={10} strokeDasharray="6 7" strokeLinecap="butt" />
      </g>
    );
  }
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

/** Cauda de quatro patas a partir da anca, em frações da altura: `[para trás, para cima]`. */
const QUAD_TAILS: Record<string, { points: [number, number][]; width: number; tip?: 'pale' | 'dark' }> = {
  cat_long: { points: [[0, 0], [0.2, 0], [0.3, 0.24], [0.2, 0.46]], width: 0.085 },
  long_curled: { points: [[0, 0], [0.2, 0], [0.3, 0.24], [0.2, 0.46]], width: 0.085 },
  wagging: { points: [[0, 0], [0.14, 0.06], [0.19, 0.17], [0.23, 0.3]], width: 0.08 },
  bushy: { points: [[0, 0], [0.26, -0.08], [0.42, 0.08], [0.44, 0.3]], width: 0.18, tip: 'pale' },
  tufted: { points: [[0, 0], [0.16, -0.02], [0.14, -0.2], [0.17, -0.32]], width: 0.045, tip: 'dark' },
  short_round: { points: [[0, 0], [0.02, 0.01], [0.04, 0.02], [0.05, 0.04]], width: 0.13 },
};

/** Patas do plano de fundo: a mesma pelagem, mais escura. */
export const FAR_LEG_SHADE = 0.22;

/** Capa de cada coisa de ler. */
export const BOOK_COVERS: Record<string, string> = { lab_notebook: '#B3322C', book: '#2F6FB8', diary: '#7A4A8A' };

/** Livro ou caderno fechado em perspectiva 3/4: capa, lombada e o bloco de páginas de lado e embaixo. Origem no alto, ao centro. */
export const Book2D: React.FC<{ kind: string; line: string; w?: number }> = ({ kind, line, w = 17 }) => {
  const cover = BOOK_COVERS[kind] || BOOK_COVERS.book;
  const ink = { stroke: line, strokeWidth: 1.2, strokeLinejoin: 'round' as const };
  return (
    <g data-prop="book" transform={`scale(${w / 17})`}>
      {/* Contracapa, páginas e capa, cada uma deslocada: é o que dá o volume. */}
      <path d="M-6,-1.5 L10,0.5 L10,13.5 L-6,11.5 Z" fill={mix(cover, INK, 0.35)} {...ink} />
      <path d="M-7,11 L-6,-0.5 L9.4,1.4 L9.4,13 L8,14.6 Z" fill="#FBF6E6" {...ink} strokeWidth={0.8} />
      <path d="M-5.4,12 L8.4,13.7 M-4.6,12.9 L8,14.4 M8.7,2.4 L8.7,13.2" stroke="#A89C80" strokeWidth={0.45} fill="none" />
      <path d="M-8.5,0 L7.5,2 L7.5,14.5 L-8.5,12.5 Z" fill={cover} {...ink} />
      <path d="M-8.5,0 L-6,0.3 L-6,12.8 L-8.5,12.5 Z" fill={mix(cover, INK, 0.28)} />
      <path d="M-3.4,4.6 L4.6,5.6 M-3.4,7.2 L2.4,7.9" stroke="#F4EBD0" strokeWidth={1.1} fill="none" />
    </g>
  );
};

export interface Quadruped2DProps {
  quad: QuadShape;
  pose: QuadPose;
  creature: Creature;
  wear: Wear;
  line: string;
  sign: number;
  /** Silhueta ou raio-X: tudo na cor do traço. */
  flat?: boolean;
  shut: boolean;
  blink: boolean;
  mouthOpen: number;
  collar: boolean;
  /** Contorno de luz (noite) ou borda de recorte. */
  rim?: string;
  glow?: string;
  snout?: string;
  robust: boolean;
  /** O que vai na boca, já desenhado na escala da mão humana. */
  held?: React.ReactNode;
  heldKind?: string;
}

/** Bicho de quatro patas visto de lado, com o rosto virado para a câmera; origem no chão sob o tronco. */
export const Quadruped2D: React.FC<Quadruped2DProps> = ({ quad, pose, creature: c, wear, line, sign, flat, shut, blink, mouthOpen, collar, rim, glow, snout, robust, held, heldKind }) => {
  const sk = quadSkeleton(quad, pose, 1);
  const { bodyR, headR: r, height } = quad;
  const flip = ([, y, z]: readonly number[], dx = 0): Pt => [z * sign + dx, -y];
  const fur = flat ? line : c.fur;
  const pale = flat ? line : c.muzzle;
  const limbFur = flat ? line : c.limb || c.fur;
  const shade = flat ? line : mix(c.limb || c.fur, '#000000', FAR_LEG_SHADE);
  const thick = height * (robust ? 0.13 : c.hoofed ? 0.066 : 0.085);
  const rump = flip(sk.rump);
  const chest = flip(sk.chest);
  const head = flip(sk.head);
  const torso = `M${rump} L${chest}`;
  const neck = `M${chest[0]},${chest[1] - bodyR * 0.2} L${head[0] - sign * r * 0.35},${head[1] + r * 0.35}`;
  // As patas de longe ficam um pouco recuadas e mais escuras: assim as quatro aparecem.
  const legs = sk.legs.map((l, i) => {
    const far = i % 2 === 0;
    const dx = far ? -sign * quad.bodyX * 0.75 : 0;
    const end = flip(l.end, dx);
    const root = flip(l.root, dx);
    let joint = flip(l.joint, dx);
    // Casco: perna esguia e quase reta, com o joelho discreto; muito dobrada, parecia mangueira.
    if (c.hoofed && !pose.lie && !pose.sit) joint = [joint[0] + ((root[0] + end[0]) / 2 - joint[0]) * 0.7, joint[1] + ((root[1] + end[1]) / 2 - joint[1]) * 0.7];
    return { far, d: `M${root} L${joint} L${end}`, thigh: `M${root} L${joint}`, end };
  });
  const limb = (d: string, color: string, width: number, k: string) => (
    <g key={k}>
      <path d={d} stroke={line} strokeWidth={width + 2.4} />
      <path d={d} stroke={color} strokeWidth={width} />
    </g>
  );
  const foot = (l: (typeof legs)[number]) => {
    const [x, y] = [l.end[0], Math.min(-thick * 0.35, l.end[1])];
    if (c.hoofed) {
      const [w, h] = [thick * 0.72, thick * 1.05];
      return <path data-foot="hoof" d={`M${x - w * 0.62},${y - h * 0.55} L${x + w * 0.62},${y - h * 0.55} L${x + w * (1 + 0.25 * sign)},${y + h * 0.45} L${x - w * (1 - 0.25 * sign)},${y + h * 0.45} Z`} fill={flat ? line : l.far ? '#1E1714' : '#332822'} stroke={line} strokeWidth={1.2} />;
    }
    return <ellipse cx={x + sign * thick * 0.3} cy={y} rx={thick * 0.86} ry={thick * 0.55} fill={flat ? line : robust && !c.trunk ? '#3A2E28' : c.trunk || l.far ? shade : c.muzzle} stroke={line} strokeWidth={1.3} />;
  };
  const leg = (l: (typeof legs)[number], color: string) => (
    <>
      {limb(l.d, color, thick, 'leg')}
      {/* A coxa engrossa onde a perna sai do corpo. */}
      {c.hoofed ? <path d={l.thigh} stroke={color} strokeWidth={thick * 1.5} /> : null}
      {foot(l)}
    </>
  );

  const tail = QUAD_TAILS[c.tail];
  const from: Pt = [rump[0] - sign * bodyR * 0.75, rump[1] - bodyR * 0.45];
  const wag = pose.tail * height * 0.07;
  const at = ([back, up]: [number, number], k: number): Pt => [from[0] - sign * back * height + wag * k, from[1] - up * height];
  const tailPath = tail ? `M${at(tail.points[0], 0)} C${at(tail.points[1], 0.2)} ${at(tail.points[2], 0.6)} ${at(tail.points[3], 1)}` : '';

  const ring = (color: string, extra: number, opacity: number, k: string) => (
    <g key={k} stroke={color} opacity={opacity}>
      {legs.map((l, i) => <path key={i} d={l.d} strokeWidth={thick + extra} />)}
      <path d={torso} strokeWidth={bodyR * 2 + extra} />
      <path d={neck} strokeWidth={r * 1.1 + extra} />
      <circle cx={head[0]} cy={head[1]} r={r} strokeWidth={extra} />
      {tail ? <path d={tailPath} strokeWidth={tail.width * height + extra} /> : null}
    </g>
  );
  const cover = flat ? '' : wear.coat ? COAT_WHITE : wear.apron ? '#C4512F' : wear.top === 'suit' ? '#2B2F3A' : '';
  const along = (k: number): Pt => [rump[0] + (chest[0] - rump[0]) * k, rump[1] + (chest[1] - rump[1]) * k];
  const m = mouthOffset(snout);
  // Boca na cabeça de raio 13: onde o lábio prende o que o bicho carrega.
  const lipX = sign * 2.6 * (snout === 'long_snout' ? 1.9 : 1.2);
  const lipY = snout === 'long_snout' ? 14.2 : snout === 'broad' ? 11.4 : 7.4;
  const book = held && heldKind && heldKind in BOOK_COVERS ? heldKind : '';
  const tilt = (pose.tilt + pose.head * 22) * sign;

  return (
    <g>
      {glow ? [13, 8.5].map((extra) => ring(glow, extra, extra > 10 ? 0.16 : 0.3, `glow${extra}`)) : null}
      {rim ? ring(rim, 6, 1, 'rim') : null}
      <g data-layer="patas_fundo">{legs.filter((l) => l.far).map((l, i) => <g key={i}>{leg(l, shade)}</g>)}</g>
      {c.tailShape === 'flat' ? (
        <g data-tail="flat" transform={`translate(${from[0] - sign * height * 0.16 + wag},${from[1] + height * 0.12}) rotate(${sign * -18})`}>
          <ellipse rx={height * 0.22} ry={height * 0.085} fill={flat ? line : c.limb || mix(c.fur, INK, 0.35)} stroke={line} strokeWidth={1.7} />
        </g>
      ) : tail ? (
        <g>
          {limb(tailPath, fur, tail.width * height, 'tail')}
          {c.tailShape === 'ringed' && !flat ? <path data-tail="ringed" d={tailPath} stroke={c.patternColor} strokeWidth={tail.width * height} strokeDasharray={`${height * 0.07} ${height * 0.08}`} strokeLinecap="butt" /> : null}
          {tail.tip ? <circle cx={at(tail.points[3], 1)[0]} cy={at(tail.points[3], 1)[1]} r={tail.width * height * (tail.tip === 'dark' ? 1.1 : 0.42)} fill={flat ? line : tail.tip === 'dark' ? mix(c.fur, INK, 0.6) : c.muzzle} /> : null}
        </g>
      ) : null}
      <g data-layer="tronco">{limb(torso, fur, bodyR * 2, 'torso')}</g>
      {/* Barriga clara por baixo do tronco. */}
      <path d={`M${along(0.18)[0]},${along(0.18)[1] + bodyR * 0.52} L${along(0.92)[0]},${along(0.92)[1] + bodyR * 0.52}`} stroke={pale} strokeWidth={bodyR * 0.7} />
      {!flat && c.pattern === 'spotted' ? BODY_SPOTS.map(([k, up, rx, ry], i) => {
        const [x, y] = along(k);
        // Mancha de contorno irregular, sempre dentro do tronco.
        return <path key={i} data-pattern="spot" transform={`translate(${x},${y - bodyR * up * 0.72}) scale(${bodyR * rx * 0.8},${bodyR * Math.min(ry, 0.95 - Math.abs(up) * 0.5) * 0.8})`} d="M-1,-0.1 C-1,-0.9 -0.3,-1 0.1,-0.75 C0.6,-1.1 1.15,-0.5 0.85,0 C1.2,0.5 0.6,1.1 0.05,0.85 C-0.5,1.15 -1.05,0.7 -1,-0.1 Z" fill={c.patternColor} stroke="none" />;
      }) : null}
      {!flat && c.pattern === 'striped' ? BODY_STRIPES.map((k) => {
        const [x, y] = along(k);
        return <path key={k} data-pattern="stripe" d={`M${x},${y - bodyR * 0.9} Q${x + bodyR * 0.2},${y - bodyR * 0.4} ${x - bodyR * 0.05},${y + bodyR * 0.15}`} stroke={c.patternColor} strokeWidth={bodyR * 0.24} fill="none" />;
      }) : null}
      {cover ? <path d={`M${along(0.24)} L${along(0.76)}`} stroke={cover} strokeWidth={bodyR * 1.9} /> : null}
      {limb(neck, fur, r * 1.1, 'neck')}
      {c.mane === 'crest' ? <path d={`M${chest[0] - sign * bodyR * 0.5},${chest[1] - bodyR * 0.75} L${head[0] - sign * r * 0.85},${head[1] - r * 0.4}`} stroke={flat ? line : mix(c.fur, INK, 0.65)} strokeWidth={r * 0.5} /> : null}
      <g data-layer="patas_frente">{legs.filter((l) => !l.far).map((l, i) => <g key={i}>{leg(l, limbFur)}</g>)}</g>
      <g transform={`translate(${head}) rotate(${tilt})`}>
        {/* Coleira antes da cabeça: o queixo cobre a borda de cima e ela fica no pescoço. */}
        {collar ? (
          <g data-layer="coleira">
            <path d={`M${-r * 0.78},${r * 0.74} Q0,${r * 1.46} ${r * 0.78},${r * 0.74}`} stroke={line} strokeWidth={r * 0.32 + 2} />
            <path d={`M${-r * 0.78},${r * 0.74} Q0,${r * 1.46} ${r * 0.78},${r * 0.74}`} stroke="#D8362E" strokeWidth={r * 0.32} />
            <circle cx={sign * r * 0.12} cy={r * 1.34} r={r * 0.19} fill="#FFC857" stroke={line} strokeWidth={1.1} />
          </g>
        ) : null}
        <CreatureHead2D creature={c} wear={wear} r={r} line={line} shift={sign * 2.6} shut={shut} blink={blink} lookX={0} mouthOpen={mouthOpen} flat={flat} />
        {book ? (
          <g data-layer="boca" transform={`scale(${r / 13})`}>
            {/* Pendurado na mandíbula, para o lado do focinho; o lábio cobre o ponto da mordida. */}
            <g transform={`translate(${lipX + sign * 4.5},${lipY - 1.4}) scale(${sign},1) rotate(-12)`}><Book2D kind={book} line={line} w={19} /></g>
            <path d={`M${lipX - 3.6},${lipY - 1.2} Q${lipX},${lipY + 2.6} ${lipX + 3.6},${lipY - 1.2} Z`} fill={flat ? line : c.muzzle} stroke={line} strokeWidth={1.1} />
          </g>
        ) : held ? <g data-layer="boca" transform={`translate(${sign * r * (m.z - 0.75)},${-r * m.y}) scale(${mouthScale(quad)}) rotate(${sign * 78})`}>{held}</g> : null}
      </g>
    </g>
  );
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
