import React from 'react';
import * as THREE from 'three';
import { easeOut, progress } from '../../primitives/timing';
import { Halo, Mat, Slab } from '../kit';
import { grid } from '../materials/softAtlas';
import { Barrier, Building, Car, Lamp, Tree } from './pieces';
import { HeightRuler3D, type Mood3D, type World3DProps } from './shared';
import { THEMES } from './themes';
import { LightCone } from './WorldStreet3D';

const DARK = ['xray_dark', 'split_diagram', 'dark_reveal'];
const PAPER = { line: '#AEBFD0', back: '#D3DEE8' };
const NIGHT = { line: '#27466B', back: '#0D1829' };

const day = (sky: string[], k = 1): Mood3D => ({ sky, fog: [sky[1], 18, 46], ambient: ['#F2F7FF', '#B9C3CE', 1.45 * k], sun: ['#FFF1DC', 1.55 * k, 4, 7, 7] });
const night = (k: number): Mood3D => ({ sky: ['#060D18', '#13243C'], fog: ['#0A1424', 12, 34], ambient: ['#BFD8FF', '#1B2A40', 1.15 * k], sun: ['#E8F1FF', 1.25 * k, 4, 7, 7] });

export const STUDIO_MOODS: Record<string, Mood3D> = {
  street: day(['#C9D9E8', '#E4ECF4']),
  studio_paper: day(['#D3DEE9', '#EEF3F8']),
  room: day(['#CFE0E6', '#E9F2F4']),
  xray_dark: night(1),
  split_diagram: night(1.25),
  dark_reveal: night(0.8),
};

/** Fundo infinito: chão, curva e parede numa folha só, com a malha de medição correndo por ela. */
const CYCLORAMA = (() => {
  const [near, back, bend, top] = [9, -5.5, 3.2, 13];
  const steps = 26;
  const flat = near - back;
  const arc = (Math.PI / 2) * bend;
  const total = flat + arc + (top - bend);
  const g = new THREE.PlaneGeometry(44, total, 1, steps * 3);
  const pos = g.attributes.position;
  for (let i = 0; i < pos.count; i += 1) {
    const s = pos.getY(i) + total / 2;
    const a = Math.min(Math.PI / 2, Math.max(0, (s - flat) / bend));
    const z = s < flat ? near - s : back - Math.sin(a) * bend;
    const y = s < flat ? 0 : (1 - Math.cos(a)) * bend + Math.max(0, s - flat - arc);
    pos.setXYZ(i, pos.getX(i), y, z);
  }
  g.computeVertexNormals();
  g.userData.repeat = [44, Math.round(total)];
  return g;
})();

