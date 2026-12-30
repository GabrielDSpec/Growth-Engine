import React from 'react';
import { iconPath, lerp } from '../primitives';

/** Ângulos em graus a partir da vertical para baixo; positivo gira para a direita da tela. */
export interface Pose {
  lean: number;
  bob: number;
  armL: [number, number];
  armR: [number, number];
  legL: [number, number];
  legR: [number, number];
  sit?: number;
}

export const POSES: Record<string, Pose> = {
  idle: { lean: 0, bob: 0, armL: [-16, -8], armR: [16, 8], legL: [-9, -4], legR: [9, 4] },
  explain: { lean: 2, bob: 0, armL: [-24, 30], armR: [62, 128], legL: [-9, -4], legR: [9, 4] },
  point: { lean: 4, bob: 0, armL: [-18, -8], armR: [112, 108], legL: [-12, -4], legR: [12, 4] },
  think: { lean: 3, bob: 0, armL: [-22, 48], armR: [34, 196], legL: [-7, -3], legR: [7, 3] },
  celebrate: { lean: 0, bob: 14, armL: [-118, -152], armR: [118, 152], legL: [-20, -10], legR: [20, 10] },
  scared: { lean: -9, bob: 5, armL: [-52, -176], armR: [40, 172], legL: [-16, 6], legR: [14, 30] },
  sad: { lean: 11, bob: 0, armL: [2, 8], armR: [12, 16], legL: [-6, -3], legR: [6, 3] },
  sit: { lean: 0, bob: 0, armL: [-20, 40], armR: [22, 60], legL: [74, 6], legR: [82, 4], sit: 1 },
  hold: { lean: 0, bob: 0, armL: [42, 100], armR: [52, 112], legL: [-9, -4], legR: [9, 4] },
};
export const POSE_IDS = [...Object.keys(POSES), 'walk', 'run'];

function gait(frame: number, fps: number, running: boolean): Pose {
  const a = ((frame / fps) * (running ? 2.6 : 1.5)) * Math.PI * 2;
  const s = Math.sin(a);
  const amp = running ? 46 : 27;
  const knee = (v: number) => (running ? 62 : 28) * Math.max(0, v);
  return {
    lean: running ? 13 : 4,
    bob: Math.abs(Math.cos(a)) * (running ? 15 : 7),
    armL: [-s * amp, -s * amp + (running ? 78 : 16)],
    armR: [s * amp, s * amp + (running ? 78 : 16)],
    legL: [s * amp, s * amp - knee(Math.cos(a))],
    legR: [-s * amp, -s * amp - knee(-Math.cos(a))],
  };
}

export function poseAt(id: string | undefined, frame: number, fps: number, t: number): Pose {
  if (id === 'walk' || id === 'run') return gait(frame, fps, id === 'run');
  const target = POSES[id || 'idle'] || POSES.idle;
  const base = POSES.idle;
  const breath = Math.sin((frame / fps) * 2.4);
  const pair = (a: [number, number], b: [number, number], wob: number): [number, number] => [lerp(a[0], b[0], t) + breath * wob, lerp(a[1], b[1], t) + breath * wob * 2];
  return {
    lean: lerp(0, target.lean, t) + breath * 0.6,
    bob: target.bob * Math.abs(Math.sin((frame / fps) * 6)) * t,
    armL: pair(base.armL, target.armL, 1),
    armR: pair(base.armR, target.armR, -1.5),
    legL: [lerp(base.legL[0], target.legL[0], t), lerp(base.legL[1], target.legL[1], t)],
    legR: [lerp(base.legR[0], target.legR[0], t), lerp(base.legR[1], target.legR[1], t)],
    sit: target.sit ? t : 0,
  };
}

interface RigProps {
  /** Ponto entre os pés e altura total do personagem. */
  x: number;
  y: number;
  height: number;
  pose: Pose;
  expression?: string;
  look: 'stick' | 'flat' | 'silhouette';
  colors: { line: string; skin: string; shirt: string; pants: string };
  frame: number;
  /** Ícone segurado na mão direita. */
  prop?: string;
  flip?: boolean;
}

const rad = (d: number) => (d * Math.PI) / 180;
const step = (x: number, y: number, angle: number, len: number): [number, number] => [x + Math.sin(rad(angle)) * len, y + Math.cos(rad(angle)) * len];

