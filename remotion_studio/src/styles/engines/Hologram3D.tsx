import React, { useLayoutEffect, useMemo } from 'react';
import { useThree } from '@react-three/fiber';
import { ThreeCanvas } from '@remotion/three';
import * as THREE from 'three';
import type { ChartPoint } from '../../types';
import { DrawOnce } from '../DrawOnce';
import { SvgText, clamp01, easeInOut, easeOut, fitText, hash, iconPath, isSeries, mix, numberFont, progress, readable, rectPath, type SceneData } from '../primitives';
import { grid, softHalo, softSky } from '../stage3d/materials/softAtlas';
import type { Box, StageLayout, StyleDefinition } from '../types';

type V3 = [number, number, number];

const DISTANCE = 6;
const PITCH = 0.2;
const FLOOR = -1.42;

/** Enquadramento da projeção: `m` é o ponto da tela em que fica a origem e `ppu`, os pixels por unidade ali. */
export interface HoloView {
  m: { x: number; y: number };
  ppu: number;
}

/** Ponto do mundo em pixels da tela, para os rótulos em SVG acompanharem a geometria. */
function project({ m, ppu }: HoloView, [x, y, z]: V3): [number, number] {
  const up = y * Math.cos(PITCH) - z * Math.sin(PITCH);
  const k = (ppu * DISTANCE) / (DISTANCE - y * Math.sin(PITCH) - z * Math.cos(PITCH));
  return [m.x + x * k, m.y - up * k];
}

const Camera: React.FC<{ view: HoloView; W: number; H: number }> = ({ view, W, H }) => {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  useLayoutEffect(() => {
    camera.fov = (Math.atan(H / (2 * view.ppu * DISTANCE)) * 360) / Math.PI;
    camera.position.set(0, Math.sin(PITCH) * DISTANCE, Math.cos(PITCH) * DISTANCE);
    camera.lookAt(0, 0, 0);
    camera.setViewOffset(W, H, W / 2 - view.m.x, H / 2 - view.m.y, W, H);
    camera.updateProjectionMatrix();
  });
  return null;
};

/** Luz pura: tudo no holograma soma brilho sobre o fundo. */
const Glow: React.FC<{ color: string; opacity?: number; side?: THREE.Side; map?: THREE.Texture }> = ({ color, opacity = 1, side = THREE.FrontSide, map }) => (
  <meshBasicMaterial color={color} map={map || null} transparent opacity={opacity} depthWrite={false} blending={THREE.AdditiveBlending} side={side} toneMapped={false} />
);

/** Fio luminoso: miolo nítido e auréola larga. */
const Ring: React.FC<{ r?: number; tube?: number; arc?: number; color: string; opacity?: number; halo?: number }> = ({ r = 1, tube = 0.008, arc = Math.PI * 2, color, opacity = 1, halo = 0 }) => (
  <>
    <mesh><torusGeometry args={[r, tube, 5, 72, arc]} /><Glow color={color} opacity={opacity} /></mesh>
    {halo ? <mesh><torusGeometry args={[r, tube * 4, 5, 72, arc]} /><Glow color={color} opacity={opacity * halo} /></mesh> : null}
  </>
);

const Wire: React.FC<{ curve: THREE.Curve<THREE.Vector3>; k?: number; r: number; color: string; opacity?: number }> = ({ curve, k = 1, r, color, opacity = 1 }) => {
  const [core, glow] = useMemo(() => [r, r * 2.8].map((radius) => new THREE.TubeGeometry(curve, 72, radius, 7, false)), [curve, r]);
  const count = Math.floor(72 * clamp01(k)) * 7 * 6;
  core.setDrawRange(0, count);
  glow.setDrawRange(0, count);
  return <><mesh geometry={core}><Glow color={color} opacity={opacity} /></mesh><mesh geometry={glow}><Glow color={color} opacity={opacity * 0.22} /></mesh></>;
};

/** Ponto da superfície do globo de raio 1. */
const onGlobe = (lat: number, lon: number, r = 1) => new THREE.Vector3(Math.cos(lat) * Math.sin(lon) * r, Math.sin(lat) * r, Math.cos(lat) * Math.cos(lon) * r);

/** Terras imaginárias em pontos: o globo não finge ser um mapa verdadeiro. */
const LAND = Array.from({ length: 520 }, (_, i) => {
  const lat = Math.asin(1 - (2 * (i + 0.5)) / 520);
  const lon = i * 2.39996;
  const p = onGlobe(lat, lon);
  const mass = Math.sin(p.x * 3.1 + 1) + Math.sin(p.y * 4.2 + p.z * 2.3) + Math.sin(p.z * 3.7 - p.x * 1.6);
  return mass > 0.25 ? p : null;
}).filter((p): p is THREE.Vector3 => p !== null);

