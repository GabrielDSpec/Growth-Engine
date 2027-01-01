import React from 'react';
import { loadedImage, useImages } from '../../components/textureLoader';
import { mix, rectPath } from '../primitives';
import { DOOR_2D_STRETCH, project2DDepth } from '../stage/depth';
import { wallSpans } from '../stage/doorway';
import { ANCHOR_STAND, PODIUM, PODIUM_Z, paintOf, placeAnchors, surfaceFrame, surfaceRect, type AnchorPart, type PlacedAnchor, type ScreenZone } from '../stage/places';
import { BACK_WALL_Z } from '../stage/props';
import { ARCHITECTURE, coversTitle, onScreen2D, type TitleGuard } from '../stage/headline';
import { ACTOR_HEIGHT } from '../stage/contract';
import type { StagePlan } from '../stage/timeline';
import { BlueprintProp2D } from './BlueprintProp2D';
import { Ink, usePen } from './Ink';
import { Layer, type WorldProps } from './worldLayer';

/** Lugar por dados (`stage.set_3d.shell`) em SVG: casca, paleta, luz e âncoras, na perspectiva do palco. */
type PlaceProps = WorldProps & { plan: StagePlan; guard?: TitleGuard };

const ppuOf = (plan: StagePlan) => plan.geo.actorH / ACTOR_HEIGHT;

/** Véu de luz sobre o cenário; o elenco é desenhado depois e não escurece. */
const VEILS: Record<string, [color: string, opacity: number]> = {
  dim_industrial: ['#06121C', 0.2], moonlit: ['#1B2456', 0.2], alarm_tint: ['#C81E1E', 0.18], warm_indoor: ['#FFB45A', 0.07], bright_clinical: ['#FFFFFF', 0.1],
};

const doorsOf = (plan: StagePlan) => plan.props.filter((p) => p.wall && p.spec.kind === 'door');

const Part2D: React.FC<{ part: AnchorPart; unit: number; palette: Record<string, string>; line: string; seed: number }> = ({ part, unit, palette, line }) => {
  const [x, y, w, h, color, shape = 'box'] = part;
  const fill = paintOf(color, palette);
  const ink = { fill, stroke: line, strokeWidth: Math.max(1.6, unit * 0.012) };
  if (shape === 'disc' || shape === 'ball') return <ellipse cx={x * unit} cy={-(y + h / 2) * unit} rx={(w / 2) * unit} ry={(h / 2) * unit} {...ink} />;
  const round = shape === 'cyl' || shape === 'pipe' ? Math.min(w, h) * unit * 0.45 : Math.min(w, h) * unit * 0.08;
  return <rect x={(x - w / 2) * unit} y={-(y + h) * unit} width={w * unit} height={h * unit} rx={round} {...ink} />;
};

const Anchor2D: React.FC<{ placed: PlacedAnchor; plan: StagePlan; palette: Record<string, string>; line: string; seed: number }> = ({ placed, plan, palette, line, seed }) => {
  const { groundY, scale } = project2DDepth(plan.geo, placed.z);
  const unit = ppuOf(plan) * scale;
  const { shape, fx, y, anchor } = placed;
  const lift = shape.stand && anchor.slot !== 'wall_mount' ? ANCHOR_STAND : 0;
  const image = placed.detail.length ? loadedImage(anchor.texture) : null;
  const face = surfaceRect(anchor.surface_detail, shape);
  const parts = image ? surfaceFrame(anchor.surface_detail, placed.detail) : placed.detail;
  return (
    <g data-anchor={anchor.kind} transform={`translate(${(plan.geo.screen / 2) * (1 + fx)} ${groundY - y * unit})`}>
      {lift ? (
        <>
          <Part2D part={[0, 0, shape.w * 1.15, lift - 0.07, 'wall']} unit={unit} palette={palette} line={line} seed={seed} />
          <Part2D part={[0, lift - 0.07, shape.w * 1.3, 0.07, 'trim']} unit={unit} palette={palette} line={line} seed={seed} />
        </>
      ) : null}
      <g transform={`translate(0 ${-lift * unit})`}>
        {anchor.blueprint ? <BlueprintProp2D data={anchor.blueprint} unit={unit * placed.fit} line={line} /> : shape.parts.map((part, i) => <Part2D key={i} part={part} unit={unit} palette={palette} line={line} seed={seed + i} />)}
        {placed.detail.length ? (
          <g data-detail={anchor.surface_detail}>
            {image ? (
              <image href={image} x={(-face.w / 2) * unit} y={-(face.y + face.h) * unit} width={face.w * unit} height={face.h * unit} preserveAspectRatio="xMidYMid slice" style={face.round ? { clipPath: 'ellipse(50% 50%)' } : undefined} />
            ) : null}
            {parts.map((part, i) => <Part2D key={i} part={part} unit={unit} palette={palette} line={line} seed={seed + 20 + i} />)}
          </g>
        ) : null}
      </g>
    </g>
  );
};

