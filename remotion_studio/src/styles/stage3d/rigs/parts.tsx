import React from 'react';
import type * as THREE from 'three';
import { Mat, roundBox, type V3 } from '../kit';
import { softFace, type FaceStyle } from '../materials/softAtlas';
import type { FaceState } from '../materials/pixelAtlas';
import { align } from './shared';

export const between = (a: V3, b: V3, k: number): V3 => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];

/** Bloco chanfrado de comprimento fixo entre duas articulações: membro de brinquedo. */
export const Brick: React.FC<{ a: V3; b: V3; length: number; w: number; d: number; r: number; children: React.ReactNode }> = ({ a, b, length, w, d, r, children }) => (
  <mesh position={between(a, b, 0.5)} quaternion={align(b, a)} geometry={roundBox(w, length, d, r, 2)}>{children}</mesh>
);

/** Rosto desenhado numa casca curva um pouco à frente da cabeça de raio `r`. */
export const FaceShell: React.FC<{ r: number; look: FaceStyle; hair: string; face: FaceState; squash?: V3; wide?: number; tall?: number; children?: never }> = ({ r, look, hair, face, squash = [1, 1, 1], wide = 1, tall = 0.88 }) => (
  <mesh scale={squash}>
    <sphereGeometry args={[r * 1.012, 20, 16, Math.PI / 2 - wide, wide * 2, Math.PI / 2 - tall, tall * 2]} />
    <Mat map={softFace(look, hair, face)} cutout />
  </mesh>
);

/** Volume entre dois pontos com raios diferentes e pontas redondas. */
export const Tube: React.FC<{ a: V3; b: V3; r0: number; r1: number; children: React.ReactNode }> = ({ a, b, r0, r1, children }) => {
  const length = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) || 1e-4;
  return (
    <mesh position={between(a, b, 0.5)} quaternion={align(a, b)} scale={[1, length, 1]}>
      <cylinderGeometry args={[r1, r0, 1, 16, 1, true] as ConstructorParameters<typeof THREE.CylinderGeometry>} />
      {children}
    </mesh>
  );
};