/** Personagem modular em SVG: o mesmo esqueleto veste os estilos palito, vetor e silhueta. */
export const Rig: React.FC<RigProps> = ({ x, y, height, pose, expression = 'neutral', look, colors, frame, prop, flip }) => {
  const u = height / 100;
  const legs = 21;
  const hipY = -lerp(legs * 2 - 1, legs + 1, pose.sit || 0) - pose.bob / 5;
  const torso = 25;
  const chest = step(0, hipY, 180 - pose.lean, torso);
  const head = step(chest[0], chest[1], 180 - pose.lean, 19);
  const limb = (sx: number, sy: number, [a, b]: [number, number], l1: number, l2: number) => {
    const j = step(sx, sy, a, l1);
    const e = step(j[0], j[1], b, l2);
    return { d: `M${sx},${sy} L${j[0]},${j[1]} L${e[0]},${e[1]}`, end: e };
  };
  const stick = look === 'stick';
  const sw = stick ? 3.4 : 8.5;
  const shoulder = stick ? 0 : 7.5;
  const hip = stick ? 0 : 4.5;
  const dark = look === 'silhouette';
  const line = colors.line;
  const armL = limb(chest[0] - shoulder, chest[1] + 3, pose.armL, 14, 14);
  const armR = limb(chest[0] + shoulder, chest[1] + 3, pose.armR, 14, 14);
  const legL = limb(-hip, hipY, pose.legL, legs, legs);
  const legR = limb(hip, hipY, pose.legR, legs, legs);
  const blink = frame % 96 < 4;
  const R = 13;
  const eye = expression === 'surprised' || expression === 'scared' ? 2.6 : 1.7;
  const mouth: Record<string, string> = {
    neutral: 'M-4,5.5 L4,5.5', happy: 'M-5.5,4 Q0,11 5.5,4', sad: 'M-5,8 Q0,3 5,8', angry: 'M-5,7.5 Q0,4 5,7.5', thinking: 'M-3,6 L4,4.5', surprised: '', scared: 'M-5,7 L-2.5,5 L0,7 L2.5,5 L5,7',
  };
  const brows: Record<string, string> = { angry: 'M-8,-7 L-2.5,-4.2 M8,-7 L2.5,-4.2', sad: 'M-8,-4.5 L-2.5,-7 M8,-4.5 L2.5,-7', scared: 'M-8,-5 L-2.5,-7.5 M8,-5 L2.5,-7.5', thinking: 'M-8,-6 L-2.5,-6 M2.5,-8 L8,-7' };
  const seg = (d: string, color: string, k: string) => (
    <g key={k}>
      {look === 'flat' ? <path d={d} stroke={line} strokeWidth={sw + 2.4} /> : null}
      <path d={d} stroke={dark || stick ? line : color} strokeWidth={sw} />
    </g>
  );
  return (
    <g transform={`translate(${x},${y}) scale(${flip ? -u : u},${u})`} fill="none" strokeLinecap="round" strokeLinejoin="round">
      <ellipse cx={0} cy={1} rx={20} ry={3} fill={line} opacity={0.18} />
      {pose.sit ? <path d="M-14,-18 L14,-18 M-11,-18 L-11,0 M11,-18 L11,0" stroke={line} strokeWidth={3.4} opacity={pose.sit} /> : null}
      {seg(armL.d, colors.shirt, 'al')}
      {seg(legL.d, colors.pants, 'll')}
      {seg(legR.d, colors.pants, 'lr')}
      {stick ? (
        <path d={`M0,${hipY} L${chest[0]},${chest[1]} L${lerp(chest[0], head[0], 0.4)},${lerp(chest[1], head[1], 0.4)}`} stroke={line} strokeWidth={sw} />
      ) : (
        <path d={`M-7,${hipY + 2} L${chest[0] - 9.5},${chest[1]} Q${chest[0]},${chest[1] - 6} ${chest[0] + 9.5},${chest[1]} L7,${hipY + 2} Z`} fill={dark ? line : colors.shirt} stroke={line} strokeWidth={dark ? 3 : 1.6} />
      )}
      <g transform={`translate(${head[0]},${head[1]}) rotate(${pose.lean})`}>
        <circle r={R} fill={dark ? line : colors.skin} stroke={line} strokeWidth={stick ? 3 : 1.6} />
        {look === 'flat' ? <path d={`M${-R},-2 C-13,-18 13,-18 ${R},-2 C7,-8 -5,-9 ${-R},-2 Z`} fill={colors.pants} stroke={line} strokeWidth={1.4} /> : null}
        {dark ? null : (
          <g transform="translate(2.5,0)">
            {blink ? <path d="M-6.5,-1 L-3,-1 M3,-1 L6.5,-1" stroke={line} strokeWidth={1.6} /> : <g fill={line}><circle cx={-4.8} cy={-1} r={eye} /><circle cx={4.8} cy={-1} r={eye} /></g>}
            {brows[expression] ? <path d={brows[expression]} stroke={line} strokeWidth={1.6} /> : null}
            {expression === 'surprised' ? <ellipse cy={7} rx={2.4} ry={3.2} fill={line} /> : <path d={mouth[expression] || mouth.neutral} stroke={line} strokeWidth={1.8} />}
          </g>
        )}
      </g>
      {seg(armR.d, colors.shirt, 'ar')}
      {!stick && !dark ? <g fill={colors.skin} stroke={line} strokeWidth={1.4}><circle cx={armL.end[0]} cy={armL.end[1]} r={4.4} /><circle cx={armR.end[0]} cy={armR.end[1]} r={4.4} /></g> : null}
      {prop ? (
        <g transform={`translate(${armR.end[0] + 11},${armR.end[1] - 5}) scale(${flip ? -0.2 : 0.2},0.2) translate(-50,-50)`}>
          <circle cx={50} cy={50} r={62} fill={colors.skin} stroke={line} strokeWidth={8} />
          <path d={iconPath(prop)} stroke={line} strokeWidth={9} />
        </g>
      ) : null}
    </g>
  );
};