/** Estúdio científico: ciclorama claro ou escuro, luz de três pontos, disco de medição e maquetes brancas. */
export const WorldStudioAnatomy3D: React.FC<World3DProps> = ({ plan, space, sec, vertical, wet, light, hazard }) => {
  const { world } = plan;
  const dark = DARK.includes(world);
  const tone = dark ? NIGHT : PAPER;
  const t = THEMES.studio;
  const half = vertical ? 1.75 : 3.3;
  const [rx, ry] = CYCLORAMA.userData.repeat as [number, number];
  const mark = dark ? '#4F8FD0' : '#8FA6BC';
  const grow = easeOut(progress(sec, 0, 0.7));
  return (
    <>
      {/* Contraluz fria atrás e preenchimento lateral: com o sol da cena, formam a luz de três pontos. */}
      <directionalLight color={dark ? '#6FB2FF' : '#D8E8FF'} intensity={dark ? 2 : 1.3} position={[-4, 5, -6]} />
      <directionalLight color="#FFD9C0" intensity={dark ? 0.25 : 0.4} position={[-6, 2, 5]} />
      <group position={[space.screenX, 0, 0]}>
        <mesh geometry={CYCLORAMA}><Mat color="#FFFFFF" map={grid(tone.line, tone.back, rx, ry)} /></mesh>
        <group position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, 0]} scale={[vertical ? 1 : 1.75, 0.62, 1]}>
          {[2.05, 1.5].map((r, i) => <mesh key={r}><ringGeometry args={[r - 0.02, r + 0.015 - i * 0.01, 72, 1, 0, Math.PI * 2 * Math.max(0.001, grow)]} /><Mat solid color={mark} opacity={0.75} /></mesh>)}
          {Array.from({ length: 48 }, (_, i) => {
            const a = (i / 48) * Math.PI * 2;
            const long = i % 4 === 0;
            return i / 48 <= grow ? <mesh key={i} position={[Math.cos(a) * 1.94, Math.sin(a) * 1.94, 0]} rotation={[0, 0, a]}><planeGeometry args={[long ? 0.18 : 0.09, 0.022]} /><Mat solid color={mark} opacity={0.75} /></mesh> : null;
          })}
        </group>
        {world === 'street' ? (
          <>
            {[-1, 1].flatMap((d) => [0, 1].map((i) => <Building key={`${d}${i}`} t={t} i={i + (d > 0 ? 1 : 0)} x={d * (half * 1.25 + 1.6 + i * 0.5)} z={-5.6 - i * 3.6} turn={-d * 0.6} floors={1 + ((i + (d > 0 ? 1 : 0)) % 2)} w={3} />))}
            {Array.from({ length: 7 }, (_, i) => <Slab key={i} at={[(i - 3) * half * 0.34, 0.014, -1.9]} size={[half * 0.18, 0.014, 1]} color="#FFFFFF" />)}
            <Car t={t} x={-(half - 0.5)} z={-5.4} i={0} turn={0.35} />
            <Tree t={t} sec={sec} x={half + 0.45} z={-4.4} h={2.2} seed={2} />
            <Lamp t={t} x={-(half + 0.35)} z={-3.6} />
          </>
        ) : null}
        {world === 'room' ? (
          <>
            <Slab at={[0, 1.6, -4]} size={[half * 2.2, 3.2, 0.16]} r={0.06} color="#E3EDF1" />
            <Slab at={[half * 0.42, 1.95, -3.88]} size={[1.5, 1.5, 0.08]} r={0.06} color="#D8F2FF" emissive="#D8F2FF" glow={0.55} />
            {wet ? (
              <>
                <Slab at={[-half * 0.55, 0.45, -3.4]} size={[1.1, 0.9, 0.7]} r={0.1} color="#FFFFFF" />
                <Slab at={[-half * 0.55, 2, -3.86]} size={[0.95, 1.2, 0.06]} r={0.08} color="#BFE4EE" emissive="#BFE4EE" glow={0.3} />
                <Slab at={[half * 0.55, 0.32, -3.1]} size={[1.9, 0.64, 0.95]} r={0.22} color="#FFFFFF" />
                <Slab at={[half * 0.55, 0.62, -3.1]} size={[1.62, 0.05, 0.7]} r={0.02} color="#79CDEE" />
              </>
            ) : (
              <>
                <Slab at={[-half * 0.5, 0.36, -3.2]} size={[1.9, 0.5, 0.95]} r={0.16} color="#FFFFFF" />
                <Slab at={[-half * 0.5, 0.82, -3.55]} size={[1.9, 0.8, 0.3]} r={0.14} color="#F1F5F8" />
              </>
            )}
          </>
        ) : null}
        {world === 'studio_paper' ? [-1, 1].map((d) => (
          <group key={d} position={[d * (half + 0.55), 0, -3.2]}>
            <Slab at={[0, 0.55 + (d > 0 ? 0.3 : 0), 0]} size={[1, 1.1 + (d > 0 ? 0.6 : 0), 1]} r={0.08} color="#FFFFFF" />
            <mesh position={[0, d > 0 ? 2.15 : 1.6, 0]} rotation={[sec * 0.25, sec * 0.35, 0]}>{d > 0 ? <icosahedronGeometry args={[0.42, 1]} /> : <torusKnotGeometry args={[0.28, 0.09, 64, 10]} />}<Mat color={d > 0 ? '#7FC4FF' : '#FF8A7D'} /></mesh>
          </group>
        )) : null}
        {hazard ? <><Barrier t={t} x={-half * 0.58} z={-1.6} turn={0.1} /><Barrier t={t} x={half * 0.5} z={-1.8} turn={-0.1} /></> : null}
        {dark ? <Halo at={[0, 1.6, -5]} size={[9, 7, 1]} color="#1E4C80" opacity={0.75} /> : null}
      </group>
      {world === 'xray_dark' ? <HeightRuler3D plan={plan} space={space} grow={easeOut(progress(sec, 0.2, 1))} /> : null}
      {world === 'dark_reveal' ? <LightCone x={light} color="#8FB6E8" /> : null}
    </>
  );
};
