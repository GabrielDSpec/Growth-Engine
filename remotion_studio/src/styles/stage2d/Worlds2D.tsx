import React from 'react';
import { circlePath, clamp01, hash, linePath, mix, rectPath } from '../primitives';
import { cameraTransform, type CameraState } from '../stage/camera';
import type { StageLayout } from '../types';
import { Ink, usePen } from './Ink';

export interface WorldProps {
  layout: StageLayout;
  ground: number;
  cam: CameraState;
  sec: number;
  /** Banheiro com azulejo, quando a cena tem banho. */
  wet?: boolean;
  /** Onde a luz principal cai (x em pixels). */
  light: number;
}

/** Camada do cenário: `depth` 1 acompanha os atores; valores menores ficam ao fundo e se movem menos. */
const Layer: React.FC<{ cam: CameraState; sec: number; depth: number; children: React.ReactNode }> = ({ cam, sec, depth, children }) => (
  <g transform={cameraTransform(cam, sec, depth)}>{children}</g>
);

const CLOUD = 'M-90,20 C-110,-10 -60,-34 -42,-16 C-30,-56 34,-54 40,-18 C70,-34 106,-6 88,20 Z';

/** Silhueta da cidade no horizonte, num caminho só: topo em degraus, com antenas. */
const skyline = (W: number, base: number, unit: number, seed: number) => {
  const step = 118 * unit;
  let d = `M${-W * 0.6},${base}`;
  for (let i = 0; i * step < W * 2.2; i += 1) {
    const x = -W * 0.6 + i * step;
    const y = base - (330 + hash(i, seed) * 430) * unit;
    d += ` L${x},${y}`;
    if (hash(i, seed + 1) > 0.7) d += ` h${step * 0.45} v${-70 * unit} h${step * 0.08} v${70 * unit}`;
    d += ` L${x + step},${y}`;
  }
  return `${d} V${base} Z`;
};

/** Trecho que alguma câmera pode mostrar; o resto nem é desenhado. */
const seen = (x: number, w: number, W: number) => x + w > -W * 0.45 && x < W * 1.45;

