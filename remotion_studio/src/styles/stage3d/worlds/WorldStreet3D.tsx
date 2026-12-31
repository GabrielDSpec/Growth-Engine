import React, { useMemo } from 'react';
import * as THREE from 'three';
import { easeOut, hash, progress } from '../../primitives/timing';
import { doorZones, placeDressing, ROOMS, wallSpans } from '../../stage/doorway';
import { Block, Mat, Swarm, type Bit, useLook } from '../kit';
import { haloTexture, texel } from '../materials/pixelAtlas';
import { Bench, Bin, Hydrant, Pendant, Planter, PottedPlant, RoadSign, Skyline, WallClock, BathKit } from './dressing';
import { HeightRuler3D, Vestibule, type Mood3D, type World3DProps } from './shared';

export const STREET_MOODS: Record<string, Mood3D> = {
  street: { sky: ['#140D3A', '#2E1660', '#6A2482', '#C23C86', '#FF7A5C', '#FFB061', '#FFDC8C'], fog: ['#B4487F', 9, 46], ambient: ['#E8D2FF', '#5A3A5E', 2.1], sun: ['#FFC58A', 2, -4, 5, 5] },
  room: { sky: ['#2A2140', '#2A2140'], fog: ['#2A2140', 12, 40], ambient: ['#FFF1DC', '#7A5A48', 2.2], sun: ['#FFDFAE', 1.7, 4, 6, 6] },
  xray_dark: { sky: ['#020814', '#061D33'], fog: ['#04121F', 7, 20], ambient: ['#9BE4FF', '#0B2740', 1.6], sun: ['#7FDBFF', 0.8, 2, 5, 4] },
  split_diagram: { sky: ['#0A1626', '#102A44'], fog: ['#0A1626', 9, 24], ambient: ['#F0EAFF', '#3A3550', 2.4], sun: ['#FFFFFF', 1.6, 3, 5, 6] },
  dark_reveal: { sky: ['#04050D', '#0A0D22'], fog: ['#060818', 6, 24], ambient: ['#6A7BD0', '#0B0E20', 0.85], sun: ['#8FA6EA', 0.5, -3, 5, 4] },
  studio_paper: { sky: ['#1A1440', '#3B2A7E', '#6C3FA8'], fog: ['#3B2A7E', 11, 30], ambient: ['#F1E6FF', '#5B4590', 2.2], sun: ['#FFE2B0', 1.9, -3, 6, 6] },
};

/** Entardecer de cada console: o de 32 bits some na neblina fria; o de 128 bits é dourado e poeirento. */
export const CONSOLE_STREETS: Record<string, Mood3D> = {
  ps1: { sky: ['#1B222C', '#2E3A46', '#4B5A66', '#66757E'], fog: ['#56646E', 6, 22], ambient: ['#C6D4DE', '#4A4E56', 1.7], sun: ['#E6DCC6', 1.1, -4, 5, 5] },
  ps2: { sky: ['#4A4A34', '#7A6A3C', '#B08A48', '#DDA956', '#FFD58A'], fog: ['#A98A50', 8, 38], ambient: ['#FFEFCB', '#5A4A32', 2], sun: ['#FFCF86', 2.1, -4, 5, 5] },
};

const Sign: React.FC<{ x: number; z: number; color: string; turn: number }> = ({ x, z, color, turn }) => (
  <group position={[x, 2.5, z]} rotation={[0, turn, 0]}>
    <mesh><boxGeometry args={[1.5, 0.5, 0.12]} /><Mat solid color={color} /></mesh>
    <mesh position={[0, 0, 0.1]}><planeGeometry args={[3, 1.8]} /><Mat solid additive map={haloTexture(color)} opacity={0.7} /></mesh>
  </group>
);

