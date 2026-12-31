import React, { useMemo } from 'react';
import { mix } from '../../primitives/color';
import { hash } from '../../primitives/timing';
import { Ball, Block, Halo, Mat, Slab, Swarm, type Bit } from '../kit';
import type { Theme } from './themes';

// Mobiliário e fundo que dão vida ao cenário. O que se repete vai num desenho só (`Swarm`), porque sem placa de vídeo
// cada chamada e cada triângulo contam.

/** Silhueta da cidade no horizonte, com janelas acesas quando `glow` vem preenchido. */
export const Skyline: React.FC<{ color: string; z: number; wide: number; low?: number; high?: number; glow?: string }> = ({ color, z, wide, low = 3, high = 9, glow }) => {
  const towers: Bit[] = useMemo(() => Array.from({ length: 16 }, (_, i) => {
    const h = low + hash(i, 31) * (high - low);
    return { p: [((i + 0.5) / 16 - 0.5) * wide, h / 2, z - hash(i, 7) * 2], s: [(wide / 16) * (0.7 + hash(i, 13) * 0.4), h, 1] };
  }), [z, wide, low, high]);
  const lights: Bit[] = useMemo(() => (glow ? Array.from({ length: 60 }, (_, i) => ({ p: [(hash(i, 3) - 0.5) * wide, 1 + hash(i, 4) * low * 1.2, z + 0.7], s: [0.16, 0.26, 0.05] })) : []), [glow, wide, low, z]);
  return (
    <>
      <Swarm bits={towers} shape="cube"><Mat solid color={color} fog={false} /></Swarm>
      {glow ? <Swarm bits={lights} shape="cube"><Mat solid color={glow} fog={false} /></Swarm> : null}
    </>
  );
};

/** Banco de praça voltado para a rua. */
export const Bench: React.FC<{ x: number; z: number; turn: number; wood: string; metal: string }> = ({ x, z, turn, wood, metal }) => (
  <group position={[x, 0.1, z]} rotation={[0, turn, 0]}>
    <Block at={[0, 0.42, 0]} size={[1.3, 0.08, 0.42]} color={wood} />
    <Block at={[0, 0.74, -0.2]} size={[1.3, 0.3, 0.07]} color={wood} />
    {[-0.5, 0.5].map((d) => <Block key={d} at={[d, 0.2, -0.04]} size={[0.08, 0.42, 0.38]} color={metal} />)}
  </group>
);

export const Hydrant: React.FC<{ x: number; z: number; color: string }> = ({ x, z, color }) => (
  <group position={[x, 0.1, z]}>
    <mesh position={[0, 0.28, 0]}><cylinderGeometry args={[0.12, 0.14, 0.56, 8]} /><Mat color={color} /></mesh>
    <mesh position={[0, 0.6, 0]}><cylinderGeometry args={[0.05, 0.14, 0.12, 8]} /><Mat color={mix(color, '#FFFFFF', 0.25)} /></mesh>
    <Block at={[0, 0.36, 0]} size={[0.38, 0.1, 0.1]} color={mix(color, '#FFFFFF', 0.25)} />
  </group>
);

export const Bin: React.FC<{ x: number; z: number; color: string }> = ({ x, z, color }) => (
  <group position={[x, 0.1, z]}>
    <mesh position={[0, 0.34, 0]}><cylinderGeometry args={[0.2, 0.16, 0.68, 9]} /><Mat color={color} /></mesh>
    <mesh position={[0, 0.71, 0]}><cylinderGeometry args={[0.22, 0.22, 0.07, 9]} /><Mat color={mix(color, '#FFFFFF', 0.35)} /></mesh>
  </group>
);

/** Canteiro com flores. */
export const Planter: React.FC<{ x: number; z: number; box: string; leaf: string; blooms: string[] }> = ({ x, z, box, leaf, blooms }) => (
  <group position={[x, 0.1, z]}>
    <Block at={[0, 0.17, 0]} size={[0.9, 0.34, 0.42]} color={box} />
    <Block at={[0, 0.4, 0]} size={[0.8, 0.2, 0.34]} color={leaf} />
    {[-0.28, 0, 0.28].map((d, i) => <Ball key={d} at={[d, 0.54 + (i % 2) * 0.07, 0.08]} r={0.1}><Mat color={blooms[i % blooms.length]} /></Ball>)}
  </group>
);

/** Placa de rua: losango de atenção ou placa azul de direção. */
export const RoadSign: React.FC<{ x: number; z: number; kind: 'warn' | 'way'; turn?: number }> = ({ x, z, kind, turn = 0 }) => (
  <group position={[x, 0, z]} rotation={[0, turn, 0]}>
    <Block at={[0, 1.05, 0]} size={[0.07, 2.1, 0.07]} color="#C9D3DA" />
    <group position={[0, 2.05, 0.06]} rotation={[0, 0, kind === 'warn' ? Math.PI / 4 : 0]}>
      <Block at={[0, 0, 0]} size={kind === 'warn' ? [0.62, 0.62, 0.04] : [0.95, 0.42, 0.04]} color="#FFFFFF" />
      <Block at={[0, 0, 0.02]} size={kind === 'warn' ? [0.53, 0.53, 0.04] : [0.87, 0.34, 0.04]} color={kind === 'warn' ? '#FFC21F' : '#2468D8'} />
    </group>
    {kind === 'warn' ? <Block at={[0, 2.08, 0.11]} size={[0.07, 0.3, 0.03]} color="#1B1B1F" /> : <Block at={[0, 2.05, 0.11]} size={[0.5, 0.07, 0.03]} color="#FFFFFF" />}
  </group>
);

