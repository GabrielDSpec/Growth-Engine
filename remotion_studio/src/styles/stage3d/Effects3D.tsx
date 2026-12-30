import React from 'react';
import * as THREE from 'three';
import { easeOut, lerp, popOut, progress } from '../primitives/timing';
import { isWaste } from '../stage/contract';
import { actorAt, anchorOf, dustyActors, fxAt, type ActorPlan, type StagePlan } from '../stage/timeline';
import type { Space } from './camera3d';
import { alphaBits, auraBits, dropBits, dustBits, gammaBits, splashBits } from './fx3d';
import { Block, Bone, Halo, Mat, Swarm, useLook, useSurface, type BitShape, type V3 } from './kit';
import { HazardBag3D, Prop3D } from './rigs/shared';

interface FxProps {
  plan: StagePlan;
  space: Space;
  sec: number;
  /** Metade do palco dividido; sem valor, os raios dependem só do roteiro. */
  side?: 'alpha' | 'gamma';
}

/** Efeitos que vivem no mundo e acompanham os atores. */
export const Effects3D: React.FC<FxProps> = ({ plan, space, sec, side }) => {
  const { kind, finish } = useLook();
  const surface = useSurface();
  const voxel = kind === 'voxel';
  const shape: BitShape = voxel || kind === 'toy' ? 'cube' : finish === 'texel' || finish === 'facet' ? 'gem' : 'ball';
  // Lados de anéis e canos: quadrados nos blocos, facetados no console, lisos nos demais.
  const sides = (poly: number) => (voxel ? 4 : finish === 'texel' || finish === 'facet' ? poly : poly * 3);
  const xOf = (a: ActorPlan, t = sec) => space.X(actorAt(plan.actors, a, t).x);
  const k = (a: ActorPlan) => a.u / space.ppu;
  const parts: React.ReactNode[] = [];

  const glow = fxAt(plan, 'radiation_aura', sec);
  if (glow) {
    const a = anchorOf(plan, glow.cue.anchor, 'source');
    const color = a.spec.glow_color || '#39FF6A';
    const h = 100 * k(a);
    const x = xOf(a);
    parts.push(
      <group key="aura">
        <Swarm bits={auraBits(sec, x, h, 5)} shape={shape}><Mat solid color={color} fog={false} /></Swarm>
        {[0, 1].map((i) => {
          const life = (sec * 0.55 + i / 2) % 1;
          return (
            <mesh key={i} position={[x, h * (0.1 + life), 0]} rotation={[Math.PI / 2, 0, 0]} scale={h * (0.42 + life * 0.12)}>
              <torusGeometry args={[1, 0.028, 4, sides(14)]} />
              <Mat solid additive color={color} opacity={(1 - life) * glow.enter} fog={false} />
            </mesh>
          );
        })}
        <pointLight position={[x, h * 0.6, 0.7]} color={color} intensity={0.9 + Math.sin(sec * 4) * 0.2} distance={3} decay={1.6} />
      </group>
    );
  }

  const target = fxAt(plan, 'heat_target', sec);
  if (target) {
    const a = anchorOf(plan, target.cue.anchor, 'target');
    const r = lerp(34, 14, easeOut(target.enter)) * k(a);
    const red = <Mat solid color="#FF3B30" fog={false} />;
    parts.push(
      <group key="target" position={[xOf(a), 50 * k(a), 0.42]} scale={1 + 0.05 * Math.sin(sec * 8)}>
        <Halo at={[0, 0, 0]} size={r * 3} color="#FF3B30" opacity={0.75} />
        <mesh rotation={[0, 0, sec * 0.9]}><torusGeometry args={[r, 0.026, 4, sides(12)]} />{red}</mesh>
        <mesh><torusGeometry args={[r * 0.45, 0.02, 4, sides(10)]} />{red}</mesh>
        {[0, 1, 2, 3].map((i) => <mesh key={i} position={[Math.cos((i * Math.PI) / 2) * r * 1.15, Math.sin((i * Math.PI) / 2) * r * 1.15, 0]} rotation={[0, 0, (i * Math.PI) / 2]}><boxGeometry args={[r * 0.6, 0.035, 0.035]} />{red}</mesh>)}
      </group>
    );
  }

  dustyActors(plan, sec).forEach((a) => {
    const st = actorAt(plan.actors, a, sec);
    const back = (st.seg.do === 'step_back' ? 1 : -1) * (st.dir || 1);
    parts.push(<Swarm key={`dust-${a.spec.id}`} bits={dustBits(sec, xOf(a), back, k(a), a.index + 2)} shape={shape}><Mat {...surface(undefined, '#CDBFA6')} /></Swarm>);
  });

  const bather = plan.actors.find((a) => actorAt(plan.actors, a, sec).seg.do === 'shower');
  const wet = fxAt(plan, 'water_drops', sec);
  if (bather || wet) {
    const a = bather || anchorOf(plan, wet?.cue.anchor, 'target');
    const x = xOf(a);
    const top = 119 * k(a);
    const spread = 21 * k(a);
    const post = x - 34 * k(a);
    const metal = <Mat {...surface('metal')} />;
    const pipe = (from: V3, to: V3) => <Bone a={from} b={to} r0={0.045} r1={0.045} sides={sides(6)}>{metal}</Bone>;
    parts.push(
      <group key="water">
        {bather ? (
          <group>
            {pipe([post, 0.7, -0.35], [post, top + 0.12, -0.35])}
            {pipe([post, top + 0.12, -0.35], [x, top + 0.12, 0])}
            <Block at={[post, 0.75, -0.3]} size={[0.16, 0.16, 0.16]} color="#E5484D" />
            {voxel ? <Block at={[x, top + 0.05, 0]} size={[0.5, 0.12, 0.5]} tex="metal" /> : <mesh position={[x, top + 0.06, 0]}><cylinderGeometry args={[0.1, 0.26, 0.14, sides(9)]} />{metal}</mesh>}
          </group>
        ) : null}
        <Swarm bits={dropBits(sec, x, top, spread, voxel)} shape={shape}><Mat solid color="#5CC4FF" /></Swarm>
        <Swarm bits={splashBits(sec, x, spread * 1.3)} shape={shape}><Mat solid color="#D8F3FF" /></Swarm>
        <mesh position={[x, 0.02, 0.1]} rotation={[-Math.PI / 2, 0, voxel ? 0 : sec * 0.1]} scale={spread * 1.7}>
          {voxel ? <planeGeometry args={[2, 2]} /> : <circleGeometry args={[1, sides(11)]} />}
          <Mat {...surface('water', '#FFFFFF', [2, 2])} opacity={0.72} />
        </mesh>
      </group>
    );
  }

  // Arremesso: o objeto sai da mão em arco e cai no recipiente de risco; objeto comum cai no chão e fica.
  plan.actors.forEach((a) => {
    const seg = a.segs.find((s) => s.do === 'toss_prop' && sec >= s.start - 0.6);
    if (!seg) return;
    const t = sec - seg.start;
    const flight = progress(t, 0.48, 1.05);
    const waste = isWaste(a.spec.prop_in_hand);
    const from = space.X(actorAt(plan.actors, a, seg.start).x + seg.dir * 26 * a.u);
    const to = space.X(seg.aim);
    const size = k(a) * 1.2;
    const enter = popOut(progress(t, -0.6, -0.25));
    const squash = 1 + Math.sin(progress(t, 1.05, 1.35) * Math.PI) * 0.14;
    parts.push(
      <group key={`toss-${a.spec.id}`}>
        {flight > 0 && (flight < 1 || !waste) ? (
          <group position={[lerp(from, to, flight), lerp(82 * k(a), waste ? 30 * size : 7 * k(a), flight) + Math.sin(flight * Math.PI) * 34 * k(a), 0.15]} rotation={[flight * 5, flight * 3, 0]} scale={k(a)}>
            <Prop3D id={a.spec.prop_in_hand || 'shirt'} color={a.spec.shirt_color || '#3B82F6'} voxel={voxel} />
          </group>
        ) : null}
        {waste ? <group position={[to, 0, 0.1]} scale={[size * enter * squash, (size * enter) / squash, size * enter * squash]}><HazardBag3D voxel={voxel} open={t < 1.1} /></group> : null}
      </group>
    );
  });

  const alpha = side ? side === 'alpha' : Boolean(fxAt(plan, 'particles_bounce', sec));
  const gamma = side ? side === 'gamma' : Boolean(fxAt(plan, 'beam_pierce', sec));
  if (alpha || gamma) {
    const source = anchorOf(plan, undefined, 'source');
    const other = anchorOf(plan, undefined, 'target');
    const sx = xOf(source);
    const tx = other === source ? sx + 1.6 : xOf(other);
    const dir = Math.sign(tx - sx) || 1;
    const x0 = sx + dir * 16 * k(source);
    const skinX = tx - dir * (voxel ? 27 : 28) * k(other);
    const y = 46 * Math.min(k(source) * 1.2, k(other));
    const tall = 46 * k(other);
    if (alpha) {
      const { bits, hits } = alphaBits(sec, x0, skinX - dir * 0.08, y, tall);
      parts.push(
        <group key="alpha">
          {/* A pele como parede: é nela que a partícula alfa para. */}
          {voxel
            ? <Block at={[skinX, tall, 0.1]} size={[0.06, tall * 2.05, 0.8]} color="#FFC9A3" />
            : <mesh position={[skinX + dir * 1.1, tall * 1.02, 0.1]} rotation={[0, dir > 0 ? Math.PI : 0, 0]}><cylinderGeometry args={[1.1, 1.1, tall * 2.05, 10, 1, true, Math.PI / 2 - 0.42, 0.84]} /><Mat {...surface(undefined, '#FFC9A3')} side={THREE.DoubleSide} /></mesh>}
          <Swarm bits={bits} shape={shape}><Mat solid color="#FFB020" fog={false} /></Swarm>
          {hits.map(({ p, k: hit }, i) => <mesh key={i} position={[p[0], p[1], p[2] + 0.1]}><ringGeometry args={[0.05 + 0.2 * (1 - hit), 0.08 + 0.2 * (1 - hit), sides(10)]} /><Mat solid color="#FFF1B8" opacity={hit} side={THREE.DoubleSide} fog={false} /></mesh>)}
        </group>
      );
    }
    if (gamma) {
      parts.push(
        <group key="gamma">
          {[-0.34, 0, 0.34].map((lane) => <Swarm key={lane} bits={gammaBits(sec, x0, x0 + dir * 9, y + lane * tall, 0.075)} shape={shape}><Mat solid color="#E3B4FF" fog={false} /></Swarm>)}
          <Halo at={[tx, y, 0.35]} size={1.5} color="#C77DFF" opacity={0.65 + Math.sin(sec * 14) * 0.15} />
        </group>
      );
    }
  }
  return <>{parts}</>;
};
