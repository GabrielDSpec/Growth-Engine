import React, { useMemo } from 'react';
import * as THREE from 'three';
import { mix } from '../../primitives/color';
import { DEFAULT_PORTAL } from '../../stage/door';
import { PROP_SHAPES } from '../../stage/props';
import type { DoorPortal } from '../../../types';
import { Block, Halo, Mat } from '../kit';
import { ProceduralProp3D, PROP_RECIPES } from './ProceduralProp3D';

/** Fundo e largura do cômodo atrás da porta: a parede (ou a torre) esconde o resto. */
const DEPTH = 3.3;
const WIDE = 2.2;
/** Face do portal, atrás da folha fechada. */
const FRONT = -0.1;

const Preview: React.FC<{ kind: string; sec: number; lit: string }> = ({ kind, sec, lit }) => {
  if (kind === 'control_panel') return (
    <group position={[0, 0, 0]}>
      <Block at={[0, 0.5, 0]} size={[0.8, 1, 0.3]} color="#3A4252" solid />
      <Block at={[0, 1.08, 0.08]} size={[0.86, 0.3, 0.34]} color="#525C70" solid />
      {['#FF5A4F', '#FFD24A', '#59F2A0'].map((color, i) => <Block key={color} at={[-0.24 + i * 0.24, 1.1, 0.27]} size={[0.12, 0.1, 0.03]} color={color} solid />)}
    </group>
  );
  if (kind === 'key') return (
    <group>
      <Block at={[0, 0.32, 0]} size={[0.5, 0.64, 0.4]} color="#5B3A24" solid />
      <mesh position={[-0.1, 0.82, 0]}><torusGeometry args={[0.09, 0.03, 6, 14]} /><Mat solid color="#FFD24A" /></mesh>
      <Block at={[0.1, 0.82, 0]} size={[0.24, 0.05, 0.04]} color="#FFD24A" solid />
      <Halo at={[0, 0.84, 0.05]} size={0.9} color={lit} opacity={0.5} />
    </group>
  );
  const known = PROP_RECIPES.includes(kind) && PROP_SHAPES[kind] ? kind : 'crate';
  const shape = PROP_SHAPES[known];
  const lift = shape.stand ? 0.72 : 0;
  return (
    <group>
      {lift ? <Block at={[0, lift / 2, 0]} size={[0.6, lift, 0.4]} color="#5B3A24" solid /> : null}
      <group position={[0, lift, 0]}><ProceduralProp3D kind={known} shape={shape} sec={sec} light={1} /></group>
    </group>
  );
};

/** Trapézio de luz no chão, da soleira para a frente. */
const Spill: React.FC<{ w: number; color: string; k: number }> = ({ w, color, k }) => {
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const [near, far, reach] = [w * 0.45, w * 0.95, 1.5];
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-near, 0, 0, -far, 0, reach, far, 0, reach, -near, 0, 0, far, 0, reach, near, 0, 0]), 3));
    return g;
  }, [w]);
  return <mesh geometry={geometry} position={[0, 0.04, 0.05]}><Mat solid additive color={color} opacity={0.34 * k} side={THREE.DoubleSide} /></mesh>;
};

/**
 * O lugar do outro lado da porta: piso, paredes, teto, um foco de luz e um objeto da cena seguinte. Tudo sem sombra nem
 * luz calculada, para não pesar; visto de fora as faces somem e só aparece pelo vão.
 */
export const Portal3D: React.FC<{ portal?: DoorPortal; w: number; h: number; swing: number; sec: number }> = ({ portal, w, h, swing, sec }) => {
  const p = portal || DEFAULT_PORTAL;
  const tall = h - 0.03;
  const middle = FRONT - DEPTH / 2;
  const face = (color: string) => <Mat solid color={color} fog={false} />;
  return (
    <group>
      <mesh position={[0, tall / 2, FRONT - DEPTH]}><planeGeometry args={[WIDE, tall]} />{face(p.wall_color)}</mesh>
      {[-1, 1].map((s) => <mesh key={s} position={[(s * WIDE) / 2, tall / 2, middle]} rotation={[0, (-s * Math.PI) / 2, 0]}><planeGeometry args={[DEPTH, tall]} />{face(mix(p.wall_color, '#000000', 0.35))}</mesh>)}
      <mesh position={[0, 0.008, middle]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[WIDE, DEPTH]} />{face(p.floor_color)}</mesh>
      <mesh position={[0, tall, middle]} rotation={[Math.PI / 2, 0, 0]}><planeGeometry args={[WIDE, DEPTH]} />{face(mix(p.wall_color, '#000000', 0.55))}</mesh>
      {/* Tábuas do piso e rodapé dão a profundidade. */}
      {[-0.55, 0, 0.55].map((x) => <Block key={x} at={[x, 0.012, middle]} size={[0.02, 0.004, DEPTH]} color={mix(p.floor_color, '#000000', 0.4)} solid />)}
      <Block at={[0, 0.07, FRONT - DEPTH + 0.02]} size={[WIDE, 0.14, 0.02]} color={mix(p.wall_color, '#000000', 0.45)} solid />
      <Block at={[0.42, 1.5, FRONT - DEPTH + 0.03]} size={[0.42, 0.56, 0.02]} color={p.light_color} solid />
      <Halo at={[0.42, 1.5, FRONT - DEPTH + 0.3]} size={2.2} color={p.light_color} opacity={0.55} />
      <group position={[0.12, 0, FRONT - 2.2]}><Preview kind={p.preview_prop || 'lamp'} sec={sec} lit={p.light_color} /></group>
      {swing > 0.08 ? <Spill w={w} color={p.light_color} k={swing} /> : null}
    </group>
  );
};
