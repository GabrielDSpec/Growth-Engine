import React from 'react';
import { mix } from '../../primitives/color';
import { hash } from '../../primitives/timing';
import { Awning } from './dressing';
import { Ball, Block, Halo, Mat, Slab, type V3 } from '../kit';
import { studs } from '../materials/softAtlas';
import type { Theme } from './themes';

// Peças de cenário. Cada uma lê o tema e muda de forma, não só de cor.
type Piece<T = object> = React.FC<{ t: Theme } & T>;

const stud = (t: Theme, w: number, d: number) => (t.studs ? studs(Math.max(1, Math.round(w / 0.34)), Math.max(1, Math.round(d / 0.34))) : undefined);

/** Chão plano; nos temas de brinquedo, uma base de pinos. */
export const Floor: Piece<{ color: string; w: number; d: number; z?: number; x?: number; y?: number; map?: React.ComponentProps<typeof Mat>['map'] }> = ({ t, color, w, d, z = 0, x = 0, y = 0, map }) => (
  <mesh rotation={[-Math.PI / 2, 0, 0]} position={[x, y, z]}><planeGeometry args={[w, d]} /><Mat color={color} map={map || stud(t, w, d)} /></mesh>
);

/** Tampo com pinos por cima de um volume. */
const Studded: Piece<{ at: V3; w: number; d: number; color: string }> = ({ t, at, w, d, color }) => (t.studs ? <Floor t={t} color={color} w={w * 0.96} d={d * 0.96} x={at[0]} y={at[1] + 0.012} z={at[2]} /> : null);

export const Tree: Piece<{ x: number; z: number; h?: number; seed?: number; sec: number; y?: number }> = ({ t, x, z, h = 2.6, seed = 0, sec, y = 0 }) => {
  const sway = Math.sin(sec * 1.2 + seed) * 0.02;
  const leaf = (i: number) => t.leaves[Math.floor(hash(seed, i + 3) * t.leaves.length)];
  const s = h / 2.6;
  return (
    <group position={[x, y, z]} scale={s}>
      {t.tree === 'block'
        ? <Slab at={[0, 0.65, 0]} size={[0.42, 1.3, 0.42]} r={0.06} color={t.trunk} />
        : <mesh position={[0, 0.65, 0]}><cylinderGeometry args={[0.11, 0.2, 1.3, t.r ? 12 : 5]} /><Mat color={t.trunk} /></mesh>}
      <group position={[0, 1.2, 0]} rotation={[0, seed, sway]}>
        {t.tree === 'block' ? [[1.7, 0.8, 0.5], [1.25, 0.6, 1.15], [0.7, 0.45, 1.65]].map(([w, high, up], i) => (
          <React.Fragment key={i}><Slab at={[0, up, 0]} size={[w, high, w]} r={0.12} color={leaf(i)} /><Studded t={t} at={[0, up + high / 2, 0]} w={w} d={w} color={leaf(i)} /></React.Fragment>
        )) : null}
        {t.tree === 'cone' ? [[0.95, 1.1, 0.35], [0.74, 0.95, 0.95], [0.5, 0.8, 1.5]].map(([r, high, up], i) => <mesh key={i} position={[0, up, 0]} rotation={[0, i * 0.6, 0]}><coneGeometry args={[r, high, 6]} /><Mat color={leaf(i)} /></mesh>) : null}
        {t.tree === 'round' ? [[0, 0.75, 0, 0.85], [-0.5, 0.5, 0.2, 0.55], [0.52, 0.55, 0.1, 0.55], [0.05, 1.25, 0.05, 0.6]].map(([a, b, c, r], i) => <Ball key={i} at={[a, b, c]} r={r}><Mat color={leaf(i)} /></Ball>) : null}
        {t.tree === 'ball' ? <><Ball at={[0, 0.75, 0]} r={1} squash={[1, 0.92, 1]}><Mat color={leaf(0)} /></Ball><Ball at={[0.55, 1.35, 0.25]} r={0.52}><Mat color={mix(leaf(0), '#FFFFFF', 0.14)} /></Ball></> : null}
      </group>
    </group>
  );
};

