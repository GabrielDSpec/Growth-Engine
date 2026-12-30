import React from 'react';
import { mix } from '../../primitives/color';
import { Ball, Bone, Mat, useLook } from '../kit';
import type { FaceStyle } from '../materials/softAtlas';
import { fabrics } from '../../stage/appearance';
import { HeadAt, HeadParts3D, Physique, TorsoParts3D } from './CharacterParts3D';
import { Handprints, Prop3D, align, type RigProps } from './shared';
import { FaceShell, between } from './parts';

const FACE: FaceStyle = { id: 'facet', eye: 'dot', gap: 0.36, rx: 0.12, ry: 0.17, iris: '#1A1420', brow: 0.055, lip: '#7A2B34', blush: '#FF8F7A' };

/** Corpo geométrico: troncos de pirâmide, juntas em cristal e cabelo em pontas, sempre com faces planas. */
export const RigFacet: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints, wear }) => {
  const { xray } = useLook();
  const { hip, neck, head, headR: r } = sk;
  const top = bare ? skin : shirt;
  const skinMat = <Mat color={skin} />;
  const topMat = <Mat color={top} />;
  const legMat = <Mat color={pants} />;
  const cut = fabrics({ skin, top, pants, wear, bare });
  const thighMat = <Mat color={cut.thigh} />;
  const shinMat = <Mat color={cut.shin} />;
  const upperMat = <Mat color={cut.upper} />;
  const foreMat = <Mat color={cut.fore} />;
  const hairMat = <Mat color={hair} />;
  return (
    <Physique wear={wear}>
      {sk.legs.map((l, i) => (
        <group key={i}>
          <Bone a={l.root} b={l.joint} r0={6.2} r1={3.8} sides={5}>{thighMat}</Bone>
          <Ball at={l.joint} r={4}>{shinMat}</Ball>
          <Bone a={l.joint} b={[l.end[0], l.end[1] + 3, l.end[2]]} r0={4.4} r1={2.6} sides={5}>{shinMat}</Bone>
          <mesh position={[l.end[0], l.end[1] + 2.6, l.end[2] + 2.8]} rotation={[0, Math.PI / 4, 0]} scale={[1, 1, 1]}><cylinderGeometry args={[4.4, 7.6, 5.2, 4]} /><Mat color={cut.shoes || '#3B3350'} /></mesh>
        </group>
      ))}
      <Bone a={[hip[0], hip[1] - 4, hip[2]]} b={between(hip, neck, 0.16)} r0={6.4} r1={8} sides={6} flat={0.74}>{legMat}</Bone>
      {/* Tronco em pirâmide invertida: ombro largo, cintura fina. */}
      <Bone a={between(hip, neck, 0.1)} b={between(hip, neck, 0.86)} r0={7} r1={13} sides={6} flat={0.62}>{topMat}</Bone>
      <Bone a={between(hip, neck, 0.86)} b={between(hip, neck, 1.04)} r0={13} r1={5} sides={6} flat={0.62}>{topMat}</Bone>
      <Bone a={neck} b={head} r0={3.6} r1={3.6} sides={5}>{skinMat}</Bone>

      {sk.arms.map((l, i) => (
        <group key={i}>
          <Ball at={l.root} r={5.2}>{upperMat}</Ball>
          <Bone a={l.root} b={l.joint} r0={4.8} r1={3} sides={5}>{upperMat}</Bone>
          <Ball at={l.joint} r={3.2}>{foreMat}</Ball>
          <Bone a={l.joint} b={l.end} r0={3.1} r1={cut.fore === skin ? 2.2 : 3} sides={5}>{foreMat}</Bone>
          <mesh position={l.end}><octahedronGeometry args={[4.6, 0]} />{skinMat}</mesh>
        </group>
      ))}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}

      <TorsoParts3D hip={hip} neck={neck} w={10} d={7} top={shirt} pants={pants} skin={skin} wear={wear} bare={bare} />
      <HeadAt at={head} nod={nod} turn={turn} wear={wear}>
        <Ball at={[0, 0, 0]} r={r} squash={[0.96, 1.05, 0.96]}>{skinMat}</Ball>
        {xray ? null : (
          <>
            {wear ? <HeadParts3D shape={{ r, squash: [1, 1.06, 1], eye: [0.34, 0.13] }} hair={hair} wear={wear} /> : null}
            {wear?.hair ? null : <Ball at={[0, r * 0.34, -r * 0.24]} r={r} squash={[1.04, 0.92, 0.96]}>{hairMat}</Ball>}
            {(wear?.hair ? [] : [[-0.55, 0.95, 0.5, 0.7], [0, 1.08, 0.62, 0.15], [0.55, 0.95, 0.46, -0.6], [-0.25, 1.2, -0.1, 0.35], [0.35, 1.2, -0.15, -0.35], [0, 1.05, -0.65, 0]]).map(([x, y, z, lean], i) => (
              <mesh key={i} position={[x * r, y * r, z * r]} rotation={[z * 0.9, 0, lean]}><coneGeometry args={[r * 0.4, r * 0.8, 4]} /><Mat color={i % 2 ? mix(hair, '#FFFFFF', 0.12) : hair} /></mesh>
            ))}
            {[-1, 1].map((d) => <mesh key={d} position={[d * r * 0.96, -r * 0.08, 0]}><octahedronGeometry args={[r * 0.2, 0]} />{skinMat}</mesh>)}
            <mesh position={[0, -r * 0.1, r * 1.0]} rotation={[0.3, 0, 0]}><coneGeometry args={[r * 0.13, r * 0.32, 3]} /><Mat color={mix(skin, '#C8553A', 0.22)} /></mesh>
            <FaceShell r={r * 1.0} look={FACE} hair={mix(hair, '#000000', 0.2)} face={face} squash={[0.98, 1.06, 0.99]} wide={0.95} />
          </>
        )}
      </HeadAt>
      <group position={between(hip, neck, 0.58)} quaternion={align(hip, neck)}>
        <group position={[0, 0, 7.8]} rotation={[0.12, 0, 0]}><Handprints grow={prints} size={8.8} gap={4.8} /></group>
      </group>
    </Physique>
  );
};
