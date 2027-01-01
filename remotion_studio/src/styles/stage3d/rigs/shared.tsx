import type { Blueprint } from '../../../types';
import { BlueprintMesh3D } from '../props/BlueprintMesh3D';
import React from 'react';
import * as THREE from 'three';
import { blockFace, hazardFace, texel } from '../materials/pixelAtlas';
import { softHand, softSkull } from '../materials/softAtlas';
import type { FaceState } from '../materials/pixelAtlas';
import { Ball, Block, Bone, Halo, Mat, useLook, useSurface, type V3 } from '../kit';
import type { Wear } from '../../stage/appearance';
import { PROP_SHAPES } from '../../stage/props';
import { loadedModel } from '../../../components/propLoader';
import { fitModel } from '../../stage/props';
import { IconMesh3D } from '../props/IconMesh3D';
import { ITEM_SHAPES, ProceduralProp3D, PROP_RECIPES } from '../props/ProceduralProp3D';
import type { Skeleton3D } from '../skeleton3d';

/** Corte de raio-X do modelo didático. */
export interface Scan {
  /** 0 = corpo opaco; 1 = pele e roupa translúcidas. */
  open: number;
  /** O corpo inteiro, e não só o tronco. */
  full: boolean;
  /** Quanto a região atingida brilha, e em que cor. */
  heat: number;
  color: string;
  /** Batida do coração (0..1). */
  beat: number;
}

/** Tudo que um corpo precisa para ser vestido, em unidades do ator. */
export interface RigProps {
  sk: Skeleton3D;
  skin: string;
  shirt: string;
  pants: string;
  hair: string;
  face: FaceState;
  /** Inclinação e giro da cabeça, em radianos. */
  nod: number;
  turn: number;
  prop?: string;
  /** A camiseta está na mão: o tronco fica descoberto. */
  bare: boolean;
  /** Marcas de mãos no tronco: 0 = nenhuma, 1 = inteiras. */
  prints: number;
  /** Corpo, roupa e cabeça da ficha; sem ela, o visual próprio do estilo. */
  wear?: Wear;
  scan?: Scan;
}

const UP = new THREE.Vector3(0, 1, 0);

/** Giro que alinha o eixo Y de uma peça com a direção `a` → `b`. */
export const align = (a: V3, b: V3) => new THREE.Quaternion().setFromUnitVectors(UP, new THREE.Vector3(...b).sub(new THREE.Vector3(...a)).normalize());

/** Modelo do acervo para o que este ator segura; sem ele, vale o desenho por código. */
export const HandModel = React.createContext<{ id: string; glb?: string; size?: number[]; blueprint?: Blueprint } | null>(null);

