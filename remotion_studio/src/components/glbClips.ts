/** Escolhe o clipe por índice ou nome (exato, depois parcial, sem diferenciar maiúsculas); sem correspondência, o primeiro. */
export function pickClip<T extends { name: string }>(clips: readonly T[] | undefined, wanted?: string | number): T | null {
  if (!clips?.length) return null;
  if (typeof wanted === 'number') return clips[Math.trunc(wanted)] ?? clips[0];
  const name = wanted?.trim().toLowerCase();
  if (!name) return clips[0];
  return clips.find((c) => c.name.toLowerCase() === name) ?? clips.find((c) => c.name.toLowerCase().includes(name)) ?? clips[0];
}

/** Nomes de clipe que valem para cada ação do palco, do modelo ou da biblioteca. */
export const ACTION_CLIPS: Record<string, string[]> = {
  idle: ['idle', 'breathing', 'stand'], walk_to: ['walk_to', 'walk', 'walking'], run_to: ['run_to', 'run', 'running', 'sprint'],
  step_back: ['step_back', 'walk_back', 'walking_backwards', 'retreat'], hug_cling: ['hug_cling', 'hug', 'embrace'], panic: ['panic', 'terrified'],
  wave: ['wave', 'waving', 'greet'], point: ['point', 'pointing'], look_down: ['look_down'], shock: ['shock', 'surprised', 'startled'], toss_prop: ['toss_prop', 'toss', 'throw'],
  shower: ['shower', 'showering'], explain: ['explain', 'talk', 'talking', 'gesture'], celebrate: ['celebrate', 'cheer', 'victory', 'jump'], fall: ['fall', 'falling', 'knockdown'],
  answer_phone: ['answer_phone', 'phone', 'phone_call', 'talking_on_phone'], listen_closely: ['listen_closely', 'listen', 'listening'],
  inspect_prop: ['inspect_prop', 'inspect', 'examine', 'investigate'], open_door: ['open_door', 'opening_door'], kneel: ['kneel', 'kneeling'],
  injured_crouch: ['injured_crouch', 'injured', 'hurt', 'wounded'], collapse: ['collapse', 'faint', 'dying', 'passout'],
};

/** Ações que acontecem uma vez e seguram o último quadro. */
const ONCE = ['fall', 'collapse', 'kneel', 'open_door', 'toss_prop', 'shock'];

export interface LibraryClip {
  id: string;
  /** Arquivo dentro de `assets/animations/`. */
  file: string;
  /** Nome ou índice da animação no arquivo. */
  clip?: string;
  /** Ações atendidas; sem a lista, vale o nome. */
  actions?: string[];
  /** `false`: só entra quando um `clip_map` pede pelo id. */
  auto?: boolean;
  loop?: boolean;
}

export type ResolvedClip = { from: 'own'; name: string; loop: boolean } | { from: 'library'; file: string; clip?: string; loop: boolean };

/** `Armature|Walk_01` e `walk loop` valem como `walk`. */
const clipKey = (name: string) => name.split('|').pop()!.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/(_(loop|inplace|in_place|anim|cycle|\d+))+$/, '').replace(/^_+|_+$/g, '');

const serves = (action: string, name: string) => (ACTION_CLIPS[action] || [action]).includes(clipKey(name));

/** Clipe de uma ação: o `clip_map` do ator, um clipe do próprio modelo, um da biblioteca; nulo = movimento procedural. */
export function resolveClip(action: string, own: readonly string[], library: readonly LibraryClip[], clipMap?: Record<string, string>): ResolvedClip | null {
  const loop = !ONCE.includes(action);
  const shared = (c: LibraryClip): ResolvedClip => ({ from: 'library', file: c.file, clip: c.clip, loop: c.loop ?? loop });
  const wanted = clipMap?.[action]?.trim().toLowerCase();
  if (wanted) {
    const listed = library.find((c) => c.id.toLowerCase() === wanted);
    if (listed) return shared(listed);
    const mine = own.find((n) => n.toLowerCase() === wanted) ?? own.find((n) => n.toLowerCase().includes(wanted));
    if (mine) return { from: 'own', name: mine, loop };
  }
  const mine = own.find((n) => serves(action, n));
  if (mine) return { from: 'own', name: mine, loop };
  const found = library.find((c) => c.auto !== false && (c.actions?.length ? c.actions.includes(action) : serves(action, c.clip || c.id)));
  return found ? shared(found) : null;
}

/** Instante dentro do clipe: repete ou segura o fim. */
export const clipTime = (t: number, duration: number, loop: boolean) => (duration <= 0 ? 0 : loop ? Math.max(0, t) % duration : Math.min(Math.max(0, t), duration - 1e-3));

/** Movimento do corpo inteiro de um modelo que não dá para posar osso a osso (100 unidades de altura). */
export function rigidMotion(pose: { hip: readonly number[]; neck: readonly number[]; hipRest: number; nod: number; turn: number }, action: string, t: number) {
  const offset = pose.hip[1] - pose.hipRest;
  const stepping = ['walk_to', 'run_to', 'step_back'].includes(action);
  const pace = action === 'run_to' ? 11 : 8;
  return {
    y: Math.max(0, offset) + (stepping ? Math.abs(Math.sin(t * pace)) * (action === 'run_to' ? 4 : 2.2) : 0),
    // Agachar achata em vez de afundar no chão.
    scaleY: 1 - Math.min(0.5, Math.max(0, -offset) / 70) + Math.sin(t * 2.4) * 0.006,
    lean: Math.atan2(pose.neck[2] - pose.hip[2], pose.neck[1] - pose.hip[1]) + pose.nod * 0.15,
    turn: pose.turn * 0.5 + Math.sin(t * 0.9) * 0.04,
    roll: stepping ? Math.sin(t * pace) * 0.045 : 0,
  };
}
