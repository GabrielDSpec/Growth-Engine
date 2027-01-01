import type { SceneItem, StageActorSpec, StagePropSpec, StageCue, StageFxSpec, StageShotSpec, StageSpec, StageSet3D } from '../../types';
import { clamp01, easeInOut, lerp } from '../primitives/timing';
import type { SceneWord } from '../types';
import { heightOf } from './appearance';
import { quadShape, standOf, type QuadShape } from './quadruped';
import { DISTANCE } from './depth';
import { approachFor, DETAIL_FROM, DETAIL_TO, DOOR_STAND, DOOR_STEP_DEPTH, DOOR_STEP_END, DOOR_STEP_TAIL, DOOR_STEP_X, DOOR_SWING, DOOR_TAIL, handle3D, RECOIL_ACTIONS } from './door';
import { DOOR_CLEAR } from './doorway';
import { ACTOR_HEIGHT, POSITIONS, PROP_ACTIONS } from './contract';

/** Distância mínima entre dois atores, em unidades de mundo. */
export const MIN_CLEARANCE = 0.85;
/** Meia largura do corpo, em unidades do rig: é o que precisa ficar dentro da área visível. */
export const BODY_MARGIN = 16;
const isExit = (to: string | number | undefined) => to === 'off_left' || to === 'off_right' || (typeof to === 'number' && (to < 0 || to > 1));
import { APPROACH_GAP, FLOOR_PROPS, shapeOf, wallMount, type PropShape, type WallMount } from './props';
import { plainWord } from './words';

/** Palco em pixels: o mesmo roteiro é resolvido em qualquer retângulo (tela cheia, painel dividido). */
export interface StageGeo {
  x: number;
  w: number;
  ground: number;
  /** Altura de um ator de escala 1. */
  actorH: number;
  /** Largura da tela: quem sai de cena passa da borda dela, não da área dos atores. */
  screen: number;
  /** Palco desenhado: a profundidade não separa móvel de porta, então o vão é liberado na largura. */
  flat?: boolean;
}

export interface Seg {
  do: string;
  start: number;
  /** Fim da ação; depois dele o ator volta ao repouso (`Infinity` = segura até a próxima). */
  end: number;
  x0: number;
  x1: number;
  /** Profundidade no começo e no fim, em unidades de mundo, e o comprimento do caminho em pixels. */
  z0: number;
  z1: number;
  length: number;
  /** Duração do deslocamento, em segundos. */
  travel: number;
  dir: number;
  target?: string;
  /** Objeto usado pela ação. */
  prop?: PropPlan;
  /** `open_door`: instante em que a mão começa a ir à maçaneta. */
  beat?: number;
  gap: number;
  /** Onde cai o que for arremessado. */
  aim: number;
}

export interface ActorPlan {
  spec: StageActorSpec;
  index: number;
  scale: number;
  /** Pixels por unidade do rig (100 unidades = altura do ator). */
  u: number;
  segs: Seg[];
  /** Medidas do corpo de quatro patas; ausente = bípede. */
  quad?: QuadShape;
  /** Faixa do palco em que o corpo inteiro aparece. */
  bounds?: [number, number];
  /** Raia na caminhada em profundidade, da esquerda para a direita; `anchor` não cede lugar. */
  lane?: { order: number; anchor: boolean; gap: number };
}

export type Timed<T> = T & { start: number };

export interface PropPlan {
  spec: StagePropSpec;
  shape: PropShape;
  /** Centro do objeto, em pixels do palco. */
  x: number;
  /** Parede em que a peça está presa. */
  wall?: WallMount;
}

export interface StagePlan {
  world: string;
  geo: StageGeo;
  duration: number;
  delay: number;
  actors: ActorPlan[];
  props: PropPlan[];
  shots: Timed<StageShotSpec>[];
  fx: Timed<StageFxSpec>[];
  continuous?: boolean;
  /** Cenário em geometria, quando há: é ele que diz onde ficam as paredes. */
  biome?: string;
  /** Lugar por dados (`stage.set_3d` com `shell`). */
  set?: StageSet3D;
  /** Hora do dia do cenário. */
  time?: string;
}

export interface ActorState {
  x: number;
  /** Profundidade em unidades de mundo (0 = linha da frente). */
  z: number;
  dir: number;
  seg: Seg;
  prev: Seg | null;
  /** Segundos desde o início da ação. */
  t: number;
  /** Pixels já percorridos no deslocamento atual e total dele. */
  walked: number;
  distance: number;
  resting: boolean;
}

const MOVES = ['walk_to', 'run_to', 'step_back', 'hug_cling'];
/** Ações que terminam sozinhas. */
const ONE_SHOT: Record<string, number> = { toss_prop: 1.3 };

const POSE_ACTIONS: Record<string, string> = { celebrate: 'celebrate', scared: 'shock', sad: 'look_down', walk: 'walk_to', run: 'run_to' };

