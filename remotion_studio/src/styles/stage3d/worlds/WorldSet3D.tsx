import React from 'react';
import * as THREE from 'three';
import { mix } from '../../primitives/color';
import { easeOut, hash, progress } from '../../primitives/timing';
import { Ball, Halo, Mat, Slab } from '../kit';
import { grid, seams } from '../materials/softAtlas';
import { LightCone } from './WorldStreet3D';
import { Barrier, Building, Bush, Car, Fence, Floor, Hill, Lamp, Sky, Tree } from './pieces';
import { BathKit, Bench, Bin, Hydrant, Meadow, Pendant, Planter, PottedPlant, RoadSign, Skyline, WallClock } from './dressing';
import { HeightRuler3D, type World3DProps } from './shared';
import { THEMES, type Theme } from './themes';

interface SetProps extends World3DProps {
  t: Theme;
  /** Meia largura visível no plano dos atores. */
  half: number;
  night?: boolean;
}
type Set3D = React.FC<SetProps>;

/** Rua do bairro: via que recua, calçadas e construções dos dois lados. */
const Street: Set3D = ({ t, half, sec, hazard, vertical, night = false }) => {
  const road = half + 0.5;
  const side = road + 1.5;
  return (
    <group>
      <Floor t={t} color={t.grass} w={70} d={60} z={-18} y={-0.02} />
      <Floor t={t} color={t.road} w={road * 2} d={52} z={-18} y={0} />
      {[-1, 1].map((d) => <Slab key={d} at={[d * (road + 0.6), 0.05, -18]} size={[1.2, 0.14, 52]} r={t.r * 0.25} color={t.walk} />)}
      {Array.from({ length: 11 }, (_, i) => <Slab key={i} at={[0, 0.012, 3.4 - i * 3]} size={[0.18, 0.012, 1.3]} color={t.line} />)}
      {Array.from({ length: 9 }, (_, i) => <Slab key={i} at={[(i - 4) * road * 0.23, 0.014, -2.5]} size={[road * 0.12, 0.012, 1.2]} color={t.line} />)}
      {[-1, 1].flatMap((d) => Array.from({ length: 5 }, (_, i) => (
        <Building key={`${d}${i}`} t={t} night={night} i={i * 2 + (d > 0 ? 1 : 0)} x={d * (side + 1.35 + hash(i, d + 3) * 0.5)} z={-4.6 - i * 5} turn={-d * (Math.PI / 2 - 0.42)} floors={2 + Math.floor(hash(i, d + 8) * (t.building === 'house' ? 1.2 : 2.6))} />
      )))}
      {[-1, 1].flatMap((d) => [0, 1, 2].map((i) => (i % 2 === (d > 0 ? 0 : 1)
        ? <Tree key={`${d}${i}`} t={t} sec={sec} x={d * (road + 0.75)} z={-3.4 - i * 5.2} h={2.7 + hash(i, d) * 0.7} seed={i + d * 2} />
        : <Lamp key={`${d}${i}`} t={t} night={night} x={d * (road + 0.4)} z={-3 - i * 5.2} />)))}
      {t.building === 'house' ? <><Fence t={t} x={-(road + 2.5)} z={-2.2} w={2.4} /><Fence t={t} x={road + 2.5} z={-2.2} w={2.4} /></> : null}
      <Bush t={t} x={-(road + 1.1)} z={-1.9} s={0.9} />
      <Bush t={t} x={road + 1.15} z={-2.2} s={1.05} i={1} />
      <Car t={t} x={-(road - 0.8)} z={-6.4} i={0} turn={0.06} />
      <Car t={t} x={road - 0.85} z={-11.5} i={2} turn={Math.PI - 0.06} />
      <Skyline color={mix(t.moods[night ? 'dark_reveal' : 'street'].fog[0], night ? '#1B2450' : t.roofs[0], night ? 0.6 : 0.22)} z={-46} wide={vertical ? 34 : 62} high={vertical ? 13 : 10} glow={night ? '#FFD98A' : undefined} />
      <Bench x={-(road + 0.62)} z={-4.9} turn={Math.PI / 2 - 0.3} wood={t.wood} metal="#4A5060" />
      <Hydrant x={road + 0.22} z={-1.7} color={t.accents[0]} />
      <Bin x={road + 0.3} z={-5.4} color={mix(t.roofs[0], '#2B3444', 0.4)} />
      <Planter x={-(road + 0.55)} z={-6.9} box={t.wood} leaf={t.leaves[0]} blooms={t.accents} />
      <Planter x={road + 0.6} z={-7} box={t.wood} leaf={t.leaves[0]} blooms={[t.accents[1], t.accents[2]]} />
      <RoadSign x={-(road + 0.2)} z={-7.8} kind="warn" turn={0.2} />
      <RoadSign x={road + 0.25} z={-9} kind="way" turn={-0.2} />
      <Hill t={t} x={-7} z={-34} r={8} h={5.5} />
      <Hill t={t} x={6} z={-37} r={10} h={7.5} i={1} />
      {night ? <Moon /> : <Sky t={t} sec={sec} wide={vertical ? 7 : 14} />}
      {hazard ? <><Barrier t={t} x={-half * 0.55} z={-1.6} turn={0.1} /><Barrier t={t} x={half * 0.5} z={-1.8} turn={-0.1} /></> : null}
    </group>
  );
};

