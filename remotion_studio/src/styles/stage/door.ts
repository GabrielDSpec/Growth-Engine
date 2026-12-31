/**
 * A coreografia de abrir uma porta: mão até a maçaneta, giro e folha. O palco 2D, o 3D e a câmera leem daqui;
 * `core/video_factory/action_sfx.py` repete os mesmos tempos para o som cair no quadro certo (um teste compara).
 */
import { clamp01, easeInOut } from '../primitives/timing';
import type { PropPlan, StagePlan } from './timeline';

/** Tempo fixo de chegada até a porta: não depende da geometria, então o som sabe quando a mão encosta. */
export const DOOR_APPROACH = 1.6;
export const DOOR_APPROACH_MIN = 0.4;
/** Do começo do gesto, em segundos: a mão chega, a maçaneta desce, a folha abre. */
export const DOOR_REACH = 0.35;
export const DOOR_TURN = 0.65;
export const DOOR_SWING = 1.45;
/** Fim da travessia: depois de abrir, o ator entra pelo vão. */
export const DOOR_STEP_END = 2.55;
/** O que precisa sobrar da cena depois da chegada, sem e com a travessia. */
export const DOOR_TAIL = 1.7;
export const DOOR_STEP_TAIL = 2.65;
/** Quanto o ator avança além da folha e onde passa (a folha aberta fica do lado da dobradiça). */
export const DOOR_STEP_DEPTH = 1.45;
export const DOOR_STEP_X = 0.1;
/** Quem leva um susto logo depois de abrir recua em vez de entrar. */
export const RECOIL_ACTIONS = ['shock', 'step_back', 'panic', 'fall', 'collapse'];
/** Janela do close na maçaneta, centrada no giro. */
export const DETAIL_FROM = 0.15;
export const DETAIL_TO = 0.85;
/** Ângulos máximos, em radianos: maçaneta (35°) e folha (78°). */
export const HANDLE_ANGLE = 0.61;
export const LEAF_ANGLE = 1.36;
/** Altura da maçaneta numa porta de 2,2. */
export const HANDLE_Y = 0.98;
/** A que distância da folha, em profundidade e ao lado da maçaneta, o ator para. */
export const DOOR_STAND = { dx: 0.3, gap: 0.45 };

export const DEFAULT_PORTAL = { target_world: 'room', wall_color: '#C98E5A', floor_color: '#7A4A2A', light_color: '#FFD08A', preview_prop: 'lamp' };

export const approachFor = (duration: number, start: number, tail = DOOR_TAIL) => Math.min(DOOR_APPROACH, Math.max(DOOR_APPROACH_MIN, duration - start - tail));

export interface DoorPose {
  reach: number;
  turn: number;
  swing: number;
  /** Travessia do vão, 0..1. */
  step: number;
  /** Segundos desde o começo do gesto. */
  t: number;
}

export function doorPose(t: number): DoorPose {
  return { t, reach: easeInOut(clamp01(t / DOOR_REACH)), turn: easeInOut(clamp01((t - DOOR_REACH) / (DOOR_TURN - DOOR_REACH))), swing: easeInOut(clamp01((t - DOOR_TURN) / (DOOR_SWING - DOOR_TURN))), step: easeInOut(clamp01((t - DOOR_SWING) / (DOOR_STEP_END - DOOR_SWING))) };
}

/** Quando começa o gesto nesta porta; `Infinity` se ninguém a abre. */
export function doorBeat(plan: StagePlan, prop: PropPlan): number {
  return Math.min(Infinity, ...plan.actors.flatMap((a) => a.segs.filter((s) => s.do === 'open_door' && s.prop === prop).map((s) => s.beat ?? s.start + s.travel)));
}

/** Quanto da travessia já passou: a câmera avança junto. 0 quando ninguém entra. */
export function stepThrough(plan: StagePlan, sec: number): number {
  const seg = plan.actors.flatMap((a) => a.segs).find((s) => s.do === 'step_through');
  return seg ? easeInOut(clamp01((sec - seg.start) / seg.travel)) : 0;
}

/** Ponta da maçaneta em relação ao pé da porta, em unidades de mundo (porta `w` x `h`). A folha abre para dentro. */
export function handle3D(w: number, h: number, swing: number): [number, number, number] {
  const hinge = -(w / 2 - 0.12);
  const grip = (w - 0.26) * 0.76;
  const angle = swing * LEAF_ANGLE;
  return [hinge + grip * Math.cos(angle), (HANDLE_Y * h) / 2.2, -grip * Math.sin(angle) + 0.1];
}

/** A mesma maçaneta no desenho chapado, em pixels a partir do pé da porta (`y` para baixo). */
export function handle2D(w: number, h: number, swing: number): [number, number] {
  return [-0.38 * w + 0.76 * w * Math.cos(swing * LEAF_ANGLE) * 0.76, -h * (HANDLE_Y / 2.2)];
}