const Palm: React.FC<{ x: number; z: number; h: number; sec: number; seed: number }> = ({ x, z, h, sec, seed }) => (
  <group position={[x, 0, z]}>
    <mesh position={[0, h / 2, 0]} rotation={[0, 0, 0.04]}><cylinderGeometry args={[0.07, 0.13, h, 6]} /><Mat map={texel('log', 1, 4)} /></mesh>
    {Array.from({ length: 7 }, (_, i) => (
      <group key={i} position={[0, h, 0]} rotation={[0, (i / 7) * Math.PI * 2 + seed, Math.sin(sec * 1.4 + seed + i) * 0.05 - 0.45]}>
        <mesh position={[0.62, 0, 0]} scale={[1, 0.12, 0.3]}><octahedronGeometry args={[0.68, 0]} /><Mat map={texel('leaves')} color="#8FE08A" /></mesh>
      </group>
    ))}
  </group>
);

const Lamp: React.FC<{ x: number; z: number; color?: string }> = ({ x, z, color = '#FFD98A' }) => {
  const d = Math.sign(-x);
  return (
    <group position={[x, 0, z]}>
      <Block at={[0, 1.6, 0]} size={[0.09, 3.2, 0.09]} tex="metal" />
      <Block at={[d * 0.35, 3.2, 0]} size={[0.8, 0.07, 0.09]} tex="metal" />
      <mesh position={[d * 0.7, 3.12, 0]}><boxGeometry args={[0.3, 0.1, 0.18]} /><Mat solid color={color} /></mesh>
      <mesh position={[d * 0.7, 3.05, 0.1]}><planeGeometry args={[1.7, 1.7]} /><Mat solid additive map={haloTexture(color)} opacity={0.6} /></mesh>
    </group>
  );
};

const Car: React.FC<{ x: number; z: number; color: string; turn: number }> = ({ x, z, color, turn }) => (
  <group position={[x, 0, z]} rotation={[0, turn, 0]}>
    <Block at={[0, 0.42, 0]} size={[1.05, 0.38, 2.3]} color={color} />
    <Block at={[0, 0.74, -0.1]} size={[0.9, 0.34, 1.2]} tex="glass" color="#5A6A90" />
    <Block at={[0, 0.93, -0.1]} size={[0.92, 0.06, 1.15]} color={color} />
    {[-1, 1].map((a) => [-1, 1].map((b) => <mesh key={`${a}${b}`} position={[a * 0.48, 0.23, b * 0.72]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[0.23, 0.23, 0.18, 8]} /><Mat color="#17161F" /></mesh>))}
    {[-1, 1].map((a) => <mesh key={a} position={[a * 0.36, 0.45, 1.16]}><boxGeometry args={[0.2, 0.12, 0.04]} /><Mat solid color="#FFF3C4" /></mesh>)}
  </group>
);

/** Barreira listrada de área isolada. */
const Barrier: React.FC<{ x: number; z: number; turn?: number }> = ({ x, z, turn = 0 }) => (
  <group position={[x, 0, z]} rotation={[0, turn, 0]}>
    <Block at={[0, 0.62, 0]} size={[1.3, 0.24, 0.08]} tex="stripes" repeat={[4, 1]} />
    <Block at={[0, 0.32, 0]} size={[1.3, 0.16, 0.08]} tex="stripes" repeat={[4, 1]} />
    {[-0.5, 0.5].map((d) => <Block key={d} at={[d, 0.37, -0.05]} size={[0.08, 0.74, 0.08]} tex="metal" />)}
  </group>
);

