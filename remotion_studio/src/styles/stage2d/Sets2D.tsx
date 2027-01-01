import React from 'react';
import { hash, linePath, mix, rectPath } from '../primitives';
import { project2DDepth } from '../stage/depth';
import { wallSpans } from '../stage/doorway';
import { clamp01 } from '../primitives/timing';
import { BACK_WALL_Z, LIGHTHOUSE_DOOR } from '../stage/props';
import type { StagePlan } from '../stage/timeline';
import { Ink, usePen } from './Ink';
import { Anchors2D, Shell2D } from './Places2D';
import { lighthouse2D, room2D, type RoomPiece } from './layout2d';
import { Layer, type WorldProps } from './worldLayer';
import type { TitleGuard } from '../stage/headline';

/** Céu (alto e horizonte), chão, detalhe do chão e silhueta distante de cada lugar ao ar livre. */
interface Tones { top: string; bottom: string; ground: string; detail: string; far: string }

const SKIES: Record<string, [string, string]> = { night: ['#1B2456', '#4C61A8'], dusk: ['#3D3A72', '#E29066'], day: ['#72BDEB', '#D5F0FF'] };
const GROUNDS: Record<string, [string, string, string]> = {
  coast_lighthouse: ['#565F86', '#A9B2D4', '#2F3A6E'],
  forest: ['#3D6350', '#8FA67E', '#27473F'],
  mountain: ['#66708E', '#C4CCE0', '#3E4A72'],
  desert: ['#B98F63', '#E4C08C', '#7E5F6B'],
  ocean_boat: ['#9A6B45', '#6E4A30', '#2F3A6E'],
  cave: ['#6B564C', '#93786A', '#46362F'],
};

/** Lugares fechados sem parede de tábua: cor da parede e do piso. */
const HALLS: Record<string, [string, string]> = { hospital: ['#CBE0E6', '#8FAAB4'], train: ['#B08A68', '#6E4E3A'] };

export function setTones(biome: string, time = 'night'): Tones {
  const [top, bottom] = SKIES[time] || SKIES.night;
  const [ground, detail, far] = GROUNDS[biome] || GROUNDS.forest;
  const light = time === 'day' ? 0.28 : time === 'dusk' ? 0.1 : 0;
  return { top, bottom, ground: mix(ground, '#FFFFFF', light), detail: mix(detail, '#FFFFFF', light), far: mix(far, bottom, time === 'night' ? 0.12 : 0.35) };
}

/** Cor do chão que desce até a base da tela. */
export function setFloor(plan: StagePlan, wet: boolean): string {
  if (plan.set?.palette && !plan.biome) return plan.set.palette.floor;
  const biome = plan.biome || '';
  if (HALLS[biome]) return HALLS[biome][1];
  if (biome) return setTones(biome, plan.time).ground;
  return wet ? '#8FC3D1' : '#B98A62';
}

export const isNightSet = (plan: StagePlan) => Boolean(plan.biome) && !HALLS[plan.biome as string] && plan.time !== 'day';

type SetProps = WorldProps & { plan: StagePlan; guard?: TitleGuard };