export const Cloud: Piece<{ x: number; y: number; z: number; s: number }> = ({ t, x, y, z, s }) => (
  <group position={[x, y, z]} scale={s}>
    {t.studs ? [[0, 0, 2.6, 0.7], [-0.3, 0.5, 1.4, 0.6]].map(([a, b, w, h], i) => <Slab key={i} at={[a, b, 0]} size={[w, h, 1]} r={0.2} color={t.cloud} emissive={t.cloud} glow={0.35} />)
      : [[0, 0, 0.9], [-0.95, -0.12, 0.6], [0.95, -0.1, 0.66], [0.35, 0.42, 0.6]].map(([a, b, r], i) => <Ball key={i} at={[a, b, 0]} r={r} squash={[1.15, 0.8, 0.8]}><Mat color={t.cloud} emissive={t.cloud} glow={0.3} /></Ball>)}
  </group>
);

export const Sky: Piece<{ sec: number; wide: number }> = ({ t, sec, wide }) => (
  <>{Array.from({ length: 6 }, (_, i) => <Cloud key={i} t={t} x={(((i * 5.7 + sec * 0.16) % 2) - 1 + (i - 2.5) * 0.75) * wide} y={7 + (i % 3) * 2.2} z={-24 - (i % 2) * 6} s={1.5 + (i % 3) * 0.5} />)}</>
);

const Window: Piece<{ at: V3; w: number; h: number; lit: number }> = ({ t, at, w, h, lit }) => (
  <group position={at}>
    <Slab at={[0, 0, 0]} size={[w + 0.16, h + 0.16, 0.08]} r={t.r * 0.4} color="#FFFFFF" />
    <Slab at={[0, 0, 0.04]} size={[w, h, 0.06]} r={t.r * 0.3} color={t.window} emissive={t.window} glow={lit} />
  </group>
);

/** Construção do tema, com a fachada voltada para +Z. `night` acende as janelas. */
export const Building: Piece<{ x: number; z: number; i: number; turn?: number; floors?: number; w?: number; night?: boolean }> = ({ t, x, z, i, turn = 0, floors = 2, w = 3.4, night = false }) => {
  const wall = t.walls[i % t.walls.length];
  const roof = t.roofs[i % t.roofs.length];
  const lit = night ? 0.85 : 0.18;
  const h = floors * 1.7;
  const front = 1.35;
  const spots = Array.from({ length: floors }, (_, f) => [-0.3, 0.3].map((k) => [k * w, f * 1.7 + 1.05] as const)).flat().filter(([k, y]) => !(y < 1.5 && k > 0));
  const facade = (
    <>
      {spots.map(([k, y], n) => <Window key={n} t={t} at={[k, y, front]} w={0.72} h={t.building === 'puffy' ? 0.95 : 0.78} lit={hash(i * 5 + n, 17) > 0.45 ? lit * 1.6 : lit * 0.4} />)}
      {i % 3 !== 1 && t.building !== 'house' ? <Awning y={1.72} z={front} w={w * 0.9} colors={[t.accents[(i + 1) % t.accents.length], '#FFFFFF']} /> : null}
      {i % 3 === 0 && floors > 1 ? <Slab at={[-w * 0.3, 2.28, front + 0.22]} size={[1.05, 0.12, 0.5]} r={t.r * 0.3} color={mix(wall, '#000000', 0.18)} /> : null}
      <Slab at={[w * 0.27, 0.72, front]} size={[0.86, 1.44, 0.12]} r={t.r * 0.6} color={roof} />
      <Ball at={[w * 0.27 + 0.28, 0.72, front + 0.1]} r={0.05}><Mat color="#FFE08A" /></Ball>
    </>
  );
  return (
    <group position={[x, 0, z]} rotation={[0, turn, 0]}>
      {t.building === 'bricks' ? (
        <>
          {Array.from({ length: floors }, (_, f) => <Slab key={f} at={[0, f * 1.7 + 0.85, 0]} size={[w, 1.68, 2.6]} r={t.r} color={f % 2 ? mix(wall, '#FFFFFF', 0.28) : wall} />)}
          <Slab at={[0, h + 0.14, 0]} size={[w + 0.3, 0.28, 2.9]} r={t.r} color={roof} />
          <Studded t={t} at={[0, h + 0.28, 0]} w={w + 0.3} d={2.9} color={roof} />
        </>
      ) : null}
      {t.building === 'house' ? (
        <>
          <Slab at={[0, h / 2, 0]} size={[w, h, 2.6]} color={wall} />
          <mesh position={[0, h + 0.62, 0]} rotation={[0, Math.PI / 4, 0]} scale={[1, 1, 1]}><coneGeometry args={[w * 0.86, 1.3, 4]} /><Mat color={roof} /></mesh>
          <Slab at={[-w * 0.3, h + 0.85, -0.3]} size={[0.36, 1.1, 0.36]} color="#B5654A" />
          <Slab at={[w * 0.27, 1.62, front + 0.4]} size={[1.5, 0.1, 1]} r={0.04} color={roof} />
          {[-0.62, 0.62].map((d) => <Slab key={d} at={[w * 0.27 + d, 0.8, front + 0.78]} size={[0.1, 1.6, 0.1]} color="#FFFFFF" />)}
          <Slab at={[-w * 0.3, 0.42, front + 0.12]} size={[1.1, 0.18, 0.26]} color="#FFFFFF" />
          {[-0.35, 0, 0.35].map((d, n) => <Ball key={d} at={[-w * 0.3 + d, 0.58, front + 0.14]} r={0.14}><Mat color={t.accents[n + 1]} /></Ball>)}
        </>
      ) : null}
      {t.building === 'prism' ? (
        <>
          <mesh position={[0, h / 2, 0]} rotation={[0, Math.PI / 4, 0]}><cylinderGeometry args={[w * 0.62, w * 0.71, h, 4]} /><Mat color={wall} /></mesh>
          <mesh position={[0, h + 0.85, 0]} rotation={[0, Math.PI / 4, 0]}><coneGeometry args={[w * 0.82, 1.8, 4]} /><Mat color={roof} /></mesh>
        </>
      ) : null}
      {t.building === 'puffy' ? (
        <>
          <Slab at={[0, h / 2, 0]} size={[w, h + 0.3, 2.7]} r={t.r * 1.7} color={wall} />
          <Slab at={[0, h + 0.24, 0]} size={[w + 0.5, 0.62, 3.1]} r={0.3} color={roof} />
          <Slab at={[w * 0.27, 1.75, front + 0.35]} size={[1.5, 0.3, 1]} r={0.14} turn={[0.3, 0, 0]} color={mix(roof, '#FFFFFF', 0.3)} />
        </>
      ) : null}
      {t.building === 'tower' ? (
        <>
          <Slab at={[0, h * 0.9, 0]} size={[w * 0.7, h * 1.8, 2.2]} r={t.r * 2} color={wall} />
          <Slab at={[w * 0.4, h * 0.5, 0.3]} size={[w * 0.45, h, 1.8]} r={t.r * 2} color={roof} />
        </>
      ) : facade}
    </group>
  );
};

