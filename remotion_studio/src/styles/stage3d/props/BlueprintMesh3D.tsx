import React from 'react';
import type { Blueprint, BlueprintPart } from '../../../types';
import { Mat, roundBox, useLook, useSurface, type V3 } from '../kit';

const DEG = Math.PI / 180;

/** Uma primitiva no acabamento do estilo: blocada, facetada ou lisa. */
const Part: React.FC<{ part: BlueprintPart }> = ({ part }) => {
  const { finish, kind } = useLook();
  const surface = useSurface();
  const [w, h, d] = part.size;
  const voxel = kind === 'voxel';
  const faceted = finish === 'texel' || finish === 'facet';
  const sides = faceted ? 8 : 20;
  const turn = part.turn.map((v) => v * DEG) as V3;
  const paint = <Mat {...surface(undefined, part.color)} />;
  let scale: V3 = [1, 1, 1];
  let geometry: React.ReactNode;
  let rounded = false;
  if (part.shape === 'box' || (voxel && (part.shape === 'sphere' || part.shape === 'capsule'))) {
    // Brinquedo de montar tem o canto arredondado; bloco e console, quina viva.
    rounded = finish === 'plastic';
    geometry = rounded ? null : <boxGeometry args={[w, h, d]} />;
  } else if (part.shape === 'cylinder' || part.shape === 'cone') {
    scale = [w, h, d];
    const top = part.shape === 'cone' ? 0 : 0.5;
    geometry = voxel
      ? <cylinderGeometry args={[top * Math.SQRT2, Math.SQRT1_2, 1, 4, 1, false, Math.PI / 4]} />
      : <cylinderGeometry args={[top, 0.5, 1, sides]} />;
  } else if (part.shape === 'sphere') {
    scale = [w, h, d];
    geometry = faceted ? <icosahedronGeometry args={[0.5, 1]} /> : <sphereGeometry args={[0.5, 16, 11]} />;
  } else if (part.shape === 'capsule') {
    // Raio 0,25 e haste 0,5: caixa de 0,5 × 1 × 0,5.
    scale = [w * 2, h, d * 2];
    geometry = <capsuleGeometry args={[0.25, 0.5, faceted ? 2 : 4, faceted ? 7 : 12]} />;
  } else {
    // Anel de raio externo 0,5 com tubo de 0,1: a espessura pedida vai na profundidade.
    scale = [w, h, d * 5];
    geometry = <torusGeometry args={[0.4, 0.1, voxel ? 4 : faceted ? 6 : 8, voxel ? 8 : faceted ? 10 : 18]} />;
  }
  return (
    <mesh position={part.at as V3} rotation={turn} scale={scale} geometry={rounded ? roundBox(w, h, d, Math.min(w, h, d) * 0.22, 2) : undefined}>
      {geometry}
      {paint}
    </mesh>
  );
};

/** Objeto inédito montado das peças validadas; base em y = 0. */
export const BlueprintMesh3D: React.FC<{ data: Blueprint; scale?: number }> = ({ data, scale = 1 }) => (
  <group scale={scale}>
    {data.parts.map((part, i) => <Part key={i} part={part} />)}
  </group>
);