/** Âncoras do lugar, do fundo para a frente. No close, o próprio quadro corta as das bordas, como uma lente. */
export const Anchors2D: React.FC<PlaceProps> = ({ plan, cam, sec, guard }) => {
  const { skin } = usePen();
  const place = plan.set;
  useImages((place?.anchors || []).map((a) => a.texture));
  if (!place?.anchors?.length || !place.palette) return null;
  const ppu = ppuOf(plan);
  const half0 = plan.geo.screen / 2 / ppu;
  const wall = project2DDepth(plan.geo, BACK_WALL_Z);
  const doors: ScreenZone[] = doorsOf(plan).map((d) => ({ fx: (d.x - plan.geo.screen / 2) / (plan.geo.screen / 2), half: (d.shape.w * ppu * wall.scale) / plan.geo.screen }));
  const placed = placeAnchors(place.anchors, half0, doors, place.shell || 'room', plan.props.map((p) => p.spec.kind));
  const clear = placed.filter((p) => {
    if (!guard || ARCHITECTURE.includes(p.anchor.kind)) return true;
    const { groundY, scale } = project2DDepth(plan.geo, p.z);
    const unit = ppu * scale;
    const x = (plan.geo.screen / 2) * (1 + p.fx);
    const base = groundY - p.y * unit;
    const lift = p.shape.stand && p.anchor.slot !== 'wall_mount' ? ANCHOR_STAND : 0;
    const box = { left: x - (p.shape.w / 2) * unit, right: x + (p.shape.w / 2) * unit, top: base - (p.shape.h + lift) * unit, bottom: base };
    return !guard.cams.some((at) => coversTitle(onScreen2D(at, box), guard.band));
  });
  return (
    <Layer cam={cam} sec={sec} depth={1}>
      {clear.map((p, i) => <Anchor2D key={p.anchor.id} placed={p} plan={plan} palette={place.palette!} line={skin.line} seed={i * 40 + 200} />)}
    </Layer>
  );
};