/** Avenida que recua até o horizonte: prédios, palmeiras, postes, carros e o sol no ponto de fuga. */
const Avenue: React.FC<World3DProps & { night: boolean }> = ({ sec, night, hazard, vertical }) => {
  const edge = vertical ? 2.5 : 3.7;
  const era = useLook().shader?.key;
  const foggy = era === 'ps1';
  const blocks = useMemo(
    () => [-1, 1].flatMap((side) => Array.from({ length: 9 }, (_, i) => {
      const w = 3 + hash(i, side + 4) * 1.2;
      const h = 4.5 + hash(i, side + 9) * (i > 3 ? 11 : 6);
      return { side, i, w, h, z: -1.5 - i * 4.4, x: side * (edge + 1.7 + w / 2), color: ['#C58BD0', '#8FA3E0', '#E0A08F', '#9FC0C8'][Math.floor(hash(i, side + 20) * 4)] };
    })),
    [edge]
  );
  const dashes: Bit[] = useMemo(() => Array.from({ length: 14 }, (_, i) => ({ p: [0, 0.012, 3 - i * 3.2], s: [0.16, 0.01, 1.5] })), []);
  const zebra: Bit[] = useMemo(() => Array.from({ length: 12 }, (_, i) => ({ p: [(i - 5.5) * edge * 0.17, 0.014, -2.4], s: [edge * 0.09, 0.01, 1.3] })), [edge]);
  return (
    <group>
      <mesh position={[0, 0, -16]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[edge * 2, 46]} /><Mat map={texel('asphalt', 10, 60)} color={night ? '#7D84B8' : '#D8C6E0'} /></mesh>
      <Swarm bits={dashes} shape="cube"><Mat color="#FFE9A8" emissive="#FFE9A8" glow={night ? 0.05 : 0.25} /></Swarm>
      <Swarm bits={zebra} shape="cube"><Mat color="#F4EEFF" /></Swarm>
      {[-1, 1].map((d) => <Block key={d} at={[d * (edge + 6), 0.03, -16]} size={[12, 0.2, 46]} tex="sidewalk" repeat={[12, 40]} color={night ? '#6C74A8' : '#E8DDF2'} />)}
      {blocks.map((b) => (
        <group key={`${b.side}${b.i}`} position={[b.x, b.h / 2 + 0.1, b.z]}>
          <mesh>
            <boxGeometry args={[b.w, b.h, 3.9]} />
            <Mat map={texel('window', 2, Math.max(1, Math.round(b.h / 2.6)))} color={night ? '#59629C' : b.color} emissive="#FFC46B" glow={night ? 0.5 : 0.75} emissiveMap={texel('window_glow', 2, Math.max(1, Math.round(b.h / 2.6)))} />
          </mesh>
          <Block at={[-b.side * 0.04, -b.h / 2 + 0.55, 0.02]} size={[b.w + 0.06, 1.1, 3.94]} tex="brick" repeat={[5, 1]} color={night ? '#5B4A70' : '#E2B7C4'} />
          <Block at={[0, b.h / 2, 0]} size={[b.w + 0.2, 0.18, 4.05]} tex="concrete" />
        </group>
      ))}
      {[0, 1, 2, 3].flatMap((i) => [-1, 1].map((d) => (i % 2 === (d > 0 ? 0 : 1)
        ? <Palm key={`${i}${d}`} x={d * (edge + 0.45)} z={-3 - i * 4.6} h={3.2 + hash(i, d + 3)} sec={sec} seed={i + d} />
        : <Lamp key={`${i}${d}`} x={d * (edge + 0.35)} z={-3 - i * 4.6} color={night ? '#9FC0FF' : undefined} />)))}
      <Sign x={-(edge + 1.6)} z={-3.4} color="#FF3D9A" turn={Math.PI / 2 - 0.35} />
      <Sign x={edge + 1.6} z={-7.8} color="#35D6FF" turn={-Math.PI / 2 + 0.35} />
      <Skyline color={night ? '#0D1230' : foggy ? '#3C4852' : '#8A6236'} z={-42} wide={vertical ? 30 : 60} low={1.6} high={vertical ? 5.5 : 5} glow={night ? '#8FA6EA' : '#FFC46B'} />
      <Bench x={-(edge + 0.7)} z={-2.7} turn={Math.PI / 2 - 0.25} wood="#8A5A3B" metal="#2A2A36" />
      <Hydrant x={edge + 0.25} z={-1.6} color="#E8453A" />
      <Bin x={edge + 0.45} z={-4.3} color="#3F6F6A" />
      <Planter x={-(edge + 0.6)} z={-6.4} box="#7A5236" leaf="#2F8F4A" blooms={['#FF6FAE', '#FFD21F']} />
      <Planter x={edge + 0.65} z={-6.1} box="#7A5236" leaf="#2F8F4A" blooms={['#FFD21F', '#FF6FAE']} />
      <RoadSign x={edge + 0.2} z={-10.5} kind="warn" turn={-0.2} />
      <RoadSign x={-(edge + 0.2)} z={-9.4} kind="way" turn={0.2} />
      <mesh position={[edge * 0.45, 0.016, 0.9]} rotation={[-Math.PI / 2, 0, 0]}><circleGeometry args={[0.34, 12]} /><Mat map={texel('metal', 2, 2)} color="#6A6478" /></mesh>
      <Car x={-(edge - 0.75)} z={-5.6} color="#D8453B" turn={0.05} />
      <Car x={edge - 0.8} z={-10.5} color="#3FA7C9" turn={Math.PI - 0.05} />
      {night || foggy ? null : (
        <group position={[0, 5.4, -44]}>
          <mesh><circleGeometry args={[4.2, 18]} /><Mat solid color="#FFE08A" fog={false} /></mesh>
          <mesh position={[0, 0, -0.2]}><planeGeometry args={[24, 24]} /><Mat solid additive map={haloTexture('#FF9A5B')} fog={false} /></mesh>
        </group>
      )}
      {hazard ? <><Barrier x={-edge * 0.42} z={-1.5} turn={0.12} /><Barrier x={edge * 0.36} z={-1.7} turn={-0.1} /></> : null}
    </group>
  );
};