/** Palco padrão das cenas sem `stage`: pose, expressão e ícone do roteiro viram uma pequena encenação. */
export function deriveStage(scene: SceneItem, index: number, duration: number): StageSpec {
  const v = scene.visual_elements || {};
  const pose = v.character_pose || (v.metric || v.chart_points?.length || v.map_focus ? 'point' : 'explain');
  const travels = pose === 'walk' || pose === 'run';
  const home = index % 2 ? 'center_right' : 'center_left';
  const actions: StageSpec['actions'] = travels
    ? [{ actor: 'a', do: POSE_ACTIONS[pose], to: 'right', at: 0.2, duration_sec: Math.max(1.5, duration * 0.55) }]
    : [
        ...(index ? [{ actor: 'a', do: 'walk_to', to: home, at: 0, duration_sec: 1 }] : []),
        { actor: 'a', do: POSE_ACTIONS[pose] || pose, at: index ? 1.05 : 0.2 },
      ];
  if (duration > 4.5 && !['explain', 'sit'].includes(pose)) actions.push({ actor: 'a', do: 'explain', at: duration * 0.68 });
  return {
    world: travels ? 'street' : 'studio_paper',
    actors: [{ id: 'a', role: 'hero', start_at: travels ? 'left' : index ? (index % 2 ? 'off_right' : 'off_left') : home, expression: v.expression }],
    actions,
    camera: travels ? [{ shot: 'follow', target: 'a', at: 0 }] : [],
    fx: travels ? [{ type: 'dust', anchor: 'a', at: 0.2 }] : [],
  };
}

function wordTime(cue: StageCue, words: SceneWord[], fps: number, lead: number): number | null {
  if (cue.at_word === undefined || !words.length) return null;
  const hit = typeof cue.at_word === 'number'
    ? words[Math.min(words.length - 1, Math.max(0, Math.round(cue.at_word)))]
    : words.find((w) => plainWord(w.word) === cue.at_word) || words.find((w) => plainWord(w.word).startsWith(String(cue.at_word)));
  return hit ? Math.max(0, (hit.start - lead) / fps) : null;
}

/** Campo e contracampo: cortes secos entre quem fala e quem reage, no fim das frases ou, sem pontuação, entre palavras. */
function reverseShots(shot: Timed<StageShotSpec>, until: number, actors: ActorPlan[], words: SceneWord[], fps: number, lead: number): Timed<StageShotSpec>[] {
  const id = (actor?: ActorPlan) => actor?.spec.id;
  const speaker = shot.target ?? id(actors.find((a) => a.spec.speaking) || actors[0]);
  const listener = shot.actor && shot.actor !== speaker ? shot.actor : id(actors.find((a) => a.spec.id !== speaker));
  const at = (w: SceneWord) => (w.start - lead) / fps;
  const cuts = [shot.start];
  for (;;) {
    const from = cuts[cuts.length - 1];
    const options = words.map((w, i) => ({ t: at(w), phrase: i > 0 && /[.,;:!?…]$/.test(words[i - 1].word) })).filter((o) => o.t >= from + 1.3 && o.t <= until - 0.9);
    const next = options.find((o) => o.phrase && o.t <= from + 3.2) || options.find((o) => o.t >= from + 2);
    if (next) cuts.push(next.t);
    // Pausa longa ou cena muda: o contracampo entra por tempo.
    else if (!options.length && until - from > 4) cuts.push(from + 2.2);
    else break;
  }
  return cuts.map((start, i) => ({ ...shot, shot: 'over_the_shoulder', target: i % 2 ? listener : speaker, actor: i % 2 ? speaker : listener, start, cut: i > 0 || shot.cut }));
}

/** Roteiro que pede 3ª pessoa ou close na maçaneta: os cortes caem nos tempos do gesto de abrir a porta. */
function doorShots(shots: Timed<StageShotSpec>[], actors: ActorPlan[]): Timed<StageShotSpec>[] {
  if (!shots.some((s) => s.shot === 'third_person' || s.shot === 'detail_handle')) return shots;
  const opener = actors.flatMap((a) => a.segs.filter((s) => s.do === 'open_door' && s.prop?.wall && s.beat !== undefined).map((s) => ({ id: a.spec.id, seg: s })))[0];
  // Sem porta sendo aberta não há maçaneta: o detalhe vira close, em vez de mirar no vazio.
  if (!opener) return shots.map((s) => (s.shot === 'detail_handle' ? { ...s, shot: 'closeup', target: actors.some((a) => a.spec.id === s.target) ? s.target : actors[0]?.spec.id } : s));
  const { id, seg } = opener;
  const beat = seg.beat as number;
  const door = seg.prop!.spec.id;
  const kept = shots.filter((s) => s.shot !== 'detail_handle' && s.shot !== 'third_person' && (s.start < seg.start - 0.05 || s.start > beat + 2.5));
  return [
    ...kept,
    { shot: 'third_person', target: id, start: seg.start },
    { shot: 'detail_handle', target: door, start: beat + DETAIL_FROM, cut: true },
    { shot: 'third_person', target: id, start: beat + DETAIL_TO, cut: true },
  ];
}