const Street: React.FC<WorldProps> = ({ layout, ground, cam, sec }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const unit = layout.vertical ? 1 : 0.85;
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={skin.sky} />
      <Layer cam={cam} sec={sec} depth={0.08}>
        <circle cx={W * 0.82} cy={H * 0.27} r={70 * unit} fill="#FFE27A" />
        {[0, 1, 2].map((i) => {
          const x = ((i * 0.42 + sec * 0.012 + 0.1) % 1.5) * W - W * 0.2;
          return <path key={i} transform={`translate(${x},${H * (0.24 + 0.07 * i)}) scale(${unit})`} d={CLOUD} fill="#FFFFFF" opacity={0.85} />;
        })}
      </Layer>
      <Layer cam={cam} sec={sec} depth={0.2}>
        <path d={skyline(W, ground, unit, 21)} fill={mix(skin.far, skin.sky, 0.66)} />
        {[0, 1].map((i) => <path key={i} transform={`translate(${((i * 0.7 + sec * 0.02 + 0.35) % 1.5) * W - W * 0.2},${H * (0.36 + 0.06 * i)}) scale(${unit * 0.6})`} d={CLOUD} fill="#FFFFFF" opacity={0.6} />)}
      </Layer>
      <Layer cam={cam} sec={sec} depth={0.35}>
        <path
          d={Array.from({ length: 12 }, (_, i) => {
            const w = 190 * unit;
            const h = (260 + hash(i, 4) * 330) * unit;
            return seen((i - 3) * w * 1.04, w, W) ? rectPath((i - 3) * w * 1.04, ground - h, w, h + 40) : '';
          }).join(' ')}
          fill={mix(skin.far, skin.sky, 0.3)}
        />
      </Layer>
      <Layer cam={cam} sec={sec} depth={0.7}>
        {Array.from({ length: 9 }, (_, i) => {
          const w = 300 * unit;
          const x = (i - 2.5) * w * 1.08;
          const h = (300 + hash(i, 9) * 190) * unit;
          const top = ground - 30 - h;
          if (!seen(x, w, W)) return null;
          // Janelas acesas e apagadas em dois desenhos por prédio, não um por janela.
          const panes = [0, 1, 2].flatMap((c) => [0, 1].map((r) => ({ lit: hash(i * 7 + c, r) > 0.55, d: rectPath(x + w * (0.14 + c * 0.27), top + 46 * unit + r * 104 * unit, w * 0.17, 58 * unit) })));
          const glass = (lit: boolean) => panes.filter((q) => q.lit === lit).map((q) => q.d).join(' ');
          return (
            <g key={i}>
              <Ink d={rectPath(x, top, w, h + 40)} fill={mix(skin.near, i % 2 ? skin.far : '#FFFFFF', 0.35)} seed={i + 2} still />
              <path d={glass(true)} fill="#FFE9A8" stroke={skin.stroke ? skin.line : 'none'} strokeWidth={skin.stroke * 0.6} />
              <path d={glass(false)} fill={mix(skin.line, skin.sky, 0.55)} stroke={skin.stroke ? skin.line : 'none'} strokeWidth={skin.stroke * 0.6} />
            </g>
          );
        })}
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <rect x={-W} y={ground - 34} width={W * 3} height={H} fill={mix(skin.ground, '#FFFFFF', 0.35)} />
        <Ink d={linePath([[-W, ground - 34], [W * 2, ground - 34]])} seed={3} still />
        <path d={Array.from({ length: 16 }, (_, i) => `M${(i - 5) * 200 * unit},${ground - 32} l-46,74`).join(' ')} stroke={skin.line} strokeWidth={2.5} strokeOpacity={0.3} />
        <rect x={-W} y={ground + 40} width={W * 3} height={9} fill={mix(skin.ground, skin.line, 0.3)} opacity={0.5} />
        {[-0.3, 0.17, 0.82, 1.28].map((k, i) => (
          <g key={k} transform={`translate(${W * k},${ground - 32}) scale(${unit * (0.9 + (i % 2) * 0.2)})`}>
            <Ink d="M-86,0 C-104,-44 -62,-70 -40,-52 C-28,-92 30,-90 38,-52 C66,-70 100,-40 84,0 Z" fill={mix('#5FAE6B', skin.near, 0.35)} seed={i + 40} still />
          </g>
        ))}
        {[-0.62, 0.02, 0.98, 1.6].map((k, i) => (
          <g key={k} transform={`translate(${W * k},${ground - 26})`}>
            <Ink d={`M0,0 L0,${-560 * unit} Q0,${-610 * unit} ${(i % 2 ? -1 : 1) * 70 * unit},${-606 * unit}`} width={13 * unit} seed={i + 5} still />
            <path d={circlePath((i % 2 ? -1 : 1) * 78 * unit, -596 * unit, 24 * unit, 15 * unit)} fill="#FFE27A" stroke={skin.line} strokeWidth={4} />
          </g>
        ))}
      </Layer>
    </>
  );
};