const Moon: React.FC = () => (
  <group position={[2.2, 9.5, -32]}>
    <Ball at={[0, 0, 0]} r={1.5}><Mat solid color="#F4F0D8" fog={false} /></Ball>
    <Halo at={[0, 0, -0.6]} size={9} color="#8FA0F0" opacity={0.7} />
    {Array.from({ length: 26 }, (_, i) => <Ball key={i} at={[(hash(i, 1) - 0.6) * 30, hash(i, 2) * 11 - 3, -2]} r={0.05 + hash(i, 3) * 0.06}><Mat solid color="#FFFFFF" fog={false} /></Ball>)}
  </group>
);

/** Lugar aberto e neutro de cada tema: plataformas, jardim, ilha, campina ou estúdio. */
const Open: Set3D = ({ t, half, sec, vertical, hazard }) => {
  const wide = half + 0.9;
  const barriers = hazard ? <><Barrier t={t} x={-half * 0.55} z={-1.5} /><Barrier t={t} x={half * 0.5} z={-1.6} /></> : null;
  if (t.open === 'platforms') {
    return (
      <group>
        <Slab at={[0, -0.3, 1]} size={[wide * 2.4, 0.6, 9]} r={0.1} color={t.grass} />
        <Floor t={t} color={t.grass} w={wide * 2.4} d={9} z={1} y={0.004} />
        {Array.from({ length: 9 }, (_, i) => {
          const d = i % 2 ? 1 : -1;
          const y = 0.2 + i * 0.62 + Math.sin(sec * 1.1 + i) * 0.1;
          const color = t.accents[i % t.accents.length];
          return <group key={i} position={[d * (1.2 + (i % 3) * 0.8) * (vertical ? 1 : 1.9), y, -5.5 - i * 1.7]}><Slab at={[0, 0, 0]} size={[2.1, 0.4, 1.6]} r={0.08} color={color} /><Floor t={t} color={color} w={2} d={1.5} y={0.21} /></group>;
        })}
        <Meadow t={t} from={half * 0.8} to={wide * 1.1} />
        <Tree t={t} sec={sec} x={-(wide + 0.1)} z={-2.6} h={2.8} seed={1} />
        <Tree t={t} sec={sec} x={wide + 0.2} z={-2.9} h={3.2} seed={3} />
        <Sky t={t} sec={sec} wide={vertical ? 7 : 14} />
        {barriers}
      </group>
    );
  }
  if (t.open === 'podium') {
    return (
      <group>
        <Floor t={t} color={t.walk} w={60} d={50} z={-12} y={-0.3} />
        <mesh position={[0, -0.15, 0]} scale={[vertical ? 1 : 1.9, 1, 1]}><cylinderGeometry args={[2.3, 2.4, 0.3, 48]} /><Mat color={t.walls[1]} /></mesh>
        {[[-2, 1.5, -4, 0.7, 0], [2, 2.5, -5, 0.9, 1], [-1.3, 3.6, -7, 1.1, 2], [2.6, 0.7, -3.4, 0.45, 3], [-3.4, 0.9, -5.5, 0.8, 1]].map(([x, y, z, r, i], n) => <Ball key={n} at={[x * (vertical ? 1 : 1.8), y + Math.sin(sec * 0.8 + n) * 0.12, z]} r={r}><Mat color={t.accents[i]} /></Ball>)}
        {[-1, 1].map((d) => <Slab key={d} at={[d * (half + 1.8), 2.6, -6]} size={[1.4, 5.6, 0.3]} r={0.14} turn={[0, -d * 0.5, 0]} color={d > 0 ? t.walls[2] : t.walls[0]} />)}
        {barriers}
      </group>
    );
  }
  const island = t.open === 'island';
  return (
    <group>
      {island ? (
        <>
          <Floor t={t} color="#2FA4C9" w={90} d={70} z={-22} y={-0.75} />
          <mesh position={[0, -0.42, -1.6]} scale={[vertical ? 1 : 1.6, 1, 1]}><cylinderGeometry args={[5.4, 6.2, 0.8, 11]} /><Mat color={t.grass} /></mesh>
          <mesh position={[0, -0.72, -1.6]} scale={[vertical ? 1 : 1.6, 1, 1]}><cylinderGeometry args={[6.2, 6.9, 0.5, 11]} /><Mat color={t.walk} /></mesh>
          {[[-1.6, -4.2, 0.5], [2.6, -3, 0.35], [2.1, -3.4, 0.55]].map(([x, z, r], i) => <Ball key={i} at={[x * (half / 1.7), 0.1, z]} r={r}><Mat color="#A9B4C4" /></Ball>)}
        </>
      ) : (
        <>
          <Floor t={t} color={t.grass} w={70} d={60} z={-18} />
          <Hill t={t} x={-5} z={-15} r={6.5} h={2.6} />
          <Hill t={t} x={5.5} z={-17} r={7.5} h={3.4} i={1} />
        </>
      )}
      <Hill t={t} x={-7} z={-26} r={6.5} h={island ? 8 : 4.6} i={2} />
      <Hill t={t} x={5} z={-30} r={8} h={island ? 10.5 : 6} i={1} />
      <Tree t={t} sec={sec} x={-(half + 0.8)} z={-3.2} h={3.1} seed={2} />
      <Tree t={t} sec={sec} x={half + 0.7} z={-3.8} h={2.6} seed={5} />
      <Tree t={t} sec={sec} x={half - 0.6} z={-8.5} h={3} seed={7} y={island ? -0.6 : 0} />
      {t.open === 'garden' ? (
        <>
          <Building t={t} x={-1.6} z={-10} i={0} w={4.2} />
          <Fence t={t} x={0} z={-5} w={vertical ? 6 : 11} />
          <Slab at={[0, 0.02, 0.3]} size={[wide * 2.1, 0.06, 3]} r={0.03} color={t.walk} />
        </>
      ) : null}
      {[-0.9, -0.35, 0.3, 0.8].map((k, i) => <Bush key={i} t={t} x={k * (half + 0.4)} z={-2.4 - (i % 2) * 1.1} s={0.55 + (i % 3) * 0.12} i={i} />)}
      {island ? null : <Skyline color={mix(t.moods.studio_paper.fog[0], t.leaves[0], 0.18)} z={-46} wide={vertical ? 34 : 62} low={2} high={8} />}
      <Meadow t={t} from={half * 0.7} to={half + 1.6} />
      {island ? null : <Bench x={-(half + 0.1)} z={-2} turn={0.35} wood={t.wood} metal="#4A5060" />}
      <Sky t={t} sec={sec} wide={vertical ? 7 : 14} />
      {barriers}
    </group>
  );
};