/** Transforma o roteiro em trechos com tempo e posição; depois disso todo quadro é uma consulta pura. */
export function resolveStage(spec: StageSpec, geo: StageGeo, words: SceneWord[], duration: number, fps: number, lead: number): StagePlan {
  const when = (cue: StageCue) => {
    const t = wordTime(cue, words, fps, lead) ?? cue.at;
    return t === undefined ? null : Math.min(t, Math.max(0, duration - 0.3));
  };
  const place = (value: string | number | undefined, fallback = 0.5) =>
    value === 'off_left' ? -geo.screen * 0.16 : value === 'off_right' ? geo.screen * 1.16 : geo.x + geo.w * (typeof value === 'number' ? value : POSITIONS[value || ''] ?? fallback);

  const ppu = geo.actorH / ACTOR_HEIGHT;
  const room = MIN_CLEARANCE * ppu;
  /** Dentro do palco visível, com o corpo inteiro. */
  const walkable = (x: number, u: number, half = BODY_MARGIN) => Math.min(geo.x + geo.w - half * u, Math.max(geo.x + half * u, x));
  /** Meio comprimento de um quadrúpede, em pixels; bípede não pede folga além da mínima. */
  const longOf = (spec: StageSpec['actors'][number]) => ((quadShape(spec)?.half || 0) * geo.actorH * heightOf(spec)) / 100;
  const marginOf = (a: ActorPlan) => Math.max(BODY_MARGIN, a.quad?.half || 0);
  /** Lugar livre mais próximo do desejado; sem nenhum, fica o desejado e a faixa lateral (`laneAt`) separa os corpos. */
  const clear = (x: number, others: { x: number; half: number }[], u: number, mine = 0, margin = BODY_MARGIN) => {
    // Com um bicho comprido em jogo, conta também a largura do corpo do vizinho.
    const need = (half: number) => (mine || half ? Math.max(room, (mine || 15 * u) + (half || 15 * u)) : room);
    const free = (c: number) => others.every((o) => Math.abs(o.x - c) >= need(o.half) - 1);
    if (free(x)) return x;
    const spots = others.flatMap((o) => [o.x - need(o.half), o.x + need(o.half)]).filter((c) => Math.abs(walkable(c, u, margin) - c) < 1 && free(c));
    return spots.sort((a, b) => Math.abs(a - x) - Math.abs(b - x))[0] ?? x;
  };
  const xs = spec.actors.map((a) => place(a.start_at));
  xs.forEach((x, i) => {
    // Quem começa fora de cena fica fora; os demais nascem dentro do palco e separados.
    if (isExit(spec.actors[i].start_at)) return;
    const u = (geo.actorH * heightOf(spec.actors[i])) / 100;
    const margin = Math.max(BODY_MARGIN, quadShape(spec.actors[i])?.half || 0);
    const others = xs.slice(0, i).map((o, k) => ({ x: o, half: longOf(spec.actors[k]), out: isExit(spec.actors[k].start_at) })).filter((o) => !o.out);
    xs[i] = clear(walkable(x, u, margin), others, u, longOf(spec.actors[i]), margin);
  });
  const actors: ActorPlan[] = spec.actors.map((actor, index) => {
    const scale = heightOf(actor);
    const others = xs.filter((_, i) => i !== index);
    const facing = actor.facing === 'left' ? -1 : actor.facing === 'right' ? 1 : actor.facing === 'front' || !others.length ? 0 : Math.sign(others.reduce((n, x) => n + x, 0) / others.length - xs[index]) || 1;
    const z = actor.start_z ?? 0;
    const rest: Seg = { do: 'idle', start: -1, end: Infinity, x0: xs[index], x1: xs[index], z0: z, z1: z, length: 0, travel: 0, dir: facing, gap: 0, aim: xs[index] };
    return { spec: actor, index, scale, u: (geo.actorH * scale) / 100, segs: [rest], quad: quadShape(actor), bounds: [geo.x, geo.x + geo.w] };
  });

  // Objeto largo não passa da área dos atores; o palco inteiro usa a escala de um ator adulto.
  const biome = spec.set_3d?.biome;
  const mounts = (spec.props || []).map((item) => wallMount(item.kind, spec.world, biome));
  // Com profundidade em cena, o corredor do meio é o caminho: móvel de chão vai para o lado.
  const deep = mounts.some(Boolean) || spec.actions.some((a) => (a.to_z ?? 0) < -1) || spec.actors.some((a) => (a.start_z ?? 0) < -1);
  const props: PropPlan[] = (spec.props || []).map((item, i) => {
    const shape = shapeOf(item);
    const half = (shape.w * ppu) / 2;
    const wall = mounts[i] ?? undefined;
    if (wall?.x !== undefined) return { spec: item, shape, wall, x: geo.screen / 2 + wall.x * ppu };
    let x = Math.min(geo.x + geo.w - half, Math.max(geo.x + half, place(item.x)));
    const middle = geo.x + geo.w / 2;
    // O móvel pode passar da borda da tela; o que não pode é ficar no meio do caminho.
    const clearance = half + 0.3 * ppu;
    if (deep && FLOOR_PROPS.includes(item.kind) && Math.abs(x - middle) < clearance) x = middle + (x < middle ? -clearance : clearance);
    return { spec: item, shape, wall, x };
  });

  // Nada preso à parede fica atrás ou na frente do vão: relógio e espelho vão para o outro lado da porta.
  const door = props.find((p) => p.wall && p.spec.kind === 'door' && p.wall.x === undefined);
  if (door) {
    for (const item of props) {
      if (item === door || !item.wall || item.wall.x !== undefined) continue;
      const reach = (DOOR_CLEAR + item.shape.w / 2) * ppu;
      if (Math.abs(item.x - door.x) < reach) item.x = door.x + (door.x >= geo.screen / 2 ? -reach : reach);
    }
  }

  // No desenho, móvel solto na frente do vão tapa a porta: ele vai para o lado em que couber.
  if (door && geo.flat) {
    const opening = door.shape.w * (DISTANCE / (DISTANCE - door.wall!.z));
    for (const item of props) {
      if (item === door || item.wall) continue;
      const half = (item.shape.w * ppu) / 2;
      const reach = (opening / 2 + 0.35) * ppu + half;
      if (Math.abs(item.x - door.x) >= reach) continue;
      const [near, far] = item.x < door.x ? [door.x - reach, door.x + reach] : [door.x + reach, door.x - reach];
      item.x = [near, far].find((x) => x - half >= geo.x && x + half <= geo.x + geo.w) ?? (door.x >= geo.screen / 2 ? door.x - reach : door.x + reach);
    }
  }

  // O objeto principal nunca nasce atrás de um corpo: vai para o vão livre mais próximo ou, sem vão, para a frente.
  const bodies = xs.map((x, i) => ({ x, half: Math.max(15, actors[i].quad?.half || 0) * actors[i].u, out: isExit(spec.actors[i].start_at) || Boolean(spec.actors[i].hidden) })).filter((b) => !b.out);
  const starred: PropPlan[] = [];
  for (const item of props) {
    if (!item.spec.focus || item.wall) continue;
    const half = (item.shape.w * ppu) / 2;
    const taken = [...bodies, ...starred.map((p) => ({ x: p.x, half: (p.shape.w * ppu) / 2 }))];
    const [low, high] = [geo.x + half, Math.max(geo.x + half, geo.x + geo.w - half)];
    const gap = (x: number) => Math.min(Infinity, ...taken.map((t) => Math.abs(x - t.x) - t.half - half));
    if (gap(item.x) < 0) {
      const spots = [low, high, ...taken.flatMap((t) => [t.x - t.half - half, t.x + t.half + half])].filter((x) => x >= low - 1 && x <= high + 1);
      const free = spots.filter((x) => gap(x) >= -1).sort((a, b) => Math.abs(a - item.x) - Math.abs(b - item.x));
      if (free.length) item.x = free[0];
      else {
        item.x = spots.sort((a, b) => gap(b) - gap(a))[0];
        item.shape = { ...item.shape, z: 0.45 };
        item.spec = { ...item.spec, z: undefined };
      }
    }
    starred.push(item);
  }

  const clock: Record<string, number> = {};
  const timed = spec.actions
    .map((action, order) => {
      const free = clock[action.actor] ?? 0.25;
      const start = when(action) ?? free;
      clock[action.actor] = start + (action.duration_sec || 1.1);
      return { action, start, order };
    })
    .sort((a, b) => a.start - b.start || a.order - b.order);

  for (const [at, { action, start }] of timed.entries()) {
    const me = actors.find((a) => a.spec.id === action.actor);
    if (!me) continue;
    const now = actorAt(actors, me, start);
    // Abraçar sem alvo escolhe o vizinho mais próximo.
    const near = actors.filter((a) => a !== me).sort((a, b) => Math.abs(xOf(actors, a, start) - now.x) - Math.abs(xOf(actors, b, start) - now.x))[0];
    const other = actors.find((a) => a.spec.id === action.target) || (action.do === 'hug_cling' ? near : undefined);
    const prop = other ? undefined : props.find((p) => p.spec.id === action.target_prop);
    const goal = other ? xOf(actors, other, start) : prop ? prop.x : action.target !== undefined ? place(action.target) : null;
    const body = (a: ActorPlan) => Math.max(15, a.quad?.half || 0) * a.u;
    // O focinho vai à frente do corpo: diante de um objeto o bicho para mais longe.
    const snout = me.quad ? Math.max(0, me.quad.half - 10) * me.u : 0;
    // Ao lado do objeto, sem tapá-lo; se do lado de cá não couber o corpo, vai para o outro.
    // A porta é alcançada com o braço estendido; dos demais objetos o ator fica ao lado.
    const beside = !prop ? 0 : snout + (action.do === 'open_door' ? (prop.shape.w * ppu) / 4 + 12 * me.u : (prop.shape.w * ppu) / 2 + (prop.spec.focus ? 34 : 10) * me.u);
    const approach = Boolean(prop) && PROP_ACTIONS.includes(action.do);
    const moves = approach || MOVES.includes(action.do);
    const near0 = goal === null ? 1 : Math.sign(now.x - goal) || (goal > geo.x + geo.w / 2 ? -1 : 1);
    const cramped = prop ? prop.x + near0 * beside < geo.x + body(me) * 0.6 || prop.x + near0 * beside > geo.x + geo.w - body(me) * 0.6 : false;
    const side = cramped ? -near0 : near0;
    const gap = action.do === 'hug_cling' && other ? 7 * me.u + 5 * other.u : other ? body(me) + body(other) : beside;

    let x1 = now.x;
    // Porta na parede: o ator para ao lado da maçaneta, ao alcance do braço.
    const doorway = action.do === 'open_door' && prop?.spec.kind === 'door' && prop.wall ? prop : undefined;
    // A porta com vão leva o ator para dentro, a menos que o roteiro o faça recuar (ou o ocupe) logo depois.
    const next = timed.slice(at + 1).find((item) => item.action.actor === action.actor);
    const full = approachFor(duration, start, DOOR_STEP_TAIL);
    const steps = Boolean(doorway?.spec.portal) && !(next && (RECOIL_ACTIONS.includes(next.action.do) ? next.start < start + full + DOOR_STEP_END + 1 : next.start < start + full + DOOR_STEP_END - 0.05));
    const hold = action.do === 'open_door' && prop ? (steps ? full : approachFor(duration, start, DOOR_TAIL)) : 0;
    // Profundidade: para diante do objeto (na parede, na porta do farol) ou onde o roteiro mandar.
    const front = prop ? Math.min(0, (prop.wall?.z ?? prop.spec.z ?? prop.shape.z) + APPROACH_GAP) : other ? zOf(actors, other, start) : now.z;
    const z1 = doorway ? doorway.wall!.z + DOOR_STAND.gap : moves && action.do !== 'step_back' ? action.to_z ?? (approach || prop || other ? front : now.z) : now.z;
    if (action.do === 'step_back') {
      const away = near ? Math.sign(now.x - xOf(actors, near, start)) || 1 : -(now.dir || 1);
      x1 = action.to === undefined ? now.x + away * 60 * me.u : place(action.to);
    } else if (moves) {
      if (action.to !== undefined) x1 = place(action.to);
      else if (goal !== null) x1 = goal + side * gap;
      else if (action.to_z === undefined) x1 = place(now.x < geo.x + geo.w / 2 ? 'right' : 'left');
    }
    if (doorway) x1 = doorway.x + (handle3D(doorway.shape.w, doorway.shape.h, 0)[0] + DOOR_STAND.dx) * ppu;
    if (moves && !doorway && !isExit(action.to) && !isExit(action.target)) {
      // No fundo a tela enxerga mais: o limite lateral só vale na linha da frente.
      if (z1 > -1) x1 = walkable(x1, me.u, marginOf(me));
      // Não estaciona em cima de ninguém; o abraço é o único encontro de propósito.
      if (action.do !== 'hug_cling') {
        // Também não estaciona na frente do objeto principal, a menos que seja para mexer nele.
        const near1 = actors.filter((a) => a !== me && Math.abs(zOf(actors, a, start + 1) - z1) < 0.6).map((a) => ({ x: xOf(actors, a, start + 1), half: (a.quad?.half || 0) * a.u }))
          .concat(starred.filter((p) => p !== prop).map((p) => ({ x: p.x, half: (p.shape.w * ppu) / 2 })));
        x1 = clear(x1, near1, me.u, (me.quad?.half || 0) * me.u, marginOf(me));
      }
    }
    const distance = Math.hypot(x1 - now.x, (z1 - now.z) * ppu);
    const pace = approach || action.do === 'walk_to' ? 85 : action.do === 'step_back' ? 70 : 170;
    const moving = moves && distance > 1;
    const natural = Math.max(0.35, distance / (pace * me.u * Math.sqrt(1 / me.scale)));
    // Ao chegar ao objeto ainda tem de sobrar tempo para o gesto.
    const travel = !moving ? 0 : hold ? hold : approach ? Math.min(natural, 2.4, Math.max(0.4, duration - start - 0.8)) : action.do === 'hug_cling' ? Math.min(natural, 0.9) : Math.min(action.duration_sec || natural, Math.max(0.4, duration - start));
    const reach = geo.w * 0.36 * (now.x < geo.x + geo.w / 2 ? 1 : -1);
    const aim = action.to !== undefined ? place(action.to) : goal ?? now.x + reach;
    const toward = Math.sign(x1 - now.x) || 1;
    // Sem espaço para recuar, encara a ameaça e faz o gesto no lugar.
    const dir = action.do === 'step_back' ? (moving ? -toward : near ? Math.sign(xOf(actors, near, start) - now.x) || now.dir : now.dir) : action.do === 'hug_cling' ? -side : moving ? toward : action.do === 'toss_prop' ? Math.sign(aim - now.x) || 1 : goal !== null ? Math.sign(goal - now.x) || 1 : now.dir;
    const end = approach ? start + Math.max(action.duration_sec || Infinity, travel + 0.8) : MOVES.includes(action.do) && action.do !== 'hug_cling' ? start + (travel || 0.9) : start + (action.duration_sec || ONE_SHOT[action.do] || Infinity);
    me.segs.push({ do: action.do, start, end, beat: hold ? start + hold : undefined, x0: now.x, x1, z0: now.z, z1, length: distance, travel, dir, target: other?.spec.id, prop, gap: side * gap, aim });
    if (steps) {
      const x2 = doorway!.x + DOOR_STEP_X * ppu;
      const z2 = doorway!.wall!.z - DOOR_STEP_DEPTH;
      me.segs.push({ do: 'step_through', start: start + hold + DOOR_SWING, end: Infinity, beat: start + hold, x0: x1, x1: x2, z0: z1, z1: z2, length: Math.hypot(x2 - x1, (z2 - z1) * ppu), travel: DOOR_STEP_END - DOOR_SWING, dir: Math.sign(x2 - x1) || dir, prop, gap: 0, aim: x2 });
    }
  }

  // Quem vinha junto chega até a soleira, atrás de quem entra.
  const entry = actors.flatMap((a) => a.segs.filter((s) => s.do === 'step_through').map((seg) => ({ a, seg })))[0];
  if (entry) {
    const z = entry.seg.prop!.wall!.z + 0.75;
    const start = entry.seg.start + 0.2;
    for (const mate of actors) {
      if (mate === entry.a || !mate.segs.some((s) => MOVES.includes(s.do)) || mate.segs[mate.segs.length - 1].start > start) continue;
      const now = actorAt(actors, mate, start);
      if (now.z - z < 0.2) continue;
      mate.segs.push({ do: 'walk_to', start, end: start + 1, x0: now.x, x1: now.x, z0: now.z, z1: z, length: (now.z - z) * ppu, travel: 1, dir: now.seg.dir, gap: 0, aim: now.x });
    }
  }

  // Quem anda junto em profundidade ganha raia fixa: lado a lado, sem atravessar o outro.
  // O farol é visto de longe, onde dois corpos encostados viram um só: as raias valem desde o primeiro quadro.
  if (actors.length > 1 && (biome === 'coast_lighthouse' || actors.some((a) => a.segs.some((s) => s.z1 < -1 || s.z0 < -1)))) {
    const user = actors.find((a) => a.segs.some((s) => s.prop));
    [...actors].sort((a, b) => a.segs[0].x0 - b.segs[0].x0 || a.index - b.index)
      .forEach((a, order) => { a.lane = { order, anchor: a === user, gap: LANE_GAP * ppu }; });
  }

  const fx = spec.fx.map((item, i) => ({ ...item, start: when(item) ?? 0.3 + i * 0.5 }));
  const shots = spec.camera.map((item, i) => ({ ...item, start: when(item) ?? (i ? (duration * i) / spec.camera.length : 0) }));
  if (!shots.length) {
    // Direção automática: a câmera reage ao susto, à fuga ou ao abraço.
    const beat = timed.find(({ action }) => ['shock', 'panic', 'hug_cling', 'fall', 'collapse'].includes(action.do));
    if (beat) shots.push({ shot: 'zoom_punch', target: beat.action.actor, shake: 0.3, start: beat.start + 0.1 });
  }
  const staged = doorShots(shots, actors);
  const talk = staged.flatMap((shot, i) => (shot.shot === 'shot_reverse_shot' ? reverseShots(shot, shots.slice(i + 1).find((s) => s.start > shot.start)?.start ?? duration, actors, words, fps, lead) : [shot]));
  const byStart = (a: { start: number }, b: { start: number }) => a.start - b.start;
  return { world: spec.world, geo, duration, continuous: spec.continuous, biome, set: spec.set_3d?.shell ? spec.set_3d : undefined, time: spec.set_3d?.time, delay: spec.caption_delay_sec || 0, actors, props, shots: talk.sort(byStart), fx: fx.sort(byStart) };
}

