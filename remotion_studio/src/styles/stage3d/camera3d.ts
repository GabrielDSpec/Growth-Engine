import { clamp01, lerp } from '../primitives/timing';
import { ACTOR_HEIGHT, DISTANCE, handheldAt } from '../stage/camera';
import { handle3D, stepThrough } from '../stage/door';
import { propMotion } from '../stage/propMotion';
import { actorAt, findActor } from '../stage/timeline';
import type { StageView } from '../stage/useStage';
import type { V3 } from './kit';

export { ACTOR_HEIGHT };
const PITCH = 0.15;

/** Conversão entre os pixels do plano comum (o mesmo do 2D) e o mundo 3D. */
export interface Space {
  ppu: number;
  /** Pixel do palco para X do mundo; os atores andam em Z = 0. */
  X: (px: number) => number;
  /** X do mundo no centro da tela: em 16:9 a área dos atores não fica no meio. */
  screenX: number;
}

export function spaceOf(view: StageView, W: number): Space {
  const { geo } = view.plan;
  const middle = geo.x + geo.w / 2;
  const ppu = geo.actorH / ACTOR_HEIGHT;
  return { ppu, X: (px) => (px - middle) / ppu, screenX: (W / 2 - middle) / ppu };
}

export interface Lens {
  position: V3;
  target: V3;
  fov: number;
  /** Inclinação lateral, em radianos. */
  roll: number;
  /** Deslocamento da janela, em pixels: leva o alvo ao ponto da tela livre de painéis, manchete e legenda. */
  offset: [number, number];
}

/** Câmera 3D do quadro. O enquadramento vem de `stage/camera.ts`; aqui o zoom vira aproximação real e o susto vira tremor. */
export function lensOf(view: StageView, space: Space, W: number, H: number): Lens {
  const { cam, sec, plan, split, free, half } = view;
  const { X, ppu } = space;
  const height = split ? half : H;
  const vy = split ? plan.geo.ground - free : cam.vy;
  const x = X(cam.cx);
  const y = split ? 0 : (plan.geo.ground - cam.cy) / ppu;
  // Aproximações orbitam um pouco em volta do ator: é o que mostra que a cena tem profundidade.
  const close = clamp01((cam.zoom - 1) / 0.5);
  const yaw = split ? 0 : cam.yaw + cam.sway * (Math.sin(sec * 0.45) * 0.035 + close * 0.14 * Math.sin(sec * 0.6 + 0.8));
  const pitch = split ? PITCH : cam.pitch;
  const hand = handheldAt(sec, split ? 0 : cam.hand);
  const amp = cam.shake * 0.05;
  const shakeX = (Math.sin(sec * 41) + Math.sin(sec * 67 + 1.3)) * 0.5 * amp;
  const shakeY = (Math.sin(sec * 53 + 0.7) + Math.sin(sec * 37)) * 0.5 * amp;
  const d = DISTANCE / (split ? 1 : cam.zoom);
  const cz = split ? 0 : cam.cz || 0;
  const target: V3 = [x + shakeX + hand.x, y + shakeY + hand.y, cz];
  const flat: Lens = {
    target,
    position: [target[0] + Math.sin(yaw) * Math.cos(pitch) * d, target[1] + Math.sin(pitch) * d, cz + Math.cos(yaw) * Math.cos(pitch) * d],
    roll: split ? 0 : cam.roll + hand.roll,
    fov: (Math.atan(height / (2 * ppu * DISTANCE)) * 360) / Math.PI,
    offset: [W / 2 - (split ? plan.geo.x + plan.geo.w / 2 : cam.vx), height / 2 - vy],
  };
  if (split) return flat;
  return mix(mix(flat, shoulderLens(view, space, hand), cam.third || 0), handleLens(view, space, hand), cam.detail || 0);
}

function mix(a: Lens, b: Lens | null, k: number): Lens {
  if (!b || k <= 0) return a;
  const at = (u: number, v: number) => u + (v - u) * Math.min(1, k);
  const v3 = (u: V3, v: V3): V3 => [at(u[0], v[0]), at(u[1], v[1]), at(u[2], v[2])];
  return { position: v3(a.position, b.position), target: v3(a.target, b.target), fov: at(a.fov, b.fov), roll: at(a.roll, b.roll), offset: [at(a.offset[0], b.offset[0]), at(a.offset[1], b.offset[1])] };
}

type Hand = { x: number; y: number; roll: number };

/** Ponto do mundo na tela, com a mesma conta de `<Camera>`: olhar, inclinação lateral e janela deslocada. */
export function projectPoint(lens: Lens, [px, py, pz]: V3, W: number, H: number): [number, number] {
  const [cx, cy, cz] = lens.position;
  const f: V3 = [lens.target[0] - cx, lens.target[1] - cy, lens.target[2] - cz];
  const d = Math.hypot(...f) || 1;
  const [fx, fy, fz] = [f[0] / d, f[1] / d, f[2] / d];
  const side = Math.hypot(fx, fz) || 1;
  const [rx, rz] = [-fz / side, fx / side];
  const up: V3 = [-rz * fy, rz * fx - rx * fz, rx * fy];
  const [vx, vy, vz] = [px - cx, py - cy, pz - cz];
  const depth = Math.max(0.1, vx * fx + vy * fy + vz * fz);
  const k = H / 2 / Math.tan((lens.fov * Math.PI) / 360) / depth;
  const x = (vx * rx + vz * rz) * k;
  const y = -(vx * up[0] + vy * up[1] + vz * up[2]) * k;
  const cos = Math.cos(lens.roll);
  const sin = Math.sin(lens.roll);
  return [W / 2 + x * cos - y * sin - lens.offset[0], H / 2 + x * sin + y * cos - lens.offset[1]];
}

