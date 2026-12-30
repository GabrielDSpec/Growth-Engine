import React from 'react';
import { mix } from '../../primitives/color';
import { Ball, Mat, Slab, roundBox, useLook, type V3 } from '../kit';
import { softFace, type FaceStyle } from '../materials/softAtlas';
import { fabrics } from '../../stage/appearance';
import { HeadAt, HeadParts3D, Physique, TorsoParts3D } from './CharacterParts3D';
import { Handprints, Prop3D, align, type RigProps } from './shared';
import { Brick, between } from './parts';

const FACE: FaceStyle = { id: 'toy', eye: 'dot', gap: 0.33, rx: 0.13, ry: 0.23, iris: '#1A1420', brow: 0.05, lip: '#1A1420' };

/** Boneco de brinquedo: blocos chanfrados que dobram no cotovelo e no joelho e cabeça em cilindro arredondado. */
export const RigToy: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints, wear }) => {
  const { xray, figure } = useLook();
  const brick = figure === 'brick';
  const { hip, neck, head, headR: r } = sk;
  const top = bare ? skin : shirt;
  const w = 9.8;
  const cut = fabrics({ skin, top, pants, wear, bare }, brick);
  const paint = (color: string) => <Mat color={color} />;
  const cylinder = (radius: number, y0: number, y1: number, color: string, bevel = 0.8) => (
    <mesh position={[0, (y0 + y1) / 2, 0]}><cylinderGeometry args={[radius * bevel, radius, y1 - y0, 22]} />{paint(color)}</mesh>
  );
  return (
    <Physique wear={wear}>
      {sk.legs.map((l, i) => (
        <group key={i}>
          <Brick a={l.root} b={l.joint} length={23} w={w} d={11} r={1.8}>{paint(cut.thigh)}</Brick>
          <Brick a={l.joint} b={l.end} length={23} w={w - 0.5} d={10.4} r={1.8}>{paint(mix(cut.shin, '#000000', cut.shin === skin ? 0 : 0.12))}</Brick>
          <Slab at={[l.end[0], l.end[1] + 2.8, l.end[2] + 2]} size={[w + 0.6, 5.6, 15]} r={1.6} color={cut.shoes || (brick ? pants : '#F4F4F4')} />
        </group>
      ))}
      <group position={between(hip, neck, 0.5)} quaternion={align(hip, neck)}>
        {/* Tronco trapezoidal: mais largo no ombro. */}
        <mesh geometry={roundBox(24, 31, 12.5, 2.4, 2)} position={[0, -0.5, 0]}>{paint(top)}</mesh>
        <Slab at={[0, 9.5, 0]} size={[26.5, 10, 13.2]} r={2.4} color={top} />
        <Slab at={[0, -14, 0]} size={[24.6, 4, 13]} r={1.2} color={mix(pants, '#000000', 0.25)} />
        {bare || wear?.top ? null : (
          <>
            <Slab at={[0, 3, 6.5]} size={[10, 9, 0.8]} r={0.38} color={mix(top, '#FFFFFF', 0.75)} />
            <Slab at={[0, 3, 7]} size={[5, 5, 0.6]} r={0.28} turn={[0, 0, Math.PI / 4]} color={mix(top, '#000000', 0.25)} />
          </>
        )}
        <group position={[0, 1, 7.4]}><Handprints grow={prints} size={9.4} gap={5.4} /></group>
      </group>

      {sk.arms.map((l, i) => {
        const cuff = between(l.joint, l.end, 0.8);
        return (
          <group key={i}>
            <Brick a={l.root} b={l.joint} length={19} w={w - 1} d={9.6} r={2}>{paint(cut.upper)}</Brick>
            <Brick a={l.joint} b={cuff} length={14} w={w - 1.8} d={8.8} r={1.8}>{paint(cut.fore)}</Brick>
            {brick ? (
              // Mão de encaixe, em forma de "C".
              <mesh position={l.end} quaternion={align(l.joint, l.end)}><torusGeometry args={[3.4, 1.7, 8, 14, Math.PI * 1.5]} />{paint(skin)}</mesh>
            ) : <Ball at={l.end} r={4.7}>{paint(skin)}</Ball>}
          </group>
        );
      })}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}

      <TorsoParts3D hip={hip} neck={neck} w={11.5} d={6.9} top={shirt} pants={pants} skin={skin} wear={wear} bare={bare} />
      <HeadAt at={head} nod={nod} turn={turn} wear={wear}>
        {cylinder(r * 0.5, -r * 1.25, -r * 0.7, skin, 1)}
        {cylinder(r * 0.94, -r * 0.78, -r * 0.62, skin, 1.08)}
        {cylinder(r * 1.02, -r * 0.63, r * 0.66, skin, 1)}
        {cylinder(r * 1.02, r * 0.65, r * 0.86, skin, 0.84)}
        {brick ? cylinder(r * 0.5, r * 0.84, r * 1.14, xray || wear?.hair === 'bald' ? skin : hair, 1) : null}
        {wear && !xray ? <HeadParts3D shape={{ r, squash: [1.06, 1, 1.06], eye: [0.32, 0.12], form: 'drum' }} hair={hair} wear={wear} /> : null}
        {xray ? null : (
          <>
            <mesh>
              <cylinderGeometry args={[r * 1.035, r * 1.035, r * 1.5, 20, 1, true, -0.98, 1.96]} />
              <Mat map={softFace(FACE, mix(hair, '#000000', 0.35), face)} cutout />
            </mesh>
            {wear?.hair ? null : brick ? (
              <>
                {cylinder(r * 1.1, r * 0.5, r * 0.98, hair, 0.86)}
                <Slab at={[0, r * 0.12, -r * 0.62]} size={[r * 2.05, r * 1.2, r * 1.05]} r={2.6} color={hair} />
              </>
            ) : (
              <>
                {/* Cabelo em gomos grossos, como peça encaixada. */}
                <Slab at={[0, r * 0.82, -r * 0.08]} size={[r * 2.2, r * 0.56, r * 2.15]} r={3.2} color={hair} />
                <Slab at={[0, r * 0.25, -r * 0.72]} size={[r * 2.1, r * 1.3, r * 0.86]} r={3} color={hair} />
                {[-0.62, 0, 0.62].map((x, i) => <Slab key={i} at={[x * r, r * 0.68 + (i % 2) * 1.2, r * 0.86]} size={[r * 0.72, r * 0.5, r * 0.5]} r={2} turn={[0.25, 0, x * -0.3]} color={mix(hair, '#FFFFFF', 0.08)} />)}
              </>
            )}
          </>
        )}
      </HeadAt>
    </Physique>
  );
};

