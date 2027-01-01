import type { StageShotSpec } from '../../types';
import { clamp01, easeInOut, lerp } from '../primitives/timing';
import { ACTOR_HEIGHT } from './contract';
import { DISTANCE, door2DBox, project2DDepth } from './depth';
import { handle2D, stepThrough } from './door';
import { propMotion } from './propMotion';
import { standOf } from './quadruped';
import type { Span } from './span';
import { actorAt, findActor, type PropPlan, type StagePlan, type Timed } from './timeline';

export { ACTOR_HEIGHT, DISTANCE };
/** Inclinação da câmera 3D no plano aberto. */
export const PITCH = 0.15;

export interface CameraState {
  /** Ponto do palco enquadrado e ponto da tela onde ele aparece. */
  cx: number;
  cy: number;
  vx: number;
  vy: number;
  zoom: number;
  /** Profundidade do assunto, em unidades de mundo: a câmera 3D viaja junto até lá. */
  cz: number;
  shake: number;
  /** Ângulos da câmera 3D, em radianos. O 2D usa só a inclinação lateral (`roll`). */
  yaw: number;
  pitch: number;
  roll: number;
  /** 1 = câmera na mão. */
  hand: number;
  /** 1 = órbita lenta em volta do ator; 0 = câmera presa ao lugar. */
  sway: number;
  /** Peso da lente por cima do ombro (só o 3D muda de lugar) e quem ela segue. */
  third: number;
  thirdOn?: string;
  /** Peso do close na maçaneta e a porta. */
  detail: number;
  detailOn?: string;
  /** Ator de costas em primeiro plano e quem ele encara. */
  over?: string;
  facing?: string;
  /** Plano fechado: nenhuma correção de enquadramento abre o zoom abaixo disto. */
  floor?: number;
}

type Frame2D = Pick<CameraState, 'cx' | 'cy' | 'vx' | 'vy' | 'zoom' | 'cz'>;

export interface CameraRig {
  /** Centro horizontal da área livre para os atores. */
  middle: number;
  /** Faixa vertical livre da tela, entre os painéis e a legenda. */
  zone: { top: number; bottom: number };
  /** Maior zoom em que o ator mais alto ainda cabe abaixo dos painéis. */
  maxZoom: number;
  /** Ponto de interesse do alvo no instante; rosto, ou abdômen quando há marcas nele. */
  focus: (target: string | undefined, sec: number) => { x: number; y: number; z?: number };
  /** Profundidade média do elenco no instante, para os planos que não miram ninguém. */
  depth?: (sec: number) => number;
  /** Cabeças em cena no instante, em pixels do palco: centro, topo e meia largura. */
  faces?: (sec: number) => { id: string; x: number; top: number; half: number; z?: number }[];
  /** Palco 3D: quem está à frente do assunto cresce na tela e sobe. */
  deep?: boolean;
  /** Largura da tela, para saber que cabeça aparece no quadro. */
  screen?: number;
  /** Rosto + mão/objeto ativos entre dois instantes, como afastamentos do rosto; nulo se o ator não age. */
  span?: (target: string | undefined, from: number, to: number) => Span | null;
}

/** O rosto focado não desce mais que isto acima do fim da área livre. */
const HEADROOM_FLOOR = 160;
/** Respiro entre o alto da cabeça e a manchete, em pixels: cobre o contorno da letra e o balanço da lente. */
export const HEADLINE_AIR = 18;

/**
 * Nenhum rosto visível fica atrás da manchete ou da tarja: focar um ator baixo empurraria o alto para lá.
 * Primeiro o quadro desce; o que faltar sai do zoom. A entrada pela lateral é gradual, sem salto.
 */
