import { clamp01, easeInOut, easeOut, lerp } from '../primitives/timing';
import { PROP_ACTIONS } from '../stage/contract';
import { standOf } from '../stage/quadruped';
import { actorAt, findActor, type ActorPlan, type ActorState, type Seg, type StagePlan } from '../stage/timeline';

/** Medidas do rig em unidades: 100 = altura do ator. */
export const BODY = { thigh: 22, shin: 22, hip: 43.8, torso: 27, arm: 15, forearm: 14, head: 13 };

type Hand = [x: number, y: number, bend: number];

/** Alvos de mãos (a partir do pescoço) e pés (a partir do chão), olhando para a direita. */
export interface Pose2D {
  lean: number;
  crouch: number;
  lift: number;
  tilt: number;
  /** Queda: 0 em pé, 1 deitado. */
  fall: number;
  handF: Hand;
  handN: Hand;
  footF: [number, number];
  footN: [number, number];
  look: [number, number];
  /** Plano do gesto, usado em 3D: 0 = à frente do corpo (andar, apontar), 1 = aberto para os lados (acenar, pânico). */
  side: number;
}

const REST: Pose2D = {
  lean: 0, crouch: 0, lift: 0, tilt: 0, fall: 0,
  handF: [-9, 27, 1], handN: [10, 27, 1], footF: [-6, 0], footN: [6, 0], look: [0, 0], side: 1,
};

/** Pé ancorado: na fase de apoio recua exatamente o que o corpo avança, então não desliza no chão. */
function stride(walked: number, distance: number, u: number, running: boolean, back: boolean): Pose2D {
  const length = running ? 74 : 46;
  const total = distance / u;
  if (total < 0.5) return REST;
  const at = walked / u;
  const cycles = Math.max(1, Math.round(total / length));
  const step = total / cycles;
  const duty = running ? 0.36 : 0.6;
  // Nas pontas do trajeto os pés saem da posição de repouso e voltam a ela.
  const blend = easeInOut(Math.min(at, total - at) / (step * 0.22));
  const foot = (offset: number, rest: number): [number, number] => {
    const f = (at / step + offset) % 1;
    const half = (step * duty) / 2;
    const swing = clamp01((f - duty) / (1 - duty));
    const x = f < duty ? half - f * step : lerp(-half, half, easeInOut(swing));
    const y = f < duty ? 0 : Math.sin(swing * Math.PI) * (running ? 15 : 6);
    return [lerp(rest, x * (back ? -1 : 1), blend), -y * blend];
  };
  const swing = Math.sin((at / step) * Math.PI * 2) * blend;
  const reach = running ? 15 : 10;
  return {
    ...REST,
    side: 1 - blend,
    lean: (running ? 14 : 5) * blend * (back ? -0.8 : 1),
    // O sobe e desce vem do quadril: `lift` tiraria do chão o pé de apoio.
    crouch: (running ? 5.8 - Math.abs(Math.sin((at / step) * Math.PI * 2)) * 4 : 3 - Math.abs(Math.cos((at / step) * Math.PI * 2)) * 1.6) * blend,
    footF: foot(0.5, -6),
    footN: foot(0, 6),
    handF: running ? [2 + swing * reach, 15.8 - Math.abs(swing) * 3, 1] : [swing * reach - 1, 26, 1],
    handN: running ? [2 - swing * reach, 15.8 - Math.abs(swing) * 3, 1] : [1 - swing * reach, 26, 1],
  };
}

const bounceOut = (t: number) => {
  const k = clamp01(t);
  if (k < 0.62) return (k / 0.62) ** 2;
  return 1 - Math.sin(((k - 0.62) / 0.38) * Math.PI) * 0.09;
};

export interface HugAim {
  /** Cintura do alvo em unidades do próprio ator, a partir do pescoço, já virada para a direita. */
  near: [number, number];
  far: [number, number];
}

/** Cintura do alvo vista do pescoço de quem abraça, em unidades do próprio ator. */
export function waistAim(plan: StagePlan, me: ActorPlan, st: ActorState, sec: number): HugAim | null {
  const target = st.seg.do === 'hug_cling' ? findActor(plan, st.seg.target) : undefined;
  if (!target) return null;
  const sign = st.seg.dir < 0 ? -1 : 1;
  const tx = actorAt(plan.actors, target, sec).x;
  const tall = standOf(target) / target.scale;
  const local = (dx: number, up: number): [number, number] => [((tx + dx * target.u * sign - st.x) / me.u) * sign, 70 - (up * tall * target.u) / me.u];
  return { near: local(5, 37), far: local(2, 41) };
}

