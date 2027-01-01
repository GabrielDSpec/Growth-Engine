import type { Pose2D } from '../stage2d/pose';
import { BODY } from '../stage2d/pose';
import { clamp01, lerp } from '../primitives/timing';
import { PAWS, quadHead, type QuadPose, type QuadShape } from '../stage/quadruped';
import type { V3 } from './kit';

/** Altura do banco, em unidades do ator. */
export const SEAT_HEIGHT = 18;

/** Articulações em unidades do ator (100 = altura): +Z à frente do corpo, +Y para cima, X para os lados. */
export interface Limb3D {
  root: V3;
  joint: V3;
  end: V3;
}

export interface Skeleton3D {
  hip: V3;
  neck: V3;
  head: V3;
  headR: number;
  /** Índice 0 = lado de longe da câmera; 1 = lado de perto, o da mão que age. */
  arms: Limb3D[];
  legs: Limb3D[];
}

const len = (v: V3) => Math.hypot(...v) || 1e-6;
const add = (a: V3, b: V3, k = 1): V3 => [a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** IK de dois ossos no espaço; `pole` indica para onde o cotovelo ou joelho aponta. */
export function reach3D(root: V3, target: V3, l1: number, l2: number, pole: V3): Limb3D {
  const d3 = add(target, root, -1);
  const raw = len(d3);
  const d = Math.min(raw, (l1 + l2) * 0.999);
  const u: V3 = [d3[0] / raw, d3[1] / raw, d3[2] / raw];
  const along = (l1 * l1 - l2 * l2 + d * d) / (2 * d);
  const off = Math.sqrt(Math.max(0, l1 * l1 - along * along));
  const side = add(pole, u, -dot(pole, u));
  const n = len(side);
  return { root, joint: add(add(root, u, along), side, off / n), end: add(root, u, d) };
}

/** Alvo da mão no espaço: gestos frontais abrem para os lados, os demais vão à frente do corpo. */
function handTarget([x, y]: readonly number[], outward: number, lat: number, side: number, shoulder: number, neck: V3): V3 {
  const front = y < 6 ? 8 : 4;
  return [lat * (Math.abs(outward) * side + shoulder * 0.7 * (1 - side)), neck[1] - y, neck[2] + x * (1 - side) + front * side];
}

export interface RigShape {
  hip: number;
  torso: number;
  shoulder: number;
  hipWidth: number;
  /** Membro inteiriço (blocos) ou com cotovelo e joelho. */
  jointed: boolean;
  limb: number;
  /** Tamanho da cabeça em relação ao padrão. */
  head?: number;
}

export const POLY_SHAPE: RigShape = { hip: BODY.hip, torso: BODY.torso, shoulder: 10, hipWidth: 5, jointed: true, limb: 0 };
export const TOY_SHAPE: RigShape = { ...POLY_SHAPE, shoulder: 15.5, hipWidth: 5.7, head: 0.94 };
export const SLIM_SHAPE: RigShape = { ...POLY_SHAPE, shoulder: 9, hipWidth: 4.2, head: 0.8 };
export const FACET_SHAPE: RigShape = { ...POLY_SHAPE, shoulder: 11.5, hipWidth: 4.8, head: 0.95 };
export const HERO_SHAPE: RigShape = { ...POLY_SHAPE, shoulder: 13, hipWidth: 6.4, head: 1.04 };
export const ANATOMY_SHAPE: RigShape = { ...POLY_SHAPE, shoulder: 11.6, hipWidth: 5.2, head: 0.9 };
export const VOXEL_SHAPE: RigShape = { hip: 37.5, torso: 37.5, shoulder: 18.75, hipWidth: 6.25, jointed: false, limb: 37.5 };

/** Abertura lateral máxima de um braço inteiriço abaixo do ombro, em graus. */
export const STIFF_OPEN = 12;

/** Abertura de descanso do braço inteiriço, em graus: colado ao tronco ele parece preso. */
export const STIFF_REST = 7;

/** Com a mão em repouso o braço abre um pouco para fora, dentro do limite de `STIFF_OPEN`. */
function relaxed(root: V3, target: V3, lat: number, k: number): V3 {
  const least = Math.abs(root[1] - target[1]) * Math.tan((STIFF_REST * Math.PI) / 180);
  const short = Math.max(0, least - (target[0] - root[0]) * lat) * k;
  return [target[0] + short * lat, target[1], target[2]];
}

/** Braço de bloco não dobra: com a mão baixa, o que abriria para o lado vai para a frente, e o tronco fica livre. */
function tucked(root: V3, target: V3, lat: number, k: number): V3 {
  const out = (target[0] - root[0]) * lat;
  const most = Math.abs(root[1] - target[1]) * Math.tan((STIFF_OPEN * Math.PI) / 180);
  const extra = Math.max(0, out - most) * k;
  return [target[0] - extra * lat, target[1], target[2] + extra * 0.6];
}

/** Leva a pose do palco (a mesma do 2D) para um esqueleto 3D. `near` é o lado X da mão que age. */
export function skeleton3D(pose: Pose2D, near: number, scale: number, shape: RigShape): Skeleton3D {
  const lean = (pose.lean * Math.PI) / 180;
  const hips = shape.hip - pose.crouch * (shape.jointed ? 1 : 0.4) + pose.lift;
  const legFor = (foot: readonly number[], lat: number, hipY: number): Limb3D => {
    const root: V3 = [lat * shape.hipWidth, hipY, 0];
    const target: V3 = [lat * (shape.hipWidth * (1 - pose.side) + Math.max(shape.hipWidth, Math.abs(foot[0])) * pose.side), pose.lift - foot[1], foot[0] * (1 - pose.side)];
    return shape.jointed ? reach3D(root, target, BODY.thigh, BODY.shin, [0, 0, 1]) : stiff(root, target, shape.limb);
  };
  let legs = [legFor(pose.footF, -near, hips), legFor(pose.footN, near, hips)];
  let hipY = hips;
  if (!shape.jointed) {
    // Perna inteiriça descreve um arco: o corpo desce até o pé de apoio tocar o chão.
    const drop = Math.min(...legs.map((l) => l.end[1])) - pose.lift;
    hipY -= drop;
    legs = [legFor(pose.footF, -near, hipY), legFor(pose.footN, near, hipY)].map((l, i) => stiff(l.root, add(l.root, add(legs[i].end, legs[i].root, -1)), shape.limb));
  }
  // Sentado, a perna inteiriça aponta para a frente e o quadril desce até o banco.
  // Ajoelhado (um pé bem atrás) não é sentado: a perna inteiriça abre em passada.
  const seat = shape.jointed || pose.footF[0] < -14 ? 0 : clamp01((pose.crouch - 12) / 9);
  if (seat) {
    // Mais baixo que um banco só quem desabou no chão.
    hipY = lerp(hipY, pose.crouch > 24 ? 7 : SEAT_HEIGHT + 6, seat);
    legs = legs.map((l) => stiff([l.root[0], hipY, 0], [l.root[0], hipY - shape.limb * (1 - seat), shape.limb * seat], shape.limb));
  }
  const hip: V3 = [0, hipY, 0];
  const neck: V3 = [0, hipY + Math.cos(lean) * shape.torso, Math.sin(lean) * shape.torso];
  const headR = shape.jointed ? BODY.head * (shape.head ?? 1) * (scale < 0.8 ? 1.22 : 1) : 12.5;
  const head: V3 = [0, neck[1] + headR * (shape.jointed ? 1.12 : 1), neck[2] + Math.sin(lean) * headR];
  const armFor = (hand: readonly number[], lat: number, outward: number): Limb3D => {
    const root: V3 = [lat * shape.shoulder, neck[1] - (shape.jointed ? 3.5 : 5), neck[2]];
    const target = handTarget(hand, outward + (shape.jointed ? 3 : 9), lat, pose.side, shape.shoulder, [0, neck[1] - (shape.jointed ? 0 : 5), neck[2]]);
    if (shape.jointed) return reach3D(root, target, BODY.arm + 1, BODY.forearm + 1, [lat * 0.8, -0.35, -0.7]);
    return stiff(root, relaxed(root, tucked(root, target, lat, pose.side * clamp01((hand[1] + 4) / 10)), lat, pose.side * clamp01((hand[1] - 14) / 10)), shape.limb - 5);
  };
  return { hip, neck, head, headR, legs, arms: [armFor(pose.handF, -near, Math.abs(pose.handF[0])), armFor(pose.handN, near, Math.abs(pose.handN[0]))] };
}

/** Leva a mão de um braço a um ponto do corpo (coordenadas do rig), com peso `k` sobre a pose que ele já tinha. */
export function aimArms(sk: Skeleton3D, target: V3, k: number, shape: RigShape): Skeleton3D {
  if (k <= 0) return sk;
  // Age o braço cujo ombro está mais perto do alvo.
  const i = len(add(target, sk.arms[0].root, -1)) < len(add(target, sk.arms[1].root, -1)) ? 0 : 1;
  const arm = sk.arms[i];
  const goal = add(arm.end, add(target, arm.end, -1), k);
  const aimed = shape.jointed ? reach3D(arm.root, goal, BODY.arm + 1, BODY.forearm + 1, [Math.sign(arm.root[0]) * 0.8, -0.35, -0.7]) : stiff(arm.root, goal, shape.limb - 5);
  // A outra mão desce ao lado do corpo: levantada, ela ficaria na frente do close da maçaneta.
  const other = sk.arms[1 - i];
  const hang = add(other.end, add([other.root[0] * 1.15, other.root[1] - BODY.arm - BODY.forearm, other.root[2]], other.end, -1), k);
  const lowered = shape.jointed ? reach3D(other.root, hang, BODY.arm + 1, BODY.forearm + 1, [Math.sign(other.root[0]) * 0.8, -0.35, -0.7]) : stiff(other.root, hang, shape.limb - 5);
  return { ...sk, arms: sk.arms.map((_, n) => (n === i ? aimed : lowered)) };
}

export interface QuadSkeleton {
  /** Ombro e anca: as duas pontas do tronco. */
  chest: V3;
  rump: V3;
  head: V3;
  /** Patas na ordem de `PAWS`. */
  legs: Limb3D[];
}

/** Esqueleto de quatro patas; o 3D o usa inteiro e o 2D o vê de lado (`z` vira `x`). `near` é o lado da câmera. */
export function quadSkeleton(quad: QuadShape, pose: QuadPose, near: number): QuadSkeleton {
  const { leg, bodyR, bodyX, bodyZ, shift } = quad;
  const base = quad.bodyY + pose.bob + pose.lift - pose.lie * leg * 0.82;
  const chest: V3 = [0, base + pose.sit * leg * 0.16, bodyZ - shift];
  const rump: V3 = [0, base - pose.sit * leg * 0.72, -bodyZ * (1 - pose.sit * 0.22) - shift];
  // Comprimento da perna em pé, um pouco maior que a distância ao chão: o joelho nunca trava reto.
  const bone = (quad.bodyY - bodyR * 0.3) * 0.53;
  const legs = PAWS.map(([side, front], i): Limb3D => {
    const from = front > 0 ? chest : rump;
    const root: V3 = [side * bodyX * 0.68, from[1] - bodyR * 0.3, from[2]];
    const [step, up] = pose.paws[i];
    // Deitado, as quatro vão para a frente; sentado, as de trás dobram sob o corpo.
    const ahead = pose.lie * leg * (front > 0 ? 0.85 : 0.7) + (front < 0 ? pose.sit * leg * 0.62 : 0);
    const raised = front > 0 && side === near ? pose.paw : 0;
    const target: V3 = [side * bodyX * 0.74, up + pose.lift + raised * leg * 0.75, from[2] + step + ahead + raised * leg * 0.7];
    // Deitado, cotovelo e joelho abrem para o lado: para trás ou para a frente, entrariam no chão.
    return reach3D(root, target, bone, bone, [side * pose.lie * 2, 0, (front > 0 ? -1 : 1) * (1 - pose.lie) + 1e-3]);
  });
  const head = quadHead(quad, pose);
  return { chest, rump, head: [0, head.y, head.z], legs };
}

function stiff(root: V3, target: V3, length: number): Limb3D {
  const d = add(target, root, -1);
  const k = length / len(d);
  return { root, joint: add(root, d, k * 0.5), end: add(root, d, k) };
}
