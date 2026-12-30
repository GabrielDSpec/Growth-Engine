import React from 'react';
import { easeInOut, iconPath, lerp, mix, rectPath } from '../primitives';
import { ACTOR_HEIGHT } from '../stage/contract';
import { STAND_HEIGHT } from '../stage/props';
import type { PropPlan, StagePlan } from '../stage/timeline';
import { Ink, usePen } from './Ink';

/** `[x, y, largura, altura, cor, raio]` em frações do objeto: x a partir do centro, y a partir do chão. */
type Slab2D = [x: number, y: number, w: number, h: number, color: string, r?: number];

const WOOD = '#A8713E';
const DARK = '#7A4B28';
const INK = '#23262E';

const RECIPES: Record<string, Slab2D[]> = {
  payphone: [[-0.05, 0, 0.1, 0.6, '#8B95A3'], [-0.3, 0, 0.6, 0.04, '#4A505C'], [-0.5, 0.44, 1, 0.5, '#2B86D9', 0.06], [-0.42, 0.47, 0.84, 0.4, '#CFE9FA', 0.03], [-0.14, 0.5, 0.46, 0.32, '#C9D0D8', 0.03], [-0.06, 0.72, 0.3, 0.06, '#6BF0A2'],
    [-0.05, 0.62, 0.07, 0.05, INK], [0.06, 0.62, 0.07, 0.05, INK], [0.17, 0.62, 0.07, 0.05, INK], [-0.05, 0.55, 0.07, 0.05, INK], [0.06, 0.55, 0.07, 0.05, INK], [0.17, 0.55, 0.07, 0.05, INK], [-0.34, 0.55, 0.11, 0.24, INK, 0.05], [-0.53, 0.88, 1.06, 0.12, '#1F6FB8', 0.04], [-0.36, 0.92, 0.72, 0.05, '#EAF8FF', 0.02]],
  vhs_tape: [[-0.5, 0, 1, 1, INK, 0.08], [-0.42, 0.62, 0.84, 0.28, '#F4EBD0', 0.03], [-0.34, 0.14, 0.68, 0.38, '#0F1014', 0.1], [-0.26, 0.2, 0.18, 0.26, '#E8E8EE', 0.5], [0.08, 0.2, 0.18, 0.26, '#E8E8EE', 0.5]],
  tv: [[-0.5, 0, 1, 0.82, '#6B4A30', 0.08], [-0.44, 0.1, 0.68, 0.62, '#9CC4FF', 0.14], [0.31, 0.52, 0.12, 0.13, '#D9CDB4', 0.5], [0.31, 0.3, 0.12, 0.13, '#D9CDB4', 0.5], [-0.16, 0.82, 0.03, 0.18, '#8B95A3'], [0.08, 0.82, 0.03, 0.18, '#8B95A3']],
  tape_player: [[-0.5, 0, 1, 0.9, '#33363F', 0.1], [-0.28, 0.4, 0.56, 0.4, '#C9D0D8', 0.06], [-0.2, 0.5, 0.14, 0.22, INK, 0.5], [0.06, 0.5, 0.14, 0.22, INK, 0.5], [-0.42, 0.12, 0.14, 0.16, '#D8362E'], [-0.2, 0.12, 0.14, 0.16, '#C9D0D8'], [0.02, 0.12, 0.14, 0.16, '#C9D0D8'], [0.24, 0.12, 0.14, 0.16, '#C9D0D8']],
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
};

const Slabs: React.FC<{ list: Slab2D[]; w: number; h: number; seed: number }> = ({ list, w, h, seed }) => (
  <>{list.map(([x, y, sw, sh, color, r = 0], i) => <Ink key={i} d={rectPath(x * w, -(y + sh) * h, sw * w, sh * h, Math.min(r * w, (sw * w) / 2, (sh * h) / 2))} fill={color} seed={seed + i} width={Math.max(2, Math.min(5, h * 0.02))} />)}</>
);