const Room: React.FC<World3DProps> = ({ wet, vertical, plan }) => {
  // Com porta ou espelho preso, a face da parede vai para -3,75 e leva junto o que está nela.
  const back = plan.props.some((p) => p.wall) ? -1.25 : 0;
  const half = vertical ? 2.3 : 4;
  const wall = wet ? 'tile' : 'wallpaper';
  // Com porta, a parede abre um vão e o que ficaria na frente dele muda de lugar ou sai.
  const zones = doorZones(plan);
  const at = placeDressing(ROOMS.street(half, wet), zones, half);
  const spans = wallSpans(-half, half, zones);
  const strip = (y: number, z: number, h: number, d: number, props: { tex?: 'sea_tile' | 'dark_planks'; color?: string }) => spans.map(([l, r]) => (
    <Block key={`${y}${l}`} at={[(l + r) / 2, y, z]} size={[r - l, h, d]} {...props} repeat={props.tex ? [(r - l) * 2, 1] : undefined} />
  ));
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 1.5 + back / 2]}><planeGeometry args={[half * 2, 9 - back]} /><Mat map={texel(wet ? 'sea_tile' : 'planks', wet ? half * 3 : half * 2, wet ? 12 : 8)} /></mesh>
      {[-1, 1].map((d) => <Block key={d} at={[d * (half + 0.1), 2.6, 1.2 + back / 2]} size={[0.2, 5.2, 7.8 - back]} tex={wall} repeat={[7, 5]} color="#D9D2E6" />)}
      {zones.map((zone) => <Vestibule key={zone.x} zone={zone} face={-2.5 + back} />)}
      <group position={[0, 0, back]}>
      {spans.map(([l, r]) => <Block key={l} at={[(l + r) / 2, 2.6, -2.6]} size={[r - l, 5.2, 0.2]} tex={wall} repeat={[r - l, 5]} />)}
      {zones.map((zone) => <Block key={zone.x} at={[zone.x, (zone.h + 5.2) / 2, -2.6]} size={[zone.w, 5.2 - zone.h, 0.2]} tex={wall} repeat={[zone.w, 3]} />)}
      {strip(0.12, -2.46, 0.24, 0.1, { tex: wet ? 'sea_tile' : 'dark_planks' })}
      {at.window !== null ? (
        <group position={[at.window, 2.35, -2.46]}>
          <Block at={[0, 0, 0]} size={[1.5, 1.3, 0.1]} tex="dark_planks" />
          <mesh position={[0, 0, 0.06]}><planeGeometry args={[1.3, 1.1]} /><Mat solid map={texel('window', 2, 2)} color="#FFC9A0" /></mesh>
          <Block at={[0, 0, 0.08]} size={[0.07, 1.1, 0.05]} tex="dark_planks" />
        </group>
      ) : null}
      {wet ? (
        <>
          {at.basin !== null ? (
            <group position={[at.basin, 0, -2.1]}>
              <mesh position={[0, 0.42, 0]}><cylinderGeometry args={[0.12, 0.2, 0.84, 7]} /><Mat map={texel('metal')} /></mesh>
              <Block at={[0, 0.92, 0]} size={[0.8, 0.2, 0.5]} color="#F4FAFC" />
              <Block at={[0, 1.95, -0.38]} size={[0.85, 1.05, 0.06]} tex="glass" color="#CFEFFF" />
            </group>
          ) : null}
          <BathKit w={half} wall={-2.44} towel="#FF7A59" mat="#F2C46B" towelX={at.towel} bottlesX={at.bottles} />
          {strip(1.2, -2.48, 0.16, 0.05, { color: '#3F8F9A' })}
          {at.tub !== null ? (
            <group position={[at.tub, 0, -1.95]}>
              <Block at={[0, 0.3, 0]} size={[1.5, 0.6, 0.85]} color="#F4FAFC" />
              <Block at={[0, 0.61, 0]} size={[1.3, 0.02, 0.65]} tex="water" />
            </group>
          ) : null}
        </>
      ) : (
        <>
          {at.sofa !== null ? (
            <group position={[at.sofa, 0, -2]}>
              <Block at={[0, 0.35, 0]} size={[1.7, 0.4, 0.8]} color="#B8456B" />
              <Block at={[0, 0.8, -0.32]} size={[1.7, 0.7, 0.2]} color="#A33A5E" />
            </group>
          ) : null}
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.012, 0.1]}><planeGeometry args={[half * 1.5, 2.2]} /><Mat map={texel('wallpaper', 5, 1)} color="#E07A8C" /></mesh>
          <Pendant x={-half * 0.1} y={3.4} z={-1.2} color="#FFB347" />
          {at.clock !== null ? <WallClock x={at.clock} y={2.6} z={-2.46} rim="#6B4527" /> : null}
          <PottedPlant x={-half * 0.93} z={-1.3} pot="#C4623F" leaf="#3F9A52" />
          {at.picture !== null ? <group position={[at.picture, 2.3, -2.46]}><Block at={[0, 0, 0]} size={[0.95, 0.7, 0.06]} tex="dark_planks" /><mesh position={[0, 0, 0.04]}><planeGeometry args={[0.8, 0.55]} /><Mat map={texel('sun')} color="#FF9A6B" /></mesh></group> : null}
          {at.shelf !== null ? <Block at={[at.shelf, 1, -2.2]} size={[0.8, 2, 0.5]} tex="shelf" repeat={[1, 2]} /> : null}
        </>
      )}
      </group>
    </group>
  );
};

