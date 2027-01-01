/**
 * Caixa horizontal de um ator em ação: rosto + mão e objeto ativos. É o que o plano fechado precisa manter inteiro no
 * quadro. Contas puras, com as mesmas poses dos palcos 2D e 3D.
 */
import { BODY, poseAt2D, skeletonOf, waistAim, type Pose2D } from '../stage2d/pose';
import { POLY_SHAPE, VOXEL_SHAPE, skeleton3D } from '../stage3d/skeleton3d';
import { actorAt, type ActorPlan, type ActorState, type StagePlan } from './timeline';

/** Gestos em que a mão sai da silhueta e conta para o enquadramento. */
const GESTURES = ['inspect_prop', 'point', 'explain', 'wave', 'toss_prop', 'hold', 'think', 'answer_phone', 'listen_closely'];
/** Meia largura da cabeça (a de bicho inclui as orelhas) e folga do objeto além da mão, em unidades do rig. */
const HEAD = { human: 14, creature: 20 };
const PROP_PAD = 11;
/** Perfil médio dos rigs 3D (`Actor3D`) e o quanto a perspectiva do close amplia o que está à frente. */
const PROFILE = 68;
const DEPTH_GAIN = 1.12;

export interface Span {
  left: number;
  right: number;
  /** Lado para onde o ator olha: -1, 0 ou 1. */
  look: number;
}

const holding = (actor: ActorPlan, sec: number) => Boolean(actor.spec.prop_in_hand) && actor.spec.prop_in_hand !== 'shirt' && !actor.segs.some((s) => s.do === 'toss_prop' && sec - s.start > 0.48);

/** Mãos do instante, em unidades do rig a partir do eixo do ator, já no sentido da tela. */
function handsOf(plan: StagePlan, actor: ActorPlan, st: ActorState, pose: Pose2D): number[] {
  const sign = st.dir < -0.05 ? -1 : 1;
  if (plan.geo.flat) return skeletonOf(pose, sign, actor.scale, false).arms.map((a) => a.end[0]);
  const yaw = (st.dir * (PROFILE + (34 - PROFILE) * pose.side) * Math.PI) / 180;
  const near = st.dir < -0.05 ? 1 : -1;
  // Bloco e polígono têm braços de comprimentos diferentes: vale o que vai mais longe.
  return [POLY_SHAPE, VOXEL_SHAPE].flatMap((shape) => skeleton3D(pose, near, actor.scale, shape).arms.map((a) => (a.end[0] * Math.cos(yaw) + a.end[2] * Math.sin(yaw)) * DEPTH_GAIN));
}

/** Cabeça de um bípede em x: a inclinação do tronco a leva à frente do eixo do corpo. */
export function skullX(actor: ActorPlan, st: ActorState, pose: Pose2D): number {
  const look = Math.abs(st.dir) < 0.05 ? 1 : Math.sign(st.dir);
  return st.x + Math.sin((pose.lean * Math.PI) / 180) * BODY.torso * look * actor.u;
}

/** Caixa do ator no instante, em pixels do palco; nulo se ele não segura nem aponta nada. */
export function spanAt(plan: StagePlan, actor: ActorPlan, sec: number): Span | null {
  const st = actorAt(plan.actors, actor, sec);
  const held = holding(actor, sec);
  const acting = !st.resting && GESTURES.includes(st.seg.do) && st.t >= st.seg.travel;
  if (!held && !acting) return null;
  const look = Math.abs(st.dir) < 0.05 ? 0 : Math.sign(st.dir);
  const u = actor.u;
  const box = (xs: number[]) => ({ left: Math.min(...xs), right: Math.max(...xs), look });

  if (actor.quad) {
    // O objeto vai na boca: a caixa é a cabeça, que já vai à frente do corpo, mais a folga para o objeto.
    const head = st.x + (look < 0 ? -1 : 1) * actor.quad.half * 0.75 * u;
    const r = actor.quad.headR * 1.4 * u;
    const ahead = held ? actor.quad.headR * u : 0;
    return box([head - r - (look < 0 ? ahead : 0), head + r + (look < 0 ? 0 : ahead)]);
  }
  const pose = poseAt2D(actor, st, sec, waistAim(plan, actor, st, sec));
  const skull = skullX(actor, st, pose);
  const head = (actor.spec.body_plan && actor.spec.body_plan !== 'human_biped' ? HEAD.creature : HEAD.human) * u;
  const hands = handsOf(plan, actor, st, pose).map((x) => st.x + x * u);
  const xs = [skull - head, skull + head, ...hands.flatMap((x) => [x - PROP_PAD * u, x + PROP_PAD * u])];
  // O objeto examinado entra junto, quando está ao alcance.
  const prop = st.seg.do === 'inspect_prop' ? st.seg.prop : undefined;
  if (prop) {
    const half = (prop.shape.w * plan.geo.actorH) / 3.6;
    if (Math.abs(prop.x - st.x) < 60 * u) xs.push(prop.x - half, prop.x + half);
  }
  return box(xs);
}