const Room: React.FC<WorldProps> = ({ layout, ground, cam, sec, wet }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const k = layout.vertical ? 1 : 0.9;
  const wall = wallColor(Boolean(wet), skin);
  const base = ground - 46;
  const tile = 96 * k;
  return (
    <>
      <rect x={-40} y={-40} width={W + 80} height={H + 80} fill={wall} />
      <Layer cam={cam} sec={sec} depth={0.75}>
        {wet ? (
          <>
            <path
              d={[...Array.from({ length: 30 }, (_, i) => `M${(i - 9) * tile},-200 V${base}`), ...Array.from({ length: 22 }, (_, i) => `M${-W},${base - i * tile} H${W * 2}`)].join(' ')}
            stroke="#FFFFFF" strokeWidth={6} fill="none"
            />
            <rect x={-W} y={base - tile * 5} width={W * 3} height={tile * 0.5} fill="#5FA9BD" opacity={0.75} />
            <Ink d={rectPath(W * 0.06, base - tile * 6.6, 230 * k, 16 * k, 6)} fill="#FFFFFF" seed={21} still />
            {[0, 1, 2].map((i) => <Ink key={i} d={rectPath(W * 0.06 + (24 + i * 66) * k, base - tile * 6.6 - (74 + (i % 2) * 24) * k, 42 * k, (74 + (i % 2) * 24) * k, 8)} fill={skin.shirts[i % skin.shirts.length]} seed={22 + i} still />)}
          </>
        ) : (
          <>
            <Ink d={rectPath(W * 0.6, ground - 640 * k, 250 * k, 270 * k)} fill="#BFE6FF" seed={2} still />
            <Ink d={`M${W * 0.6 + 125 * k},${ground - 640 * k} v${270 * k} M${W * 0.6},${ground - 505 * k} h${250 * k}`} seed={3} still />
            <Ink d={rectPath(W * 0.13, ground - 600 * k, 170 * k, 130 * k)} fill={skin.paper} seed={4} still />
            <path d={`M${W * 0.13 + 22 * k},${ground - 494 * k} l${40 * k},${-52 * k} l${32 * k},${34 * k} l${22 * k},${-22 * k} l${32 * k},${40 * k} Z`} fill={skin.shirts[1]} />
          </>
        )}
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <rect x={-W} y={base} width={W * 3} height={H} fill={wet ? '#8FC3D1' : mix(skin.ground, '#C99A6B', 0.6)} />
        <Ink d={linePath([[-W, base], [W * 2, base]])} seed={6} still />
        <rect x={-W} y={base - 20} width={W * 3} height={20} fill="#FFFFFF" opacity={0.65} />
        {wet ? null : <ellipse cx={W * 0.52} cy={ground + 14} rx={W * 0.4} ry={40} fill={mix(skin.shirts[0], '#FFFFFF', 0.6)} opacity={0.7} />}
        {wet ? null : (
          <g>
            <Ink d={rectPath(W * 0.02 - 60, ground - 210 * k, 300 * k, 180 * k, 26)} fill={skin.shirts[1]} seed={7} still />
            <Ink d={rectPath(W * 0.02 - 90, ground - 130 * k, 360 * k, 110 * k, 22)} fill={mix(skin.shirts[1], '#FFFFFF', 0.2)} seed={8} still />
            <Ink d={linePath([[W * 0.95, ground - 20], [W * 0.95, ground - 380 * k]])} width={9} seed={9} still />
            <Ink d={`M${W * 0.95 - 60 * k},${ground - 370 * k} l${26 * k},${-90 * k} h${68 * k} l${26 * k},${90 * k} Z`} fill="#FFE27A" seed={10} still />
          </g>
        )}
      </Layer>
    </>
  );
};

/** Fundo clínico escuro, silhueta anatômica ao fundo e régua de altura; os atores aparecem em raio-X. */
const XrayDark: React.FC<WorldProps> = ({ layout, ground, cam, sec }) => {
  const { W, H } = layout;
  const glow = '#7FDBFF';
  const u = (layout.vertical ? 8.6 : 6.4);
  return (
    <>
      <defs>
        <radialGradient id="vf-xray" cx="0.5" cy="0.48" r="0.62"><stop offset="0" stopColor="#14507A" stopOpacity={0.75} /><stop offset="1" stopColor="#061524" stopOpacity={0} /></radialGradient>
      </defs>
      <rect width={W} height={H} fill="#061524" />
      <rect width={W} height={H} fill="url(#vf-xray)" />
      <Layer cam={cam} sec={sec} depth={0.4}>
        <path d={[...Array.from({ length: 34 }, (_, i) => `M${(i - 8) * 80},-300 V${H + 200}`), ...Array.from({ length: 34 }, (_, i) => `M${-W},${i * 80 - 300} H${W * 2}`)].join(' ')} stroke="#143651" strokeWidth={2} />
        <g transform={`translate(${W / 2},${ground}) scale(${u})`} fill={glow} opacity={0.07}>
          <circle cy={-88} r={11} />
          <path d="M-5,-76 L5,-76 L20,-70 L26,-36 L20,-35 L15,-58 L12,-40 L14,0 L4,0 L0,-34 L-4,0 L-14,0 L-12,-40 L-15,-58 L-20,-35 L-26,-36 L-20,-70 Z" />
        </g>
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <rect x={-W} y={ground} width={W * 3} height={H} fill="#0A2236" />
        <path d={`M${-W},${ground} H${W * 2}`} stroke={glow} strokeWidth={4} />
      </Layer>
      <rect y={((sec * 0.28) % 1) * ground} width={W} height={5} fill={glow} opacity={0.35} />
    </>
  );
};

