import type { CameraRig } from './camera';
import { ACTOR_HEIGHT } from './contract';
import { STAND_HEIGHT } from './props';
import { actorAt, findActor, type StagePlan } from './timeline';

/** Quanto a cabeça desce em cada ação, em unidades do rig. */
const LOW_HEAD: Record<string, number> = { fall: 70, collapse: 60, kneel: 24, injured_crouch: 22 };

export interface RigFrame {
  free: number;
  strip: number;
  ground: number;
  split: boolean;
  wet: boolean;
  crown: number;
  screen: number;
}

/** O que a câmera precisa saber do palco: puro, para o motor e para a telemetria fora do Remotion. */
export function rigFor(plan: StagePlan, { free, strip, ground, split, wet, crown, screen }: RigFrame): CameraRig {
  const rig: CameraRig = {
    middle: plan.geo.x + plan.geo.w / 2,
    zone: { top: free, bottom: strip },
    maxZoom: Math.max(1, (ground - free) / (Math.max(...plan.actors.map((a) => a.u)) * Math.max(wet ? 140 : 114, crown))),
    depth: (at) => plan.actors.reduce((n, a) => n + actorAt(plan.actors, a, at).z, 0) / plan.actors.length,
    focus: (id, at) => {
      const object = findActor(plan, id) ? undefined : plan.props.find((p) => p.spec.id === id);
      if (object) {
        const base = object.wall?.y ?? (object.shape.stand ? STAND_HEIGHT : 0);
        const z = object.wall?.z ?? object.spec.z ?? object.shape.z;
        return { x: object.x, y: plan.geo.ground - (base + object.shape.h / 2) * (plan.geo.actorH / ACTOR_HEIGHT), z };
      }
      const actor = findActor(plan, id) || plan.actors[0];
      const st = actorAt(plan.actors, actor, at);
      const marked = plan.fx.some((f) => f.type === 'glowing_handprints' && f.start <= at + 0.4 && (!f.anchor || f.anchor === actor.spec.id));
      const low: Record<string, number> = { fall: 12, collapse: 30, kneel: 56, injured_crouch: 60 };
      const lift = low[st.seg.do] ?? (marked ? 62 : 76);
      return { x: st.x, y: plan.geo.ground - lift * actor.u, z: st.z };
    },
  };
  rig.screen = screen;
  if (!split) {
    rig.faces = (at) => plan.actors.map((actor) => {
      const st = actorAt(plan.actors, actor, at);
      return { id: actor.spec.id, x: st.x, top: plan.geo.ground - (100 - (LOW_HEAD[st.seg.do] || 0)) * actor.u, half: 13 * actor.u };
    });
  }
  return rig;
}