/** Objeto na mão ou solto, em unidades do ator. */
export const Prop3D: React.FC<{ id: string; color: string; voxel: boolean }> = ({ id, color, voxel }) => {
  const surface = useSurface();
  const texelled = useLook().finish === 'texel';
  const held = React.useContext(HandModel);
  const model = held && held.id === id && held.glb ? loadedModel(held.glb) : null;
  const drawn = held && held.id === id ? held.blueprint : undefined;
  if (drawn) {
    // O ponto de pega vai para a mão; o maior lado cabe nela.
    const k = 22 / Math.max(...drawn.size);
    return <group position={[-drawn.grip_point[0] * k, -drawn.grip_point[1] * k, 5 - drawn.grip_point[2] * k]}><BlueprintMesh3D data={drawn} scale={k} /></group>;
  }
  if (held?.size && model) {
    const fit = fitModel(held.size, { w: 26, h: 22 });
    return (
      <group position={[0, -6, 5]}>
        <mesh geometry={model.geometry} position={[0, fit.lift, 0]} scale={fit.scale} rotation={[fit.tilt, 0, 0]}><Mat vertexColors side={THREE.DoubleSide} /></mesh>
      </group>
    );
  }
  if (id === 'hazard_bag') return <HazardBag3D voxel={voxel} open={false} />;
  if (id === 'shirt') {
    return (
      <group>
        <Block at={[0, -8, 0]} size={[15, 20, 4]} color={color} />
        {[-1, 1].map((d) => <Block key={d} at={[d * 9.5, -2.5, 0]} size={[7, 8, 3.6]} turn={voxel ? undefined : [0, 0, d * 0.5]} color={color} />)}
      </group>
    );
  }
  // Na orelha, o monofone de perfil: a placa do celular seria vista de quina e sumiria.
  if (id === 'phone_ear') {
    return (
      <group position={[0, 3, 1]} rotation={[0.5, 0, 0]}>
        <Block at={[0, 0, 0]} size={[3.6, 17, 3.6]} color="#23262E" />
        {[-1, 1].map((d) => <Block key={d} at={[0, d * 8, -2]} size={[5.6, 5.6, 7.4]} color="#15171C" />)}
      </group>
    );
  }
  // O que a cena mais usa na mão tem forma própria; o resto é uma placa com o ícone.
  if (id === 'phone' && texelled && !voxel) {
    return (
      <group position={[0, 3, 3]} rotation={[0.2, 0, 0.35]}>
        <Block at={[0, 0, 0]} size={[3.4, 15, 3.4]} color="#2B2E36" />
        {[-1, 1].map((d) => <Block key={d} at={[0, d * 7.2, 1.8]} size={[5.4, 4.6, 6]} color="#1D2027" />)}
      </group>
    );
  }
  if (id === 'phone') {
    return (
      <group position={[0, 4, 3]}>
        <Block at={[0, 0, 0]} size={[8.5, 16, 1.8]} color="#23262E" />
        <Block at={[0, 0.4, 1]} size={[7.2, 13.2, 0.3]} color="#BFE6FF" emissive="#8FC8FF" glow={0.6} />
      </group>
    );
  }
  if (id === 'book') {
    return (
      <group position={[0, 3, 3]} rotation={[-0.25, 0.3, 0]}>
        <Block at={[0, 0, 0]} size={[13, 17, 3.6]} color="#8E3B32" />
        <Block at={[0.7, 0, 0]} size={[12.4, 15.8, 2.6]} color="#EFE4C8" />
      </group>
    );
  }
  if (PROP_RECIPES.includes(id)) {
    // Mesma receita do objeto no chão, no tamanho da mão.
    const shape = PROP_SHAPES[id] || ITEM_SHAPES[id];
    const k = Math.min(20 / shape.h, 26 / shape.w);
    return <group position={[0, -shape.h * k * 0.3, 4]} scale={k}><ProceduralProp3D kind={id} shape={shape} sec={0} /></group>;
  }
  return <group position={[0, -9, 3]}><IconMesh3D kind={id} w={20} h={20} d={5} /></group>;
};

/** Saco (ou baú, em blocos) amarelo de risco; base em y = 0. */
export const HazardBag3D: React.FC<{ voxel: boolean; open: boolean }> = ({ voxel, open }) => {
  if (voxel) {
    return (
      <group>
        <mesh position={[0, 13, 0]}><boxGeometry args={[30, 26, 26]} /><Mat map={hazardFace()} /></mesh>
        <group position={[0, 26, -13]} rotation={[open ? -1.5 : 0, 0, 0]}><Block at={[0, 4, 13]} size={[31, 8, 27]} tex="stripes" /></group>
      </group>
    );
  }
  return (
    <group>
      <mesh position={[0, 13, 0]}><cylinderGeometry args={[open ? 12 : 7, 15, 26, 9]} /><Mat color="#FFD21F" emissive="#5A4300" glow={0.5} /></mesh>
      {open
        ? <mesh position={[0, 26.4, 0]} rotation={[-Math.PI / 2, 0, 0]}><circleGeometry args={[11, 9]} /><Mat color="#4A3800" solid /></mesh>
        : <mesh position={[0, 29, 0]}><coneGeometry args={[7, 8, 7]} /><Mat color="#FFD21F" /></mesh>}
      <mesh position={[0, 12, 14.4]} rotation={[-0.12, 0, 0]}><planeGeometry args={[17, 17]} /><Mat map={hazardFace(32)} solid /></mesh>
    </group>
  );
};