const Lab: React.FC<World3DProps & { ruler: boolean }> = ({ plan, space, sec, ruler }) => (
  <group>
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, -6]}><planeGeometry args={[30, 28]} /><Mat map={texel('grid', 30, 28)} emissive="#2E9FD0" glow={0.5} emissiveMap={texel('grid', 30, 28)} /></mesh>
    <mesh position={[0, 5, -4.2]}><planeGeometry args={[30, 10]} /><Mat map={texel('grid', 30, 10)} emissive="#2E9FD0" glow={0.35} emissiveMap={texel('grid', 30, 10)} /></mesh>
    {ruler ? (
      <>
        <group position={[-space.screenX, 0, 0]}><HeightRuler3D plan={plan} space={space} grow={easeOut(progress(sec, 0.2, 1))} /></group>
        <mesh position={[0, 1.05 + Math.sin(sec * 1.6) * 0.95, 0]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[14, 1.6]} /><Mat solid additive color="#1F6F94" opacity={0.5} side={THREE.DoubleSide} fog={false} /></mesh>
      </>
    ) : null}
  </group>
);

/** Pódio de seleção de personagem: fundo neutro das cenas sem cenário. */
const Podium: React.FC<World3DProps> = ({ sec, vertical }) => (
  <group>
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.32, -8]}><planeGeometry args={[60, 40]} /><Mat map={texel('grid', 40, 26)} color="#C9A8FF" emissive="#FF3D9A" glow={0.35} emissiveMap={texel('grid', 40, 26)} /></mesh>
    <mesh position={[0, -0.15, 0]} scale={[vertical ? 1 : 1.9, 1, 1]}><cylinderGeometry args={[2.3, 2.45, 0.3, 20]} /><Mat map={texel('concrete', 6, 1)} color="#D8C8FF" /></mesh>
    <mesh position={[0, -0.04, 0]} scale={[vertical ? 1 : 1.9, 1, 1]} rotation={[Math.PI / 2, 0, 0]}><torusGeometry args={[2.34, 0.05, 4, 22]} /><Mat solid color="#FFB800" /></mesh>
    {Array.from({ length: 9 }, (_, i) => {
      const a = i * 2.1 + sec * 0.12;
      return <mesh key={i} position={[Math.cos(a) * (5 + (i % 3)), 1.6 + (i % 4) * 1.3 + Math.sin(sec + i) * 0.2, -6 - (i % 3) * 2]} rotation={[sec * 0.4 + i, sec * 0.3, 0]}><octahedronGeometry args={[0.35 + (i % 3) * 0.15, 0]} /><Mat color={i % 2 ? '#FF3D9A' : '#FFB800'} emissive={i % 2 ? '#FF3D9A' : '#FFB800'} glow={0.3} /></mesh>;
    })}
  </group>
);

