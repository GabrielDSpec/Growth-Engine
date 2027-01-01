/**
 * Plano corporal quadrúpede: medidas por porte, marcha e poses, em contas puras lidas pelo 2D, pelo 3D e pela câmera.
 * Unidades do ator (100 = altura de um adulto): +z à frente do bicho, +y para cima, origem no chão sob o tronco.
 */
import type { StageActorSpec } from '../../types';
import { clamp01, easeInOut, easeOut, lerp } from '../primitives/timing';
import type { ActorPlan, ActorState } from './timeline';

// Mesmos valores de `core/video_factory/species.py`; um teste compara as tabelas.
export const SIZE_CLASSES = ['tiny', 'small', 'medium', 'large', 'huge'] as const;
/** `[altura até o alto da cabeça, raio da cabeça em fração da altura]`. */
export const QUAD_SIZES: Record<string, [number, number]> = { tiny: [22, 0.22], small: [38, 0.22], medium: [58, 0.19], large: [105, 0.13], huge: [155, 0.16] };
const TORSO: Record<string, [length: number, radius: number]> = { compact: [0.52, 0.15], long: [0.7, 0.135], robust: [0.68, 0.19] };
const LEGS: Record<string, number> = { short: 0.28, medium: 0.38, long: 0.47 };
const NECK: Record<string, number> = { short: 0.1, medium: 0.17, long: 0.23 };

export interface QuadShape {
  height: number;
  headR: number;
  /** Centro da cabeça: altura e avanço em relação ao meio do tronco. */
  headY: number;
  headZ: number;
  /** Meio do tronco, meio comprimento dele (de quadril a ombro), raio vertical e meia largura. */
  bodyY: number;
  bodyZ: number;
  bodyR: number;
  bodyX: number;
  leg: number;
  /** Meio comprimento ocupado no chão, do focinho à anca, para ninguém parar em cima. */
  half: number;
  /** Quanto o tronco recua da posição do ator, para focinho e anca sobrarem por igual. */
  shift: number;
}

export function quadShape(spec: StageActorSpec): QuadShape | undefined {
  if (spec.body_plan !== 'quadruped') return undefined;
  const parts = spec.parts || {};
  const [height, head] = QUAD_SIZES[spec.size_class || 'medium'] || QUAD_SIZES.medium;
  const [length, radius] = TORSO[parts.torso_ratio || 'compact'] || TORSO.compact;
  const leg = height * (LEGS[parts.leg_length || 'medium'] || LEGS.medium);
  const headR = height * head;
  const bodyR = height * radius;
  const bodyZ = (height * length) / 2;
  const neck = height * (NECK[parts.neck_length || 'medium'] || NECK.medium);
  const headZ = bodyZ + neck;
  const front = headZ + headR;
  const rear = bodyZ + bodyR;
  return { height, headR, headY: height - headR * 1.05, headZ, bodyY: leg + bodyR * 0.72, bodyZ, bodyR, bodyX: bodyR * 0.86, leg, half: (front + rear) / 2, shift: (front - rear) / 2 };
}

/** Altura do que o ator ocupa em relação a um adulto: o elefante passa dele, o rato mal chega à canela. */
export const standOf = (actor: ActorPlan) => actor.scale * (actor.quad ? actor.quad.height / 100 : 1);

/** Com bicho grande em cena, o elenco inteiro encolhe junto para caber lado a lado, sem mudar a proporção. */
export function fitCast(cast: { spec: StageActorSpec; scale: number }[], width: number, actorH: number): number {
  const shapes = cast.map(({ spec }) => quadShape(spec));
  if (!shapes.some((q) => q && q.height >= 80)) return actorH;
  const units = cast.reduce((n, { scale }, i) => n + (shapes[i] ? shapes[i]!.half * 2 : 34) * scale, 0);
  // Piso: com o palco lotado, sobrepor é melhor que virar formiga.
  return Math.max(actorH * 0.75, Math.min(actorH, (width * 100) / units));
}

/** Quem carrega objeto sem ter mão leva na boca. */
export const socketOf = (spec: StageActorSpec): 'hand' | 'mouth' => (spec.body_plan === 'quadruped' ? 'mouth' : 'hand');

/** Escala do objeto (desenhado para a mão humana) quando vai na boca. */
export const mouthScale = (quad: QuadShape) => Math.min(1.25, Math.max(0.34, quad.headR / 13));

/** Ordem das patas: dianteira esquerda, dianteira direita, traseira esquerda, traseira direita. */
export const PAWS: [side: number, front: number][] = [[-1, 1], [1, 1], [-1, -1], [1, -1]];
/** Marcha diagonal: dianteira esquerda com traseira direita, depois o outro par. */
export const PAW_PHASE = [0, 0.5, 0.5, 0];

export interface QuadPose {
  /** Deslocamento de cada pata a partir do repouso: `[à frente, para cima]`. */
  paws: [number, number][];
  /** Sobe e desce do tronco e salto do corpo inteiro. */
  bob: number;
  lift: number;
  /** 0 = cabeça erguida, 1 = focinho no chão. */
  head: number;
  /** Graus de cabeça pendida para o lado. */
  tilt: number;
  /** 1 = sentado nas patas de trás. */
  sit: number;
  /** 1 = deitado. */
  lie: number;
  /** Pata dianteira erguida (apontar, acenar). */
  paw: number;
  /** Balanço da cauda, de -1 a 1. */
  tail: number;
  walking: boolean;
}