const DarkReveal: React.FC<WorldProps> = ({ layout, ground, cam, sec, light }) => {
  const { W, H } = layout;
  const flick = 0.85 + 0.15 * Math.sin(sec * 9) * Math.sin(sec * 23);
  return (
    <>
      <rect width={W} height={H} fill="#070A14" />
      <defs>
        <linearGradient id="vf-cone" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#5E7BC4" stopOpacity={0.5} /><stop offset="1" stopColor="#5E7BC4" stopOpacity={0.06} /></linearGradient>
        <radialGradient id="vf-pool"><stop offset="0" stopColor="#7E9BE6" stopOpacity={0.6} /><stop offset="1" stopColor="#7E9BE6" stopOpacity={0} /></radialGradient>
      </defs>
      <Layer cam={cam} sec={sec} depth={1}>
        <path d={`M${light - 60},${-H * 0.6} L${light + 60},${-H * 0.6} L${light + W * 0.36},${ground} L${light - W * 0.36},${ground} Z`} fill="url(#vf-cone)" opacity={flick} />
        <ellipse cx={light} cy={ground} rx={W * 0.42} ry={46} fill="url(#vf-pool)" opacity={flick} />
      </Layer>
    </>
  );
};

const StudioPaper: React.FC<WorldProps> = ({ layout, ground, cam, sec }) => {
  const { skin } = usePen();
  const { W, H } = layout;
  const k = layout.vertical ? 1 : 0.9;
  return (
    <>
      <Layer cam={cam} sec={sec} depth={0.22}>
        <path d={`M${-W},${ground - 130} Q${-W * 0.1},${ground - 330} ${W * 0.34},${ground - 190} T${W * 1.1},${ground - 230} T${W * 2},${ground - 170} L${W * 2},${H} L${-W},${H} Z`} fill={mix(skin.near, skin.sky, 0.68)} />
        {[0, 1].map((i) => <path key={i} transform={`translate(${((i * 0.75 + sec * 0.014 + 0.3) % 1.5) * W - W * 0.2},${ground - (560 - i * 130) * k}) scale(${k * 0.8})`} d={CLOUD} fill={mix(skin.sky, '#FFFFFF', 0.6)} />)}
      </Layer>
      <Layer cam={cam} sec={sec} depth={0.5}>
        <path d={`M${-W},${ground - 60} Q${W * 0.1},${ground - 200} ${W * 0.55},${ground - 80} T${W * 2},${ground - 120} L${W * 2},${H} L${-W},${H} Z`} fill={mix(skin.near, skin.sky, 0.35)} />
      </Layer>
      <Layer cam={cam} sec={sec} depth={1}>
        <path d={`M${-W},${ground - 24} Q${W / 2},${ground - 50} ${W * 2},${ground - 24} L${W * 2},${H * 1.4} L${-W},${H * 1.4} Z`} fill={skin.near} />
        <Ink d={`M${-W},${ground - 24} Q${W / 2},${ground - 50} ${W * 2},${ground - 24}`} seed={3} still />
        {[0.03, 0.97].map((x, i) => {
          const sway = Math.sin(sec * 1.1 + i * 2) * 1.6;
          return (
            <g key={x} transform={`translate(${W * x},${ground - 26}) rotate(${sway}) scale(${k})`}>
              <Ink d={rectPath(-13, -150, 26, 154)} fill="#8A5A3B" seed={i + 4} still />
              <Ink d={circlePath(0, -205, 82 + i * 12)} fill={mix(skin.near, skin.shirts[1], 0.55)} seed={i + 6} still />
            </g>
          );
        })}
      </Layer>
    </>
  );
};

