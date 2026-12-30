import React from 'react';
import { mix } from '../../primitives/color';
import { cloth, polyFace } from '../materials/pixelAtlas';
import { Bone, Mat, useLook, type V3 } from '../kit';
import { fabrics } from '../../stage/appearance';
import { HeadAt, HeadParts3D, Physique, TorsoParts3D } from './CharacterParts3D';
import { Handprints, Prop3D, align, type RigProps } from './shared';

const between = (a: V3, b: V3, k: number): V3 => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
const Ball: React.FC<{ at: V3; r: number; children: React.ReactNode }> = ({ at, r, children }) => <mesh position={at}><icosahedronGeometry args={[r, 0]} />{children}</mesh>;

/** Corpo facetado de console: cotovelos e joelhos dobram, rosto pintado numa casca sobre a cabeça. */
export const RigLowPoly: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints, wear }) => {
  const { xray } = useLook();
  const { hip, neck, head, headR: r } = sk;
  const skinMat = <Mat map={cloth(skin, 0.05)} />;
  const topMat = <Mat map={cloth(bare ? skin : shirt, bare ? 0.05 : 0.12)} />;
  const wool = (color: string) => <Mat map={cloth(color, color === skin ? 0.05 : 0.12)} />;
  const cut = fabrics({ skin, top: bare ? skin : shirt, pants, wear, bare });
  const legMat = wool(cut.thigh);
  const shinMat = wool(cut.shin);
  const upperMat = wool(cut.upper);
  const foreMat = wool(cut.fore);
  const hairMat = <Mat map={cloth(hair, 0.16)} />;
  const belt = between(hip, neck, 0.1);
  const waist = between(hip, neck, 0.42);
  return (
    <Physique wear={wear}>
      {sk.legs.map((l, i) => (
        <group key={i}>
          <Bone a={l.root} b={l.joint} r0={5.4} r1={4.2} sides={7}>{legMat}</Bone>
          <Bone a={l.joint} b={[l.end[0], l.end[1] + 3, l.end[2]]} r0={4.3} r1={3.5} sides={7}>{shinMat}</Bone>
          <Ball at={l.joint} r={4.4}>{shinMat}</Ball>
          <mesh position={[l.end[0], l.end[1] + 2.4, l.end[2] + 2.6]}><boxGeometry args={[7, 4.8, 13]} /><Mat map={cloth(cut.shoes || '#2B2735', 0.2)} /></mesh>
        </group>
      ))}
      <Bone a={[hip[0], hip[1] - 4, hip[2]]} b={belt} r0={7.6} r1={8.4} sides={8} flat={0.7}>{legMat}</Bone>
      <Bone a={belt} b={waist} r0={8.4} r1={8.8} sides={8} flat={0.68}>{topMat}</Bone>
      <Bone a={waist} b={neck} r0={8.8} r1={10.6} sides={8} flat={0.64}>{topMat}</Bone>
      <Bone a={between(hip, neck, 0.06)} b={between(hip, neck, 0.15)} r0={8.8} r1={8.8} sides={8} flat={0.72}><Mat color={mix(pants, '#000000', 0.5)} /></Bone>
      <Bone a={neck} b={head} r0={3.8} r1={3.8} sides={6}>{skinMat}</Bone>

      {sk.arms.map((l, i) => (
        <group key={i}>
          <Ball at={l.root} r={4.7}>{upperMat}</Ball>
          <Bone a={l.root} b={between(l.root, l.joint, 0.78)} r0={4.5} r1={4.3} sides={7}>{upperMat}</Bone>
          <Bone a={between(l.root, l.joint, 0.7)} b={l.joint} r0={3.1} r1={2.9} sides={6}>{foreMat}</Bone>
          <Ball at={l.joint} r={3}>{foreMat}</Ball>
          <Bone a={l.joint} b={l.end} r0={cut.fore === skin ? 3 : 3.5} r1={cut.fore === skin ? 2.4 : 3} sides={6}>{foreMat}</Bone>
          <Ball at={l.end} r={3.9}>{skinMat}</Ball>
        </group>
      ))}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}

      <TorsoParts3D hip={hip} neck={neck} w={9.8} d={6.4} top={shirt} pants={pants} skin={skin} wear={wear} bare={bare} />
      <HeadAt at={head} nod={nod} turn={turn} wear={wear}>
        <mesh scale={[0.94, 1.06, 0.96]}><sphereGeometry args={[r, 10, 8]} />{skinMat}</mesh>
        {xray ? null : (
          <>
            {/* Calota de cabelo: mais baixa na nuca do que na testa. */}
            {wear?.hair ? null : <mesh scale={[1.02, 1.12, 1.03]} rotation={[-0.42, 0, 0]}><sphereGeometry args={[r, 10, 5, 0, Math.PI * 2, 0, Math.PI * 0.47]} />{hairMat}</mesh>}
            {wear ? <HeadParts3D shape={{ r, squash: [0.96, 1.08, 0.98], eye: [0.38, 0.17] }} hair={hair} wear={wear} /> : null}
            <mesh scale={[0.95, 1.07, 0.98]}>
              <sphereGeometry args={[r * 1.03, 12, 10, Math.PI * 0.5 - 0.98, 1.96, Math.PI * 0.5 - 0.86, 1.72]} />
              <Mat map={polyFace(mix(hair, '#000000', 0.25), face)} cutout solid />
            </mesh>
            {[-1, 1].map((d) => <mesh key={d} position={[d * r * 0.95, -1, 0]}><octahedronGeometry args={[2.8, 0]} />{skinMat}</mesh>)}
            <mesh position={[0, -r * 0.12, r * 0.99]}><coneGeometry args={[1.9, 4, 4]} />{skinMat}</mesh>
          </>
        )}
      </HeadAt>
      <group position={between(hip, neck, 0.56)} quaternion={align(hip, neck)}>
        <group position={[0, 0, 7.6]}><Handprints grow={prints} size={8.5} gap={4.6} /></group>
      </group>
    </Physique>
  );
};
