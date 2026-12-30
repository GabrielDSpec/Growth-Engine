import React, { useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { TexelName } from './materials/pixelAtlas';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { mix } from '../primitives/color';
import type { Shader } from './materials/finishes';
import { cloth, haloTexture, texel } from './materials/pixelAtlas';
import { softHalo } from './materials/softAtlas';

export type V3 = [number, number, number];

/** Corpo: console facetado, blocos, brinquedo chanfrado, esguio, geométrico, parrudo ou modelo didático. */
export type RigKind = 'poly' | 'voxel' | 'toy' | 'slim' | 'facet' | 'hero' | 'anatomy';
/** `texel` = textura pixelada; os demais usam cor lisa, cada um com seu brilho. */
export type Finish = 'texel' | 'facet' | 'plastic' | 'soft' | 'stylized' | 'clay' | 'glass' | 'points' | 'holo';

export interface Look3D {
  kind: RigKind;
  finish: Finish;
  /** Detalhe do corpo: `brick` = boneco de encaixe com pinos; `mitten` = mãos e pés de massinha. */
  figure?: 'brick' | 'mitten';
  /** Ajuste de shader do cenário e, quando diferente, o dos corpos (a contraluz é só deles). */
  shader?: Shader;
  bodyShader?: Shader;
  /** Cor do raio-X: o corpo vira uma casca translúcida e só o que é `solid` continua opaco. */
  xray?: string;
  /** Brilho próprio do corpo, para quem tem `glow_color`. */
  tint?: { color: string; k: number };
}

export const LookContext = React.createContext<Look3D>({ kind: 'poly', finish: 'texel' });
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
  /** A cor vem gravada nos vértices (modelos do acervo). */
  vertexColors?: boolean;
}

/** Material único do palco, no acabamento do estilo. */
export const Mat: React.FC<MatProps> = ({ map = null, color = '#FFFFFF', emissive, glow = 1, emissiveMap = null, opacity = 1, solid, cutout, additive, fog = true, side = THREE.FrontSide, attach, vertexColors }) => {
  const { finish, shader, xray, tint } = useLook();
  // Fora do pixelado, brilhos e marcas ficam puros: só o console treme também o que não recebe luz.
  // No holograma, a malha passaria por cima dos traços do rosto.
  const wired = shader && !(finish === 'holo' && cutout) && (finish === 'texel' || !(solid || xray));
  const extra = wired ? { onBeforeCompile: shader.apply, customProgramCacheKey: () => shader.key } : {};
  if (xray && !solid) return <meshBasicMaterial attach={attach} color={xray} transparent opacity={0.15} depthWrite={false} blending={THREE.AdditiveBlending} {...extra} />;
  if (solid) {
    // Num brilho somado, a neblina acenderia o quadrado inteiro da textura.
    return (
      <meshBasicMaterial
        attach={attach} map={map} color={color} transparent={additive || opacity < 1} alphaTest={cutout ? 0.4 : 0} opacity={opacity} fog={fog && !additive} side={side}
        depthWrite={!additive} blending={additive ? THREE.AdditiveBlending : THREE.NormalBlending} toneMapped={false} {...extra}
      />
    );
  }
  const base = {
    attach, map, color, vertexColors, emissiveMap, opacity, fog, side, emissive: emissive ?? tint?.color ?? '#000000', emissiveIntensity: emissive ? glow : tint?.k ?? 0,
    alphaTest: cutout ? 0.4 : 0, transparent: opacity < 1 || finish === 'glass' || finish === 'holo', ...extra,
  };
  if (finish === 'plastic') return <meshPhongMaterial {...base} specular="#6A6A6A" shininess={48} />;
  if (finish === 'glass') return <meshPhongMaterial {...base} specular="#FFFFFF" shininess={90} />;
  if (finish === 'stylized') return <meshStandardMaterial {...base} roughness={0.74} metalness={0} />;
  return <meshLambertMaterial {...base} flatShading={finish === 'texel' || finish === 'facet'} />;
};

/** Cor lisa que substitui cada textura pixelada nos demais acabamentos. */
const PLAIN: Partial<Record<TexelName, string>> = { metal: '#C9D3DA', water: '#4DB4F2', planks: '#C9935A', dark_planks: '#7A5236', glass: '#BFE8F7', torch: '#FFC23A', concrete: '#B9B4C6' };

