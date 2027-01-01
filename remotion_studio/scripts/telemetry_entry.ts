import { getStageLayout } from '../src/styles/primitives/layout';
import { heightOf } from '../src/styles/stage/appearance';
import { cameraAt } from '../src/styles/stage/camera';
import { rigFor } from '../src/styles/stage/rig';
import { actorAt, resolveStage, type StageGeo } from '../src/styles/stage/timeline';
import { lensOf, spaceOf } from '../src/styles/stage3d/camera3d';
import type { StageView } from '../src/styles/stage/useStage';
import type { StageSpec } from '../src/types';

const FPS = 30;
const CROWN = 114;
/** Altura da manchete, como em `useStage`, sem medir a fonte. */
const TITLE = { vertical: 150, horizontal: 96 };
/** Deslocamento menor que isto (em alturas de ator) não é passo. */
const STEP_MIN = 0.04;

export interface SceneInput {
  stage: StageSpec;
  duration: number;
  words?: [string, number][];
}

const round = (n: number) => Math.round(n * 1000) / 1000;

function sceneTelemetry({ stage, duration, words = [] }: SceneInput, aspect: string) {
  const layout = getStageLayout(aspect !== '16:9');
  const c = layout.content;
  const spec: StageSpec = { ...stage, actors: stage.actors || [], actions: stage.actions || [], camera: stage.camera || [], fx: stage.fx || [] };
  const free = c.y + TITLE[layout.vertical ? 'vertical' : 'horizontal'] + 18;
  const ground = c.y + c.h - (layout.vertical ? 16 : 26);
  const strip = ground + (layout.vertical ? 44 : 34);
  const wet = spec.actions.some((a) => a.do === 'shower');
  const split = spec.world === 'split_diagram';
  const height = Math.min(layout.vertical ? 640 : 560, (ground - free) * (wet ? 0.68 : 0.9));
  const geo: StageGeo = { x: c.x, w: c.w, ground, actorH: height / Math.max(1, ...spec.actors.map(heightOf)), screen: layout.W };
  const timed = words.map(([word, at]) => ({ word, start: Math.round(at * FPS), end: Math.round(at * FPS) + 6 }));
  const plan = resolveStage(spec, geo, timed as never, duration, FPS, 0);
  const rig = rigFor(plan, { free, strip, ground, split, wet, crown: CROWN, screen: layout.W });
  const fraction = (x: number) => round((x - geo.x) / geo.w);

  const actors = plan.actors.map((actor) => {
    const place = (sec: number) => {
      const st = actorAt(plan.actors, actor, sec);
      return { x: fraction(st.x), z: round(st.z), dir: round(st.dir) };
    };
    const moving = actor.segs.flatMap((seg, i) => {
      if (!seg.travel || seg.length < geo.actorH * STEP_MIN) return [];
      const start = Math.max(0, seg.start);
      const end = Math.min(seg.start + seg.travel, actor.segs[i + 1]?.start ?? duration, duration);
      return end > start ? [{ start: round(start), end: round(end), do: seg.do, target_prop: seg.prop?.spec.id }] : [];
    });
    return { id: actor.spec.id, start: place(0), end: place(duration), moving };
  });

  const view = (sec: number) => ({ cam: cameraAt(plan, rig, sec), sec, plan, split, free, half: (strip - free) / 2 }) as unknown as StageView;
  const space = spaceOf(view(0), layout.W);
  const shots = plan.shots.map((shot, i) => {
    const next = plan.shots[i + 1]?.start ?? duration;
    const sec = Math.min(shot.start + 0.7, Math.max(shot.start, next - 0.02));
    const now = view(sec);
    const lens = lensOf(now, space, layout.W, layout.H);
    const distance = Math.hypot(...lens.position.map((v, k) => v - lens.target[k]));
    return {
      shot: shot.shot, target: shot.target, start: round(shot.start), sec: round(sec), zoom: round(now.cam.zoom),
      fov: round(lens.fov), distance: round(distance), view_height: round(2 * distance * Math.tan((lens.fov * Math.PI) / 360)),
    };
  });
  return { actors, shots };
}

export function telemetry({ aspect = '9:16', scenes }: { aspect?: string; scenes: SceneInput[] }) {
  return { scenes: scenes.map((scene) => sceneTelemetry(scene, aspect)) };
}