/** Interior mobiliado: sala de estar ou, com banho, banheiro. */
const Room: Set3D = ({ t, half, wet, night = false }) => {
  const w = half + 0.7;
  const r = t.r;
  const wall = wet ? mix(t.wallIn, '#DDF3F7', 0.7) : t.wallIn;
  const tiles = wet && !t.studs;
  return (
    <group>
      <Floor t={t} color={wet ? '#8FD0D6' : t.floorIn} w={w * 2} d={10} z={1.6} map={t.studs ? undefined : seams(wet ? 'tiles' : 'boards', wet ? w * 2.4 : w, wet ? 12 : 5)} />
      <Slab at={[0, 2.6, -2.7]} size={[w * 2, 5.4, 0.2]} color={wall} map={tiles ? seams('tiles', w * 3, 8) : undefined} />
      {[-1, 1].map((d) => <Slab key={d} at={[d * (w + 0.1), 2.6, 1.3]} size={[0.2, 5.4, 8]} color={mix(wall, '#000000', 0.08)} map={tiles ? seams('tiles', 10, 8) : undefined} />)}
      <Slab at={[0, 0.12, -2.56]} size={[w * 2, 0.24, 0.12]} r={r * 0.3} color="#FFFFFF" />
      {/* Janela com cortinas. */}
      <group position={[w * 0.4, 2.45, -2.56]}>
        <Slab at={[0, 0, 0]} size={[1.5, 1.5, 0.1]} r={r * 0.5} color="#FFFFFF" />
        <Slab at={[0, 0, 0.05]} size={[1.28, 1.28, 0.06]} r={r * 0.4} color={night ? '#26347A' : '#A9DDF7'} emissive={night ? '#3D52B8' : '#A9DDF7'} glow={night ? 0.5 : 0.45} />
        <Slab at={[0, 0, 0.1]} size={[0.08, 1.28, 0.05]} color="#FFFFFF" />
        {wet ? null : [-1, 1].map((d) => <Slab key={d} at={[d * 0.86, 0, 0.12]} size={[0.34, 1.8, 0.12]} r={0.05} color={t.accents[0]} />)}
      </group>
      {wet ? (
        <>
          <group position={[-w * 0.62, 0, -2.15]}>
            <Slab at={[0, 0.4, 0]} size={[0.8, 0.8, 0.5]} r={r * 0.6} color={t.wood} />
            <Slab at={[0, 0.88, 0]} size={[0.95, 0.18, 0.62]} r={0.08} color="#FFFFFF" />
            <Slab at={[0, 2.1, -0.36]} size={[0.9, 1.1, 0.08]} r={r} color="#D6F1FA" emissive="#D6F1FA" glow={0.25} />
          </group>
          <BathKit w={w} wall={-2.54} towel={t.accents[0]} mat={mix(t.accents[1], '#FFFFFF', 0.5)} />
          <Slab at={[0, 1.25, -2.58]} size={[w * 2, 0.16, 0.04]} color={t.accents[2]} />
          <Slab at={[w * 0.56, 0.32, -1.95]} size={[1.7, 0.64, 0.95]} r={0.2} color="#FFFFFF" />
          <Slab at={[w * 0.56, 0.62, -1.95]} size={[1.45, 0.06, 0.72]} r={0.03} color="#6CCBF2" />
        </>
      ) : (
        <>
          <Pendant x={-w * 0.12} y={3.5} z={-1.2} color={t.accents[0]} />
          <WallClock x={w * 0.84} y={2.5} z={-2.56} rim={t.wood} />
          <PottedPlant x={-w * 0.93} z={-1.5} pot={t.accents[1]} leaf={t.leaves[0]} />
          <Slab at={[0, 0.03, 0.1]} size={[w * 1.36, 0.03, 2.1]} r={0.014} color={mix(t.accents[1], '#FFFFFF', 0.68)} />
          <Slab at={[0, 1.02, -2.59]} size={[w * 2, 0.07, 0.04]} color="#FFFFFF" />
          <Slab at={[0, 0.015, 0.1]} size={[w * 1.5, 0.03, 2.4]} r={0.014} color={mix(t.accents[1], '#FFFFFF', 0.45)} />
          <group position={[-w * 0.5, 0, -1.95]}>
            <Slab at={[0, 0.32, 0.05]} size={[1.9, 0.42, 0.95]} r={r * 0.7 + 0.03} color={t.sofa} />
            <Slab at={[0, 0.78, -0.3]} size={[1.9, 0.82, 0.3]} r={r * 0.7 + 0.03} color={mix(t.sofa, '#000000', 0.08)} />
            {[-0.95, 0.95].map((d) => <Slab key={d} at={[d, 0.5, 0.05]} size={[0.26, 0.58, 0.95]} r={r * 0.6 + 0.03} color={mix(t.sofa, '#FFFFFF', 0.12)} />)}
            {[-0.45, 0.4].map((d, i) => <Slab key={d} at={[d, 0.72, -0.05]} size={[0.46, 0.42, 0.18]} r={0.08} turn={[-0.25, 0, d * 0.3]} color={t.accents[2 + i] || t.accents[0]} />)}
          </group>
          {/* Estante com livros e planta. */}
          <group position={[w * 0.82, 0, -2.3]}>
            <Slab at={[0, 0.62, 0]} size={[0.86, 1.24, 0.42]} r={r * 0.3} color={t.wood} />
            {[0.35, 0.85].flatMap((y) => [-0.24, -0.08, 0.08, 0.24].map((x, i) => <Slab key={`${y}${x}`} at={[x, y, 0.16]} size={[0.13, 0.34, 0.2]} color={t.accents[(i + Math.round(y * 4)) % t.accents.length]} />))}
          </group>
          <group position={[-w * 0.5, 2.7, -2.56]}>
            <Slab at={[-0.42, 0, 0]} size={[0.66, 0.82, 0.08]} color={t.wood} /><Slab at={[-0.42, 0, 0.04]} size={[0.52, 0.68, 0.05]} color={t.accents[2]} />
            <Slab at={[0.42, 0.1, 0]} size={[0.6, 0.6, 0.08]} color={t.wood} /><Slab at={[0.42, 0.1, 0.04]} size={[0.46, 0.46, 0.05]} color={t.accents[1]} />
          </group>
          <group position={[w * 0.12, 0, -2.2]}>
            <Slab at={[0, 0.72, 0]} size={[0.07, 1.44, 0.07]} color={t.wood} />
            <mesh position={[0, 1.6, 0]}><cylinderGeometry args={[0.2, 0.34, 0.42, t.r ? 20 : 6]} /><Mat color="#FFE9B8" emissive="#FFCB70" glow={night ? 0.9 : 0.4} /></mesh>
            <Halo at={[0, 1.6, 0.3]} size={2.4} color="#FFB85A" opacity={night ? 0.7 : 0.25} />
          </group>
        </>
      )}
    </group>
  );
};