function travelled(seg: Seg, t: number): number {
  if (!seg.travel) return 1;
  const k = clamp01(t / seg.travel);
  // Quase linear: o passo fica constante e só acelera e freia nas pontas.
  return lerp(k, easeInOut(k), 0.45);
}

function xOf(actors: ActorPlan[], actor: ActorPlan, sec: number, depth = 0): number {
  const seg = segAt(actor, sec).seg;
  const t = sec - seg.start;
  if (seg.do === 'hug_cling' && seg.target && depth < 3) {
    const target = actors.find((a) => a.spec.id === seg.target);
    if (target) return lerp(seg.x0, xOf(actors, target, sec, depth + 1) + seg.gap, travelled(seg, t));
  }
  // Na porta o corpo se centra no vão antes de cruzar o plano da folha.
  return lerp(seg.x0, seg.x1, seg.do === 'step_through' ? easeInOut(clamp01(travelled(seg, t) / 0.24)) : travelled(seg, t));
}

function zOf(actors: ActorPlan[], actor: ActorPlan, sec: number, depth = 0): number {
  const { seg } = segAt(actor, sec);
  if (seg.do === 'hug_cling' && seg.target && depth < 3) {
    const target = actors.find((a) => a.spec.id === seg.target);
    if (target) return lerp(seg.z0, zOf(actors, target, sec, depth + 1), travelled(seg, sec - seg.start));
  }
  return lerp(seg.z0, seg.z1, travelled(seg, sec - seg.start));
}