/** Duas mãos brilhando no tronco; origem no meio do peito, na frente do corpo. */
export const Handprints: React.FC<{ grow: number; size: number; gap: number; color?: string; halo?: number }> = ({ grow, size, gap, color = '#39FF6A', halo = 0.75 }) => {
  const hand = useLook().finish === 'texel' ? texel('hand') : softHand();
  return grow <= 0.01 ? null : (
    <group>
      <Halo at={[0, 0, 0.5]} size={[size * 5 * grow, size * 4 * grow, 1]} color={color} opacity={halo} />
      {[-1, 1].map((d) => (
        <mesh key={d} position={[d * gap, d, 1]} rotation={[0, 0, d * -0.2]} scale={[d * grow, grow, 1]}>
          <planeGeometry args={[size, size]} />
          <Mat solid cutout map={hand} color={color} side={THREE.DoubleSide} fog={false} />
        </mesh>
      ))}
    </group>
  );
};

/** Ossos vistos no raio-X; os mesmos para todos os corpos. */
export const Bones: React.FC<{ sk: Skeleton3D; color: string; sec: number; voxel: boolean; turn: number }> = ({ sk, color, sec, voxel, turn }) => {
  const texelled = useLook().finish === 'texel';
  const bone = <Mat solid map={texelled ? texel('bone') : null} color={color} fog={false} />;
  const spine: V3[] = [0.15, 0.35, 0.55, 0.75, 0.95].map((k) => [0, sk.hip[1] + (sk.neck[1] - sk.hip[1]) * k, sk.hip[2] + (sk.neck[2] - sk.hip[2]) * k]);
  const skull = <Mat solid map={texelled ? blockFace('#DDF6FF', '#DDF6FF', { mood: 'skull', blink: false, jaw: null }) : softSkull()} color={color} fog={false} />;
  const s = sk.headR * 1.35;
  const beat = 1 + Math.max(0, Math.sin(sec * 7)) * 0.25;
  return (
    <group>
      {[...sk.arms, ...sk.legs].map((l, i) => (
        <group key={i}>
          <Bone a={l.root} b={l.joint} r0={1.7} r1={1.4} sides={5}>{bone}</Bone>
          <Bone a={l.joint} b={l.end} r0={1.5} r1={1.2} sides={5}>{bone}</Bone>
          {[l.root, l.joint, l.end].map((p, k) => <mesh key={k} position={p}><octahedronGeometry args={[2.5, 0]} />{bone}</mesh>)}
        </group>
      ))}
      {spine.map((p, i) => <mesh key={i} position={p}><boxGeometry args={[3.4, 3.2, 3]} />{bone}</mesh>)}
      {spine.slice(2).map((p, i) => <mesh key={i} position={p} rotation={[Math.PI / 2, 0, 0]} scale={[1, 0.7, 1]}><torusGeometry args={[7 + (i === 1 ? 0.8 : 0), 0.75, 4, 10]} />{bone}</mesh>)}
      <group position={sk.head} rotation={[0, turn, 0]}>
        {voxel ? <mesh><boxGeometry args={[s, s, s]} />{skull}</mesh> : (
          <>
            {texelled ? <mesh scale={[0.92, 1, 0.9]}><icosahedronGeometry args={[s * 0.56, 1]} />{bone}</mesh> : <Ball at={[0, 0, 0]} r={s * 0.56} squash={[0.92, 1, 0.9]}>{bone}</Ball>}
            <mesh position={[0, -s * 0.05, s * 0.52]}><circleGeometry args={[s * 0.44, texelled ? 10 : 24]} />{skull}</mesh>
          </>
        )}
      </group>
      <mesh position={[0, sk.hip[1] + 1, 0]}><boxGeometry args={[12, 4, 5]} />{bone}</mesh>
      <mesh position={[2.5, sk.neck[1] - 8, sk.neck[2]]} scale={beat}><octahedronGeometry args={[3, 0]} /><Mat solid color="#FF5A6E" fog={false} /></mesh>
    </group>
  );
};