/** Laboratório quadriculado do raio-X e do palco dividido. */
const Lab: React.FC<SetProps & { ruler: boolean }> = ({ t, plan, space, sec, ruler }) => (
  <group>
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, -6]}><planeGeometry args={[30, 28]} /><Mat solid map={grid(t.lab[0], t.lab[1], 30, 28)} /></mesh>
    <mesh position={[0, 5, -4.2]}><planeGeometry args={[30, 10]} /><Mat solid map={grid(t.lab[0], t.lab[1], 30, 10)} /></mesh>
    {ruler ? (
      <>
        <group position={[-space.screenX, 0, 0]}><HeightRuler3D plan={plan} space={space} grow={easeOut(progress(sec, 0.2, 1))} /></group>
        <mesh position={[0, 1.05 + Math.sin(sec * 1.6) * 0.95, 0]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[14, 1.6]} /><Mat solid additive color={mix(t.lab[0], '#000000', 0.4)} opacity={0.5} side={THREE.DoubleSide} fog={false} /></mesh>
      </>
    ) : null}
  </group>
);

/** Cenários lisos por tema; os seis `worlds` do contrato existem em todos. */
export const worldFor = (theme: keyof typeof THEMES): React.FC<World3DProps> => {
  const t = THEMES[theme];
  const World: React.FC<World3DProps> = (props) => {
    const { plan, space, light, vertical } = props;
    const { world } = plan;
    const set = { ...props, t, half: vertical ? 1.75 : 3.3 };
    // À noite, quem mora em casa fica no quarto; os demais temas escurecem a rua.
    const indoors = t.building === 'house';
    return (
      <>
        <group position={[space.screenX, 0, 0]}>
          {world === 'street' ? <Street {...set} /> : null}
          {world === 'studio_paper' ? <Open {...set} /> : null}
          {world === 'room' ? <Room {...set} /> : null}
          {world === 'dark_reveal' ? (indoors ? <Room {...set} night /> : <Street {...set} night />) : null}
          {world === 'xray_dark' || world === 'split_diagram' ? <Lab {...set} ruler={world === 'xray_dark'} /> : null}
        </group>
        {world === 'dark_reveal' ? <LightCone x={light} color="#7C88D8" /> : null}
      </>
    );
  };
  return World;
};