/** Distância lateral entre raias, em unidades de mundo. */
export const LANE_GAP = 1.1;

/** X de cada raia no instante: o caminho do roteiro, afastado só o bastante para os corpos não se cruzarem. */
function laneX(actors: ActorPlan[], actor: ActorPlan, sec: number): number {
  const row = actors.filter((a) => a.lane).sort((a, b) => a.lane!.order - b.lane!.order);
  const raw = row.map((a) => xOf(actors, a, sec));
  const hugging = (a: ActorPlan, b: ActorPlan) => [[a, b], [b, a]].some(([m, o]) => { const s = segAt(m, sec).seg; return s.do === 'hug_cling' && s.target === o.spec.id; });
  // O abraço é o único encontro de propósito.
  const gap = (i: number, k: number) => (hugging(row[i], row[k]) ? -Infinity : row[i].lane!.gap);
  const x = [...raw];
  const fixed = row.findIndex((a) => a.lane!.anchor);
  const from = Math.max(0, fixed);
  for (let i = from + 1; i < row.length; i += 1) for (let k = from; k < i; k += 1) x[i] = Math.max(x[i], x[k] + gap(k, i));
  for (let i = from - 1; i >= 0; i -= 1) for (let k = from; k > i; k -= 1) x[i] = Math.min(x[i], x[k] - gap(i, k));
  // Sem ninguém preso a um objeto, o grupo abre por igual em volta de onde estava.
  const drift = fixed < 0 ? x.reduce((n, v, i) => n + v - raw[i], 0) / row.length : 0;
  return x[row.indexOf(actor)] - drift;
}

