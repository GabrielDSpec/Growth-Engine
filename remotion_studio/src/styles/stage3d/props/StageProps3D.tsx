import React from 'react';
import * as THREE from 'three';
import type { PropModel } from '../../../components/propLoader';
import { propMotion } from '../../stage/propMotion';
import { STAND_HEIGHT, sideways } from '../../stage/props';
import type { StagePlan } from '../../stage/timeline';
import type { Space } from '../camera3d';
import { LookContext, Mat, useLook } from '../kit';
import { softShadow } from '../materials/softAtlas';
import { AnimatedProp3D } from './AnimatedProp3D';
import { ITEM_SHAPES, ProceduralProp3D, PropStand, PROP_RECIPES } from './ProceduralProp3D';

/** Objetos do roteiro nos seus lugares: modelo do acervo quando existe, desenho por código quando não. */
export const StageProps3D: React.FC<{ plan: StagePlan; space: Space; sec: number; models: Map<string, PropModel | null> }> = ({ plan, space, sec, models }) => {
  const look = useLook();
  return (
    <>
      {plan.props.map((prop) => {
        const { spec } = prop;
        const model = spec.glb ? models.get(spec.glb) : null;
        // No mundo de blocos, a receita de caixas combina mais que um modelo de faces livres.
        // Coisa de mão do acervo vem deitada ou de quina e some no quadro: vale sempre a receita.
        const drawn = !model || Boolean(ITEM_SHAPES[spec.kind]?.stand) || (look.kind === 'voxel' && PROP_RECIPES.includes(spec.kind));
        const shape = (drawn && ITEM_SHAPES[spec.kind]) || prop.shape;
        const y = shape.stand ? STAND_HEIGHT : 0;
        const turn = sideways(spec) ? Math.PI / 2 : 0;
        const motion = propMotion(plan, prop, sec);
        return (
          <group key={spec.id} position={[space.X(prop.x), 0, spec.z ?? shape.z]}>
            <mesh position={[0, 0.05, 0.03]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[Math.max(0.7, shape.w) * 1.5, Math.max(0.5, shape.d) * 1.9]} />
              <LookContext.Provider value={{ ...look, xray: undefined }}><Mat solid map={softShadow()} opacity={0.85} /></LookContext.Provider>
            </mesh>
            {shape.stand ? <PropStand w={shape.w} h={STAND_HEIGHT} /> : null}
            <AnimatedProp3D motion={motion} shape={shape} y={y} halo={look.finish !== 'points' && look.finish !== 'holo'}>
              {drawn
                ? <ProceduralProp3D kind={spec.kind} shape={shape} sec={sec} open={motion.open} light={motion.light} spin={motion.spin} ringing={motion.ringing} label={spec.label} />
                : <mesh geometry={(model as PropModel).geometry} scale={shape.h} rotation={[0, turn, 0]}><Mat vertexColors side={THREE.DoubleSide} /></mesh>}
            </AnimatedProp3D>
          </group>
        );
      })}
    </>
  );
};