const LAND_POINTS = (() => {
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(LAND.flatMap((p) => p.toArray()), 3));
  return g;
})();

const Globe: React.FC<{ color: string; hot: string; opacity: number; k: number }> = ({ color, hot, opacity, k }) => (
  <group scale={0.3 + 0.7 * easeOut(k)}>
    <mesh><sphereGeometry args={[0.985, 32, 24]} /><Glow color={color} opacity={0.07 * opacity} side={THREE.BackSide} /></mesh>
    {[0, 1, 2, 3, 4, 5].map((i) => <group key={i} rotation={[0, (i * Math.PI) / 6, 0]}><Ring color={color} opacity={0.5 * opacity} tube={0.0055} /></group>)}
    {[-0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75].map((y) => <group key={y} position={[0, y, 0]} rotation={[Math.PI / 2, 0, 0]}><Ring r={Math.sqrt(1 - y * y)} color={color} opacity={(y ? 0.45 : 0.85) * opacity} tube={y ? 0.005 : 0.009} /></group>)}
    <points geometry={LAND_POINTS}><pointsMaterial color={mix(color, '#FFFFFF', 0.35)} size={0.034} transparent opacity={0.95 * opacity} depthWrite={false} blending={THREE.AdditiveBlending} /></points>
    {[[0.5, 0.3, 0.1, 1.7], [-0.3, 2.4, 0.45, 3.6], [0.2, 4.2, -0.5, 5.4]].map(([a, b, c, d], i) => <Hop key={i} from={[a, b]} to={[c, d]} color={hot} k={k} opacity={0.75 * opacity} />)}
  </group>
);