/** Cone de luz que recorta o ator no escuro. */
export const LightCone: React.FC<{ x: number; color?: string }> = ({ x, color = '#5C70C8' }) => (
  <group position={[x, 0, 0]}>
    <pointLight position={[0.5, 2.3, 2.4]} color="#D5DEFF" intensity={9} distance={5.5} decay={1.4} />
    <mesh position={[0, 2.3, -0.1]}><cylinderGeometry args={[0.3, 1.05, 4.6, 32, 1, true]} /><Mat solid additive color={color} opacity={0.13} side={THREE.DoubleSide} fog={false} /></mesh>
    <mesh position={[0, 0.02, 0]} rotation={[-Math.PI / 2, 0, 0]}><circleGeometry args={[1.05, 32]} /><Mat solid additive color={color} opacity={0.4} fog={false} /></mesh>
  </group>
);

export const WorldStreet3D: React.FC<World3DProps> = (props) => {
  const { plan, space, light } = props;
  const { world } = plan;
  return (
    <>
      <group position={[space.screenX, 0, 0]}>
        {world === 'street' ? <Avenue {...props} night={false} /> : null}
        {world === 'dark_reveal' ? <Avenue {...props} night /> : null}
        {world === 'room' ? <Room {...props} /> : null}
        {world === 'xray_dark' || world === 'split_diagram' ? <Lab {...props} ruler={world === 'xray_dark'} /> : null}
        {world === 'studio_paper' ? <Podium {...props} /> : null}
      </group>
      {world === 'dark_reveal' ? <LightCone x={light} /> : null}
    </>
  );
};
