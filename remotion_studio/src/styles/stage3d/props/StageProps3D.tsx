import React from 'react';
import * as THREE from 'three';
import type { PropModel } from '../../../components/propLoader';
import { easeInOut } from '../../primitives/timing';
import { STAND_HEIGHT, sideways } from '../../stage/props';
import type { PropPlan, StagePlan } from '../../stage/timeline';
import type { Space } from '../camera3d';
import { Halo, LookContext, Mat, useLook } from '../kit';
import { softShadow } from '../materials/softAtlas';
import { ProceduralProp3D, PropStand, PROP_RECIPES } from './ProceduralProp3D';

/** Quanto a porta está aberta: abre quando alguém age sobre ela e não fecha mais. */
export function doorOpen(plan: StagePlan, prop: PropPlan, sec: number): number {
  const hits = plan.actors.flatMap((a) => a.segs.filter((s) => s.do === 'open_door' && s.prop === prop).map((s) => s.start + s.travel + 0.35));
  return hits.length ? easeInOut((sec - Math.min(...hits)) / 0.8) : 0;
}

/** Objetos do roteiro nos seus lugares: modelo do acervo quando existe, desenho por código quando não. */
export const StageProps3D: React.FC<{ plan: StagePlan; space: Space; sec: number; models: Map<string, PropModel | null> }> = ({ plan, space, sec, models }) => {
  const look = useLook();
  return (
    <>
      {plan.props.map((prop) => {
        const { spec, shape } = prop;
        const model = spec.glb ? models.get(spec.glb) : null;
        // No mundo de blocos, a receita de caixas combina mais que um modelo de faces livres.
        const drawn = !model || (look.kind === 'voxel' && PROP_RECIPES.includes(spec.kind));
        const y = shape.stand ? STAND_HEIGHT : 0;
        const turn = sideways(spec) ? Math.PI / 2 : 0;
        return (
          <group key={spec.id} position={[space.X(prop.x), 0, spec.z ?? shape.z]}>
            <mesh position={[0, 0.05, 0.03]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[Math.max(0.7, shape.w) * 1.5, Math.max(0.5, shape.d) * 1.9]} />
              <LookContext.Provider value={{ ...look, xray: undefined }}><Mat solid map={softShadow()} opacity={0.85} /></LookContext.Provider>
            </mesh>
            {shape.stand ? <PropStand w={shape.w} h={STAND_HEIGHT} /> : null}
            <group position={[0, y, 0]}>
              {drawn
                ? <ProceduralProp3D kind={spec.kind} shape={shape} sec={sec} open={spec.kind === 'door' ? doorOpen(plan, prop, sec) : 0} />
                : <mesh geometry={(model as PropModel).geometry} scale={shape.h} rotation={[0, turn, 0]}><Mat vertexColors side={THREE.DoubleSide} /></mesh>}
            </group>
            {shape.glow && look.finish !== 'points' && look.finish !== 'holo'
              ? <Halo at={[0, y + shape.h * (shape.stand ? 0.5 : 0.82), shape.d / 2 + 0.12]} size={Math.max(1.1, shape.w * 1.9)} color={shape.glow} opacity={0.34 + 0.05 * Math.sin(sec * 5)} />
              : null}
          </group>
        );
      })}
    </>
  );
};