/** Salto em arco entre dois pontos do globo. */
const Hop: React.FC<{ from: [number, number]; to: [number, number]; color: string; k: number; opacity: number; r?: number }> = ({ from, to, color, k, opacity, r = 0.011 }) => {
  const key = [...from, ...to].join();
  const curve = useMemo(() => {
    const [a, b] = [onGlobe(...from), onGlobe(...to)];
    const lift = 1.12 + a.distanceTo(b) * 0.3;
    return new THREE.CatmullRomCurve3([0, 0.2, 0.5, 0.8, 1].map((t) => a.clone().lerp(b, t).normalize().multiplyScalar(1 + (lift - 1) * Math.sin(Math.PI * t))));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return <Wire curve={curve} k={k} r={r} color={color} opacity={opacity} />;
};

/** Ícone do roteiro em fio de luz, com espessura. */
const Icon: React.FC<{ icon?: string; color: string; k: number }> = ({ icon, color, k }) => {
  const curves = useMemo(() => {
    const probe = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    return iconPath(icon).split(/(?=M)/).map((sub) => {
      probe.setAttribute('d', sub.trim());
      const len = probe.getTotalLength();
      const n = Math.max(2, Math.ceil(len / 3));
      return new THREE.CatmullRomCurve3(Array.from({ length: n + 1 }, (_, i) => {
        const q = probe.getPointAtLength((len * i) / n);
        return new THREE.Vector3((q.x - 50) / 62, (50 - q.y) / 62, 0);
      }), false, 'catmullrom', 0);
    });
  }, [icon]);
  return <>{[-0.07, 0.07].map((z) => <group key={z} position={[0, 0, z]}>{curves.map((curve, i) => <Wire key={i} curve={curve} k={k} r={0.024} color={color} opacity={z > 0 ? 1 : 0.45} />)}</group>)}</>;
};

/** Barra de luz: miolo translúcido e arestas acesas. */
const Bar: React.FC<{ x: number; h: number; w: number; color: string }> = ({ x, h, w, color }) => {
  const e = 0.012;
  const half = w / 2;
  const edges: [V3, V3][] = [
    ...[-1, 1].flatMap((a) => [-1, 1].map((b): [V3, V3] => [[a * half, h / 2, b * half], [e, h, e]])),
    ...[0, h].flatMap((y) => [-1, 1].flatMap((a): [V3, V3][] => [[[0, y, a * half], [w, e, e]], [[a * half, y, 0], [e, e, w]]])),
  ];
  return (
    <group position={[x, FLOOR, 0]}>
      <mesh position={[0, h / 2, 0]}><boxGeometry args={[w, h, w]} /><Glow color={color} opacity={0.26} /></mesh>
      <mesh position={[0, h, 0]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[w, w]} /><Glow color={color} opacity={0.55} /></mesh>
      {edges.map(([at, size], i) => <mesh key={i} position={at}><boxGeometry args={size} /><Glow color={color} opacity={0.95} /></mesh>)}
    </group>
  );
};

const CHART_W = 2.5;
const CHART_H = 1.75;
const unitText = (p: ChartPoint, t: number) => {
  const v = t >= 1 ? p.value : Number((p.value * t).toFixed(Number.isInteger(p.value) ? 0 : 1));
  return `${v.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}${p.unit && !/^[%°xX]/.test(p.unit) ? ' ' : ''}${p.unit || ''}`;
};

function chartOf(points: ChartPoint[], t: number) {
  const top = Math.max(...points.map((p) => Math.abs(p.value)), 1e-6);
  const step = CHART_W / points.length;
  return points.map((p, i) => {
    const k = easeOut(progress(t, i * 0.1, i * 0.1 + 0.5));
    return { p, k, x: (i - (points.length - 1) / 2) * step, h: Math.max(0.03, (Math.abs(p.value) / top) * CHART_H * k), w: Math.min(0.46, step * 0.58), best: Math.abs(p.value) === top };
  });
}

const PIN: [number, number] = [0.28, 0.32];
const ORIGIN: [number, number] = [-0.3, -0.72];
/** Giro do globo do mapa: chega girando e para com o destino de frente. */
const mapTurn = (t: number) => (1 - easeOut(progress(t, 0, 0.55))) * -2.4;

const percentOf = (data: SceneData) => (data.metric ? Number((data.metric.value.match(/^\s*(\d+(?:[.,]\d+)?)\s*%/) || [])[1]?.replace(',', '.')) : NaN);

export interface HoloProps {
  data: SceneData;
  style: StyleDefinition;
  layout: StageLayout;
  box: Box;
  /** Segundos de cena, construção (0..1) e ênfase (0..1). */
  s: number;
  t: number;
  pulse: number;
}

export function holoView({ box, data }: Pick<HoloProps, 'box' | 'data'>): HoloView {
  const chart = data.kind === 'chart';
  const ppu = Math.min(box.w / (chart ? 3 : 2.75), box.h / (chart ? 3.05 : 2.8));
  return { m: { x: box.x + box.w / 2, y: box.y + box.h * (chart ? 0.46 : 0.44) }, ppu };
}

/** Projeção holográfica em Three.js: piso em perspectiva, globo, anéis orbitais e o dado da cena em volume. */
export const HologramCanvas: React.FC<HoloProps> = (props) => {
  const { data, style, layout: { W, H }, s, t, pulse } = props;
  const p = style.palette;
  const view = holoView(props);
  const chart = data.kind === 'chart';
  const metric = data.kind === 'metric';
  const map = data.kind === 'map';
  const percent = percentOf(data);
  const bars = chart ? chartOf(data.points, t) : [];
  const series = chart && isSeries(data.points);
  const key = JSON.stringify(data.points);
  const line = useMemo(() => (series ? new THREE.CatmullRomCurve3(chartOf(data.points, 9).map((b) => new THREE.Vector3(b.x, FLOOR + b.h, 0)), false, 'catmullrom', 0.12) : null), [key, series]); // eslint-disable-line react-hooks/exhaustive-deps
  const boot = easeOut(progress(s, 0, 0.7));
  const flicker = 0.93 + 0.07 * hash(Math.floor(s * 15), 3);
  const pin = onGlobe(...PIN);
  return (
    <div style={{ position: 'absolute', inset: 0 }}>
      <ThreeCanvas flat frameloop="never" width={W} height={H} dpr={1} gl={{ antialias: true, preserveDrawingBuffer: true }} camera={{ near: 0.1, far: 60, position: [0, 1, DISTANCE] }}>
        <primitive attach="background" object={softSky([p.bg, mix(p.bg, p.accent, 0.1), mix(p.bg, p.accent, 0.03)])} />
        <fog attach="fog" args={[mix(p.bg, p.accent, 0.06), 5.5, 17]} />
        <Camera view={view} W={W} H={H} />
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, FLOOR, -5]}><planeGeometry args={[40, 26]} /><meshBasicMaterial map={grid(mix(p.bg, p.accent, 0.4), mix(p.bg, p.accent, 0.05), 80, 52)} toneMapped={false} /></mesh>
        {/* Projetor no piso: discos graduados e o feixe que sustenta a imagem. */}
        <group position={[0, FLOOR + 0.01, 0]} rotation={[-Math.PI / 2, 0, s * 0.25]}>
          {[1.35, 1.12, 0.6].map((r, i) => <Ring key={r} r={r * boot} color={i === 1 ? p.accent2 : p.accent} opacity={0.8} tube={0.01} halo={0.2} arc={Math.PI * (i === 1 ? 1.55 : 2)} />)}
          {Array.from({ length: 36 }, (_, i) => <mesh key={i} position={[Math.cos((i * Math.PI) / 18) * 1.24 * boot, Math.sin((i * Math.PI) / 18) * 1.24 * boot, 0]} rotation={[0, 0, (i * Math.PI) / 18]}><planeGeometry args={[i % 3 ? 0.06 : 0.13, 0.014]} /><Glow color={p.accent} opacity={0.8} /></mesh>)}
        </group>
        <mesh position={[0, FLOOR + 0.55, 0]}><cylinderGeometry args={[1.2, 0.55, 1.1, 40, 1, true]} /><Glow color={p.accent} opacity={0.075 * boot} side={THREE.DoubleSide} /></mesh>
        <mesh position={[0, 0, -1.4]} scale={5.4}><planeGeometry /><Glow color="#FFFFFF" map={softHalo(mix(p.bg, p.accent, 0.42))} opacity={0.55 * boot} /></mesh>

        <group position={chart ? [0, 1.02, -2.6] : [0, 0, 0]} scale={chart ? 0.62 : 1}>
          <group rotation={[map ? 0.12 : 0.28, map ? mapTurn(t) : s * 0.4, 0.08]}>
            <Globe color={p.accent} hot={p.accent2} opacity={(chart ? 0.4 : metric ? 0.42 : data.kind === 'icon' ? 0.62 : 0.95) * flicker} k={boot} />
            {map ? (
              <>
                <Hop from={ORIGIN} to={PIN} color={p.accent2} k={progress(t, 0.35, 0.85)} opacity={1} r={0.018} />
                <group position={pin} quaternion={new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), pin.clone().normalize())}>
                  {[0.07, 0.07 + pulse * 0.16].map((r, i) => <Ring key={i} r={r * easeOut(progress(t, 0.75, 1))} color={p.accent2} tube={0.012} opacity={i ? 1 - pulse * 0.7 : 1} halo={0.3} />)}
                </group>
              </>
            ) : null}
          </group>
          {[[1.28, 1.25, 0.3, 0.9], [1.42, 1.9, -0.45, -0.6], [1.2, 1.45, 1.1, 0.7]].map(([r, tilt, roll, speed], i) => (
            <group key={i} rotation={[tilt, roll, 0]} scale={boot}>
              <Ring r={r} color={i === 1 ? p.accent2 : p.accent} tube={0.0065} opacity={metric ? 0.4 : 0.75} halo={0.18} />
              <mesh position={[Math.cos(s * speed + i * 2) * r, Math.sin(s * speed + i * 2) * r, 0]}><octahedronGeometry args={[0.04, 0]} /><Glow color="#FFFFFF" /></mesh>
            </group>
          ))}
        </group>

        {data.kind === 'icon' ? <group rotation={[0, Math.sin(s * 0.9) * 0.45, 0]} scale={1 + 0.05 * Math.sin(pulse * Math.PI)}><Icon icon={data.icon} color={mix(p.accent, '#FFFFFF', 0.45)} k={t} /></group> : null}
        {metric ? (
          <group rotation={[0, Math.sin(s * 0.7) * 0.22, 0]}>
            <group rotation={[0, Math.PI, Math.PI / 2]}><Ring r={1.12} tube={0.035} color={p.accent} opacity={0.95} halo={0.18} arc={Math.max(0.01, Math.PI * 2 * (Number.isFinite(percent) ? clamp01(percent / 100) : 1) * easeOut(t))} /></group>
            {Array.from({ length: 60 }, (_, i) => <mesh key={i} position={[Math.sin((i * Math.PI) / 30) * 1.24, Math.cos((i * Math.PI) / 30) * 1.24, 0]} rotation={[0, 0, (-i * Math.PI) / 30]}><boxGeometry args={[0.012, i % 5 ? 0.05 : 0.1, 0.04]} /><Glow color={i % 5 ? p.accent : p.accent2} opacity={0.8 * boot} /></mesh>)}
          </group>
        ) : null}
        {series && line ? (
          <>
            <Wire curve={line} k={easeInOut(progress(t, 0.1, 0.95))} r={0.026} color={p.accent} />
            {bars.map((b, i) => <group key={i}><mesh position={[b.x, FLOOR + b.h / 2, 0]}><boxGeometry args={[0.012, b.h, 0.012]} /><Glow color={p.accent} opacity={0.5} /></mesh><mesh position={[b.x, FLOOR + b.h, 0]}><sphereGeometry args={[0.055, 14, 10]} /><Glow color={b.best ? p.accent2 : '#FFFFFF'} /></mesh></group>)}
          </>
        ) : bars.map((b, i) => <Bar key={i} x={b.x} h={b.h} w={b.w} color={b.best ? p.accent2 : p.accent} />)}
        {Array.from({ length: 34 }, (_, i) => {
          const rise = (s * (0.08 + hash(i, 5) * 0.1) + hash(i, 1)) % 1;
          const a = hash(i, 2) * Math.PI * 2;
          return <mesh key={i} position={[Math.cos(a) * (0.5 + hash(i, 3)), FLOOR + rise * 2.8, Math.sin(a) * (0.5 + hash(i, 3))]}><octahedronGeometry args={[0.013, 0]} /><Glow color={p.accent} opacity={Math.sin(rise * Math.PI) * 0.9} /></mesh>;
        })}
        <DrawOnce />
      </ThreeCanvas>
    </div>
  );
};