export function clearFaces(cam: CameraState, rig: CameraRig, sec: number): CameraState {
  if (!rig.faces || !rig.screen) return cam;
  let { vy, zoom } = cam;
  const floor = Math.max(vy, rig.zone.bottom - HEADROOM_FLOOR);
  for (const face of rig.faces(sec)) {
    // Quem está de costas em primeiro plano é o ombro, não um rosto.
    if (face.id === cam.over) continue;
    // Perspectiva: a cabeça mais perto da lente que o plano do assunto aparece maior do que o palco chapado diz.
    const near = rig.deep ? DISTANCE / Math.max(DISTANCE / 2, DISTANCE - ((face.z || 0) - cam.cz) * zoom) : 1;
    const half = face.half * zoom * near;
    const x = cam.vx + (face.x - cam.cx) * zoom * near;
    // Conta por inteiro assim que um quarto da cabeça entra no quadro.
    const seen = clamp01((Math.min(x, rig.screen - x) + half) / (half / 2));
    // Com a lente inclinada, a orelha ou a antena do lado que sobe chega mais alto que o centro da cabeça.
    const sin = Math.sin(cam.roll);
    const top = vy + ((face.x - cam.cx) * sin + (face.top - cam.cy) * Math.cos(cam.roll)) * zoom * near - half * Math.abs(sin);
    const hidden = (rig.zone.top + HEADLINE_AIR - top) * seen;
    if (hidden <= 0) continue;
    const down = Math.min(hidden, floor - vy);
    vy += down;
    const rest = hidden - down;
    const tall = cam.cy - face.top;
    if (rest > 0 && tall > 0) zoom -= rest / (tall * near);
  }
  return { ...cam, vy, zoom: Math.max(Math.min(cam.zoom, 0.9), Math.min(cam.zoom, cam.floor || 0), zoom) };
}

const ZOOM: Record<string, number> = { wide: 1, follow: 1.14, zoom_punch: 1.32, closeup: 2.7, pan: 1.16, split: 1,
  over_the_shoulder: 1.75, shot_reverse_shot: 1.75, third_person: 1.35, detail_handle: 3.1, low_angle: 1.45, high_angle: 1.05, dutch_angle: 1.4, fixed_cam: 1,
};
/** `closeup` nunca fica mais aberto que isto: o plano médio mais fechado é o `low_angle` (1,45). */
export const CLOSE_MIN = 2.3;
/** Para tirar um vizinho de trás da manchete o close recua até aqui, ainda mais fechado que o plano médio. */
const CLOSE_FLOOR = 1.6;
/** O `zoom_punch` fecha ao menos isto sobre o plano anterior, até o limite da maçaneta em close. */
export const PUNCH_STEP = 1.2;
const PUNCH_MAX = 3.8;
/** Planos abertos do farol: zoom na partida e já na porta. A lente recua para a torre caber e fecha com o elenco. */
const TOWER_ZOOM = [0.4, 0.6];
/** Altura do olho nesses planos, em unidades: a lente fica baixa e nivelada, e a torre cabe acima do horizonte. */
const TOWER_EYE = 0.95;
const BLEND: Record<string, number> = { third_person: 0.9, zoom_punch: 0.16, closeup: 0.45, follow: 0.9, pan: 0.9 };
const DEG = Math.PI / 180;

/** Quem está de costas e quem é visto num plano sobre o ombro; nulo se o plano não faz sentido naquele instante. */
export function shoulderPair(plan: StagePlan, shot: StageShotSpec, sec: number): { over: string; facing: string } | null {
  const seen = findActor(plan, shot.target) || plan.actors.find((a) => a.spec.id !== shot.actor);
  const back = findActor(plan, shot.actor) || plan.actors.find((a) => a !== seen);
  if (!seen || !back || seen === back) return null;
  const { geo } = plan;
  // Um bicho baixo não faz de ombro em primeiro plano: a lente ficaria no chão, atrás dele.
  if (back.quad && back.quad.height < 80) return null;
  for (const actor of [seen, back]) {
    const st = actorAt(plan.actors, actor, sec);
    // Quem está fora de cena, abraçado ou no chão não conversa de frente.
    if (['hug_cling', 'fall', 'collapse'].includes(st.seg.do) || st.x < geo.x - geo.w * 0.1 || st.x > geo.x + geo.w * 1.1) return null;
  }
  return { over: back.spec.id, facing: seen.spec.id };
}