const WORLDS: Record<string, React.FC<WorldProps>> = { street: Street, room: Room, xray_dark: XrayDark, dark_reveal: DarkReveal, studio_paper: StudioPaper };

export const World2D: React.FC<WorldProps & { id: string }> = ({ id, ...props }) => {
  const Scene = WORLDS[id] || StudioPaper;
  return <Scene {...props} />;
};

const wallColor = (wet: boolean, skin: ReturnType<typeof usePen>['skin']) => (wet ? '#CBEAF2' : mix(skin.near, '#FFFFFF', 0.55));

/** Cor de fundo do cenário; vazio quando ele deixa ver o fundo do próprio estilo. */
export function backColor(id: string, wet: boolean, skin: ReturnType<typeof usePen>['skin']): string {
  if (id === 'street') return skin.sky;
  if (id === 'room') return wallColor(wet, skin);
  if (id === 'xray_dark' || id === 'split_diagram') return '#061524';
  return id === 'dark_reveal' ? '#070A14' : '';
}

/** Cor do chão que desce até a base da tela e serve de fundo para a legenda. */
export function floorColor(id: string, wet: boolean, skin: ReturnType<typeof usePen>['skin']): string {
  if (id === 'street') return mix(skin.ground, '#FFFFFF', 0.35);
  if (id === 'room') return wet ? '#8FC3D1' : mix(skin.ground, '#C99A6B', 0.6);
  if (id === 'xray_dark' || id === 'split_diagram') return '#0A2236';
  if (id === 'dark_reveal') return '#070A14';
  return skin.near;
}

/** Primeiro plano abaixo da legenda: completa o quadro onde a interface dos Shorts cobre a tela. */
export const Foreground: React.FC<{ world: string; W: number; H: number; top: number }> = ({ world, W, H, top }) => {
  const { skin } = usePen();
  if (world === 'street') {
    return (
      <g>
        <rect y={top} width={W} height={H - top} fill={mix(skin.line, skin.ground, 0.35)} />
        <rect y={top} width={W} height={26} fill={mix(skin.ground, '#FFFFFF', 0.6)} stroke={skin.line} strokeWidth={5} />
        {[0, 1, 2, 3].map((i) => <path key={i} d={`M${i * 320 - 60},${top + 210} h170 l-26,34 h-170 Z`} fill="#FFFFFF" opacity={0.85} />)}
      </g>
    );
  }
  if (world === 'room') {
    return <path d={[0, 1, 2, 3].map((i) => `M0,${top + i * 110} H${W} M${((i % 2) + 1) * 300},${top + i * 110} v110 M${((i % 2) + 1) * 300 + 420},${top + i * 110} v110`).join(' ')} stroke="#FFFFFF" strokeWidth={5} opacity={0.35} fill="none" />;
  }
  if (world === 'studio_paper') {
    return (
      <g stroke={mix(skin.near, skin.line, 0.45)} strokeWidth={6} strokeLinecap="round" fill="none">
        {Array.from({ length: 11 }, (_, i) => <path key={i} d={`M${hash(i, 1) * W},${top + hash(i, 2) * (H - top - 60)} q-8,-20 -18,-26 m18,26 q0,-24 4,-36 m-4,36 q8,-18 20,-22`} />)}
      </g>
    );
  }
  return null;
};

export const isDarkWorld = (id: string) => id === 'xray_dark' || id === 'dark_reveal' || id === 'split_diagram';

export const fadeIn = (sec: number, start: number, span = 0.35) => clamp01((sec - start) / span);
