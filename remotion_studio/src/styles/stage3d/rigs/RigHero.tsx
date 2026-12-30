import React from 'react';
import { mix } from '../../primitives/color';
import { Ball, Bone, Mat, Slab, useLook, type V3 } from '../kit';
import type { FaceStyle } from '../materials/softAtlas';
import { fabrics } from '../../stage/appearance';
import { HeadAt, HeadParts3D, Physique, TorsoParts3D } from './CharacterParts3D';
import { Handprints, Prop3D, align, type RigProps } from './shared';
import { FaceShell, Tube, between } from './parts';

const FACE: FaceStyle = { id: 'hero', eye: 'iris', gap: 0.38, rx: 0.22, ry: 0.25, iris: '#3C7DD9', brow: 0.075, lip: '#A8434C', blush: '#FF9A86' };
const CLAY_FACE: FaceStyle = { id: 'clay', eye: 'dot', gap: 0.34, rx: 0.13, ry: 0.15, iris: '#1A1420', brow: 0.06, lip: '#8E3A30', blush: '#E98A72' };

/** Corpo parrudo e estilizado: formas cheias, antebraços e canelas marcados, moletom com volume, tênis e mãos grandes. */
export const RigHero: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints, wear }) => {
  const { xray, figure } = useLook();
  const clay = figure === 'mitten';
  const { hip, neck, head, headR: r } = sk;
  const top = bare ? skin : shirt;
  const trim = mix(top, '#FFFFFF', 0.72);
  const skinMat = <Mat color={skin} />;
  const topMat = <Mat color={top} />;
  const legMat = <Mat color={pants} />;
  const cut = fabrics({ skin, top, pants, wear, bare }, !clay);
  const thighMat = <Mat color={cut.thigh} />;
  const shinMat = <Mat color={cut.shin} />;
  const upperMat = <Mat color={cut.upper} />;
  const foreMat = <Mat color={cut.fore} />;
  const sneaker = cut.shoes || mix(shirt, '#FF5A3C', 0.55);
  const slimArm = cut.fore === skin && !clay ? 0.8 : 1;
  const hairMat = <Mat color={hair} />;
  const belly = between(hip, neck, 0.3);
  const chest = between(hip, neck, 0.72);
  const lock = (at: V3, size: number, squash: V3, turned: V3, light = 0) => <Ball at={[at[0] * r, at[1] * r, at[2] * r]} r={r * size} squash={squash} turn={turned}><Mat color={mix(hair, '#FFFFFF', light)} /></Ball>;
  return (
    <Physique wear={wear}>
      {sk.legs.map((l, i) => {
        const ankle: V3 = [l.end[0], l.end[1] + 5, l.end[2]];
        const calf = between(l.joint, ankle, 0.38);
        const toe: V3 = [l.end[0], l.end[1], l.end[2] + 3];
        return (
          <group key={i}>
            <Ball at={l.root} r={7}>{thighMat}</Ball>
            <Tube a={l.root} b={l.joint} r0={7} r1={5.1}>{thighMat}</Tube>
            <Ball at={l.joint} r={5.2}>{shinMat}</Ball>
            <Tube a={l.joint} b={calf} r0={5.1} r1={5.6}>{shinMat}</Tube>
            <Tube a={calf} b={ankle} r0={5.6} r1={4.1}>{shinMat}</Tube>
            {clay ? <Ball at={[toe[0], toe[1] + 3.4, toe[2]]} r={6.4} squash={[0.92, 0.56, 1.35]}><Mat color={cut.shoes || '#5B3A2C'} /></Ball> : (
              <>
                <Slab at={[toe[0], toe[1] + 1.5, toe[2]]} size={[10, 3, 18]} r={1.4} color="#FFFFFF" />
                <Ball at={[toe[0], toe[1] + 3.6, toe[2] + 3]} r={5} squash={[0.96, 0.8, 1.25]}><Mat color={sneaker} /></Ball>
                <Tube a={[l.end[0], l.end[1] + 2.4, l.end[2] - 1]} b={ankle} r0={5} r1={4.7}><Mat color={sneaker} /></Tube>
                <Slab at={[toe[0], toe[1] + 6.4, toe[2] + 2]} size={[5, 1.2, 6]} r={0.55} turn={[0.45, 0, 0]} color="#FFFFFF" />
              </>
            )}
          </group>
        );
      })}
      <Ball at={[hip[0], hip[1] + 0.5, hip[2]]} r={10.4} squash={[1, 0.72, 0.8]}>{legMat}</Ball>
      <Bone a={between(hip, neck, 0.06)} b={belly} r0={10.2} r1={10.4} sides={20} flat={0.8}>{topMat}</Bone>
      <Bone a={belly} b={chest} r0={10.4} r1={12.4} sides={20} flat={0.78}>{topMat}</Bone>
      <Ball at={chest} r={12.4} squash={[1, 0.66, 0.78]}>{topMat}</Ball>
      {bare || clay || (wear?.top && wear.top !== 'hoodie') ? null : (
        <>
          {/* Moletom: barra, bolso, capuz e cordões. */}
          <Bone a={between(hip, neck, 0.02)} b={between(hip, neck, 0.13)} r0={10.6} r1={10.8} sides={20} flat={0.82}><Mat color={mix(top, '#000000', 0.18)} /></Bone>
          <group position={between(hip, neck, 0.3)} quaternion={align(hip, neck)}>
            <Slab at={[0, 0, 8]} size={[12, 7, 2.4]} r={1.1} color={mix(top, '#000000', 0.1)} />
          </group>
          <group position={between(hip, neck, 0.98)} quaternion={align(hip, neck)}>
            <mesh rotation={[Math.PI / 2 - 0.15, 0, 0]} position={[0, 0.5, -1.2]} scale={[1.12, 1, 1]}><torusGeometry args={[6.6, 2.7, 10, 22]} /><Mat color={mix(top, '#000000', 0.1)} /></mesh>
            {[-1, 1].map((d) => <Tube key={d} a={[d * 2.8, -1, 8]} b={[d * 3.2, -7, 9.8]} r0={0.55} r1={0.55}><Mat color={trim} /></Tube>)}
          </group>
        </>
      )}
      <Tube a={between(hip, neck, 0.9)} b={head} r0={4.4} r1={4.2}>{skinMat}</Tube>

      {sk.arms.map((l, i) => {
        const wrist = between(l.joint, l.end, 0.72);
        const muscle = between(l.joint, l.end, 0.28);
        return (
          <group key={i}>
            <Ball at={l.root} r={5.9}>{upperMat}</Ball>
            <Tube a={l.root} b={l.joint} r0={5.7} r1={4.6}>{upperMat}</Tube>
            <Ball at={l.joint} r={4.6 * slimArm}>{foreMat}</Ball>
            <Tube a={l.joint} b={muscle} r0={4.5 * slimArm} r1={4.9 * slimArm}>{foreMat}</Tube>
            <Tube a={muscle} b={wrist} r0={4.9 * slimArm} r1={3.7 * slimArm}>{foreMat}</Tube>
            {clay || bare || cut.fore === skin ? null : <Tube a={between(l.joint, l.end, 0.64)} b={between(l.joint, l.end, 0.82)} r0={4.3} r1={4.3}><Mat color={trim} /></Tube>}
            <Ball at={l.end} r={5.1} squash={[0.9, 1.05, 0.9]}>{skinMat}</Ball>
            <Ball at={[l.end[0] + (i ? 1 : -1) * 1, l.end[1] + 1.6, l.end[2] + 4]} r={2}>{skinMat}</Ball>
          </group>
        );
      })}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}

      {wear?.top === 'hoodie' && !clay ? <TorsoParts3D hip={hip} neck={neck} w={11} d={9.6} top={shirt} pants={pants} skin={skin} wear={{ ...wear, top: undefined }} bare={bare} /> : <TorsoParts3D hip={hip} neck={neck} w={11} d={9.4} top={shirt} pants={pants} skin={skin} wear={wear} bare={bare} />}
      <HeadAt at={head} nod={nod} turn={turn} wear={wear}>
        <Ball at={[0, 0, 0]} r={r} squash={[0.98, 1.02, 0.95]}>{skinMat}</Ball>
        {clay ? null : <Ball at={[0, -r * 0.42, r * 0.12]} r={r * 0.74} squash={[1, 0.82, 0.98]}>{skinMat}</Ball>}
        {xray ? null : (
          <>
            {wear ? <HeadParts3D shape={{ r, squash: [1, 1.03, 0.98], eye: [0.36, 0.12] }} hair={hair} wear={wear} /> : null}
            {wear?.hair ? null : clay ? (
              // Cabelo de massinha: bolinhas prensadas umas nas outras.
              [[-0.5, 0.82, 0.35], [0, 0.98, 0.35], [0.5, 0.82, 0.35], [-0.75, 0.62, -0.2], [0.75, 0.62, -0.2], [-0.3, 1, -0.2], [0.35, 1, -0.25], [-0.45, 0.6, -0.7], [0.45, 0.6, -0.7], [0, 0.2, -0.85]].map((q, i) => <Ball key={i} at={[q[0] * r, q[1] * r, q[2] * r]} r={r * 0.42}>{hairMat}</Ball>)
            ) : (
              <>
                {lock([0, 0.24, -0.26], 1.02, [1.02, 0.98, 0.94], [0, 0, 0])}
                {lock([-0.42, 0.86, 0.46], 0.5, [1.2, 0.72, 0.95], [0.4, 0, 0.5], 0.06)}
                {lock([0.1, 1, 0.5], 0.52, [1.3, 0.66, 0.9], [0.5, 0, 0.15], 0.12)}
                {lock([0.6, 0.78, 0.38], 0.42, [1, 0.8, 1], [0.3, 0, -0.6], 0.04)}
                {lock([0, 1.1, -0.1], 0.6, [1.15, 0.6, 1.2], [0, 0, 0.1], 0.08)}
                {[-1, 1].map((d) => <React.Fragment key={d}>{lock([d * 0.9, 0.1, 0.16], 0.24, [0.5, 1.4, 0.8], [0, 0, 0])}</React.Fragment>)}
              </>
            )}
            {[-1, 1].map((d) => <Ball key={d} at={[d * r * 0.98, -r * 0.12, -r * 0.04]} r={r * 0.24} squash={[0.6, 1.1, 0.9]}>{skinMat}</Ball>)}
            <Ball at={[0, -r * 0.16, r * 0.98]} r={r * (clay ? 0.2 : 0.15)}><Mat color={mix(skin, '#E0604A', 0.18)} /></Ball>
            <FaceShell r={r} look={clay ? CLAY_FACE : FACE} hair={mix(hair, '#000000', 0.25)} face={face} squash={[0.995, 1.03, 0.975]} />
          </>
        )}
      </HeadAt>
      <group position={between(hip, neck, 0.56)} quaternion={align(hip, neck)}>
        <group position={[0, 0, 10.4]}><Handprints grow={prints} size={10} gap={5.6} /></group>
      </group>
    </Physique>
  );
};
