import React from 'react';
import type * as THREE from 'three';
import { armSkin, blockFace, cloth, hairSide, legSkin, shirtFront } from '../materials/pixelAtlas';
import { Mat, useLook, type V3 } from '../kit';
import { Handprints, Prop3D, align, type RigProps } from './shared';
import type { Limb3D } from '../skeleton3d';

const W = 12.5;
const L = 37.5;

/** Corpo em blocos: seis caixas com pivô no ombro e no quadril, rosto 16×16. */
export const RigVoxel: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints }) => {
  const { xray } = useLook();
  const top = bare ? skin : shirt;
  const limb = (l: Limb3D, maps: [side: THREE.Texture, top: THREE.Texture, tip: THREE.Texture], above: number, key: string) => {
    const reach = Math.hypot(l.end[0] - l.root[0], l.end[1] - l.root[1], l.end[2] - l.root[2]) || 1;
    const k = (L / 2 - above) / reach;
    const at: V3 = [l.root[0] + (l.end[0] - l.root[0]) * k, l.root[1] + (l.end[1] - l.root[1]) * k, l.root[2] + (l.end[2] - l.root[2]) * k];
    return <mesh key={key} position={at} quaternion={align(l.end, l.root)}><boxGeometry args={[W - 0.3, L, W - 0.3]} />{[0, 0, 1, 2, 0, 0].map((m, f) => <Mat key={f} attach={`material-${f}`} map={maps[m]} />)}</mesh>;
  };
  const { hip, neck, head } = sk;
  const side = hairSide(hair, skin);
  // Ordem das faces da caixa: +X, −X, +Y, −Y, +Z (rosto), −Z.
  const faces = [side, side, cloth(hair, 0.18), cloth(skin, 0.07), blockFace(skin, hair, face), cloth(hair, 0.18)];
  const trunk = [cloth(top), cloth(top), cloth(top), cloth(pants), shirtFront(top, skin), cloth(top)];
  return (
    <group>
      {sk.legs.map((l, i) => limb(l, [legSkin(pants), cloth(pants), cloth('#2A2A30')], 0, `l${i}`))}
      <mesh position={[(hip[0] + neck[0]) / 2, (hip[1] + neck[1]) / 2, (hip[2] + neck[2]) / 2]} quaternion={align(hip, neck)}>
        <boxGeometry args={[25, L, W]} />
        {trunk.map((map, i) => <Mat key={i} attach={`material-${i}`} map={map} />)}
      </mesh>
      {sk.arms.map((l, i) => limb(l, [armSkin(top, skin), cloth(top), cloth(skin, 0.07)], 5, `a${i}`))}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel /></group> : null}
      <group position={neck} rotation={[nod, turn, 0]}>
        <mesh position={[0, head[1] - neck[1], 0]}>
          <boxGeometry args={[25, 25, 25]} />
          {xray ? <Mat /> : faces.map((map, i) => <Mat key={i} attach={`material-${i}`} map={map} />)}
        </mesh>
      </group>
      <group position={[0, (hip[1] + neck[1]) / 2 + 3, (hip[2] + neck[2]) / 2 + W / 2 + 0.3]} quaternion={align(hip, neck)}>
        <Handprints grow={prints} size={9.4} gap={5.6} />
      </group>
    </group>
  );
};