/** Casca interior: sala, casco de submarino ou salão com estrado, com o vão das portas aberto. */
export const Shell2D: React.FC<PlaceProps> = (props) => {
  const { layout, ground, cam, sec, plan } = props;
  const { skin } = usePen();
  const { W, H } = layout;
  const place = plan.set!;
  const palette = place.palette!;
  const shell = place.shell || 'room';
  const { groundY: base, scale } = project2DDepth(plan.geo, BACK_WALL_Z);
  const ppu = ppuOf(plan);
  const unit = ppu * scale;
  const middle = plan.geo.screen / 2;
  const ceiling = base - 3.35 * unit;
  const [from, to] = [-W * 1.5, W * 2.5];
  const zones = doorsOf(plan).map((d) => ({ x: d.x, w: d.shape.w * unit, h: d.shape.h * DOOR_2D_STRETCH * unit }));
  const spans = wallSpans(from, to, zones);
  const horizon = project2DDepth(plan.geo, -1e6).groundY;
  const front = ground + 340;
  const toFront = (x: number) => middle + (x - middle) * ((front - horizon) / (base - horizon));
  const joints = Array.from({ length: 23 }, (_, i) => middle + (i - 11) * 0.5 * unit);
  const wallFill = (y: number, h: number, fill: string) => (
    <>
      {spans.map(([l, r]) => <rect key={l} x={l} y={y} width={r - l} height={h} fill={fill} />)}
    </>
  );
  const veil = VEILS[place.lighting || ''];
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={palette.wall} />
      <Layer cam={cam} sec={sec} depth={1}>
        {wallFill(ceiling, base - ceiling, palette.wall)}
        {zones.map((d) => <rect key={d.x} x={d.x - d.w / 2} y={ceiling} width={d.w} height={Math.max(0, base - d.h - ceiling)} fill={palette.wall} />)}
        <rect x={from} y={ceiling - H} width={to - from} height={H} fill={palette.ceiling} />
        <path d={`M${from},${ceiling} H${to}`} stroke={skin.line} strokeWidth={6} />
        {shell === 'room' ? (
          <>
            {wallFill(base - 0.9 * unit, 0.9 * unit, mix(palette.wall, palette.trim, 0.28))}
            {wallFill(base - 0.95 * unit, 0.07 * unit, palette.accent)}
          </>
        ) : null}
        {shell === 'hall_podium' ? (
          <>
            {Array.from({ length: 7 }, (_, i) => middle + (i - 3) * 1.15 * unit)
              .filter((x) => !zones.some((d) => Math.abs(x - d.x) < d.w / 2 + 0.4 * unit))
              .map((x) => <rect key={x} x={x - 0.42 * unit} y={base - 2.75 * unit} width={0.84 * unit} height={2.3 * unit} fill={mix(palette.wall, palette.trim, 0.22)} stroke={palette.trim} strokeWidth={5} />)}
            {wallFill(ceiling, 0.18 * unit, palette.accent)}
          </>
        ) : null}
        {shell === 'hull_tunnel' ? (
          <>
            {[0.75, 1.65, 2.55].map((y) => <path key={y} d={spans.map(([l, r]) => `M${l},${base - y * unit} H${r}`).join(' ')} stroke={mix(palette.wall, '#0B1218', 0.4)} strokeWidth={5} />)}
            {[0.75, 1.65, 2.55].flatMap((y) => Array.from({ length: 13 }, (_, i) => middle + (i - 6) * 0.42 * unit).filter((x) => !zones.some((d) => Math.abs(x - d.x) < d.w / 2)).map((x) => <circle key={`${x}-${y}`} cx={x} cy={base - (y + 0.1) * unit} r={0.022 * unit} fill={palette.trim} />))}
          </>
        ) : null}
        <rect x={from} y={base} width={to - from} height={H} fill={palette.floor} />
        <path d={joints.map((x) => `M${x},${base} L${toFront(x)},${front}`).join(' ')} stroke={mix(palette.floor, '#0B1218', shell === 'hull_tunnel' ? 0.5 : 0.22)} strokeWidth={shell === 'hull_tunnel' ? 6 : 3} fill="none" />
        <path d={[-3, -2.4, -1.8, -1.2, -0.6, 0, 0.6, 1.1].map((z) => `M${from},${project2DDepth(plan.geo, z).groundY} H${to}`).join(' ')} stroke={mix(palette.floor, '#0B1218', shell === 'hull_tunnel' ? 0.5 : 0.22)} strokeWidth={shell === 'hull_tunnel' ? 6 : 3} fill="none" />
        <path d={`M${from},${base} H${to}`} stroke={skin.line} strokeWidth={5} />
        {shell === 'room' ? spans.map(([l, r]) => <Ink key={l} d={rectPath(l, base - 0.12 * unit, r - l, 0.12 * unit)} fill={palette.trim} seed={6} width={3} still />) : null}
        {shell === 'hall_podium' ? wallSpans(from, to, zones).map(([l, r]) => {
          const edge = project2DDepth(plan.geo, PODIUM_Z);
          const top = edge.groundY - PODIUM * ppu * edge.scale;
          return (
            <g key={l}>
              <path d={`M${l},${base - PODIUM * unit} H${r} V${top} H${l} Z`} fill={mix(palette.floor, '#FFFFFF', 0.22)} />
              <Ink d={rectPath(l, top, r - l, edge.groundY - top)} fill={palette.trim} seed={9} width={3} still />
              <path d={`M${l},${top + 4} H${r}`} stroke={palette.accent} strokeWidth={7} />
            </g>
          );
        }) : null}
        {shell === 'hull_tunnel' ? (
          <>
            {/* Costelas do casco: cada uma emoldura a tela na sua profundidade, e o túnel ganha fundo. */}
            {[-3.55, -2.4, -1.1].map((z, i) => {
              const at = project2DDepth(plan.geo, z);
              const u = ppu * at.scale;
              const edge = middle * (0.99 - i * 0.005);
              const [l, r] = [middle - edge, middle + edge];
              const d = `M${l},${at.groundY} V${at.groundY - 2.3 * u} Q${l},${at.groundY - 3.2 * u} ${l + 0.75 * u},${at.groundY - 3.34 * u} H${r - 0.75 * u} Q${r},${at.groundY - 3.2 * u} ${r},${at.groundY - 2.3 * u} V${at.groundY}`;
              return (
                <g key={z} fill="none" strokeLinecap="butt">
                  <path d={d} stroke={skin.line} strokeWidth={0.2 * u + 7} />
                  <path d={d} stroke={mix(palette.trim, '#0B1218', 0.3 - i * 0.1)} strokeWidth={0.2 * u} />
                  <path d={d} stroke={palette.accent} strokeWidth={0.022 * u} strokeDasharray={`${0.03 * u} ${0.3 * u}`} />
                </g>
              );
            })}
          </>
        ) : null}
      </Layer>
      <Anchors2D {...props} />
      {veil ? <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={veil[0]} opacity={veil[1]} /> : null}
    </>
  );
};