/** Ombros são mais largos que a cabeça; folga mínima, em pixels, até a borda. */
const BODY_HALF = 1.4;
const EDGE = 6;

/**
 * Close sem meia pessoa na borda: desloca o centro até o vizinho caber inteiro ou sair de vez, mantendo o alvo na metade
 * central; se não der, abre o zoom aos poucos. Calculado num instante fixo do plano, então não treme.
 */
export function frameBystanders(rig: CameraRig, target: string, sec: number, cx: number, zoom: number, objectX?: number): { dx: number; scale: number } {
  const faces = rig.faces?.(sec);
  const screen = rig.screen;
  const same = { dx: 0, scale: 1 };
  if (!faces || !screen) return same;
  // Num close de objeto o assunto é a coisa: todo o elenco é vizinho.
  const onObject = objectX !== undefined;
  const lead = onObject ? { x: objectX } : faces.find((f) => f.id === target) || faces[0];
  const others = faces.filter((f) => f !== lead).map((f) => ({ x: f.x, half: f.half * BODY_HALF }));
  const { middle } = rig;
  const cut = (c: number, z: number) => others.some((o) => {
    const left = middle + (o.x - o.half - c) * z;
    const right = middle + (o.x + o.half - c) * z;
    return (left < 0 && right > 0) || (left < screen && right > screen);
  });
  if (!cut(cx, zoom)) return same;
  // Objeto é pequeno: antes de abrir, a lente pode fechar mais e deixar a cabeça toda de fora.
  const scales = onObject ? [1, 1.15, 1.3, 0.92, 0.84, 0.76, 0.68, 0.6] : [1, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.65, 0.6];
  for (const scale of scales) {
    const z = zoom * scale;
    const options = [cx, ...others.flatMap((o) => [
      o.x - o.half - (EDGE - middle) / z, o.x + o.half - (screen - EDGE - middle) / z,
      o.x + o.half - (-EDGE - middle) / z, o.x - o.half - (screen + EDGE - middle) / z,
    ])].filter((c) => {
      const seen = middle + (lead.x - c) * z;
      return seen >= screen * 0.25 && seen <= screen * 0.75 && !cut(c, z);
    });
    if (options.length) {
      const best = options.reduce((a, b) => (Math.abs(b - cx) < Math.abs(a - cx) ? b : a));
      return { dx: best - cx, scale };
    }
  }
  return same;
}

/** Folga entre a ação e as bordas e espaço extra para onde o ator olha, em frações da largura da tela. */
export const ACTION_EDGE = 0.05;
const LEAD_ROOM = 0.04;

/**
 * Plano fechado de quem age: centra a caixa [rosto + mão/objeto] e, se ela não couber, recua só o necessário. Nada do
 * que o ator segura sai pela borda.
 */