function poseOf(seg: Seg, t: number, sec: number, st: ActorState, actor: ActorPlan, hug: HugAim | null): Pose2D {
  const s = sec + actor.index * 1.37;
  const breath = Math.sin(s * 2.4);
  const calm: Pose2D = {
    ...REST, crouch: 0.12 + breath * 0.1, tilt: Math.sin(s * 0.9) * 2.5, look: [Math.sin(s * 0.7) * 0.8, 0],
    handF: [-9, 27 + breath * 0.5, 1], handN: [10, 27 + breath * 0.5, 1],
  };
  const travelling = seg.travel > 0 && t < seg.travel;
  // Quem vai até um objeto caminha primeiro; o gesto sobe depois da chegada.
  const arrive = (gesture: Pose2D, span = 0.3): Pose2D =>
    travelling ? stride(st.walked, st.distance, actor.u, false, false) : blend(calm, gesture, easeInOut((t - seg.travel) / span));
  switch (seg.do) {
    case 'answer_phone':
      return arrive({ ...calm, side: 0.9, lean: 2, tilt: 9 + Math.sin(s * 1.3) * 2, handN: [11, -13, 1], look: [-0.6, 0.6] });
    case 'listen_closely': {
      const still = Math.sin(s * 1.6);
      return arrive({ ...calm, side: 0.8, lean: 11 + still, crouch: 2.5, tilt: 17 + still * 1.5, handN: [15, -9, 1], handF: [-10, 25, 1], look: [1.6, 0.4] }, 0.45);
    }
    case 'inspect_prop':
      return arrive({ ...calm, side: 0.15, lean: 21 + Math.sin(s * 2.1) * 2, crouch: 5, tilt: 9, look: [1.6 + Math.sin(s * 1.9), 2], handF: [5, -1, 1], handN: [24, 13 + Math.sin(s * 3) * 1.5, 0.8], footN: [10, 0] }, 0.45);
    case 'open_door': {
      const push = easeInOut((t - seg.travel - 0.3) / 0.6);
      return arrive({ ...calm, side: 0, lean: 4 + push * 9, handN: [22 + push * 7, 6 - push * 2, 0.5], footF: [-8 - push * 3, 0], footN: [8 + push * 4, 0], look: [1.4, 0] });
    }
    case 'kneel':
      return blend(calm, { ...calm, side: 0, lean: 7 + breath, crouch: 20, tilt: 8, handF: [-2, 25, 1], handN: [15, 19, 1], footF: [-21, 0], footN: [15, 0], look: [0, 1.4] }, easeInOut(t / 0.45));
    case 'injured_crouch': {
      const ache = Math.sin(s * 9) * Math.max(0, Math.sin(s * 1.7));
      return blend(calm, { ...calm, side: 0.25, lean: 29 + ache * 1.5 + breath * 2, crouch: 10, tilt: 13, handF: [-8, 17, 1], handN: [1, 14, -1], footF: [-9, 0], footN: [9, 0], look: [0, 2.6] }, easeOut(t / 0.35));
    }
    case 'collapse': {
      // Primeiro os joelhos cedem; depois o tronco desaba sobre as pernas, sem tombar de costas como em `fall`.
      const buckle: Pose2D = { ...calm, side: 0, lean: -6, crouch: 14, tilt: -10, handF: [-11, 24, 1], handN: [11, 24, 1], look: [0, -1] };
      const heap: Pose2D = { ...calm, side: 0, lean: 46, crouch: 30, tilt: 26, handF: [6, 27, 1], handN: [15, 28, 1], footF: [21, 0], footN: [27, 0], look: [0, 3.2] };
      return t < 0.4 ? blend(calm, buckle, easeInOut(t / 0.4)) : blend(buckle, heap, bounceOut((t - 0.4) / 0.7));
    }
    case 'walk_to':
    case 'run_to':
    case 'step_through':
    case 'step_back': {
      if (!travelling) return calm;
      const running = seg.do === 'run_to';
      const gait = stride(st.walked, st.distance, actor.u, running, seg.do === 'step_back');
      return seg.do === 'step_back' ? { ...gait, side: 0, handF: [14, 8, 1], handN: [19, 5, 1] } : gait;
    }
    case 'hug_cling': {
      if (travelling) return { ...stride(st.walked, st.distance, actor.u, true, false), side: 0, handF: [20, -4, 1], handN: [23, 0, 1] };
      const squeeze = Math.sin((t - seg.travel) * 5) * 0.8;
      return { ...calm, side: 0, lean: 7 + squeeze, tilt: 9, handF: [...(hug?.far || [18, 2]), 0.7], handN: [...(hug?.near || [20, 6]), 0.7] };
    }
    case 'panic': {
      const hop = Math.abs(Math.sin(s * 11));
      return { ...REST, lift: hop * 5, lean: Math.sin(s * 11) * 4, tilt: Math.sin(s * 17) * 6, handF: [-15 + Math.sin(s * 23) * 4, -21 + Math.cos(s * 19) * 4, -1], handN: [15 + Math.sin(s * 21) * 4, -21 + Math.sin(s * 19) * 4, 1], footF: [-8, -hop * 3], footN: [8, 0] };
    }
    case 'wave':
      return { ...calm, lean: 2, handN: [22 + Math.sin(s * 9) * 4, -16, 1] };
    case 'point':
      return { ...calm, side: 0.25, lean: 4 + breath, handN: [27 + easeOut(t / 0.3) * 2, -3 + Math.sin(s * 5) * 0.8, 0.4], look: [1.5, 0] };
    case 'look_down':
      return { ...calm, lean: 4, tilt: 15 + Math.sin(s * 3) * 2, look: [0, 3.2], handF: [-14, 17 + breath, 1], handN: [14, 17 + breath, -1] };
    case 'shock': {
      const jump = Math.sin(clamp01(t / 0.35) * Math.PI);
      const shake = Math.sin(s * 38) * Math.exp(-t * 1.2);
      return { ...calm, lift: jump * 9, lean: -7 + shake, tilt: -4 + shake * 2, handF: [-11, -8 + shake, -1], handN: [11, -8 - shake, 1], footF: [-10, 0], footN: [10, 0] };
    }
    case 'toss_prop': {
      const wind = easeInOut(t / 0.35);
      const release = easeOut((t - 0.35) / 0.18);
      return { ...calm, side: 0.2, lean: lerp(-9 * wind, 12, release), handN: [lerp(lerp(10, -14, wind), 26, release), lerp(lerp(20, -12, wind), -8, release), 1], footN: [6 + release * 6, 0] };
    }
    case 'shower':
      return { ...calm, lean: Math.sin(s * 4) * 3, tilt: -6 + Math.sin(s * 6) * 4, handF: [-7 + Math.sin(s * 9) * 5, -13 + Math.cos(s * 9) * 5, -1], handN: [6 + Math.cos(s * 8) * 6, 14 + Math.sin(s * 8) * 8, 1] };
    case 'explain':
      return { ...calm, lean: 2 + Math.sin(s * 1.7), handN: [20 + Math.sin(s * 3.1) * 4, 4 + Math.sin(s * 4.3) * 8, 0.8], handF: [-15 + Math.sin(s * 2.3) * 3, 14 + Math.cos(s * 3.3) * 5, 1] };
    case 'celebrate': {
      const hop = Math.abs(Math.sin(s * 6));
      return { ...REST, lift: hop * 8, crouch: (1 - hop) * 4, handF: [-15, -22 + hop * 3, -1], handN: [15, -22 + hop * 3, 1], footF: [-8, 0], footN: [8, 0] };
    }
    case 'fall':
      return { ...REST, fall: bounceOut(t / 0.65), handF: [-18, -12, -1], handN: [18, -10, 1], footF: [-9, 0], footN: [9, 0], tilt: Math.sin(s * 2) * 2 };
    // Poses herdadas de `character_pose`, usadas só pelo palco derivado.
    case 'think':
      return { ...calm, side: 0.4, lean: 2, tilt: 6, look: [1.5, -2], handF: [8, 14, 1], handN: [7, -3, 1] };
    case 'hold':
      return { ...calm, side: 0.2, handF: [15, 10, 1], handN: [18, 9, 1] };
    case 'sit':
      return { ...calm, side: 0, crouch: 21, footF: [13, 0], footN: [18, 0], handF: [8, 20, 1], handN: [12, 19, 1] };
    default:
      return calm;
  }
}