/** Céu em tela cheia e, ao longe, lua e estrelas que quase não andam. */
const Sky: React.FC<SetProps & { tones: Tones }> = ({ layout, cam, sec, plan, tones }) => {
  const { W, H } = layout;
  const night = plan.time !== 'day' && plan.time !== 'dusk';
  return (
    <>
      <linearGradient id="vf-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={tones.top} /><stop offset="0.6" stopColor={tones.bottom} /></linearGradient>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill="url(#vf-sky)" />
      <Layer cam={cam} sec={sec} depth={0.08}>
        {night ? Array.from({ length: 46 }, (_, i) => <circle key={i} cx={hash(i, 71) * W * 1.3 - W * 0.15} cy={H * 0.08 + hash(i, 72) * H * 0.38} r={2 + hash(i, 73) * 2.6} fill="#F4F6FF" opacity={0.45 + 0.4 * Math.abs(Math.sin(sec * (0.6 + hash(i, 74)) + i))} />) : null}
        <circle cx={W * 0.17} cy={H * 0.23} r={120} fill={night ? '#C9D6FF' : '#FFF0B0'} opacity={0.18} />
        <circle cx={W * 0.17} cy={H * 0.23} r={62} fill={night ? '#F5F1D8' : '#FFE27A'} />
        {night ? [[-20, -14, 12], [18, 10, 16], [-6, 26, 8]].map(([dx, dy, r]) => <circle key={dx} cx={W * 0.17 + dx} cy={H * 0.23 + dy} r={r} fill="#D8D2B4" />) : null}
      </Layer>
    </>
  );
};

/** Mar até o horizonte, com faixas de onda que se apertam ao longe. */
const Sea: React.FC<{ W: number; H: number; horizon: number; sec: number; water: string }> = ({ W, H, horizon, sec, water }) => (
  <g>
    <rect x={-W * 1.5} y={horizon} width={W * 4} height={H} fill={water} />
    <path d={`M${-W * 1.5},${horizon} H${W * 2.5}`} stroke="#B9CBFF" strokeWidth={4} opacity={0.7} />
    {[10, 26, 48, 78, 118, 170].map((drop, i) => (
      <path key={drop} d={`M${-W * 1.5},${horizon + drop} ${Array.from({ length: 36 }, () => `q${30 + i * 4},${-4 - i * 1.6} ${60 + i * 8},0 t${60 + i * 8},0`).join(' ')}`} transform={`translate(${Math.sin(sec * 0.9 + i * 1.7) * (10 + i * 4)} 0)`} fill="none" stroke="#C4D4FF" strokeWidth={2 + i * 0.7} opacity={0.42 - i * 0.03} />
    ))}
  </g>
);

/** Farol da costa: mar, falésia, caminho de pedra em perspectiva, torre listrada e o facho varrendo o céu. */
const Coast: React.FC<SetProps> = (props) => {
  const { layout, ground, cam, sec, plan } = props;
  const { skin } = usePen();
  const { W, H } = layout;
  const tones = setTones('coast_lighthouse', plan.time);
  const horizon = project2DDepth(plan.geo, -1e6).groundY;
  const at = (z: number) => project2DDepth(plan.geo, z).groundY;
  const tower = lighthouse2D(plan);
  const { x, base, unit } = tower;
  const top = base - tower.height;
  const halfAt = (k: number) => (tower.width + (tower.top - tower.width) * k) / 2;
  const band = (i: number) => {
    const [a, b] = [i / 8, (i + 1) / 8];
    return `M${x - halfAt(a)},${base - tower.height * a} L${x + halfAt(a)},${base - tower.height * a} L${x + halfAt(b)},${base - tower.height * b} L${x - halfAt(b)},${base - tower.height * b} Z`;
  };
  const lantern = top - 0.55 * unit;
  const swing = Math.sin(sec * 0.55);
  const beam = (s: number) => `M${x},${lantern} L${x + s * W * 1.6},${lantern + (-260 + swing * 240) - 130} L${x + s * W * 1.6},${lantern + (-260 + swing * 240) + 130} Z`;
  const door = plan.props.some((p) => p.spec.kind === 'door');
  const near = plan.geo.screen / 2;
  const far = project2DDepth(plan.geo, LIGHTHOUSE_DOOR.z);
  return (
    <>
      <Sky {...props} tones={tones} />
      <Layer cam={cam} sec={sec} depth={1}>
        <Sea W={W} H={H} horizon={horizon} sec={sec} water={tones.far} />
        {[-1, 1].map((s) => <path key={s} d={beam(s)} fill="#FFF2C0" opacity={0.13 + 0.05 * s * swing} />)}
        {/* Falésia: o promontório sobe até o pé da torre e cai para o mar do lado esquerdo. */}
        <path d={`M${-W * 1.5},${ground + H} V${at(-1.2)} L${-W * 0.1},${at(-2)} L${W * 0.08},${at(-2.6)} L${W * 0.13},${at(-4)} L${W * 0.24},${at(-6)} L${x - tower.width},${at(-7.5)} H${x + tower.width} L${W * 1.08},${at(-5.5)} L${W * 2.5},${at(-3)} V${ground + H} Z`} fill={tones.ground} stroke="#C9D4FF" strokeWidth={4} />
        <path d={`M${-W * 0.1},${at(-2) + 34} l60,26 l90,-8 M${W * 0.13},${at(-4) + 40} l44,52 l70,10 M${W * 0.8},${at(-4) + 60} l66,-18 l80,20`} fill="none" stroke={mix(tones.ground, '#10142C', 0.4)} strokeWidth={6} />
        {[[0.1, -1.4, 1.1], [0.93, -3, 1], [0.2, -5.2, 0.6]].map(([k, z, size]) => (
          <path key={k} transform={`translate(${W * k},${at(z)}) scale(${size * project2DDepth(plan.geo, z).scale})`} d="M-90,8 L-72,-50 L-18,-72 L40,-56 L84,-12 L94,8 Z" fill={mix(tones.ground, '#10142C', 0.28)} stroke="#AEBBE8" strokeWidth={5} />
        ))}
        {/* Caminho de pedra: cada laje menor e mais junta até a soleira. */}
        {Array.from({ length: 12 }, (_, i) => {
          const z = 0.55 + (LIGHTHOUSE_DOOR.z - 0.55) * (i / 11.6);
          const p = project2DDepth(plan.geo, z);
          const cx = near + (x - near) * Math.min(1, Math.max(0, z / LIGHTHOUSE_DOOR.z)) ** 1.3 + (hash(i, 5) - 0.5) * 26 * p.scale;
          return <ellipse key={i} cx={cx} cy={p.groundY + 6 * p.scale} rx={(150 - i * 4) * p.scale} ry={17 * p.scale} fill={tones.detail} stroke={mix(tones.ground, '#10142C', 0.45)} strokeWidth={3} />;
        })}
        {Array.from({ length: 8 }, (_, i) => <path key={i} d={band(i)} fill={i % 2 ? '#C8474C' : '#E9E6EE'} />)}
        <path d={`M${x - tower.width / 2},${base} L${x - tower.top / 2},${top} L${x - tower.top * 0.12},${top} L${x - tower.width * 0.2},${base} Z`} fill="#141A40" opacity={0.2} />
        <path d={`M${x - tower.width / 2},${base} L${x - tower.top / 2},${top} H${x + tower.top / 2} L${x + tower.width / 2},${base} Z`} fill="none" stroke={skin.line} strokeWidth={5} />
        {[0.45, 0.72].map((k) => <rect key={k} x={x - 0.11 * unit} y={base - tower.height * k} width={0.22 * unit} height={0.36 * unit} rx={0.1 * unit} fill="#FFD98A" stroke={skin.line} strokeWidth={3} />)}
        {/* Galeria, lanterna acesa e cúpula. */}
        <circle cx={x} cy={lantern} r={1.5 * unit} fill="#FFF2C0" opacity={0.2} />
        <Ink d={rectPath(x - tower.top * 0.62, top - 0.16 * unit, tower.top * 1.24, 0.2 * unit, 4)} fill="#3A4266" seed={51} still />
        <Ink d={rectPath(x - tower.top * 0.36, lantern - 0.4 * unit, tower.top * 0.72, 0.8 * unit, 4)} fill="#FFF2B0" seed={52} still />
        <Ink d={`M${x - tower.top * 0.46},${lantern - 0.4 * unit} L${x},${lantern - 1.05 * unit} L${x + tower.top * 0.46},${lantern - 0.4 * unit} Z`} fill="#C8474C" seed={53} still />
        {/* Cantaria em volta do vão: a porta fica embutida na alvenaria. */}
        <path d={`M${x - 0.82 * unit},${base} V${base - 2.25 * unit} Q${x},${base - 3.05 * unit} ${x + 0.82 * unit},${base - 2.25 * unit} V${base} Z`} fill="#8A90AC" stroke={skin.line} strokeWidth={4} />
        {door ? null : <Ink d={rectPath(x - tower.doorWidth / 2, base - tower.doorHeight, tower.doorWidth, tower.doorHeight, 6)} fill="#7A4B28" seed={54} still />}
      </Layer>
    </>
  );
};

/** Demais lugares abertos: horizonte, silhueta distante, chão em perspectiva e marcos do bioma. */
const Outdoors: React.FC<SetProps> = (props) => {
  const { layout, ground, cam, sec, plan } = props;
  const { W, H } = layout;
  const biome = plan.biome || 'forest';
  const tones = setTones(biome, plan.time);
  const horizon = project2DDepth(plan.geo, -1e6).groundY;
  const at = (z: number) => project2DDepth(plan.geo, z);
  const rays = Array.from({ length: 13 }, (_, i) => `M${W / 2 + (i - 6) * 40},${horizon} L${W / 2 + (i - 6) * 420},${ground + 420}`).join(' ');
  const pine = (x: number, y: number, k: number, color: string, key: number) => (
    <path key={key} transform={`translate(${x},${y}) scale(${k})`} d="M-14,0 V-50 H-96 L-52,-150 H-78 L-34,-260 H-54 L0,-390 L54,-260 H34 L78,-150 H52 L96,-50 H14 V0 Z" fill={color} />
  );
  return (
    <>
      <Sky {...props} tones={tones} />
      <Layer cam={cam} sec={sec} depth={0.3}>
        {biome === 'mountain' || biome === 'desert' ? (
          <path d={`M${-W},${horizon + 40} ${Array.from({ length: 8 }, (_, i) => `L${-W + i * W * 0.42 + W * 0.21},${horizon - (biome === 'desert' ? 90 : 330) - hash(i, 8) * (biome === 'desert' ? 60 : 220)} L${-W + (i + 1) * W * 0.42},${horizon + 40}`).join(' ')} Z`} fill={tones.far} />
        ) : null}
        {biome === 'forest' ? Array.from({ length: 24 }, (_, i) => pine((i - 6) * 112 + hash(i, 3) * 60, horizon + 30, 0.8 + hash(i, 4) * 0.5, tones.far, i)) : null}
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        {biome === 'ocean_boat' ? <Sea W={W} H={H} horizon={horizon} sec={sec} water={tones.far} /> : null}
        <rect x={-W * 1.5} y={biome === 'ocean_boat' ? at(-4).groundY : horizon} width={W * 4} height={H} fill={tones.ground} />
        <path d={`M${-W * 1.5},${biome === 'ocean_boat' ? at(-4).groundY : horizon} H${W * 2.5}`} stroke="#D2DBFF" strokeWidth={4} opacity={0.6} />
        <path d={[rays, ...[-6, -3, -1.4].map((z) => `M${-W},${at(z).groundY} H${W * 2}`)].join(' ')} stroke={tones.detail} strokeWidth={3} opacity={biome === 'ocean_boat' ? 0.7 : 0.22} fill="none" />
        {biome === 'forest' ? [[0.02, -4.5], [0.2, -7], [0.83, -6], [0.98, -3.6]].map(([k, z], i) => pine(W * k, at(z).groundY, at(z).scale * 1.7, mix(tones.far, '#10142C', 0.25), i)) : null}
        {biome === 'desert' ? [[0.1, -4], [0.88, -6]].map(([k, z]) => <path key={k} transform={`translate(${W * k},${at(z).groundY}) scale(${at(z).scale})`} d="M-24,0 V-150 H-86 V-270 H-56 V-180 H-24 V-330 H24 V-220 H56 V-300 H86 V-190 H24 V0 Z" fill="#4E7A52" />) : null}
        {biome === 'ocean_boat' ? <Ink d={linePath([[-W, at(-3.6).groundY - 70], [W * 2, at(-3.6).groundY - 70]])} width={14} seed={61} still /> : null}
      </Layer>
    </>
  );
};

/** Caverna: paredes de rocha, boca clara ao fundo, estalactites e chão em perspectiva. */
const Cave: React.FC<SetProps> = ({ layout, ground, cam, sec, plan }) => {
  const { W, H } = layout;
  const tones = setTones('cave', 'night');
  const back = project2DDepth(plan.geo, -6).groundY;
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={tones.far} />
      <Layer cam={cam} sec={sec} depth={0.45}>
        <path d={`M${W * 0.2},${back} Q${W * 0.18},${back - 620} ${W * 0.5},${back - 660} Q${W * 0.84},${back - 620} ${W * 0.8},${back} Z`} fill="#6E7FC0" />
        <path d={`M${W * 0.28},${back} Q${W * 0.3},${back - 430} ${W * 0.52},${back - 470} Q${W * 0.74},${back - 430} ${W * 0.72},${back} Z`} fill="#9DB0EE" />
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <rect x={-W * 1.5} y={back} width={W * 4} height={H} fill={tones.ground} />
        <path d={`M${-W * 1.5},${back} H${W * 2.5}`} stroke={tones.detail} strokeWidth={6} />
        <path d={Array.from({ length: 16 }, (_, i) => `M${-W * 0.6 + i * W * 0.15},${-H} l${W * 0.05},${H + 360 + hash(i, 6) * 300} l${W * 0.05},${-(H + 360 + hash(i, 6) * 300)} Z`).join(' ')} fill={mix(tones.ground, '#10142C', 0.3)} stroke={tones.detail} strokeWidth={3} />
        {[[0.04, -2], [0.9, -4], [0.16, -5.5]].map(([k, z]) => <path key={k} transform={`translate(${W * k},${project2DDepth(plan.geo, z).groundY}) scale(${project2DDepth(plan.geo, z).scale})`} d="M-150,10 L-110,-90 L-10,-130 L90,-80 L150,10 Z" fill={mix(tones.ground, '#FFFFFF', 0.08)} stroke={tones.detail} strokeWidth={6} />)}
        <path d={`M${-W},${ground + 90} H${W * 2}`} stroke={tones.detail} strokeWidth={4} opacity={0.3} />
      </Layer>
    </>
  );
};