export function holdAction(cam: CameraState, plan: StagePlan, rig: CameraRig, shot: Timed<StageShotSpec>, sec: number): CameraState {
  const { screen } = rig;
  const actor = findActor(plan, shot.target) || (plan.props.some((p) => p.spec.id === shot.target) ? undefined : plan.actors[0]);
  if ((shot.shot !== 'closeup' && shot.shot !== 'zoom_punch') || !screen || !actor) return cam;
  const span = rig.span?.(actor.spec.id, shot.start + 0.25, Math.max(shot.start + 0.25, Math.min(plan.duration, shot.start + 3.5)));
  if (!span) return cam;
  const edge = screen * ACTION_EDGE;
  const face = rig.focus(actor.spec.id, sec).x;
  const width = span.right - span.left;
  // O `zoom_punch` nunca abre: se a ação não couber no quadro mais fechado, ele fica centrado no rosto.
  const punch = shot.shot === 'zoom_punch' ? Math.min(cam.zoom, cam.floor || cam.zoom) : 0;
  if ((screen - 2 * edge) / width < punch) return cam;
  const zoom = Math.min(cam.zoom, (screen - 2 * edge) / width);
  const lead = Math.min((screen * LEAD_ROOM) / zoom, Math.max(0, (screen - 2 * edge) / zoom - width));
  const left = face + span.left - (span.look < 0 ? lead : 0);
  const right = face + span.right + (span.look > 0 ? lead : 0);
  const centred = (left + right) / 2 - (screen / 2 - cam.vx) / zoom;
  const held = { ...cam, cx: centred, zoom, floor: Math.min(cam.floor || zoom, zoom), sway: Math.min(cam.sway, 0.3) };
  // O vizinho inteiro ou fora, desde que a ação continue no quadro.
  const settled = shot.start + 0.6;
  const still = rig.focus(actor.spec.id, settled).x - face;
  const fix = frameBystanders(rig, actor.spec.id, settled, centred + still, zoom);
  const [cx, z] = [centred + fix.dx, zoom * fix.scale];
  if (z < punch) return held;
  const inside = cam.vx + (face + span.left - cx) * z >= edge && cam.vx + (face + span.right - cx) * z <= screen - edge;
  return inside ? { ...held, cx, zoom: z, floor: Math.min(held.floor, z) } : held;
}

/** Onde a maçaneta aparece no palco chapado, com a perspectiva de `stage/depth.ts`; `k` é o encolhimento. */
export function handleOnStage(plan: StagePlan, door: PropPlan, swing: number): { x: number; y: number; k: number } {
  const box = door2DBox(plan, door);
  const [hx, hy] = handle2D(box.w, box.h, swing);
  return { x: box.x + hx, y: box.y + hy, k: project2DDepth(plan.geo, box.z).scale };
}