/** Textura pixelada no estilo de console e de blocos; cor lisa nos demais. */
export function useSurface() {
  const texelled = useLook().finish === 'texel';
  return (tex: TexelName | undefined, color = '#FFFFFF', repeat: [number, number] = [1, 1]): { map?: THREE.Texture; color?: string } => {
    if (texelled) return { map: tex ? texel(tex, ...repeat) : cloth(color), color: tex ? color : '#FFFFFF' };
    const plain = tex && PLAIN[tex];
    return tex && !plain ? { map: texel(tex, ...repeat), color } : { color: plain ? mix(plain, color, color === '#FFFFFF' ? 0 : 0.4) : color };
  };
}

/** Bloco no acabamento do estilo. Nos pixelados, a cor recebe trama para nunca ficar chapada. */
export const Block: React.FC<{ at: V3; size: V3; tex?: TexelName; color?: string; repeat?: [number, number]; turn?: V3; emissive?: string; glow?: number; solid?: boolean; map?: THREE.Texture }> = ({
  at, size, tex, color = '#FFFFFF', repeat = [1, 1], turn, emissive, glow, solid, map,
}) => {
  const surface = useSurface();
  return (
    <mesh position={at} rotation={turn || [0, 0, 0]}>
      <boxGeometry args={size} />
      <Mat {...(map ? { map } : surface(tex, color, repeat))} emissive={emissive} glow={glow} solid={solid} />
    </mesh>
  );
};

const boxes = new Map<string, THREE.BufferGeometry>();

/** Caixa de cantos arredondados (ou chanfrados, com 1 segmento), reaproveitada entre peças do mesmo tamanho. */
export function roundBox(w: number, h: number, d: number, r: number, segments = 3): THREE.BufferGeometry {
  const key = [w, h, d, r].map((v) => v.toFixed(3)).join() + segments;
  let geometry = boxes.get(key);
  if (!geometry) {
    geometry = new RoundedBoxGeometry(w, h, d, segments, Math.min(r, w / 2.01, h / 2.01, d / 2.01));
    boxes.set(key, geometry);
  }
  return geometry;
}

export interface SlabProps {
  at: V3;
  size: V3;
  color: string;
  /** Raio do canto; 0 = quina viva. */
  r?: number;
  turn?: V3;
  map?: THREE.Texture;
  emissive?: string;
  glow?: number;
  solid?: boolean;
}

/** Peça lisa de cenário ou de corpo, com o canto que o estilo pedir. */
export const Slab: React.FC<SlabProps> = ({ at, size, color, r = 0, turn, map, emissive, glow, solid }) => {
  const plastic = useLook().finish === 'plastic';
  return (
    <mesh position={at} rotation={turn || [0, 0, 0]} geometry={r ? roundBox(...size, r, plastic ? 2 : 3) : undefined}>
      {r ? null : <boxGeometry args={size} />}
      <Mat color={color} map={map} emissive={emissive} glow={glow} solid={solid} />
    </mesh>
  );
};

/** Esfera no nível de detalhe do estilo: facetada ou lisa. */
export const Ball: React.FC<{ at: V3; r: number; squash?: V3; turn?: V3; children: React.ReactNode }> = ({ at, r, squash, turn, children }) => {
  const { finish } = useLook();
  return (
    <mesh position={at} scale={squash || [1, 1, 1]} rotation={turn || [0, 0, 0]}>
      {finish === 'texel' || finish === 'facet' ? <icosahedronGeometry args={[r, finish === 'facet' && r > 9 ? 1 : 0]} /> : <sphereGeometry args={[r, 18, 14]} />}
      {children}
    </mesh>
  );
};

/** Brilho aditivo voltado para a câmera. */
export const Halo: React.FC<{ at: V3; size: V3 | number; color: string; opacity?: number; fog?: boolean }> = ({ at, size, color, opacity = 1, fog = false }) => {
  const texelled = useLook().finish === 'texel';
  return (
    <mesh position={at} scale={size}>
      <planeGeometry args={[1, 1]} />
      <Mat solid additive map={texelled ? haloTexture(color) : softHalo(color)} opacity={opacity} fog={fog} />
    </mesh>
  );
};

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

export type BitShape = 'cube' | 'gem' | 'ball';

/** Muitas peças iguais num único desenho; a posição de cada quadro vem pronta de quem chama. */
export const Swarm: React.FC<{ bits: Bit[]; shape: BitShape; children: React.ReactNode }> = ({ bits, shape, children }) => {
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
      {shape === 'cube' ? <boxGeometry args={[1, 1, 1]} /> : shape === 'gem' ? <octahedronGeometry args={[0.62, 0]} /> : <sphereGeometry args={[0.55, 10, 8]} />}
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