/** Peça de mobília do cômodo, com a base na linha da parede do fundo. */
const Furniture: React.FC<{ piece: RoomPiece; unit: number; seed: number }> = ({ piece, unit, seed }) => {
  const { skin } = usePen();
  const { id, half } = piece;
  const u = unit;
  const box = (x: number, y: number, w: number, h: number, fill: string, r = 8, k = 0) => <Ink d={rectPath(x, -y - h, w, h, r)} fill={fill} seed={seed + k} width={4} still />;
  if (id === 'cross') return (<g>{box(-half, 1.55 * u, half * 2, half * 2, '#FFFFFF', 8)}<path d={`M0,${-1.55 * u - half * 0.3} v${-half * 1.4} M${-half * 0.7},${-1.55 * u - half} h${half * 1.4}`} stroke="#D8444A" strokeWidth={half * 0.42} /></g>);
  if (id === 'bed') return (<g>{box(-half, 0.14 * u, half * 0.12, 0.8 * u, '#8B95A3', 4)}{box(-half, 0.3 * u, half * 2, 0.24 * u, '#F4F7FA', 8, 1)}{box(-half * 0.82, 0.52 * u, half * 0.5, 0.14 * u, '#FFFFFF', 12, 2)}{box(-half * 0.2, 0.32 * u, half * 1.2, 0.3 * u, '#7FB6C9', 10, 3)}{[-0.95, 0.86].map((k, i) => <g key={k}>{box(half * k, 0, half * 0.09, 0.3 * u, '#8B95A3', 3, 4 + i)}</g>)}</g>);
  if (id.startsWith('window')) return (<g>{box(-half, 1.15 * u, half * 2, 1.15 * u, '#3B4A86', 6)}<circle cx={half * 0.4} cy={-2 * u} r={half * 0.16} fill="#F5F1D8" /><Ink d={`M0,${-2.3 * u} V${-1.15 * u} M${-half},${-1.72 * u} H${half}`} seed={seed + 1} still />{box(-half * 1.12, 1.06 * u, half * 2.24, 0.09 * u, '#F4EBD0', 3, 2)}</g>);
  if (id === 'frames') return (<g>{box(-half, 1.5 * u, half * 2, 0.7 * u, skin.paper, 5)}<path d={`M${-half * 0.75},${-1.6 * u} l${half * 0.55},${-0.32 * u} l${half * 0.4},${0.18 * u} l${half * 0.3},${-0.14 * u} l${half * 0.45},${0.28 * u} Z`} fill={skin.shirts[1]} /></g>);
  if (id === 'sofa') return (<g>{box(-half, 0.34 * u, half * 2, 0.62 * u, skin.shirts[1], 22)}{box(-half * 1.06, 0.1 * u, half * 2.12, 0.42 * u, mix(skin.shirts[1], '#FFFFFF', 0.18), 18, 1)}{[-0.9, 0.78].map((k, i) => <g key={k}>{box(half * k, 0, half * 0.12, 0.12 * u, '#5B3A24', 3, 3 + i)}</g>)}</g>);
  if (id === 'floorLamp') return (<g><circle cx={0} cy={-1.55 * u} r={half * 2.4} fill="#FFE9A8" opacity={0.22} />{box(-half * 0.55, 0, half * 1.1, 0.06 * u, '#3A3E48', 3)}<Ink d={linePath([[0, 0], [0, -1.4 * u]])} width={7} seed={seed + 1} still /><Ink d={`M${-half},${-1.38 * u} L${-half * 0.55},${-1.76 * u} H${half * 0.55} L${half},${-1.38 * u} Z`} fill="#FFE27A" seed={seed + 2} still /></g>);
  if (id === 'basin') return (<g>{box(-half * 0.25, 0, half * 0.5, 0.78 * u, '#E8F4F8', 4)}{box(-half, 0.75 * u, half * 2, 0.22 * u, '#FFFFFF', 12, 1)}</g>);
  return (<g>{box(-half, 0.9 * u, half * 2, 0.72 * u, skin.shirts[0], 6)}</g>);
};

