import React, { useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { TexelName } from './materials/pixelAtlas';
import { cloth, texel } from './materials/pixelAtlas';

export type V3 = [number, number, number];

export interface Look3D {
  kind: 'poly' | 'voxel';
  /** Compilador do material retrô, ou nada no estilo em blocos. */
  compile?: (shader: THREE.WebGLProgramParametersWithUniforms) => void;
  /** Cor do raio-X: o corpo vira uma casca translúcida e só o que é `solid` continua opaco. */
  xray?: string;
  /** Brilho próprio do corpo, para quem tem `glow_color`. */
  tint?: { color: string; k: number };
}

export const LookContext = React.createContext<Look3D>({ kind: 'poly' });
export const useLook = () => React.useContext(LookContext);

export interface MatProps {
  map?: THREE.Texture | null;
  color?: string;
  emissive?: string;
  glow?: number;
  emissiveMap?: THREE.Texture | null;
  opacity?: number;
  /** Ignora luz e raio-X: brilhos, ossos, marcas. */
  solid?: boolean;
  /** A textura tem partes vazias (rosto, flor, mão). */
  cutout?: boolean;
  additive?: boolean;
  fog?: boolean;
  side?: THREE.Side;
  attach?: string;
}

/** Material único do palco: textura pixelada com luz simples, no acabamento do estilo. */
export const Mat: React.FC<MatProps> = ({ map = null, color = '#FFFFFF', emissive, glow = 1, emissiveMap = null, opacity = 1, solid, cutout, additive, fog = true, side = THREE.FrontSide, attach }) => {
  const { compile, xray, tint } = useLook();
  const extra = compile ? { onBeforeCompile: compile } : {};
  if (xray && !solid) return <meshBasicMaterial attach={attach} color={xray} transparent opacity={0.15} depthWrite={false} blending={THREE.AdditiveBlending} {...extra} />;
  if (solid) {
    return (
      <meshBasicMaterial
        attach={attach} map={map} color={color} transparent={additive || opacity < 1} alphaTest={cutout ? 0.4 : 0} opacity={opacity} fog={fog} side={side}
        depthWrite={!additive} blending={additive ? THREE.AdditiveBlending : THREE.NormalBlending} toneMapped={false} {...extra}
      />
    );
  }
  return (
    <meshLambertMaterial
      attach={attach} map={map} color={color} emissive={emissive ?? tint?.color ?? '#000000'} emissiveIntensity={emissive ? glow : tint?.k ?? 0} emissiveMap={emissiveMap} alphaTest={cutout ? 0.4 : 0} flatShading transparent={opacity < 1} opacity={opacity} fog={fog} side={side} {...extra}
    />
  );
};

/** Bloco texturizado. Sem `tex`, a cor recebe trama para nunca ficar chapada. */
export const Block: React.FC<{ at: V3; size: V3; tex?: TexelName; color?: string; repeat?: [number, number]; turn?: V3; emissive?: string; glow?: number; solid?: boolean; map?: THREE.Texture }> = ({
  at, size, tex, color = '#FFFFFF', repeat = [1, 1], turn, emissive, glow, solid, map,
}) => (
  <mesh position={at} rotation={turn || [0, 0, 0]}>
    <boxGeometry args={size} />
    <Mat map={map || (tex ? texel(tex, repeat[0], repeat[1]) : cloth(color))} color={tex ? color : '#FFFFFF'} emissive={emissive} glow={glow} solid={solid} />
  </mesh>
);

const UP = new THREE.Vector3(0, 1, 0);

/** Peça entre dois pontos: braço, canela, cano. `sides` 4 = prisma, 6 = cilindro low-poly. */
export const Bone: React.FC<{ a: V3; b: V3; r0: number; r1: number; sides?: number; flat?: number; children: React.ReactNode }> = ({ a, b, r0, r1, sides = 6, flat = 1, children }) => {
  const from = new THREE.Vector3(...a);
  const dir = new THREE.Vector3(...b).sub(from);
  const length = Math.max(1e-4, dir.length());
  const turn = new THREE.Quaternion().setFromUnitVectors(UP, dir.clone().divideScalar(length));
  return (
    <mesh position={from.addScaledVector(dir, 0.5)} quaternion={turn} scale={[1, length, flat]}>
      <cylinderGeometry args={[r1, r0, 1, sides]} />
      {children}
    </mesh>
  );
};

export interface Bit {
  p: V3;
  s: number | V3;
  turn?: number;
}

/** Muitas peças iguais num único desenho; a posição de cada quadro vem pronta de quem chama. */
export const Swarm: React.FC<{ bits: Bit[]; shape: 'cube' | 'gem'; children: React.ReactNode }> = ({ bits, shape, children }) => {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const o = new THREE.Object3D();
    bits.forEach((bit, i) => {
      o.position.set(...bit.p);
      o.rotation.set(bit.turn || 0, (bit.turn || 0) * 1.3, 0);
      if (typeof bit.s === 'number') o.scale.setScalar(Math.max(1e-4, bit.s));
      else o.scale.set(...bit.s);
      o.updateMatrix();
      mesh.setMatrixAt(i, o.matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
  });
  return (
    <instancedMesh ref={ref} key={bits.length} args={[undefined, undefined, Math.max(1, bits.length)]} frustumCulled={false}>
      {shape === 'cube' ? <boxGeometry args={[1, 1, 1]} /> : <octahedronGeometry args={[0.62, 0]} />}
      {children}
    </instancedMesh>
  );
};

export interface VoxelCell {
  x: number;
  y: number;
  z: number;
  t: TexelName;
}

/** Terreno e construções em `InstancedMesh`: um desenho por tipo de bloco, com as faces certas da grama e do tronco. */
export const VoxelField: React.FC<{ cells: VoxelCell[] }> = ({ cells }) => {
  const groups = useMemo(() => {
    const byType = new Map<TexelName, VoxelCell[]>();
    cells.forEach((c) => byType.set(c.t, [...(byType.get(c.t) || []), c]));
    return [...byType.entries()];
  }, [cells]);
  return <>{groups.map(([type, list]) => <VoxelGroup key={type} type={type} list={list} />)}</>;
};

const FACES: Partial<Record<TexelName, [side: TexelName, top: TexelName, bottom: TexelName]>> = {
  grass_top: ['grass_side', 'grass_top', 'dirt'],
  log: ['log', 'log_top', 'log_top'],
  shelf: ['shelf', 'planks', 'planks'],
};
const GLOWS: Partial<Record<TexelName, string>> = { glowstone: '#FFB84A' };

const VoxelGroup: React.FC<{ type: TexelName; list: VoxelCell[] }> = ({ type, list }) => {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const m = new THREE.Matrix4();
    list.forEach((c, i) => ref.current?.setMatrixAt(i, m.makeTranslation(c.x, c.y, c.z)));
    if (ref.current) ref.current.instanceMatrix.needsUpdate = true;
  }, [list]);
  const [side, top, bottom] = FACES[type] || [type, type, type];
  return (
    <instancedMesh ref={ref} args={[undefined, undefined, list.length]} frustumCulled={false}>
      <boxGeometry args={[1, 1, 1]} />
      {[side, side, top, bottom, side, side].map((t, i) => <Mat key={i} attach={`material-${i}`} map={texel(t)} emissive={GLOWS[type]} glow={0.9} emissiveMap={GLOWS[type] ? texel(t) : null} />)}
    </instancedMesh>
  );
};