/** Leituras nítidas por cima da projeção: números e rótulos presos aos pontos 3D. */
export const HologramLabels: React.FC<HoloProps & { number: React.ReactNode }> = ({ number, ...props }) => {
  const { data, style, layout, box, t } = props;
  const p = style.palette;
  const view = holoView(props);
  const heading = numberFont(style.fonts.heading);
  const ink = readable(p.ink, p.bg);
  const { content: c } = layout;
  const inside = (x: number, w: number) => Math.min(Math.max(x, Math.max(c.x, box.x - 20)), Math.min(c.x + c.w, box.x + box.w + 20) - w);
  if (data.kind === 'metric') return <>{number}</>;
  if (data.kind === 'chart') {
    const bars = chartOf(data.points, t);
    const step = (CHART_W / bars.length) * view.ppu;
    return (
      <>
        {bars.map(({ p: point, k, x, h, best }, i) => {
          const [px, py] = project(view, [x, FLOOR + h, 0]);
          const [, base] = project(view, [x, FLOOR, 0.45]);
          return (
            <g key={i} opacity={clamp01(k * 3)}>
              <SvgText text={unitText(point, k)} box={{ x: px - step * 0.52, y: py - 74, w: step * 1.04, h: 54 }} family={heading} maxSize={best ? 50 : 42} color={best ? '#FFFFFF' : ink} align="center" valign="bottom" stroke={p.bg} strokeWidth={10} />
              <SvgText text={point.label} box={{ x: px - step * 0.48, y: base + 6, w: step * 0.96, h: 62 }} family={style.fonts.body} maxSize={30} color={ink} align="center" stroke={p.bg} strokeWidth={8} />
            </g>
          );
        })}
      </>
    );
  }
  if (data.kind === 'map' && data.map) {
    const turn = new THREE.Euler(0.12, mapTurn(t), 0.08);
    const at = (spot: [number, number]) => project(view, onGlobe(...spot, 1.02).applyEuler(turn).toArray() as V3);
    const tag = (text: string, [px, py]: [number, number], dy: number, show: number, main: boolean) => {
      const fit = fitText(text, style.fonts.heading, box.w * 0.66, 100, main ? 46 : 32);
      const w = fit.width + 44;
      const x = inside(px + (main ? 50 : -w - 10), w);
      const y = py + dy;
      return (
        <g opacity={show}>
          <path d={`M${px},${py} L${x + (main ? 0 : w)},${y + fit.height / 2 + 10}`} stroke={p.accent2} strokeWidth={3} fill="none" />
          <path d={rectPath(x, y, w, fit.height + 22, 4)} fill={mix(p.bg, p.accent, 0.12)} stroke={main ? p.accent2 : p.accent} strokeWidth={3} />
          <SvgText text={text} box={{ x: x + 22, y: y + 11, w: fit.width + 2, h: fit.height + 2 }} family={style.fonts.heading} maxSize={fit.size} color={ink} />
        </g>
      );
    };
    return <>{data.map.origin ? tag(data.map.origin, at(ORIGIN), 60, progress(t, 0.45, 0.6), false) : null}{tag(data.map.label, at(PIN), -130, progress(t, 0.8, 1), true)}</>;
  }
  return null;
};