/** Até onde a mão (com o objeto) vai à frente, em unidades do rig, nos gestos de braço estendido. */
export const ARM_REACH: Record<string, number> = { inspect_prop: 46, point: 44, toss_prop: 40 };
/** Meio corpo de quem está na frente do gesto, já com o braço junto ao tronco. */
export const MATE_HALF = 19;

const baseX = (actors: ActorPlan[], actor: ActorPlan, sec: number) => (actor.lane ? laneX(actors, actor, sec) : xOf(actors, actor, sec));

/** Quanto falta para o braço de `doer` não atravessar `mate`, em pixels e no sentido do gesto. */
function shortfall(actors: ActorPlan[], doer: ActorPlan, mate: ActorPlan, sec: number): number {
  if (doer.quad || mate.quad) return 0;
  const theirs = segAt(mate, sec).seg;
  // Abraço é encontro de propósito; quem ainda anda só abre espaço depois de chegar.
  if (theirs.do === 'hug_cling') return 0;
  const arrived = theirs.travel ? easeInOut((sec - theirs.start - theirs.travel) / 0.4) : 1;
  const i = doer.segs.indexOf(segAt(doer, sec).seg);
  const of = (seg: Seg, fade: number) => {
    const reach = ARM_REACH[seg.do];
    if (!reach) return 0;
    const face = seg.prop && seg.travel ? Math.sign(seg.prop.x - seg.x1) || seg.dir : seg.dir;
    const dx = baseX(actors, mate, sec) - baseX(actors, doer, sec);
    if (!face || Math.sign(dx) !== Math.sign(face) || Math.abs(zOf(actors, mate, sec) - zOf(actors, doer, sec)) > 0.6) return 0;
    const up = easeInOut((sec - seg.start) / Math.max(0.6, seg.travel)) * (1 - easeInOut((sec - seg.end) / 0.4));
    return Math.sign(dx) * Math.max(0, reach * doer.u + MATE_HALF * mate.u - Math.abs(dx)) * up * fade;
  };
  const now = of(doer.segs[i], 1);
  // O gesto anterior solta o espaço aos poucos: sem isso o vizinho saltaria no corte de ação.
  const old = i > 0 ? of(doer.segs[i - 1], 1 - easeInOut((sec - doer.segs[i].start) / 0.4)) : 0;
  return (Math.abs(now) >= Math.abs(old) ? now : old) * arrived;
}