const Door2D: React.FC<{ w: number; h: number; open: number }> = ({ w, h, open }) => {
  // A folha gira na dobradiça: na projeção, a largura encolhe e o lado solto cresce um pouco.
  const leaf = (w - 0.24 * w) * Math.cos(open * 1.25);
  const grow = Math.sin(open * 1.25) * h * 0.06;
  const left = -w * 0.38;
  const point = (kx: number, ky: number) => `${left + leaf * kx},${-h * 0.94 * ky - grow * kx * (ky * 2 - 1)}`;
  const quad = (x0: number, y0: number, x1: number, y1: number) => `M${point(x0, y0)} L${point(x1, y0)} L${point(x1, y1)} L${point(x0, y1)} Z`;
  return (
    <>
      <Slabs list={[[-0.5, 0, 1, 1, '#5B3A24', 0.02], [-0.38, 0, 0.76, 0.94, '#05060A']]} w={w} h={h} seed={3} />
      <Ink d={quad(0, 0, 1, 1)} fill="#9A6436" seed={7} width={4} />
      <Ink d={quad(0.18, 0.56, 0.82, 0.9)} fill="#7A4B28" seed={8} width={3} />
      <Ink d={quad(0.18, 0.12, 0.82, 0.44)} fill="#7A4B28" seed={9} width={3} />
      <circle cx={left + leaf * 0.88} cy={-h * 0.46} r={h * 0.018} fill="#E9C24A" />
    </>
  );
};

function openness(plan: StagePlan, prop: PropPlan, sec: number): number {
  const hits = plan.actors.flatMap((a) => a.segs.filter((s) => s.do === 'open_door' && s.prop === prop).map((s) => s.start + s.travel + 0.35));
  return hits.length ? easeInOut((sec - Math.min(...hits)) / 0.8) : 0;
}

/** Objetos do roteiro no palco 2D, no traço do estilo: as mesmas posições e medidas do palco 3D. */
export const StageProps2D: React.FC<{ plan: StagePlan; sec: number }> = ({ plan, sec }) => {
  const { skin } = usePen();
  const ppu = plan.geo.actorH / ACTOR_HEIGHT;
  return (
    <>
      {plan.props.map((prop, i) => {
        const { spec, shape } = prop;
        const [w, h] = [shape.w * ppu, shape.h * ppu];
        const lift = shape.stand ? STAND_HEIGHT * ppu : 0;
        // Quem está atrás aparece um pouco mais alto no chão.
        const ground = plan.geo.ground + lerp(0, 26, Math.min(1, spec.z ?? shape.z));
        const wide = Math.max(0.62, shape.w + 0.16) * ppu;
        const known = RECIPES[spec.kind];
        const icon = Math.min(w, h) * 0.6;
        return (
          <g key={spec.id} transform={`translate(${prop.x} ${ground})`}>
            <ellipse cx={0} cy={2} rx={Math.max(w, lift ? wide : 0) * 0.56} ry={9} fill="#000000" opacity={0.2} />
            {lift ? <Slabs list={[[-0.44, 0, 0.09, 0.94, DARK], [0.35, 0, 0.09, 0.94, DARK], [-0.5, 0.9, 1, 0.1, WOOD, 0.02]]} w={wide} h={lift} seed={i * 9 + 40} /> : null}
            <g transform={`translate(0 ${-lift})`}>
              {shape.glow ? <circle cx={0} cy={-h * 0.72} r={Math.max(w, h * 0.4) * 0.8} fill={shape.glow} opacity={0.16 + 0.04 * Math.sin(sec * 5)} /> : null}
              {spec.kind === 'door' ? <Door2D w={w} h={h} open={openness(plan, prop, sec)} /> : known ? <Slabs list={known} w={w} h={h} seed={i * 9 + 2} /> : (
                <>
                  <Slabs list={[[-0.5, 0, 1, 1, mix(skin.paper, WOOD, 0.35), 0.08]]} w={w} h={h} seed={i * 9 + 2} />
                  <g transform={`translate(${-icon / 2} ${-h / 2 - icon / 2}) scale(${icon / 100})`} fill="none" strokeLinecap="round" strokeLinejoin="round"><path d={iconPath(spec.kind)} stroke={INK} strokeWidth={7} /></g>
                </>
              )}
            </g>
          </g>
        );
      })}
    </>
  );
};