export const Lamp: Piece<{ x: number; z: number; night?: boolean }> = ({ t, x, z, night }) => (
  <group position={[x, 0, z]}>
    <Slab at={[0, 1.3, 0]} size={[0.12, 2.6, 0.12]} r={t.r * 0.3} color={mix(t.roofs[0], '#20243A', 0.55)} />
    <Slab at={[0, 0.12, 0]} size={[0.36, 0.24, 0.36]} r={t.r * 0.5} color={mix(t.roofs[0], '#20243A', 0.55)} />
    <Ball at={[0, 2.75, 0]} r={0.24}><Mat color="#FFF3C9" emissive="#FFD98A" glow={night ? 1 : 0.35} /></Ball>
    {night ? <Halo at={[0, 2.75, 0.2]} size={2.6} color="#FFC46B" opacity={0.7} /> : null}
  </group>
);

export const Bush: Piece<{ x: number; z: number; s?: number; i?: number }> = ({ t, x, z, s = 1, i = 0 }) => (
  <group position={[x, 0, z]} scale={s}>
    {t.studs ? <Slab at={[0, 0.25, 0]} size={[0.9, 0.5, 0.6]} r={0.12} color={t.leaves[i % t.leaves.length]} />
      : [[0, 0.26, 0.36], [-0.34, 0.18, 0.26], [0.34, 0.2, 0.28]].map(([a, b, r], n) => <Ball key={n} at={[a, b, 0]} r={r}><Mat color={t.leaves[(i + n) % t.leaves.length]} /></Ball>)}
    {[-0.3, 0.05, 0.36].map((a, n) => <Ball key={n} at={[a, 0.42 + (n % 2) * 0.1, 0.24]} r={0.07}><Mat color={t.accents[(i + n) % t.accents.length]} /></Ball>)}
  </group>
);