/** Afasta o vizinho do braço estendido; o que não couber no palco recua quem faz o gesto. */
function reachShift(actors: ActorPlan[], me: ActorPlan, sec: number): number {
  if (actors.length < 2) return 0;
  const room = (a: ActorPlan, x: number) => (a.bounds ? Math.min(a.bounds[1] - BODY_MARGIN * a.u, Math.max(a.bounds[0] + BODY_MARGIN * a.u, x)) : x);
  /** Quanto o vizinho anda e quanto sobra para o autor recuar. */
  const split = (doer: ActorPlan, mate: ActorPlan) => {
    const need = shortfall(actors, doer, mate, sec);
    if (!need) return [0, 0];
    const from = baseX(actors, mate, sec);
    const moved = room(mate, from + need) - from;
    const mine = baseX(actors, doer, sec);
    return [moved, room(doer, mine - (need - moved)) - mine];
  };
  return actors.reduce((n, other) => (other === me ? n : n + split(other, me)[0] + split(me, other)[1]), 0);
}

function segAt(actor: ActorPlan, sec: number): { seg: Seg; prev: Seg | null } {
  let i = actor.segs.length - 1;
  while (i > 0 && actor.segs[i].start > sec) i -= 1;
  return { seg: actor.segs[i], prev: actor.segs[i - 1] || null };
}

