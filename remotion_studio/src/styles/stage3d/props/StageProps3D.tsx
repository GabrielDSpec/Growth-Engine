import React from 'react';
import * as THREE from 'three';
import type { PropModel } from '../../../components/propLoader';
import { propMotion } from '../../stage/propMotion';
import { STAND_HEIGHT, fitModel, sideways, supportOf } from '../../stage/props';
import type { StagePlan } from '../../stage/timeline';
import type { Space } from '../camera3d';
import { Block, LookContext, Mat, useLook } from '../kit';
import { softShadow } from '../materials/softAtlas';
import { AnimatedProp3D } from './AnimatedProp3D';
import { BlueprintMesh3D } from './BlueprintMesh3D';
import { Portal3D } from './Portal3D';
import { ITEM_SHAPES, ProceduralProp3D, PropStand, PROP_RECIPES } from './ProceduralProp3D';

/**
 * A parede em volta da peça presa fora de um cômodo: vão com batentes para a porta (atrás dela, o escuro da soleira)
 * e um painel de alvenaria para as demais. No cômodo a parede já existe e a porta só ganha a guarnição.
 */
const Surround: React.FC<{ kind: string; w: number; h: number; d: number; indoors: boolean; thick?: number }> = ({ kind, w, h, d, indoors, thick = 0.16 }) => {
  if (kind === 'door') {
    const side = indoors ? 0.12 : 0.85;
    const back = indoors ? -0.03 : -0.14;
    const depth = indoors ? 0.1 : 0.22;
    const color = indoors ? '#E6D8C2' : '#8C8794';
    const tex = indoors ? undefined : 'stone';
    return (
      <group>
        {[-1, 1].map((s) => <Block key={s} at={[s * (w / 2 + side / 2), (h + 0.14) / 2, back]} size={[side, h + 0.14, depth]} color={color} tex={tex} />)}
        <Block at={[0, h + (indoors ? 0.07 : 0.34), back]} size={[w + side * 2, indoors ? 0.14 : 0.68, depth]} color={color} tex={tex} />
        {indoors ? null : <Block at={[0, 0.03, 0.22]} size={[w + 0.2, 0.06, 0.42]} color="#6E6A76" />}
      </group>
    );
  }
  return indoors ? null : <Block at={[0, (h + 0.35) / 2, -d / 2 - thick / 2 - 0.01]} size={[w + 0.6, h + 0.35, thick]} color="#8C8794" tex="stone" />;
};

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
        // Quando o resolver escolheu o acervo para este estilo, a escolha vale mesmo para coisa de mão.
        const chosen = Boolean(model) && spec.source === 'polyfork';
        const drawn = !spec.blueprint && !chosen && (!model || spec.kind === 'door' || Boolean(ITEM_SHAPES[spec.kind]?.stand) || (look.kind === 'voxel' && PROP_RECIPES.includes(spec.kind)));
        const shape = (drawn && ITEM_SHAPES[spec.kind]) || prop.shape;
        const { wall } = prop;
        const stand = shape.stand && !wall;
        const y = wall ? wall.y : stand ? STAND_HEIGHT : 0;
        // Na entrada do farol a torre já é a parede.
        const lighthouse = plan.biome === 'coast_lighthouse';
        const turn = sideways(spec) ? Math.PI / 2 : 0;
        const motion = propMotion(plan, prop, sec);
        // Porta na parede abre para um lugar de verdade.
        const portal = Boolean(wall) && spec.kind === 'door';
        const fit = !drawn && chosen && shape.stand && spec.size ? fitModel(spec.size, shape) : null;
        return (
          <group key={spec.id} position={[space.X(prop.x), 0, wall?.z ?? spec.z ?? shape.z]}>
            <mesh position={[0, 0.05, 0.03]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[Math.max(0.7, shape.w) * 1.5, Math.max(0.5, shape.d) * 1.9]} />
              <LookContext.Provider value={{ ...look, xray: undefined }}><Mat solid map={softShadow()} opacity={0.85} /></LookContext.Provider>
            </mesh>
            {stand ? <PropStand w={shape.w} h={STAND_HEIGHT} kind={supportOf(plan.set, plan.biome)} /> : null}
            {wall && !(lighthouse && (spec.kind === 'door' || spec.kind === 'clock'))
              ? <group position={[0, spec.kind === 'clock' ? wall.y : 0, 0]}><Surround kind={spec.kind} w={shape.w} h={shape.h} d={shape.d} indoors={plan.world === 'room' && !plan.biome} thick={lighthouse ? 0.55 : undefined} /></group> : null}
            {portal ? <Portal3D portal={spec.portal} w={shape.w} h={shape.h} swing={motion.open} sec={sec} /> : null}
            <AnimatedProp3D motion={motion} shape={shape} y={y} halo={look.finish !== 'points' && look.finish !== 'holo'}>
              {spec.blueprint
                ? <BlueprintMesh3D data={spec.blueprint} />
                : drawn
                ? <ProceduralProp3D kind={spec.kind} shape={shape} sec={sec} open={motion.open} light={motion.light} spin={motion.spin} ringing={motion.ringing} label={spec.label} handle={motion.handle} portal={portal} />
                : <mesh geometry={(model as PropModel).geometry} position={[0, fit?.lift || 0, 0]} scale={fit?.scale ?? shape.h} rotation={fit ? [fit.tilt, 0, 0] : [0, turn, 0]}><Mat vertexColors side={THREE.DoubleSide} /></mesh>}
            </AnimatedProp3D>
          </group>
        );
      })}
    </>
  );
};