function shotState(plan: StagePlan, rig: CameraRig, shot: Timed<StageShotSpec>, sec: number): CameraState {
  const { geo } = plan;
  const t = Math.max(0, sec - shot.start);
  const { middle } = rig;
  const asked = shot.zoom || ZOOM[shot.shot] || 1;
  const tower = plan.biome === 'coast_lighthouse' && (asked <= 1.2 || shot.shot === 'low_angle');
  const zoom = tower ? lerp(TOWER_ZOOM[0], TOWER_ZOOM[1], easeInOut(-(rig.depth?.(sec) || 0) / 3.5)) : asked;
  // O chão fica parado na tela em planos abertos: o zoom cresce a partir dos pés.
  const depthOf = (at: number) => rig.focus(shot.target, at).z || 0;
  const still = { cz: rig.depth?.(sec) || 0, shake: shot.shake || 0, yaw: 0, pitch: PITCH, roll: 0, hand: shot.handheld ? 1 : 0, sway: 1, third: 0, detail: 0 };
  const unit = geo.actorH / ACTOR_HEIGHT;
  const eye = tower ? TOWER_EYE * unit : 0;
  const grounded = (z: number, cx: number): CameraState => {
    const near = Math.min(z, rig.maxZoom);
    return { ...still, cx, cy: geo.ground - eye, vx: middle, vy: geo.ground - eye * near, zoom: near, pitch: tower ? 0 : PITCH };
  };
  const scale = standOf(findActor(plan, shot.target) || plan.actors[0]);
  /** Enquadra o alvo na altura pedida (em unidades de mundo) no meio da área livre. */
  const framed = (height: number, z: number, at = 0.5): Frame2D => ({
    cx: Math.min(geo.x + geo.w, Math.max(geo.x, rig.focus(shot.target, sec).x)), cy: geo.ground - height * scale * unit, vx: middle, vy: lerp(rig.zone.top, rig.zone.bottom, at), zoom: z, cz: depthOf(sec),
  });
  // Por cima do ombro: no chapado o ator cresce em primeiro plano; no 3D a lente vai para trás dele.
  if (shot.shot === 'third_person') {
    const door = plan.props.find((p) => p.spec.kind === 'door');
    const x = rig.focus(shot.target, sec).x;
    // Na travessia o quadro avança até o vão e acompanha quem entra.
    const enter = stepThrough(plan, sec);
    let cx = door ? lerp(x, door.x, lerp(0.35, 1, enter)) : x;
    // No desenho não há lente por trás do ombro: o quadro puxa para o grupo, senão o acompanhante sai pela borda.
    if (geo.flat && plan.actors.length > 1) cx = lerp(cx, plan.actors.reduce((n, a) => n + actorAt(plan.actors, a, sec).x, 0) / plan.actors.length, 0.6);
    return { ...grounded(zoom * (1 + (geo.flat ? 0.04 : 0.12) * enter), cx), cz: depthOf(sec), third: 1, thirdOn: shot.target, sway: 0 };
  }
  if (shot.shot === 'detail_handle') {
    const door = plan.props.find((p) => p.spec.id === shot.target && p.spec.kind === 'door') || plan.props.find((p) => p.spec.kind === 'door');
    if (door) {
      const hand = handleOnStage(plan, door, propMotion(plan, door, sec).open);
      return { ...still, cx: hand.x, cy: hand.y, cz: door.wall?.z ?? door.shape.z, vx: middle, vy: lerp(rig.zone.top, rig.zone.bottom, 0.5), zoom: zoom / Math.max(0.6, hand.k), sway: 0, detail: 1, detailOn: door.spec.id };
    }
  }
  // Diante do farol o contra-plongée é o próprio plano aberto: inclinar a lente cortaria a torre.
  if (shot.shot === 'low_angle' && tower) return { ...grounded(zoom, middle), cz: depthOf(sec) };
  if (shot.shot === 'low_angle') {
    const f = framed(1.1, zoom);
    // A lente desce até perto do chão sem atravessá-lo.
    return { ...still, ...f, pitch: -Math.asin(Math.min(0.32, Math.max(0, 1.1 * scale - 0.22) / (DISTANCE / zoom))) };
  }
  if (shot.shot === 'high_angle') return { ...still, ...framed(0.85, zoom * (1 + 0.012 * Math.min(t, 6))), pitch: 0.62 };
  if (shot.shot === 'dutch_angle') {
    const f = framed(1.15, zoom);
    return { ...still, ...f, roll: (f.cx > middle ? -1 : 1) * lerp(9, 13, easeInOut(t / 4)) * DEG };
  }
  if (shot.shot === 'fixed_cam') {
    const f = framed(0.95, zoom);
    // O canto é escolhido uma vez, do lado oposto ao alvo no início do plano, e não muda mais.
    const corner = rig.focus(shot.target, shot.start).x > middle ? -1 : 1;
    const dx = corner * (geo.w > unit * 3.5 ? 2.7 : 1.35) - (f.cx - middle) / unit;
    const dy = 3.1 - 0.95 * scale;
    const d = Math.hypot(dx, dy, 5.2);
    // Câmera presa: não viaja com o alvo depois que o plano começa.
    return { ...still, ...f, cz: depthOf(shot.start), zoom: (DISTANCE / d) * zoom, yaw: Math.atan2(dx, 5.2), pitch: Math.asin(dy / d), sway: 0 };
  }
  if (shot.shot === 'over_the_shoulder') {
    const f = rig.focus(shot.target, sec);
    const pair = shoulderPair(plan, shot, sec);
    const base = { ...still, cz: f.z || 0, cx: f.x, cy: f.y, vx: middle, vy: lerp(rig.zone.top, rig.zone.bottom, 0.45), zoom: zoom * (1 + 0.01 * Math.min(t, 6)) };
    return pair ? { ...base, ...pair, pitch: 0.11, sway: 0.3 } : base;
  }
  // O travelling acompanha o ator de lado e em profundidade, à mesma distância.
  if (shot.shot === 'follow') return { ...grounded(zoom * (1 + 0.12 * stepThrough(plan, sec)), rig.focus(shot.target, sec).x), cz: depthOf(sec) };
  if (shot.shot === 'pan') return grounded(zoom, lerp(middle - geo.w * 0.12, middle + geo.w * 0.12, easeInOut(t / Math.max(1.5, plan.duration - shot.start))));
  if (shot.shot === 'zoom_punch') {
    const kick = Math.exp(-t * 7) * Math.sin(t * 26) * 0.07;
    // Enquadra o rosto sem o teto do plano aberto: preso a ele, o "soco" podia abrir o quadro.
    const f = rig.focus(shot.target, sec);
    return { ...still, cz: f.z || 0, cx: f.x, cy: f.y, vx: middle, vy: (rig.zone.top + rig.zone.bottom) / 2, zoom: zoom + kick, floor: zoom, shake: (shot.shake ?? 0.35) * Math.exp(-t * 2.2) };
  }
  if (shot.shot === 'closeup') {
    const f = rig.focus(shot.target, sec);
    const settled = shot.start + 0.6;
    const id = (findActor(plan, shot.target) || plan.actors[0]).spec.id;
    // Plano fechado num objeto: não há vizinho a enquadrar, e coisa pequena pede a lente mais perto.
    const object = plan.props.find((p) => p.spec.id === shot.target && !findActor(plan, shot.target));
    const tight = object ? Math.max(CLOSE_MIN, zoom * (object.shape.stand && !shot.zoom ? 1.25 : 1)) : 0;
    const aside = rig.focus(shot.target, settled).x;
    // Diante de um objeto quem chega ainda está andando no começo do plano: mede-se com ele já parado ao lado.
    const arrived = Math.max(settled, Math.min(plan.duration, shot.start + 1.8));
    const fix = object ? frameBystanders(rig, id, arrived, aside, tight * 1.04, aside) : frameBystanders(rig, id, settled, aside, zoom * 1.04);
    // Cabeça pequena pede a lente mais perto para o rosto ocupar o quadro como o de uma pessoa.
    const quad = object ? undefined : (findActor(plan, shot.target) || plan.actors[0]).quad;
    const near = (object ? Math.max(CLOSE_FLOOR, tight * fix.scale) : Math.max(CLOSE_MIN, zoom * fix.scale)) * (quad ? Math.min(1.6, Math.max(1, 12 / quad.headR)) : 1);
    return { ...still, cz: f.z || 0, cx: f.x + fix.dx, cy: f.y, vx: middle, vy: (rig.zone.top + rig.zone.bottom) / 2, zoom: near * (1 + 0.012 * Math.min(t, 6)), floor: CLOSE_FLOOR };
  }
  // Aproximação lenta: nem o plano geral fica congelado.
  return grounded(zoom * (1 + 0.05 * clamp01(sec / Math.max(3, plan.duration))), middle);
}

