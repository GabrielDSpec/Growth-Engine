import React from 'react';
import type { PropMotion } from '../../stage/propMotion';
import type { PropShape } from '../../stage/props';
import { Halo, Mat } from '../kit';

/** Anel que sai do objeto e some: toque de telefone, som de rádio, pulso de alerta. */
const Ring: React.FC<{ t: number; radius: number; y: number; z: number; color: string }> = ({ t, radius, y, z, color }) => (
  <mesh position={[0, y, z]} scale={radius * (0.55 + t * 0.9)}>
    <torusGeometry args={[1, 0.035, 6, 32]} />
    <Mat solid additive color={color} opacity={(1 - t) * 0.85} />
  </mesh>
);

/**
 * Estado animado de um objeto 3D, seja modelo `.glb` ou desenho por código: tremor, balanço, pulso, ondas e luz.
 * A base do objeto fica em y = 0. Cada receita lê de `motion` o que é peça própria (fone, abajur, porta, carretel).
 */
export const AnimatedProp3D: React.FC<{ motion: PropMotion; shape: PropShape; halo: boolean; y: number; children: React.ReactNode }> = ({ motion, shape, halo, y, children }) => {
  const { w, h, d, glow } = shape;
  const slide = (1 - motion.enter) * w * 1.6;
  const center = y + h * (shape.stand ? 0.5 : 0.82);
  return (
    <>
      <group position={[motion.dx * w + slide, y + motion.dy * h, 0]} rotation={[0, 0, -(motion.tilt * Math.PI) / 180]} scale={motion.scale}>
        {children}
      </group>
      {motion.waves.map((t, i) => <Ring key={i} t={t} radius={Math.max(w, 0.5) * 0.75} y={center} z={d / 2 + 0.1} color={glow || '#FFD21F'} />)}
      {glow && halo ? <Halo at={[0, center, d / 2 + 0.12]} size={Math.max(1.1, w * 1.9)} color={glow} opacity={Math.min(1, Math.max(0, 0.34 * motion.light))} /> : null}
    </>
  );
};