/** Toldo listrado de loja, para encostar na fachada. */
export const Awning: React.FC<{ y: number; z: number; w: number; colors: [string, string] }> = ({ y, z, w, colors }) => (
  <group position={[0, y, z]} rotation={[0.42, 0, 0]}>
    {Array.from({ length: 6 }, (_, i) => <Block key={i} at={[((i + 0.5) / 6 - 0.5) * w, 0, 0.36]} size={[w / 6, 0.07, 0.78]} color={colors[i % 2]} />)}
  </group>
);

/** Florzinhas e pedras espalhadas pelo gramado, sempre nos mesmos lugares. */
export const Meadow: React.FC<{ t: Theme; from: number; to: number; seed?: number }> = ({ t, from, to, seed = 0 }) => {
  const spots = (salt: number, n: number, s: number): Bit[] => Array.from({ length: n }, (_, i) => {
    const x = from + hash(i, salt + seed) * (to - from);
    return { p: [(i % 2 ? 1 : -1) * x, s * 0.5, -1.3 - hash(i, salt + 9) * 7], s };
  });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const [blooms, petals, rocks] = useMemo(() => [spots(2, 16, 0.13), spots(5, 16, 0.11), spots(8, 7, 0.24)], [from, to, seed]);
  const shape = t.studs ? 'cube' : t.r ? 'ball' : 'gem';
  return (
    <>
      <Swarm bits={blooms} shape={shape}><Mat color={t.accents[0]} /></Swarm>
      <Swarm bits={petals} shape={shape}><Mat color={mix(t.accents[1], '#FFFFFF', 0.4)} /></Swarm>
      <Swarm bits={rocks} shape={shape}><Mat color={mix(t.walk, '#7C8796', 0.5)} /></Swarm>
    </>
  );
};

/** Luminária de teto acesa. */
export const Pendant: React.FC<{ x: number; y: number; z: number; color: string }> = ({ x, y, z, color }) => (
  <group position={[x, y, z]}>
    <Block at={[0, 0.8, 0]} size={[0.03, 1.3, 0.03]} color="#3A3440" />
    <mesh><cylinderGeometry args={[0.1, 0.34, 0.26, 12]} /><Mat color={color} /></mesh>
    <Ball at={[0, -0.12, 0]} r={0.12}><Mat color="#FFF3C9" emissive="#FFD98A" glow={0.9} /></Ball>
    <Halo at={[0, -0.1, 0.2]} size={1.7} color="#FFB85A" opacity={0.3} />
  </group>
);

/** Relógio de parede com ponteiros parados. */
export const WallClock: React.FC<{ x: number; y: number; z: number; rim: string }> = ({ x, y, z, rim }) => (
  <group position={[x, y, z]}>
    <mesh rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.3, 0.3, 0.07, 18]} /><Mat color={rim} /></mesh>
    <mesh position={[0, 0, 0.03]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.24, 0.24, 0.05, 18]} /><Mat color="#FFFFFF" /></mesh>
    <Block at={[0, 0.07, 0.07]} size={[0.03, 0.17, 0.02]} color="#22222C" />
    <Block at={[0.05, 0, 0.07]} size={[0.13, 0.03, 0.02]} color="#22222C" />
  </group>
);

/** Vaso com planta alta, para o canto da sala. */
export const PottedPlant: React.FC<{ x: number; z: number; pot: string; leaf: string }> = ({ x, z, pot, leaf }) => (
  <group position={[x, 0, z]}>
    <mesh position={[0, 0.22, 0]}><cylinderGeometry args={[0.24, 0.17, 0.44, 10]} /><Mat color={pot} /></mesh>
    {[[0, 0.95, 0, 0], [-0.17, 0.8, 0.45, 1], [0.18, 0.82, -0.45, 2], [0.05, 0.72, -0.2, 3]].map(([a, b, tilt, i]) => (
      <Ball key={i} at={[a, b, i * 0.04]} r={0.36} squash={[0.36, 1, 0.3]} turn={[0, 0, tilt]}><Mat color={mix(leaf, '#0F3A1E', i * 0.09)} /></Ball>
    ))}
  </group>
);

/** Toalha pendurada, tapete e frascos do banheiro. */
export const BathKit: React.FC<{ w: number; towel: string; mat: string; wall: number; towelX?: number | null; bottlesX?: number | null }> = ({ w, towel, mat, wall, towelX = -w * 0.08, bottlesX = w * 0.36 + 0.16 }) => (
  <>
    {towelX !== null ? (
      <group position={[towelX, 0, 0]}>
        <Slab at={[0, 1.9, wall]} size={[0.8, 0.05, 0.08]} color="#C9D3DA" />
        <Slab at={[0, 1.55, wall + 0.05]} size={[0.6, 0.74, 0.06]} r={0.03} color={towel} />
        <Slab at={[0, 1.33, wall + 0.09]} size={[0.6, 0.08, 0.03]} color="#FFFFFF" />
      </group>
    ) : null}
    <Slab at={[0, 0.02, -0.9]} size={[1.9, 0.04, 0.8]} r={0.02} color={mat} />
    {bottlesX !== null && [0, 1, 2].map((i) => <Slab key={i} at={[bottlesX - 0.16 + i * 0.16, 0.74, -2.28]} size={[0.1, 0.2 + i * 0.05, 0.1]} r={0.02} color={['#FF8A5B', '#FFD166', '#7FB069'][i]} />)}
  </>
);