export const Fence: Piece<{ x: number; z: number; w: number }> = ({ t, x, z, w }) => (
  <group position={[x, 0, z]}>
    {[0.24, 0.5].map((y) => <Slab key={y} at={[0, y, 0]} size={[w, 0.07, 0.05]} color="#FFFFFF" />)}
    {Array.from({ length: Math.round(w / 0.32) }, (_, i) => <Slab key={i} at={[-w / 2 + 0.16 + i * 0.32, 0.36, 0.04]} size={[0.14, 0.72, 0.05]} r={t.r * 0.4} color="#FFFFFF" />)}
  </group>
);

export const Car: Piece<{ x: number; z: number; i: number; turn?: number }> = ({ t, x, z, i, turn = 0 }) => {
  const color = t.accents[i % t.accents.length];
  return (
    <group position={[x, 0, z]} rotation={[0, turn, 0]}>
      <Slab at={[0, 0.45, 0]} size={[1.15, 0.5, 2.2]} r={t.r * 0.9} color={color} />
      <Slab at={[0, 0.86, -0.12]} size={[0.98, 0.46, 1.15]} r={t.r * 0.8} color={t.window} />
      <Slab at={[0, 1.1, -0.12]} size={[1, 0.1, 1.05]} r={t.r * 0.2} color={color} />
      {[-1, 1].flatMap((a) => [-1, 1].map((b) => <mesh key={`${a}${b}`} position={[a * 0.54, 0.25, b * 0.68]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[0.26, 0.26, 0.2, t.r ? 16 : 7]} /><Mat color="#2A2A36" /></mesh>))}
      {[-1, 1].map((a) => <Ball key={a} at={[a * 0.36, 0.48, 1.09]} r={0.11} squash={[1, 1, 0.5]}><Mat color="#FFF6D0" emissive="#FFF0B0" glow={0.6} /></Ball>)}
    </group>
  );
};

/** Barreira listrada da área evacuada. */
export const Barrier: Piece<{ x: number; z: number; turn?: number }> = ({ t, x, z, turn = 0 }) => (
  <group position={[x, 0, z]} rotation={[0, turn, 0]}>
    <Block at={[0, 0.66, 0]} size={[1.3, 0.26, 0.1]} tex="stripes" repeat={[4, 1]} />
    {[-0.5, 0.5].map((d) => <Slab key={d} at={[d, 0.38, -0.04]} size={[0.12, 0.76, 0.12]} r={t.r * 0.3} color="#FFFFFF" />)}
    {[-0.5, 0.5].map((d) => <Ball key={d} at={[d, 0.86, 0]} r={0.09}><Mat color="#FF7A2F" emissive="#FF7A2F" glow={0.6} /></Ball>)}
  </group>
);

/** Morro arredondado, montanha facetada ou pilha de blocos. */
export const Hill: Piece<{ x: number; z: number; r: number; h: number; i?: number }> = ({ t, x, z, r, h, i = 0 }) => {
  const color = mix(t.leaves[i % t.leaves.length], t.grass, 0.5);
  if (t.studs) return <>{[1, 0.68, 0.36].map((k, n) => <React.Fragment key={n}><Slab at={[x, (h * (n + 0.5)) / 3, z]} size={[r * 2 * k, h / 3, r * 1.6 * k]} r={0.1} color={mix(color, '#FFFFFF', n * 0.1)} /><Studded t={t} at={[x, (h * (n + 1)) / 3, z]} w={r * 2 * k} d={r * 1.6 * k} color={mix(color, '#FFFFFF', n * 0.1)} /></React.Fragment>)}</>;
  if (t.r) return <Ball at={[x, 0, z]} r={1} squash={[r, h, r]}><Mat color={color} /></Ball>;
  return (
    <group position={[x, 0, z]} rotation={[0, i * 1.3, 0]}>
      <mesh position={[0, h / 2, 0]}><coneGeometry args={[r, h, 6]} /><Mat color={mix(color, '#6C7FA8', 0.45)} /></mesh>
      <mesh position={[0, h * 0.84, 0]}><coneGeometry args={[r * 0.335, h * 0.33, 6]} /><Mat color="#FFFFFF" /></mesh>
    </group>
  );
};