/** Estado completo do ator em um instante. */
export function actorAt(actors: ActorPlan[], actor: ActorPlan, sec: number): ActorState {
  const { seg, prev } = segAt(actor, sec);
  const t = sec - seg.start;
  const turn = easeInOut(t / 0.2);
  const path = xOf(actors, actor, sec);
  const x = (actor.lane ? laneX(actors, actor, sec) : path) + reachShift(actors, actor, sec);
  // Quem chega a um objeto vira para ele, mesmo que tenha dado a volta.
  const facing = seg.prop && seg.travel ? lerp(seg.dir, Math.sign(seg.prop.x - seg.x1) || seg.dir, easeInOut((t - seg.travel) / 0.25)) : seg.dir;
  // Andando em profundidade, o passo conta o caminho inteiro, não só o lado.
  const deep = seg.z0 !== seg.z1;
  return {
    x,
    z: zOf(actors, actor, sec),
    dir: prev ? lerp(prev.dir, facing, turn) : facing,
    seg,
    prev,
    t,
    walked: deep ? seg.length * travelled(seg, t) : Math.abs(path - seg.x0),
    distance: deep ? seg.length : Math.abs(seg.x1 - seg.x0),
    resting: sec >= seg.end,
  };
}

/**
 * Faixa de profundidade do ator, em unidades de mundo: quando dois se aproximam, um passa na frente do outro em vez de
 * atravessá-lo. O de índice menor vai para a frente; a curva garante a distância mínima e não dá saltos.
 */
export function laneAt(plan: StagePlan, actor: ActorPlan, sec: number): number {
  const ppu = plan.geo.actorH / ACTOR_HEIGHT;
  const mine = actorAt(plan.actors, actor, sec);
  const hugs = (seg: Seg, id: string) => seg.do === 'hug_cling' && seg.target === id;
  return plan.actors.reduce((z, other) => {
    if (other === actor) return z;
    const theirs = actorAt(plan.actors, other, sec);
    if (hugs(mine.seg, other.spec.id) || hugs(theirs.seg, actor.spec.id)) return z;
    // A faixa começa a abrir um pouco antes da distância mínima: assim a soma dos dois eixos nunca fica abaixo dela.
    const r = Math.hypot((theirs.x - mine.x) / ppu, theirs.z - mine.z) / (MIN_CLEARANCE * 1.25);
    return r >= 1 ? z : z + (actor.index < other.index ? 0.5 : -0.5) * MIN_CLEARANCE * 1.02 * (1 - r ** 4);
  }, 0);
}

export const findActor = (plan: StagePlan, id?: string) => plan.actors.find((a) => a.spec.id === id);

/** Efeito de um tipo em vigor no instante, com a entrada (0..1) e o valor animado entre os disparos. */
export function fxAt(plan: StagePlan, type: string, sec: number): { cue: Timed<StageFxSpec>; first: number; enter: number; value: number | null; run: number } | null {
  const cues = plan.fx.filter((f) => f.type === type);
  if (!cues.length || sec < cues[0].start) return null;
  const i = cues.reduce((best, cue, k) => (cue.start <= sec ? k : best), 0);
  const cue = cues[i];
  const from = cue.value_from ?? cues[i - 1]?.value_to ?? 0;
  const to = cue.value_to;
  const room = Math.max(0.3, (cues[i + 1]?.start ?? plan.duration - 0.25) - cue.start);
  const span = Math.min(room, type === 'stopwatch' && to !== undefined ? Math.max(0.5, Math.abs(to - from)) : 1.5);
  const run = clamp01((sec - cue.start) / span);
  return {
    cue: { ...cue, label: cue.label || cues.find((c) => c.label)?.label },
    first: cues[0].start,
    enter: clamp01((sec - cues[0].start) / 0.35),
    value: to === undefined ? null : lerp(from, to, type === 'stopwatch' ? run : easeInOut(run)),
    run,
  };
}

/** Ator que o efeito acompanha: o indicado, senão o que brilha (ou o primeiro). */
export function anchorOf(plan: StagePlan, id: string | undefined, prefer: 'source' | 'target'): ActorPlan {
  const source = plan.actors.find((a) => a.spec.glow_color) || plan.actors.find((a) => a.spec.role === 'short') || plan.actors[0];
  return findActor(plan, id) || (prefer === 'source' ? source : plan.actors.find((a) => a !== source) || source);
}

/** Quem levanta poeira agora: quem corre, mais o ator indicado pelo efeito `dust`. */
export function dustyActors(plan: StagePlan, sec: number): Set<ActorPlan> {
  const travelling = (a: ActorPlan) => {
    const st = actorAt(plan.actors, a, sec);
    return st.seg.travel > 0 && st.t < st.seg.travel ? st.seg.do : '';
  };
  const dusty = new Set(plan.actors.filter((a) => ['run_to', 'hug_cling'].includes(travelling(a))));
  const puff = fxAt(plan, 'dust', sec);
  if (puff) {
    const a = anchorOf(plan, puff.cue.anchor, 'source');
    if (travelling(a) || sec - puff.cue.start < 1.4) dusty.add(a);
  }
  return dusty;
}
