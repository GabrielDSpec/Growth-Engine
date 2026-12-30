import React from 'react';
import * as THREE from 'three';
import type { StageVfx } from '../stage/contract';
import type { StagePlan } from '../stage/timeline';
import { vfxBits, vfxOf, type VfxArea } from '../stage/vfx';
import type { StageSpec } from '../../types';
import type { Space } from './camera3d';
import { Halo, Swarm, useLook, type BitShape } from './kit';

interface Paint {
  color: string;
  opacity: number;
  /** Soma luz (chuva, faísca) ou cobre o fundo (fumaça, neve). */
  glows: boolean;
}

const PAINT: Record<StageVfx, Paint> = {
  rain: { color: '#A9C8F5', opacity: 0.5, glows: true },
  fog_wisps: { color: '#8FA8D8', opacity: 0.27, glows: true },
  sparks: { color: '#FFB347', opacity: 0.95, glows: true },
  smoke: { color: '#77778A', opacity: 0.2, glows: false },
  fire_glow: { color: '#FF7A2A', opacity: 0.85, glows: true },
  dust_motes: { color: '#FFE3AE', opacity: 0.55, glows: true },
  snow: { color: '#F4F8FF', opacity: 0.9, glows: false },
};
/** No holograma e na nuvem de pontos o clima é dado: arame na cor do visor. */
const DATA = '#5FE6FF';

const Particles: React.FC<{ kind: StageVfx; sec: number; area: VfxArea }> = ({ kind, sec, area }) => {
  const look = useLook();
  const data = look.finish === 'holo' || look.finish === 'points';
  const pixel = look.finish === 'texel' || look.kind === 'voxel';
  const bits = vfxBits(kind, sec, area);
  const { opacity, glows } = PAINT[kind];
  const color = data ? DATA : PAINT[kind].color;
  const flicker = 0.8 + 0.2 * Math.sin(sec * 17) * Math.sin(sec * 11 + 1);

  if (kind === 'fog_wisps' && !data) {
    return <>{bits.map((bit, i) => <Halo key={i} at={bit.p} size={bit.s as [number, number, number]} color={color} opacity={opacity} />)}</>;
  }
  const shape: BitShape = pixel || data ? 'cube' : 'ball';
  return (
    <>
      <Swarm bits={data && kind === 'fog_wisps' ? bits.map((b) => ({ ...b, s: [(b.s as number[])[0] * 0.5, 0.025, 0.2] as [number, number, number] })) : bits} shape={shape}>
        <meshBasicMaterial color={color} transparent opacity={data ? 0.7 : opacity} wireframe={data} depthWrite={false} toneMapped={false} blending={glows || data ? THREE.AdditiveBlending : THREE.NormalBlending} />
      </Swarm>
      {kind === 'fire_glow' ? <Halo at={[area.floor[0], area.floor[1] + 0.35, area.floor[2]]} size={1.7 * flicker} color={color} opacity={0.6 * flicker} /> : null}
      {kind === 'sparks' ? <Halo at={area.spark} size={0.55 * flicker} color={color} opacity={0.7 * flicker} /> : null}
    </>
  );
};

/** Chuva, névoa, faíscas e companhia: instâncias cuja posição é função pura do segundo da cena. */
export const Vfx3DLayer: React.FC<{ spec: StageSpec; plan: StagePlan; space: Space; sec: number; width: number }> = ({ spec, plan, space, sec, width }) => {
  const kinds = vfxOf(spec);
  if (!kinds.length) return null;
  const x = space.screenX;
  // Faísca e fogo saem de um aparelho da cena quando há um; senão, das laterais.
  const source = plan.props.find((p) => ['lamp', 'payphone', 'tv', 'radio', 'tape_player'].includes(p.spec.kind));
  const at = source ? space.X(source.x) : null;
  const depth = source ? (source.spec.z ?? source.shape.z) + source.shape.d / 2 : 0;
  const area: VfxArea = {
    x, w: width,
    spark: at === null ? [x - width * 0.3, 1.85, -0.7] : [at, (source!.shape.stand ? 0.72 : 0) + source!.shape.h * 0.85, depth + 0.05],
    floor: [x + width * 0.3, 0.06, -0.7],
  };
  return <>{kinds.map((kind) => <Particles key={kind} kind={kind} sec={sec} area={area} />)}</>;
};