function blend(a: Pose2D, b: Pose2D, k: number): Pose2D {
  const list = <T extends number[]>(x: T, y: T) => x.map((v, i) => lerp(v, y[i], k)) as T;
  return {
    side: lerp(a.side, b.side, k), lean: lerp(a.lean, b.lean, k), crouch: lerp(a.crouch, b.crouch, k), lift: lerp(a.lift, b.lift, k), tilt: lerp(a.tilt, b.tilt, k), fall: lerp(a.fall, b.fall, k),
    handF: list(a.handF, b.handF), handN: list(a.handN, b.handN), footF: list(a.footF, b.footF), footN: list(a.footN, b.footN), look: list(a.look, b.look),
  };
}

/** Pose do quadro, com passagem suave entre ações e no retorno ao repouso. */
export function poseAt2D(actor: ActorPlan, st: ActorState, sec: number, hug: HugAim | null): Pose2D {
  const idle = { ...st.seg, do: 'idle', travel: 0 };
  const cur = poseOf(st.seg, st.t, sec, st, actor, hug);
  const moved = st.seg.travel && st.t >= st.seg.travel ? st.t - st.seg.travel : null;
  if (st.seg.do === 'hug_cling' && moved !== null) return blend(poseOf(idle, 0, sec, st, actor, null), cur, easeOut(0.4 + moved / 0.25));
  if (st.resting && (!st.seg.travel || PROP_ACTIONS.includes(st.seg.do))) return blend(cur, poseOf(idle, 0, sec, st, actor, null), easeInOut((sec - st.seg.end) / 0.3));
  const k = easeInOut(st.t / 0.22);
  if (k >= 1 || !st.prev) return cur;
  const old = st.prev.end <= st.seg.start || (st.prev.travel && !PROP_ACTIONS.includes(st.prev.do)) ? idle : st.prev;
  return blend(poseOf(old, st.seg.start - old.start + st.t, sec, { ...st, walked: 0, distance: 0 }, actor, null), cur, k);
}