/** Marcha de pé ancorado: no apoio a pata recua exatamente o que o corpo avança, então não desliza no chão. */
function gait(walked: number, distance: number, u: number, quad: QuadShape, running: boolean, back: boolean): Pick<QuadPose, 'paws' | 'bob'> {
  const total = distance / u;
  const rest: [number, number][] = PAWS.map(() => [0, 0]);
  if (total < 0.5) return { paws: rest, bob: 0 };
  const at = walked / u;
  const cycles = Math.max(1, Math.round(total / (quad.leg * (running ? 3.2 : 1.9))));
  const step = total / cycles;
  const duty = running ? 0.38 : 0.6;
  const blend = easeInOut(Math.min(at, total - at) / (step * 0.22));
  const paws = PAW_PHASE.map((offset): [number, number] => {
    const f = (at / step + offset) % 1;
    const half = (step * duty) / 2;
    const swing = clamp01((f - duty) / (1 - duty));
    const z = f < duty ? half - f * step : lerp(-half, half, easeInOut(swing));
    return [z * blend * (back ? -1 : 1), f < duty ? 0 : Math.sin(swing * Math.PI) * quad.leg * (running ? 0.42 : 0.26) * blend];
  });
  return { paws, bob: Math.abs(Math.sin((at / step) * Math.PI * 2)) * quad.leg * (running ? 0.16 : 0.06) * blend };
}

/** Pose do quadro. As ações são as mesmas do roteiro; cada uma vira o gesto que um bicho faz. */
export function quadPose(actor: ActorPlan, st: ActorState, sec: number): QuadPose {
  const quad = actor.quad as QuadShape;
  const { seg, t } = st;
  const s = sec + actor.index * 1.37;
  const calm: QuadPose = { paws: PAWS.map(() => [0, 0] as [number, number]), bob: Math.sin(s * 2.4) * quad.height * 0.004, lift: 0, head: 0, tilt: Math.sin(s * 0.9) * 3, sit: 0, lie: 0, paw: 0, tail: Math.sin(s * 2.1) * 0.35, walking: false };
  if (seg.travel > 0 && t < seg.travel) {
    const running = seg.do === 'run_to' || seg.do === 'hug_cling';
    return { ...calm, ...gait(st.walked, st.distance, actor.u, quad, running, seg.do === 'step_back'), walking: true, tail: Math.sin(s * (running ? 11 : 6)) * 0.5 };
  }
  // Depois do fim da ação o bicho volta ao repouso em 0,3 s.
  const k = (span: number) => easeInOut((t - seg.travel) / span) * (st.resting ? 1 - easeInOut((sec - seg.end) / 0.3) : 1);
  const wag = (speed: number, size = 1) => Math.sin(s * speed) * size;
  const hop = (speed: number) => Math.abs(Math.sin(s * speed)) * quad.height * 0.07;
  switch (seg.do) {
    case 'sit':
      return { ...calm, sit: k(0.45) };
    case 'fall':
    case 'collapse':
      return { ...calm, lie: easeOut((t - seg.travel) / 0.6), tail: 0 };
    case 'kneel':
    case 'injured_crouch':
      return { ...calm, lie: k(0.45) * 0.55, head: k(0.45) * 0.35, tail: wag(1.2, 0.15) };
    case 'inspect_prop':
      return { ...calm, head: k(0.45) * (0.42 + Math.sin(s * 2.1) * 0.06) };
    case 'look_down':
    case 'listen_closely':
      return { ...calm, head: k(0.35) * 0.5, tilt: k(0.35) * 12 };
    case 'open_door':
      return { ...calm, head: -0.1, paw: k(0.4) };
    case 'point':
      return { ...calm, paw: k(0.3), head: -0.08 };
    case 'wave':
      return { ...calm, paw: k(0.3) * (0.75 + 0.25 * Math.sin(s * 9)), tail: wag(9) };
    case 'explain':
      return { ...calm, head: wag(3.1, 0.07), tilt: wag(2.3, 6), tail: wag(4, 0.6) };
    case 'shock':
      return { ...calm, lift: Math.sin(clamp01(t / 0.35) * Math.PI) * quad.height * 0.16, head: -0.2, tail: wag(20, 0.4) };
    case 'panic':
      return { ...calm, lift: hop(11), head: -0.12, tilt: wag(17, 8), tail: wag(19) };
    case 'celebrate':
      return { ...calm, lift: hop(6), head: -0.18, tail: wag(12) };
    default:
      return calm;
  }
}

/** Centro da cabeça no quadro, em unidades do ator: desce com a cabeça baixa, sentado ou deitado. */
export function quadHead(quad: QuadShape, pose: QuadPose): { y: number; z: number } {
  const down = pose.head > 0 ? pose.head * (quad.headY - quad.headR * 0.9) : pose.head * quad.height * 0.18;
  const y = quad.headY - down + pose.bob - pose.lie * (quad.leg * 0.85) + pose.sit * quad.leg * 0.18;
  return { y: Math.max(quad.headR * 0.8, y) + pose.lift, z: quad.headZ - quad.shift + Math.max(0, pose.head) * quad.headR - pose.sit * quad.headR * 0.5 };
}

/** Focinho: onde o objeto é preso, a partir do centro da cabeça, em raios da cabeça. */
export function mouthOffset(snout?: string): { y: number; z: number } {
  return { y: -0.6, z: snout === 'long_snout' ? 1.75 : snout === 'broad' ? 1.6 : 1.3 };
}