/** Cômodo com estrutura: teto, parede do fundo aberta em volta das portas, rodapé e piso em perspectiva. */
const Room2D: React.FC<SetProps> = ({ layout, ground, cam, sec, plan, wet }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const room = room2D(plan, Boolean(wet));
  const { base, unit, ceiling } = room;
  const hall = HALLS[plan.biome || ''];
  const wall = hall ? hall[0] : wet ? '#CBEAF2' : mix(skin.shirts[1], '#EFE6D6', 0.74);
  const floor = setFloor(plan, Boolean(wet));
  const [from, to] = [-W * 1.5, W * 2.5];
  const zones = room.doors.map((d) => ({ x: d.x, w: d.w, h: d.h }));
  const spans = wallSpans(from, to, zones);
  const horizon = project2DDepth(plan.geo, -1e6).groundY;
  const front = ground + 260;
  // Junções do piso: retas que fogem para o ponto de fuga e réguas que se afastam do olho.
  const planks = Array.from({ length: 23 }, (_, i) => {
    const x = W / 2 + (i - 11) * 0.55 * unit;
    const k = (front - horizon) / (base - horizon);
    return `M${x},${base} L${W / 2 + (x - W / 2) * k},${front}`;
  }).join(' ');
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={wall} />
      <Layer cam={cam} sec={sec} depth={1}>
        {spans.map(([l, r]) => <rect key={l} x={l} y={ceiling} width={r - l} height={base - ceiling} fill={wall} />)}
        {room.doors.map((d) => <rect key={d.x} x={d.x - d.w / 2} y={ceiling} width={d.w} height={Math.max(0, base - d.h - ceiling)} fill={wall} />)}
        <rect x={from} y={ceiling - H} width={to - from} height={H} fill={mix(wall, '#1B2140', 0.3)} />
        <Ink d={linePath([[from, ceiling], [to, ceiling]])} width={8} seed={5} still />
        {wet ? <path d={Array.from({ length: 40 }, (_, i) => `M${from + i * 0.5 * unit},${ceiling} V${base}`).join(' ')} stroke="#FFFFFF" strokeWidth={5} /> : null}
        {spans.map(([l, r]) => <rect key={l} x={l} y={base - 0.95 * unit} width={r - l} height={0.95 * unit} fill={mix(wall, '#4A3420', wet ? 0.08 : 0.16)} />)}
        <rect x={from} y={base} width={to - from} height={H} fill={floor} />
        <path d={[planks, ...[-2.4, -1.2, -0.1, 1].map((z) => `M${from},${project2DDepth(plan.geo, z).groundY} H${to}`)].join(' ')} stroke={mix(floor, '#2A1A10', 0.35)} strokeWidth={3} opacity={0.6} fill="none" />
        <path d={`M${from},${base} H${to}`} stroke={mix(floor, '#2A1A10', 0.5)} strokeWidth={5} />
        {spans.map(([l, r]) => <Ink key={l} d={rectPath(l, base - 0.14 * unit, r - l, 0.14 * unit)} fill="#FBF7EE" seed={6} width={3} still />)}
        {room.pieces.map((piece, i) => {
          // No close, mobília que ficaria cortada na borda some junto com o zoom.
          const cut = [-1, 1].some((s) => Math.abs(cam.vx + (piece.x + s * piece.half * (piece.id === 'floorLamp' ? 2.4 : 1.1) - cam.cx) * cam.zoom - W / 2) > W / 2);
          return <g key={piece.id} opacity={cut ? 1 - clamp01((cam.zoom - 1.25) / 0.35) : 1} transform={`translate(${piece.x} ${base})`}><Furniture piece={piece} unit={unit} seed={i * 7 + 70} /></g>;
        })}
      </Layer>
    </>
  );
};

