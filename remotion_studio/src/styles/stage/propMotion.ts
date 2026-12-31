import { clamp01, easeInOut, easeOut, hash } from '../primitives/timing';
import type { PropAnim } from './contract';
import { doorBeat, doorPose } from './door';
import { PROP_SHAPES } from './props';
import type { PropPlan, StagePlan } from './timeline';

/** O que o objeto faz neste quadro. Tudo sai de `sec` e das ações do roteiro: o palco 2D e o 3D leem o mesmo. */
export interface PropMotion {
  anim: PropAnim;
  /** `asset_mode: 'static'`: o objeto é só marca, sem vida própria. */
  still: boolean;
  /** Deslocamento em frações da largura e da altura do objeto; `dy` positivo sobe. */
  dx: number;
  dy: number;
  /** Inclinação em graus, pela base. */
  tilt: number;
  scale: number;
  /** Força da luz própria: 1 é o normal. */
  light: number;
  /** Folha da porta: 0 fechada, 1 aberta. */
  open: number;
  /** Maçaneta: 0 reta, 1 toda abaixada. */
  handle: number;
  /** Giro dos carretéis, em graus. */
  spin: number;
  /** Ondas em curso, cada uma de 0 (nasceu) a 1 (sumiu). */
  waves: number[];
  ringing: boolean;
  /** Entrada deslizando: 0 fora do lugar, 1 no lugar. */
  enter: number;
}

const ANSWERS = ['answer_phone', 'listen_closely'];

/** Quando o primeiro ator chega ao objeto numa dessas ações; `Infinity` se ninguém chega. */
function reachedAt(plan: StagePlan, prop: PropPlan, actions: string[]): number {
  return Math.min(Infinity, ...plan.actors.flatMap((a) => a.segs.filter((s) => actions.includes(s.do) && s.prop === prop).map((s) => s.start + s.travel)));
}

/** Alguém está examinando o objeto agora: ele ganha a seta de atenção. */
export function inspected(plan: StagePlan, prop: PropPlan, sec: number): boolean {
  return plan.actors.some((a) => a.segs.some((s) => s.do === 'inspect_prop' && s.prop === prop && sec >= s.start && sec < s.start + s.travel + 2.2));
}

export function propMotion(plan: StagePlan, prop: PropPlan, sec: number): PropMotion {
  const { spec } = prop;
  const still = spec.asset_mode === 'static';
  const anim: PropAnim = still ? 'idle' : spec.anim || 'idle';
  const m: PropMotion = { anim, still, dx: 0, dy: 0, tilt: 0, scale: 1, light: 1, open: 0, handle: 0, spin: 0, waves: [], ringing: false, enter: 1 };
  const waves = (speed: number) => [0, 1 / 3, 2 / 3].map((offset) => (sec * speed + offset) % 1);
  // A porta obedece à ação mesmo sem `anim`: abre quando alguém age sobre ela e não fecha mais.
  const beat = doorBeat(plan, prop);
  if (beat < Infinity) {
    const door = doorPose(sec - beat);
    m.open = door.swing;
    m.handle = door.turn;
  } else if (anim === 'opening') {
    m.open = easeInOut((sec - 0.6) / 1.4);
    m.handle = easeInOut((sec - 0.3) / 0.3);
  }
  if (still) return m;
  if (spec.kind === 'comment_card') m.enter = easeOut(clamp01((sec - 0.2) / 0.6));
  if (anim === 'ringing') {
    // Toca em rajadas até alguém atender.
    m.ringing = sec < reachedAt(plan, prop, ANSWERS) && sec % 1.6 < 1.15;
    if (m.ringing) {
      m.dx = Math.sin(sec * 75) * 0.035;
      m.tilt = Math.sin(sec * 61) * 2.2;
      m.light = 1.25 + 0.55 * Math.sin(sec * 22);
      m.waves = waves(1.4);
    }
  } else if (anim === 'flickering') {
    const beat = Math.floor(sec * 11);
    m.light = hash(Math.floor(sec * 3), 9) > 0.86 ? 0.25 : 0.7 + 0.4 * hash(beat, 5);
  } else if (anim === 'spinning') {
    m.spin = (sec * 220) % 360;
  } else if (anim === 'pulsing') {
    m.scale = 1 + 0.05 * Math.sin(sec * 7);
    m.light = 1 + 0.35 * Math.sin(sec * 7);
    m.waves = waves(0.8);
  } else if (anim === 'swaying') {
    m.tilt = Math.sin(sec * 2.1) * 4;
  } else if (anim === 'idle' && !PROP_SHAPES[spec.kind]) {
    // Coisa sem desenho próprio nunca fica parada como um ícone colado.
    m.dy = 0.05 * (0.5 + 0.5 * Math.sin(sec * 2.4));
    m.tilt = Math.sin(sec * 1.7) * 2.5;
  }
  return m;
}