export type Pt = [number, number];

/** Cinemática inversa de dois ossos; `bend` de -1 a 1 escolhe o lado do cotovelo ou joelho. */
export function reach(from: Pt, to: Pt, l1: number, l2: number, bend: number): { joint: Pt; end: Pt } {
  let dx = to[0] - from[0];
  let dy = to[1] - from[1];
  const raw = Math.hypot(dx, dy) || 1e-6;
  const d = Math.min(raw, (l1 + l2) * 0.999);
  dx = (dx / raw) * d;
  dy = (dy / raw) * d;
  const along = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
  const off = Math.sqrt(Math.max(0, l1 * l1 - along * along)) * bend;
  const ux = dx / d;
  const uy = dy / d;
  return { joint: [from[0] + ux * along - uy * off, from[1] + uy * along + ux * off], end: [from[0] + dx, from[1] + dy] };
}

export interface Skeleton {
  hip: Pt;
  neck: Pt;
  head: Pt;
  headR: number;
  arms: { root: Pt; joint: Pt; end: Pt }[];
  legs: { root: Pt; joint: Pt; end: Pt }[];
}

/** Articulações em unidades, com a origem no chão entre os pés. Índice 0 = lado de trás. */
export function skeletonOf(pose: Pose2D, sign: number, scale: number, narrow: boolean): Skeleton {
  const lean = (pose.lean * Math.PI) / 180;
  const hip: Pt = [0, -(BODY.hip - pose.crouch) - pose.lift];
  const neck: Pt = [hip[0] + Math.sin(lean) * BODY.torso * sign, hip[1] - Math.cos(lean) * BODY.torso];
  // Quem é baixo mantém a cabeça proporcionalmente maior, como numa pessoa real.
  const headR = BODY.head * (scale < 0.8 ? 1.22 : 1);
  const head: Pt = [neck[0] + Math.sin(lean + (pose.tilt * Math.PI) / 360) * headR * 1.25 * sign, neck[1] - headR * 1.18];
  const shoulder = narrow ? 5 : 7;
  const wide = narrow ? 3 : 4;
  const arm = ([x, y, bend]: Hand, side: number) => {
    const root: Pt = [neck[0] + side * shoulder * sign, neck[1] + 3.5];
    return { root, ...reach(root, [neck[0] + x * sign, neck[1] + y], BODY.arm, BODY.forearm, bend * sign) };
  };
  const leg = ([x, y]: [number, number], side: number) => {
    const root: Pt = [hip[0] + side * wide * sign, hip[1]];
    return { root, ...reach(root, [x * sign, y - pose.lift], BODY.thigh, BODY.shin, -sign) };
  };
  return { hip, neck, head, headR, arms: [arm(pose.handF, -1), arm(pose.handN, 1)], legs: [leg(pose.footF, -1), leg(pose.footN, 1)] };
}