/** 3ª pessoa: atrás e acima do ombro direito, olhando além do ator, para onde ele vai. */
function shoulderLens(view: StageView, space: Space, hand: Hand): Lens | null {
  const { cam, sec, plan } = view;
  const actor = findActor(plan, cam.thirdOn) || plan.actors[0];
  if (!actor || !cam.third) return null;
  const st = actorAt(plan.actors, actor, sec);
  const x = space.X(st.x);
  const door = plan.props.find((p) => p.spec.kind === 'door');
  const aimX = door ? space.X(door.x) : x;
  const aimZ = door ? door.wall?.z ?? door.shape.z : st.z - 3;
  // Atrás de um bicho a lente desce e chega perto: na altura de gente, o gato ficaria fora do quadro.
  const head = actor.quad ? (actor.quad.headY * actor.u) / space.ppu : 0;
  const low = actor.quad ? Math.min(1, head / 1.5) : 1;
  // Assim que a folha começa a andar, a câmera passa para o outro ombro e encara o vão: senão o ator tapa o
  // cômodo que se abriu. A troca cai dentro do close da maçaneta, então não se vê o salto.
  if (door && propMotion(plan, door, sec).open > 0.02) {
    // Na travessia a lente avança devagar até o vão, em vez de colar em quem entra.
    const entry = actor.segs.find((s) => s.do === 'step_through' && sec >= s.start);
    const enter = stepThrough(plan, sec);
    return { position: [aimX - 0.95 + 0.4 * enter + hand.x, lerp(head + 0.55, 1.85, low) - 0.15 * enter + hand.y, (entry ? entry.z0 : st.z) + lerp(1.7, 2.8, low) - 0.9 * enter], target: [aimX + 0.05, lerp(Math.max(0.3, head), 1.05, low), aimZ - 0.8 - 0.4 * enter], fov: 46, roll: 0, offset: [0, 0] };
  }
  return {
    position: [x + 0.75 * low + hand.x, lerp(head + 0.55, 1.85, low) + hand.y, st.z + lerp(1.7, 2.8, low)],
    target: [x + (aimX - x) * 0.6 * low, lerp(head * 0.85, 1.15, low), st.z + (aimZ - st.z) * 0.8 * low],
    fov: 50, roll: 0, offset: [0, 0],
  };
}

/** Close na maçaneta, a um metro e pouco, do lado da dobradiça: o braço do ator entra no quadro pela direita. */
function handleLens(view: StageView, space: Space, hand: Hand): Lens | null {
  const { cam, sec, plan } = view;
  const door = plan.props.find((p) => p.spec.id === cam.detailOn);
  if (!door || !cam.detail) return null;
  const [hx, hy, hz] = handle3D(door.shape.w, door.shape.h, propMotion(plan, door, sec).open);
  const at: V3 = [space.X(door.x) + hx, hy, (door.wall?.z ?? door.shape.z) + hz];
  return { position: [at[0] - 0.62 + hand.x * 0.3, at[1] + 0.34, at[2] + 0.66], target: [at[0] + 0.02, at[1], at[2]], fov: 34, roll: 0, offset: [0, 0] };
}

/** Lugar e giro de um ator durante um plano que o reposiciona, no lugar dos da encenação. */
export interface Blocking {
  x: number;
  z: number;
  yaw: number;
}

/**
 * Plano sobre o ombro: quem está de costas vem para perto da lente, no canto do quadro, e o outro se vira para ele.
 * É o truque de marcação do cinema: o cenário continua visto de frente e nenhuma parede entra na câmera.
 */
export function blockingOf(view: StageView, space: Space, lens: Lens, W: number): Record<string, Blocking> {
  const { cam, plan, sec } = view;
  const back = findActor(plan, cam.over);
  const seen = findActor(plan, cam.facing);
  if (!back || !seen || view.split) return {};
  const x = (id: typeof back) => space.X(actorAt(plan.actors, id, sec).x);
  // Fica do lado em que já estava; com painel numa lateral, do lado livre dela.
  const side = Math.abs(cam.vx - W / 2) > 40 ? Math.sign(cam.vx - W / 2) * -1 : Math.sign(x(back) - x(seen)) || -1;
  // Em 9:16 o quadro é estreito: a lente recua e o ombro sai mais pela borda, senão a nuca toma meia tela.
  const vertical = W < 1200;
  const near = vertical ? 2.7 : 2.3;
  const edge = ((side < 0 ? cam.vx : W - cam.vx) / (space.ppu * DISTANCE)) * near;
  const [cx, , cz] = lens.position;
  const look = Math.atan2(cx - lens.target[0], cz - lens.target[2]);
  const lateral = side * (edge + (vertical ? 0.05 * back.scale : 0.02));
  return {
    [back.spec.id]: { x: cx - Math.sin(look) * near + Math.cos(look) * lateral, z: cz - Math.cos(look) * near - Math.sin(look) * lateral, yaw: Math.PI - side * 0.42 },
    [seen.spec.id]: { x: x(seen) - side * (edge > 0.7 ? 0.3 : 0.17), z: actorAt(plan.actors, seen, sec).z, yaw: side * 0.36 },
  };
}
