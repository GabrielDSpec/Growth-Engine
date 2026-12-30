import React, { useMemo } from 'react';
import { hash, lerp, mix, popOut, progress } from '../../primitives';
import { moodOf } from '../../stage/mood';
import { actorAt, anchorOf, fxAt, type ActorPlan, type StagePlan } from '../../stage/timeline';
import type { StyleDefinition } from '../../types';
import { poseAt2D, waistAim } from '../../stage2d/pose';
import { haloTexture } from '../materials/pixelAtlas';
import { Block, LookContext, Mat, useLook } from '../kit';
import type { Space } from '../camera3d';
import { POLY_SHAPE, SEAT_HEIGHT, VOXEL_SHAPE, skeleton3D } from '../skeleton3d';
import { RigLowPoly } from './RigLowPoly';
import { RigVoxel } from './RigVoxel';
import { Bones } from './shared';

const HAIR = ['#4A2E1C', '#C96A2B', '#22202A', '#D9B45A'];
/** Aparência fixa por papel: o mesmo personagem não troca de cabelo nem de calça entre as cenas. */
const LOOKS = ['hero', 'short', 'partner', 'extra'];
const PANTS = ['#26355E', '#5A4030', '#3A3A46', '#4C5A3A'];
const SKIN = '#EDB98F';
const DEG = Math.PI / 180;

export interface Actor3DProps {
  actor: ActorPlan;
  plan: StagePlan;
  space: Space;
  sec: number;
  style: StyleDefinition;
  mouth: { open: number; wide: number } | null;
  xray?: boolean;
}

/** Um ator do roteiro no mundo 3D: a mesma linha do tempo e as mesmas poses do palco 2D, com corpo de verdade. */
export const Actor3D: React.FC<Actor3DProps> = ({ actor, plan, space, sec, style, mouth, xray = false }) => {
  const look = useLook();
  const p = style.palette;
  const voxel = look.kind === 'voxel';
  const { spec, index, scale } = actor;
  const state = actorAt(plan.actors, actor, sec);
  const pose = poseAt2D(actor, state, sec, waistAim(plan, actor, state, sec));
  // Quem age mostra o gesto para a câmera; quem anda ou abraça fica quase de perfil.
  const yaw = state.dir * lerp(voxel ? 62 : 74, 34, pose.side) * DEG;
  // A mão que age é a do lado da câmera.
  const near = state.dir < -0.05 ? 1 : -1;
  const sk = skeleton3D(pose, near, scale, voxel ? VOXEL_SHAPE : POLY_SHAPE);
  const k = actor.u / space.ppu;

  const acting = state.resting ? '' : state.seg.do;
  const mood = moodOf(acting, spec.expression);
  const wide = mood === 'surprised' || mood === 'scared';
  const blink = !wide && (sec + index * 0.9) % (2.7 + hash(index, 3) * 1.6) < 0.12;
  const talking = spec.speaking && mouth && !['shock', 'panic', 'fall'].includes(acting);
  const tossed = actor.segs.some((s) => s.do === 'toss_prop' && sec - s.start > 0.48);

  const cue = fxAt(plan, 'glowing_handprints', sec);
  const prints = cue && anchorOf(plan, cue.cue.anchor, 'target') === actor ? popOut(progress(sec, cue.first, cue.first + 0.45)) : 0;
  const glow = spec.glow_color;
  const slot = LOOKS.indexOf(spec.role || '');
  // Dois atores com o mesmo papel não podem sair iguais.
  const twin = plan.actors.slice(0, index).some((a) => a.spec.role === spec.role);
  const wardrobe = slot < 0 || twin ? (Math.max(0, slot) + index) % LOOKS.length : slot;
  const ghost = glow || '#8FE3FF';
  const body = useMemo(
    () => ({ ...look, xray: xray ? ghost : undefined, tint: glow ? { color: glow, k: plan.world === 'dark_reveal' ? 0.22 : 0.07 } : undefined }),
    [look, xray, ghost, glow, plan.world]
  );
  const Rig = voxel ? RigVoxel : RigLowPoly;
  const z = state.seg.do === 'hug_cling' ? 0.2 : scale < 0.8 ? 0.12 : 0;

  return (
    <group position={[space.X(state.x), 0, z]}>
      <mesh position={[0, 0.012, 0]} rotation={[-Math.PI / 2, 0, yaw * pose.fall]} scale={[1 + pose.fall * 0.2, 1 + pose.fall * 1.6, 1]}>
        <circleGeometry args={[(voxel ? 0.42 : 0.36) * scale * (1 - pose.lift * 0.02), 14]} />
        <LookContext.Provider value={look}><Mat solid color="#05040F" opacity={0.42} /></LookContext.Provider>
      </mesh>
      {glow ? (
        <mesh position={[0, 0.95 * scale, -0.45]}>
          <planeGeometry args={[2.5 * scale, 2.9 * scale]} />
          <Mat solid additive map={haloTexture(glow)} opacity={0.5 + Math.sin(sec * 4) * 0.08} fog={false} />
        </mesh>
      ) : null}
      <LookContext.Provider value={body}>
        <group rotation={[0, yaw, 0]} scale={k}>
          {acting === 'sit' ? <Block at={[0, SEAT_HEIGHT / 2, -3]} size={[voxel ? 28 : 24, SEAT_HEIGHT, 22]} tex="planks" /> : null}
          <group rotation={[-86 * DEG * pose.fall, 0, 0]} position={[0, pose.fall * 7, pose.fall * 48]}>
            <Rig
              sk={sk} skin={spec.color || SKIN} shirt={spec.shirt_color || [p.accent, p.accent2, p.muted, mix(p.accent2, p.muted, 0.5)][wardrobe]}
              pants={PANTS[wardrobe]} hair={HAIR[wardrobe]}
              face={{ mood: xray ? 'skull' : mood, blink, jaw: talking && mouth ? mouth.open : null }}
              nod={(pose.tilt * 1.1 + pose.look[1] * 3) * DEG} turn={-yaw * 0.42 + pose.look[0] * near * -5 * DEG}
              prop={tossed ? undefined : spec.prop_in_hand} bare={spec.prop_in_hand === 'shirt'} prints={prints}
            />
            {xray ? <Bones sk={sk} color={ghost} sec={sec} voxel={voxel} turn={-yaw * 0.42} /> : null}
          </group>
        </group>
      </LookContext.Provider>
    </group>
  );
};
