import React from 'react';
import * as THREE from 'three';
import { mix } from '../../primitives/color';
import { clamp01, lerp } from '../../primitives/timing';
import { Ball, Mat, Slab, roundBox, useLook, type V3 } from '../kit';
import { finishShader } from '../materials/finishes';
import { softSkull, type FaceStyle } from '../materials/softAtlas';
import { fabrics } from '../../stage/appearance';
import { HeadAt, HeadParts3D, Physique, TorsoParts3D } from './CharacterParts3D';
import { Handprints, Prop3D, align, type RigProps, type Scan } from './shared';
import { FaceShell, Tube, between } from './parts';

const FACE: FaceStyle = { id: 'anatomy', eye: 'iris', gap: 0.37, rx: 0.18, ry: 0.18, iris: '#3A78B8', brow: 0.055, lip: '#A8484E' };
const CLOSED: Scan = { open: 0, full: false, heat: 0, color: '#FF5A3C', beat: 0 };
const BONE = '#F3E9D2';
const SHELL = finishShader({ shell: 0.95, rim: ['#BFE0FF', 1.6] });

/** Perfil do tronco (raio, altura de 0 a 1): uma superfície só, para o corte ficar limpo quando ela clareia. */
const TORSO = new THREE.LatheGeometry([[0, -0.1], [8.6, -0.07], [10.2, 0.03], [9.8, 0.16], [8.9, 0.34], [9.9, 0.56], [11.4, 0.76], [10.8, 0.88], [7.4, 0.97], [4.4, 1.03]].map(([r, y]) => new THREE.Vector2(r, y)), 28);

/** Pele e roupa: opacas no dia a dia; na cena de raio-X viram uma casca que só guarda o contorno. */
const Skin: React.FC<{ color: string; open: number }> = ({ color, open }) => {
  const { tint } = useLook();
  if (open < 0.02) return <Mat color={color} />;
  return (
    <meshLambertMaterial
      key="shell" color={color} emissive={tint?.color || '#000000'} emissiveIntensity={tint?.k || 0} transparent depthWrite={false} opacity={lerp(1, 0.32, open)}
      onBeforeCompile={SHELL.apply} customProgramCacheKey={() => SHELL.key}
    />
  );
};

/** Coluna, costelas e órgãos simplificados; `heat` acende a região do abdômen que a radiação atinge. */
const Insides: React.FC<{ hip: V3; neck: V3; scan: Scan }> = ({ hip, neck, scan }) => {
  const h = Math.hypot(neck[0] - hip[0], neck[1] - hip[1], neck[2] - hip[2]);
  const { heat, color, beat } = scan;
  const bone = <Mat color={BONE} emissive={BONE} glow={0.42} />;
  const organ = (base: string, hot: number) => <Mat color={mix(base, color, hot * 0.6)} emissive={mix(base, color, clamp01(hot * 0.9))} glow={0.34 + hot * 0.7} />;
  const pulse = 1 + beat * 0.16;
  return (
    <group position={hip} quaternion={align(hip, neck)}>
      {Array.from({ length: 9 }, (_, i) => <mesh key={i} position={[0, h * (0.02 + i * 0.112), -3.4]} geometry={roundBox(3.2, h * 0.082, 3, 0.7, 2)}>{bone}</mesh>)}
      {[0.5, 0.6, 0.7, 0.8, 0.89].map((y, i) => (
        <mesh key={y} position={[0, h * y, -0.2]} rotation={[Math.PI / 2 + 0.16, 0, 0]} scale={[[8, 8.9, 9.3, 8.6, 6.6][i], [5.6, 6.2, 6.4, 5.8, 4.6][i], 6]}>
          <torusGeometry args={[1, 0.085, 6, 30]} />{bone}
        </mesh>
      ))}
      <Slab at={[0, h * 0.72, 5.9]} size={[2, h * 0.34, 0.9]} r={0.4} color={BONE} />
      <mesh position={[0, 0.6, -0.6]} rotation={[Math.PI / 2 - 0.35, 0, 0]} scale={[7.4, 4.8, 5]}><torusGeometry args={[1, 0.24, 8, 24]} />{bone}</mesh>
      {[-1, 1].map((d) => <Ball key={d} at={[d * 4.2, h * 0.71, 0.4]} r={3.6} squash={[0.86, 1.75, 0.9]}>{organ('#F0A0A8', heat * 0.12)}</Ball>)}
      <group position={[1.5, h * 0.68, 3.2]} scale={pulse}><Ball at={[0, 0, 0]} r={2.7} squash={[1, 1.2, 0.9]} turn={[0, 0, 0.45]}>{organ('#E02F48', heat * 0.25)}</Ball><Tube a={[-0.4, 2.2, 0]} b={[-1, 5, -0.6]} r0={0.9} r1={0.8}>{organ('#C2273E', 0)}</Tube></group>
      <Ball at={[-3, h * 0.45, 2.4]} r={4.3} squash={[1.15, 0.66, 0.8]} turn={[0, 0, 0.2]}>{organ('#A8483A', heat * 0.6)}</Ball>
      <Ball at={[3.4, h * 0.42, 2.6]} r={3} squash={[0.9, 1.25, 0.8]} turn={[0, 0, -0.4]}>{organ('#E79A6C', heat * 0.7)}</Ball>
      {/* Intestino: alças empilhadas, a parte mais sensível da região. */}
      {[0.3, 0.225, 0.15].map((y, i) => <mesh key={y} position={[(i - 1) * 0.8, h * y, 2.6]} rotation={[Math.PI / 2, 0, i * 0.7]} scale={[1, 0.66, 1]}><torusGeometry args={[3.9 - i * 0.4, 1.25, 8, 22]} />{organ('#F2B49C', heat)}</mesh>)}
      <Ball at={[0, h * 0.215, 2.8]} r={2.7} squash={[1.15, 1.2, 0.8]}>{organ('#EFA58C', heat)}</Ball>
    </group>
  );
};