/** Zoom máximo numa cena com comentário na tela. */
const CARD_ZOOM = 1.15;

/** O comentário na tela existe para ser lido: o quadro abre e desliza até ele caber inteiro. */
export function keepCard(cam: CameraState, plan: StagePlan, screen: number | undefined): CameraState {
  const card = plan.props.find((p) => p.spec.kind === 'comment_card');
  if (!card || !screen || cam.over) return cam;
  const zoom = Math.min(cam.zoom, CARD_ZOOM);
  const half = ((card.shape.w * plan.geo.actorH) / ACTOR_HEIGHT / 2) * zoom;
  // Folga para a lente inclinada ou na mão.
  const edge = screen * 0.04;
  const x = cam.vx + (card.x - cam.cx) * zoom;
  const inside = Math.min(screen - edge - half, Math.max(edge + half, x));
  return { ...cam, zoom, cx: cam.cx + (x - inside) / zoom };
}

/** Câmera do quadro: interpola do enquadramento anterior para o atual. */
export function cameraAt(plan: StagePlan, rig: CameraRig, sec: number): CameraState {
  const cam = blendedAt(plan, rig, sec);
  // O close na maçaneta corta rostos de propósito.
  return cam.detail > 0 ? cam : keepCard(clearFaces(cam, rig, sec), plan, rig.screen);
}