/** Porta em cenário sem cômodo nem torre: um pano de fachada na profundidade dela, para não ficar solta no ar. */
export const DoorFacade: React.FC<{ plan: StagePlan; cam: WorldProps['cam']; sec: number }> = ({ plan, cam, sec }) => {
  const { skin } = usePen();
  const { groundY, scale } = project2DDepth(plan.geo, BACK_WALL_Z);
  const unit = (plan.geo.actorH / 1.8) * scale;
  return (
    <Layer cam={cam} sec={sec} depth={1}>
      {plan.props.filter((p) => p.wall && p.spec.kind === 'door').map((p, i) => (
        <g key={p.spec.id}>
          <Ink d={rectPath(p.x - 1.2 * unit, groundY - 2.95 * unit, 2.4 * unit, 2.95 * unit)} fill={mix(skin.near, '#8A90AC', 0.5)} seed={i + 91} still />
          <Ink d={rectPath(p.x - 1.35 * unit, groundY - 3.12 * unit, 2.7 * unit, 0.2 * unit, 4)} fill={mix(skin.near, '#3A4266', 0.6)} seed={i + 92} still />
        </g>
      ))}
    </Layer>
  );
};

/** Cenário desenhado do lugar da cena. */
export const Set2D: React.FC<SetProps> = (props) => {
  const biome = props.plan.biome;
  // Lugar por dados: sem bioma, a casca é desenhada; terreno e cais reaproveitam o bioma e ganham as âncoras.
  if (props.plan.set && !biome) return <Shell2D {...props} />;
  if (props.plan.set) return <>{biome === 'cave' ? <Cave {...props} /> : <Outdoors {...props} />}<Anchors2D {...props} /></>;
  if (!biome || HALLS[biome]) return <Room2D {...props} />;
  if (biome === 'coast_lighthouse') return <Coast {...props} />;
  return biome === 'cave' ? <Cave {...props} /> : <Outdoors {...props} />;
};
