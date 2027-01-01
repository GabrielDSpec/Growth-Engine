import React from 'react';
import { loadedImage, useImages } from '../../components/textureLoader';
import { lerp, rectPath } from '../primitives';
import { ACTOR_HEIGHT } from '../stage/contract';
import { inspected, propMotion } from '../stage/propMotion';
import { STAND_HEIGHT, SUPPORT_COLORS, supportOf } from '../stage/props';
import { actorAt, type StagePlan } from '../stage/timeline';
import { AnimatedProp2D } from './AnimatedProp2D';
import { BlueprintProp2D } from './BlueprintProp2D';
import { DOOR_2D_STRETCH } from '../stage/depth';
import { depthTransform } from './depth';
import { Ink } from './Ink';
import { LottieMark } from './LottieMark';

const WOOD = '#A8713E';
const DARK = '#7A4B28';

/** Objetos do roteiro no palco 2D, no traço do estilo: as mesmas posições e medidas do palco 3D. */
export const StageProps2D: React.FC<{ plan: StagePlan; sec: number; font: string }> = ({ plan, sec, font }) => {
  const ppu = plan.geo.actorH / ACTOR_HEIGHT;
  useImages(plan.props.map((prop) => prop.spec.sprite));
  return (
    <>
      {plan.props.map((prop, i) => {
        const { spec, shape } = prop;
        const door = prop.wall && spec.kind === 'door';
        const [w, h] = [shape.w * ppu, shape.h * ppu * (door ? DOOR_2D_STRETCH : 1)];
        const lift = shape.stand ? STAND_HEIGHT * ppu : 0;
        // Quem está atrás aparece um pouco mais alto no chão; peça de parede pisa na linha da perspectiva.
        const ground = plan.geo.ground + (prop.wall ? 0 : lerp(0, 26, Math.min(1, spec.z ?? shape.z)));
        const wide = Math.max(0.62, shape.w + 0.16) * ppu;
        // Apoio das coisas pequenas, parado enquanto o objeto se mexe.
        const support = supportOf(plan.set, plan.biome);
        const [cap, body, edge] = support === 'wood' ? [WOOD, DARK, DARK] : SUPPORT_COLORS[support];
        // Console metálico numa coluna só; gelo e pedra em bloco maciço; madeira em mesinha de dois pés.
        const stand: [number, number, number, number, string][] = support === 'wood' ? [[-0.44, 0, 0.09, 0.94, DARK], [0.35, 0, 0.09, 0.94, DARK], [-0.5, 0.9, 1, 0.1, WOOD]]
          : support === 'metal' ? [[-0.34, 0, 0.68, 0.08, body], [-0.2, 0.08, 0.4, 0.82, body], [-0.03, 0.2, 0.06, 0.58, edge], [-0.5, 0.88, 1, 0.12, cap]]
            : [[-0.44, 0, 0.88, 0.88, body], [-0.3, 0.16, 0.08, 0.56, edge], [-0.5, 0.86, 1, 0.14, cap]];
        // Lado livre para as animações: longe de quem está mais perto, sem passar da borda.
        const near = plan.actors.map((a) => actorAt(plan.actors, a, sec).x).sort((a, b) => Math.abs(a - prop.x) - Math.abs(b - prop.x))[0];
        const reach = w / 2 + Math.max(120, w * 0.6);
        let side = near !== undefined && near > prop.x ? -1 : 1;
        if (prop.x + side * reach > plan.geo.x + plan.geo.w || prop.x + side * reach < plan.geo.x) side = -side;
        const arrow = Math.max(120, w * 0.6);
        return (
          <g key={spec.id} transform={prop.wall ? depthTransform(plan, prop.x, prop.wall.z) : undefined}>
          <g transform={`translate(${prop.x} ${ground - (prop.wall?.y ?? 0) * ppu})`}>
            <ellipse cx={0} cy={2} rx={Math.max(w, lift ? wide : 0) * 0.56} ry={9} fill="#000000" opacity={0.2} />
            {lift ? stand.map(([x, y, sw, sh, color], k) => <Ink key={k} d={rectPath(x * wide, -(y + sh) * lift, sw * wide, sh * lift, 2)} fill={color} seed={i * 9 + 40 + k} width={4} />) : null}
            <g transform={`translate(0 ${-lift})`}>
              {spec.blueprint ? <BlueprintProp2D data={spec.blueprint} unit={ppu} /> : <AnimatedProp2D kind={spec.kind} w={w} h={h} sec={sec} motion={propMotion(plan, prop, sec)} side={side} glow={shape.glow} seed={i * 9 + 2} label={spec.label} font={font} portal={spec.portal} through={Boolean(prop.wall)} sprite={loadedImage(spec.sprite)} />}
              {inspected(plan, prop, sec) ? <LottieMark id="attention_arrow" x={side * (w * 0.5 + arrow * 0.3)} y={-h - arrow * 0.3} size={arrow} sec={sec} /> : null}
            </g>
          </g>
          </g>
        );
      })}
    </>
  );
};