/** Um plano da lista; o `zoom_punch` depende do anterior, como ele estava no instante do corte. */
function cueState(plan: StagePlan, rig: CameraRig, cues: Timed<StageShotSpec>[], i: number, sec: number): CameraState {
  let cam = shotState(plan, rig, cues[i], sec);
  if (cues[i].shot === 'zoom_punch' && i) {
    const before = cueState(plan, rig, cues, i - 1, cues[i].start).zoom;
    const floor = Math.min(PUNCH_MAX, Math.max(cam.floor || 0, before * PUNCH_STEP));
    cam = { ...cam, zoom: Math.max(cam.zoom, floor), floor };
  }
  // Por último: caber a ação vale mais que fechar o quadro.
  return holdAction(cam, plan, rig, cues[i], sec);
}

function blendedAt(plan: StagePlan, rig: CameraRig, sec: number): CameraState {
  // Cena que continua a anterior abre já acompanhando o protagonista.
  const opening: Timed<StageShotSpec> = { shot: plan.continuous ? 'follow' : 'wide', start: 0 };
  const cues = plan.shots.length && plan.shots[0].start <= 0.05 ? plan.shots : [opening, ...plan.shots];
  const i = cues.reduce((best, cue, k) => (cue.start <= sec ? k : best), 0);
  const cur = cueState(plan, rig, cues, i, sec);
  const k = i && !cues[i].cut ? easeInOut((sec - cues[i].start) / (BLEND[cues[i].shot] || 0.4)) : 1;
  if (k >= 1) return cur;
  const old = cueState(plan, rig, cues, i - 1, sec);
  // O ator de costas muda de lugar para o plano: só um corte esconde isso.
  if (old.over || cur.over) return cur;
  const mixed = { ...cur };
  for (const key of ['cx', 'cy', 'vx', 'vy', 'zoom', 'shake', 'yaw', 'pitch', 'roll', 'hand', 'sway', 'cz', 'third', 'detail'] as const) mixed[key] = lerp(old[key], cur[key], k);
  mixed.thirdOn = cur.thirdOn ?? old.thirdOn;
  mixed.detailOn = cur.detailOn ?? old.detailOn;
  return mixed;
}

/** Respiração de câmera na mão, em frações de unidade de mundo e radianos: ondas lentas que nunca se repetem juntas. */
export function handheldAt(sec: number, k: number): { x: number; y: number; roll: number } {
  if (!k) return { x: 0, y: 0, roll: 0 };
  const wave = (a: number, b: number, c: number) => 0.55 * Math.sin(sec * a) + 0.3 * Math.sin(sec * b + 1.7) + 0.15 * Math.sin(sec * c + 0.6);
  return { x: 0.045 * k * wave(1.5, 2.7, 5.3), y: 0.035 * k * wave(1.9, 3.3, 6.1), roll: 0.011 * k * wave(1.1, 2.3, 4.1) };
}

/** Transform SVG; `depth` 1 é o plano dos atores e valores menores ficam mais longe e se movem menos. */
export function cameraTransform(cam: CameraState, sec: number, depth = 1): string {
  const z = lerp(1, cam.zoom, depth);
  const amp = cam.shake * 16 * depth;
  const sx = (Math.sin(sec * 41) + Math.sin(sec * 67 + 1.3)) * 0.5 * amp;
  const sy = (Math.sin(sec * 53 + 0.7) + Math.sin(sec * 37)) * 0.5 * amp;
  const cx = lerp(cam.vx, cam.cx, depth);
  const hand = handheldAt(sec, cam.hand);
  const roll = ((cam.roll + hand.roll) * 180) / Math.PI;
  return `translate(${cam.vx + sx + hand.x * 300 * depth} ${lerp(cam.cy, cam.vy, depth) + sy + hand.y * 300 * depth})${roll ? ` rotate(${roll})` : ''} scale(${z}) translate(${-cx} ${-cam.cy})`;
}
