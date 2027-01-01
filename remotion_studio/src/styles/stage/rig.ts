import type { CameraRig } from './camera';
import { aboveHead, creatureOf, headTop } from './creature';
import { ACTOR_HEIGHT } from './contract';
import { STAND_HEIGHT } from './props';
import { quadHead, quadPose, standOf } from './quadruped';
import { poseAt2D, waistAim } from '../stage2d/pose';
import { skullX, spanAt, type Span } from './span';
import { actorAt, findActor, type ActorPlan, type StagePlan } from './timeline';

/** Quanto a cabeça desce em cada ação, em unidades do rig. */
const LOW_HEAD: Record<string, number> = { fall: 70, collapse: 60, kneel: 24, injured_crouch: 22 };

/** Cabeça de um quadrúpede no palco: vai à frente do corpo e na altura do bicho, não na de gente. */
function quadAt(plan: StagePlan, actor: ActorPlan, sec: number) {
  const st = actorAt(plan.actors, actor, sec);
  const head = quadHead(actor.quad!, quadPose(actor, st, sec));
  const ahead = (st.dir < -0.05 ? -1 : 1) * head.z * 0.75;
  return { x: st.x + ahead * actor.u, y: plan.geo.ground - head.y * actor.u, z: st.z, top: plan.geo.ground - (head.y + actor.quad!.headR * 1.1) * actor.u };
}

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
    maxZoom: Math.max(1, (ground - free) / (Math.max(...plan.actors.map((a) => a.u * (a.quad ? standOf(a) / a.scale : 1))) * Math.max(wet ? 140 : 114, crown))),
    depth: (at) => plan.actors.reduce((n, a) => n + actorAt(plan.actors, a, at).z, 0) / plan.actors.length,
    focus: (id, at) => {
      const object = findActor(plan, id) ? undefined : plan.props.find((p) => p.spec.id === id);
      if (object) {
        const base = object.wall?.y ?? (object.shape.stand ? STAND_HEIGHT : 0);
        const z = object.wall?.z ?? object.spec.z ?? object.shape.z;
        return { x: object.x, y: plan.geo.ground - (base + object.shape.h / 2) * (plan.geo.actorH / ACTOR_HEIGHT), z };
      }
      const actor = findActor(plan, id) || plan.actors[0];
      if (actor.quad) {
        const { x, y, z } = quadAt(plan, actor, at);
        return { x, y, z };
      }
      const st = actorAt(plan.actors, actor, at);
      const marked = plan.fx.some((f) => f.type === 'glowing_handprints' && f.start <= at + 0.4 && (!f.anchor || f.anchor === actor.spec.id));
      const low: Record<string, number> = { fall: 12, collapse: 30, kneel: 56, injured_crouch: 60 };
      const lift = low[st.seg.do] ?? (marked ? 62 : 76);
      return { x: st.x, y: plan.geo.ground - lift * actor.u, z: st.z };
    },
  };
  rig.screen = screen;
  rig.deep = !plan.geo.flat;
  // Afastamentos em relação ao rosto, somados na janela do plano: o quadro segue o ator sem tremer com o gesto.
  rig.span = (id, from, to) => {
    const actor = findActor(plan, id) || plan.actors[0];
    let out = null as Span | null;
    for (let sec = from; sec <= to + 1e-6; sec += 0.25) {
      const box = spanAt(plan, actor, sec);
      if (!box) continue;
      const face = rig.focus(actor.spec.id, sec).x;
      out = { left: Math.min(out?.left ?? Infinity, box.left - face), right: Math.max(out?.right ?? -Infinity, box.right - face), look: box.look };
    }
    return out;
  };
  if (!split) {
    rig.faces = (at) => plan.actors.map((actor) => {
      if (actor.quad) {
        const { x, z, top } = quadAt(plan, actor, at);
        return { id: actor.spec.id, x, z, top: top - ((aboveHead(actor.spec) - 13) * actor.quad.headR * actor.u) / 13, half: actor.quad.headR * actor.u };
      }
      const st = actorAt(plan.actors, actor, at);
      return { id: actor.spec.id, z: st.z, x: skullX(actor, st, poseAt2D(actor, st, at, waistAim(plan, actor, st, at))), top: plan.geo.ground - (headTop(actor.spec, actor.scale, !plan.geo.flat) - (LOW_HEAD[st.seg.do] || 0)) * actor.u, half: (creatureOf(actor.spec) ? 18 : 13) * actor.u };
    });
  }
  return rig;
}