/** Modelo didático de estúdio: manequim limpo de articulações marcadas, com tronco que abre em corte de raio-X. */
export const RigAnatomy: React.FC<RigProps> = ({ sk, skin, shirt, pants, hair, face, nod, turn, prop, bare, prints, wear, scan = CLOSED }) => {
  const { hip, neck, head, headR: r } = sk;
  const { open, full } = scan;
  const limb = full ? open : 0;
  const top = bare ? skin : shirt;
  const topMat = <Skin color={top} open={open} />;
  const cut = fabrics({ skin, top, pants, wear, bare });
  const sleeveMat = <Skin color={cut.upper} open={limb} />;
  const foreMat = <Skin color={cut.fore} open={limb} />;
  const thighMat = <Skin color={cut.thigh} open={limb} />;
  const shinMat = <Skin color={cut.shin} open={limb} />;
  const skinMat = <Skin color={skin} open={limb} />;
  const legMat = <Skin color={pants} open={limb} />;
  const jointMat = <Skin color={mix(skin, '#8A5A40', 0.28)} open={limb} />;
  const hipJointMat = <Skin color={mix(pants, '#FFFFFF', 0.16)} open={limb} />;
  const bone = <Mat color={BONE} emissive={BONE} glow={0.5} />;
  const h = Math.hypot(neck[0] - hip[0], neck[1] - hip[1], neck[2] - hip[2]);
  return (
    <Physique wear={wear}>
      {limb > 0.02 ? [...sk.arms, ...sk.legs].map((l, i) => (
        <group key={`osso${i}`}>
          {[[l.root, l.joint], [l.joint, l.end]].map(([a, b], n) => <Tube key={n} a={a} b={b} r0={1.15} r1={1}>{bone}</Tube>)}
          {[l.root, l.joint, l.end].map((p, n) => <Ball key={n} at={p} r={1.9}>{bone}</Ball>)}
        </group>
      )) : null}
      {open > 0.02 ? <Insides hip={hip} neck={neck} scan={scan} /> : null}

      {sk.legs.map((l, i) => {
        const ankle: V3 = [l.end[0], l.end[1] + 3.4, l.end[2]];
        const calf = between(l.joint, ankle, 0.32);
        return (
          <group key={i}>
            <Tube a={l.root} b={l.joint} r0={5.9} r1={4.2}>{thighMat}</Tube>
            <Ball at={l.root} r={5.9}>{thighMat}</Ball>
            <Ball at={l.joint} r={4.35}>{hipJointMat}</Ball>
            <Tube a={l.joint} b={calf} r0={4.1} r1={4.5}>{shinMat}</Tube>
            <Tube a={calf} b={ankle} r0={4.5} r1={3}>{shinMat}</Tube>
            <mesh position={[l.end[0], l.end[1] + 2.3, l.end[2] + 2.8]} geometry={roundBox(6.6, 4.6, 14.5, 2.1, 4)}><Skin color={cut.shoes || '#F4F6F8'} open={limb} /></mesh>
          </group>
        );
      })}
      <mesh position={hip} quaternion={align(hip, neck)} scale={[1, h, 0.72]} geometry={TORSO}>{topMat}</mesh>
      <Ball at={[hip[0], hip[1] - 1.2, hip[2]]} r={9.2} squash={[1.02, 0.62, 0.74]}>{legMat}</Ball>
      <Tube a={between(hip, neck, 0.95)} b={head} r0={3.7} r1={3.5}>{skinMat}</Tube>
      {bare ? null : <group position={between(hip, neck, 1.01)} quaternion={align(hip, neck)}><mesh rotation={[Math.PI / 2, 0, 0]}><torusGeometry args={[4.5, 0.9, 8, 24]} /><Skin color={mix(top, '#FFFFFF', 0.45)} open={open * 0.8} /></mesh></group>}

      {sk.arms.map((l, i) => {
        const cuff = between(l.root, l.joint, 0.66);
        const palm = l.end;
        const reach = new THREE.Vector3(l.end[0] - l.joint[0], l.end[1] - l.joint[1], l.end[2] - l.joint[2]).normalize();
        const tip = (side: number, far: number): V3 => [palm[0] + reach.x * far, palm[1] + reach.y * far, palm[2] + reach.z * far + side];
        return (
          <group key={i}>
            <Ball at={l.root} r={4.9}>{sleeveMat}</Ball>
            <Tube a={l.root} b={cuff} r0={4.8} r1={4.3}>{sleeveMat}</Tube>
            <Tube a={between(l.root, l.joint, 0.6)} b={l.joint} r0={cut.fore === skin ? 3.2 : 4.1} r1={cut.fore === skin ? 2.9 : 3.6}>{foreMat}</Tube>
            <Ball at={l.joint} r={cut.fore === skin ? 3.15 : 3.6}>{cut.fore === skin ? jointMat : foreMat}</Ball>
            <Tube a={l.joint} b={l.end} r0={cut.fore === skin ? 3 : 3.6} r1={cut.fore === skin ? 2.3 : 3}>{foreMat}</Tube>
            <Ball at={palm} r={3.3} squash={[0.8, 1.1, 1]}>{skinMat}</Ball>
            {[-1.7, 0, 1.7].map((side) => <Tube key={side} a={tip(side, 1)} b={tip(side * 1.25, 6)} r0={1.05} r1={0.85}>{skinMat}</Tube>)}
            <Tube a={tip(2.4, -0.5)} b={tip(4.6, 2.6)} r0={1.1} r1={0.9}>{skinMat}</Tube>
          </group>
        );
      })}
      {prop ? <group position={sk.arms[1].end}><Prop3D id={prop} color={shirt} voxel={false} /></group> : null}

      {open < 0.02 ? <TorsoParts3D hip={hip} neck={neck} w={9.6} d={7.6} top={shirt} pants={pants} skin={skin} wear={wear} bare={bare} /> : null}
      <HeadAt at={head} nod={nod} turn={turn} wear={wear}>
        {limb > 0.02 ? (
          <>
            <Ball at={[0, r * 0.08, -r * 0.06]} r={r * 0.78} squash={[0.9, 0.98, 0.95]}>{bone}</Ball>
            <mesh position={[0, -r * 0.02, r * 0.68]}><circleGeometry args={[r * 0.56, 24]} /><Mat solid map={softSkull()} color="#FFF6E2" fog={false} /></mesh>
          </>
        ) : null}
        <Ball at={[0, 0, 0]} r={r} squash={[0.9, 1.06, 0.95]}>{skinMat}</Ball>
        <Ball at={[0, -r * 0.45, r * 0.14]} r={r * 0.66} squash={[0.95, 0.8, 0.98]}>{skinMat}</Ball>
        {wear?.hair ? null : <Ball at={[0, r * 0.26, -r * 0.18]} r={r} squash={[0.97, 0.94, 0.96]}><Skin color={hair} open={limb} /></Ball>}
        {wear && limb < 0.02 ? <HeadParts3D shape={{ r, squash: [0.94, 1.06, 0.98], eye: [0.35, 0.12] }} hair={hair} wear={wear} /> : null}
        {limb > 0.02 ? null : (
          <>
            {wear?.hair ? null : <Ball at={[-r * 0.2, r * 0.88, r * 0.38]} r={r * 0.52} squash={[1.3, 0.55, 0.9]} turn={[0.4, 0, 0.22]}><Mat color={mix(hair, '#FFFFFF', 0.08)} /></Ball>}
            {[-1, 1].map((d) => <Ball key={d} at={[d * r * 0.9, -r * 0.06, 0]} r={r * 0.19} squash={[0.55, 1.15, 0.9]}>{skinMat}</Ball>)}
            <Ball at={[0, -r * 0.12, r * 0.96]} r={r * 0.13} squash={[0.9, 1.25, 1]}>{skinMat}</Ball>
            <FaceShell r={r} look={FACE} hair={mix(hair, '#000000', 0.25)} face={face} squash={[0.912, 1.07, 0.966]} wide={0.96} tall={0.84} />
          </>
        )}
      </HeadAt>
      <group position={between(hip, neck, 0.5)} quaternion={align(hip, neck)}>
        <group position={[0, 0, 8.4]}><Handprints grow={prints} size={9} gap={5} halo={0.22} /></group>
      </group>
    </Physique>
  );
};
