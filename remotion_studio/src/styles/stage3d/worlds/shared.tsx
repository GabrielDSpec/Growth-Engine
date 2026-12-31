import React from 'react';
import type { DoorZone } from '../../stage/doorway';
import type { StagePlan } from '../../stage/timeline';
import { Mat } from '../kit';
import type { Space } from '../camera3d';

export interface World3DProps {
  plan: StagePlan;
  space: Space;
  sec: number;
  vertical: boolean;
  /** Banheiro, quando a cena tem banho. */
  wet: boolean;
  /** X do ator que recebe o foco de luz. */
  light: number;
  /** Área evacuada: barreiras listradas na rua. */
  hazard: boolean;
}

/** Luz, neblina e céu de cada cenário; o motor aplica e o cenário só constrói a geometria. */
export interface Mood3D {
  sky: string[];
  fog: [color: string, near: number, far: number];
  ambient: [sky: string, ground: string, k: number];
  sun: [color: string, k: number, x: number, y: number, z: number];
}

/** Caixa escura fechada atrás do vão: porta aberta mostra um corredor, nunca céu, janela ou lâmpada. */
export const Vestibule: React.FC<{ zone: DoorZone; face: number; depth?: number }> = ({ zone, face, depth = 1.2 }) => {
  const { x, w, h } = zone;
  const dark = <Mat solid color="#05060A" fog={false} side={2} />;
  const z = face - depth / 2;
  return (
    <group position={[x, 0, 0]}>
      <mesh position={[0, h / 2, face - depth]}><planeGeometry args={[w, h]} />{dark}</mesh>
      {[-1, 1].map((s) => <mesh key={s} position={[s * (w / 2 - 0.025), h / 2, z]} rotation={[0, Math.PI / 2, 0]}><planeGeometry args={[depth, h]} />{dark}</mesh>)}
      {[0.006, h - 0.025].map((y) => <mesh key={y} position={[0, y, z]} rotation={[Math.PI / 2, 0, 0]}><planeGeometry args={[w, depth]} />{dark}</mesh>)}
    </group>
  );
};

/** Réguas luminosas do raio-X: comparam a altura dos atores sem escrever medida nenhuma. */
export const HeightRuler3D: React.FC<{ plan: StagePlan; space: Space; grow: number }> = ({ plan, space, grow }) => {
  const left = space.X(plan.geo.x + 4);
  const wide = (plan.geo.w * 0.97) / space.ppu;
  const ray = (color: string) => <Mat solid color={color} fog={false} />;
  return (
    <group position={[0, 0, -0.5]}>
      <mesh position={[left, 0.97 * grow, 0]}><boxGeometry args={[0.03, 1.94 * grow, 0.03]} />{ray('#7FDBFF')}</mesh>
      {Array.from({ length: 11 }, (_, i) => (i / 10 <= grow ? <mesh key={i} position={[left + (i % 5 ? 0.05 : 0.09), i * 0.18, 0]}><boxGeometry args={[i % 5 ? 0.1 : 0.18, 0.02, 0.02]} />{ray('#7FDBFF')}</mesh> : null))}
      {plan.actors.map((a) => <mesh key={a.spec.id} position={[left + (wide * grow) / 2, (103 * a.u) / space.ppu, 0]}><boxGeometry args={[wide * grow, 0.02, 0.02]} />{ray(a.spec.glow_color || '#7FDBFF')}</mesh>)}
    </group>
  );
};
