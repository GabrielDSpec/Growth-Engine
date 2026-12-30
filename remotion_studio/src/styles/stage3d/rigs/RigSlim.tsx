import React from 'react';
import { mix } from '../../primitives/color';
import { Ball, Bone, Mat, Slab, useLook } from '../kit';
import type { FaceStyle } from '../materials/softAtlas';
import { fabrics } from '../../stage/appearance';
import { HeadAt, HeadParts3D, Physique, TorsoParts3D } from './CharacterParts3D';
import { Handprints, Prop3D, align, type RigProps } from './shared';
import { FaceShell, Tube, between } from './parts';

const FACE: FaceStyle = { id: 'slim', eye: 'iris', gap: 0.36, rx: 0.16, ry: 0.13, iris: '#3E8E6E', brow: 0.045, lip: '#B4545A', blush: '#F2A08E' };

/** Corpo esguio, de proporção quase real: cabeça pequena, pescoço, cintura marcada e membros longos. */
export const RigSlim: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints, wear }) => {
  const { xray, finish } = useLook();
  const { hip, neck, head, headR: r } = sk;
  const top = bare ? skin : shirt;
  const skinMat = <Mat color={skin} />;
  const topMat = <Mat color={top} />;
  const cut = fabrics({ skin, top, pants, wear, bare });
  const legMat = <Mat color={pants} />;
  const thighMat = <Mat color={cut.thigh} />;
  const shinMat = <Mat color={cut.shin} />;
  const upperMat = <Mat color={cut.upper} />;
  const foreMat = <Mat color={cut.fore} />;
  const waist = between(hip, neck, 0.36);
  const chest = between(hip, neck, 0.82);
  return (
    <Physique wear={wear}>
      {sk.legs.map((l, i) => (
        <group key={i}>
          <Ball at={l.root} r={5}>{thighMat}</Ball>
          <Tube a={l.root} b={l.joint} r0={5} r1={3.7}>{thighMat}</Tube>
          <Ball at={l.joint} r={3.7}>{shinMat}</Ball>
          <Tube a={l.joint} b={[l.end[0], l.end[1] + 3, l.end[2]]} r0={3.7} r1={2.9}>{shinMat}</Tube>
          <Slab at={[l.end[0], l.end[1] + 2.1, l.end[2] + 2.8]} size={[5.6, 4.2, 13]} r={2} color={cut.shoes || (finish === 'glass' ? pants : '#F5EFE6')} />
        </group>
      ))}
      <Bone a={[hip[0], hip[1] - 3, hip[2]]} b={between(hip, neck, 0.12)} r0={7} r1={7} sides={18} flat={0.76}>{legMat}</Bone>
      <Bone a={between(hip, neck, 0.08)} b={waist} r0={7.2} r1={6.2} sides={18} flat={0.74}>{topMat}</Bone>
      <Bone a={waist} b={chest} r0={6.2} r1={8.8} sides={18} flat={0.68}>{topMat}</Bone>
      <Bone a={chest} b={neck} r0={8.8} r1={6} sides={18} flat={0.68}>{topMat}</Bone>
      <Tube a={between(hip, neck, 0.94)} b={head} r0={3} r1={2.8}>{skinMat}</Tube>
      {bare ? null : (
        <mesh position={neck} quaternion={align(hip, neck)}><group rotation={[Math.PI / 2, 0, 0]}><mesh><torusGeometry args={[4, 1.1, 8, 20]} /><Mat color={mix(top, '#FFFFFF', 0.5)} /></mesh></group></mesh>
      )}

      {sk.arms.map((l, i) => {
        const sleeve = between(l.root, l.joint, 0.62);
        return (
          <group key={i}>
            <Ball at={l.root} r={3.9}>{upperMat}</Ball>
            <Tube a={l.root} b={sleeve} r0={3.9} r1={3.7}>{upperMat}</Tube>
            <Tube a={between(l.root, l.joint, 0.5)} b={l.joint} r0={cut.fore === skin ? 2.7 : 3.6} r1={cut.fore === skin ? 2.4 : 3.1}>{foreMat}</Tube>
            <Ball at={l.joint} r={cut.fore === skin ? 2.4 : 3.1}>{foreMat}</Ball>
            <Tube a={l.joint} b={l.end} r0={cut.fore === skin ? 2.4 : 3.1} r1={cut.fore === skin ? 1.9 : 2.7}>{foreMat}</Tube>
            <Ball at={l.end} r={3} squash={[0.85, 1.15, 0.85]}>{skinMat}</Ball>
          </group>
        );
      })}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}

      <TorsoParts3D hip={hip} neck={neck} w={8.2} d={6} top={shirt} pants={pants} skin={skin} wear={wear} bare={bare} />
      <HeadAt at={head} nod={nod} turn={turn} wear={wear}>
        <Ball at={[0, 0, 0]} r={r} squash={[0.88, 1.1, 0.94]}>{skinMat}</Ball>
        {xray ? null : (
          <>
            {wear ? <HeadParts3D shape={{ r, squash: [0.92, 1.1, 0.97], eye: [0.34, 0.12] }} hair={hair} wear={wear} /> : null}
            {wear?.hair ? null : (
              <>
            <Ball at={[0, r * 0.3, -r * 0.2]} r={r} squash={[0.99, 0.98, 0.98]}><Mat color={hair} /></Ball>
            <Ball at={[-r * 0.3, r * 0.92, r * 0.42]} r={r * 0.5} squash={[1.25, 0.62, 0.9]} turn={[0.3, 0, 0.35]}><Mat color={hair} /></Ball>
            <Ball at={[r * 0.38, r * 0.88, r * 0.36]} r={r * 0.42} squash={[1.1, 0.6, 0.9]} turn={[0.3, 0, -0.5]}><Mat color={mix(hair, '#FFFFFF', 0.1)} /></Ball>
              </>
            )}
            {[-1, 1].map((d) => <Ball key={d} at={[d * r * 0.88, -r * 0.05, 0]} r={r * 0.17} squash={[0.6, 1.2, 0.9]}>{skinMat}</Ball>)}
            <Ball at={[0, -r * 0.1, r * 0.95]} r={r * 0.12} squash={[0.9, 1.3, 1]}>{skinMat}</Ball>
            <FaceShell r={r} look={FACE} hair={mix(hair, '#000000', 0.3)} face={face} squash={[0.89, 1.11, 0.955]} wide={0.95} tall={0.82} />
          </>
        )}
      </HeadAt>
      <group position={between(hip, neck, 0.56)} quaternion={align(hip, neck)}>
        <group position={[0, 0, 6.2]}><Handprints grow={prints} size={7.6} gap={4} /></group>
      </group>
    </Physique>
  );
};

/** Cristal que gira sobre a cabeça do protagonista e muda de cor com o humor. */
const CRYSTAL: Record<string, string> = { neutral: '#3BE36B', happy: '#3BE36B', thinking: '#FFD23A', surprised: '#FFD23A', sad: '#FFD23A', scared: '#FF4238', angry: '#FF4238' };

export const MoodCrystal: React.FC<{ mood: string; y: number; sec: number; opacity: number }> = ({ mood, y, sec, opacity }) => {
  const color = CRYSTAL[mood] || CRYSTAL.neutral;
  return (
    <group position={[0, y + Math.sin(sec * 2.2) * 0.02, 0]} rotation={[0, sec * 1.5, 0]}>
      <mesh scale={[0.092, 0.15, 0.092]}><octahedronGeometry args={[1, 0]} /><Mat solid color={mix(color, '#FFFFFF', 0.45)} opacity={0.45 * opacity} fog={false} /></mesh>
      <mesh scale={[0.1, 0.165, 0.1]}><octahedronGeometry args={[1, 0]} /><meshPhongMaterial color={color} emissive={color} emissiveIntensity={0.45} specular="#FFFFFF" shininess={80} flatShading transparent opacity={0.72 * opacity} /></mesh>
    </group>
  );
};
