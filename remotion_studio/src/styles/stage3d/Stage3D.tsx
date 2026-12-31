import React, { useLayoutEffect, useMemo } from 'react';
import { useBackdrop } from '../../components/backdropLoader';
import { Backdrop3D } from './worlds/Backdrop3D';
import { useThree } from '@react-three/fiber';
import { ThreeCanvas } from '@remotion/three';
import * as THREE from 'three';
import { usePack } from '../../components/packLoader';
import { usePropModels } from '../../components/propLoader';
import { clamp01 } from '../primitives/timing';
import { REPLACES } from '../stage/props';
import { StageHud, SPLIT_FX } from '../stage/StageHud';
import { actorAt, findActor, fxAt } from '../stage/timeline';
import { useStage } from '../stage/useStage';
import { mouthAt } from '../stage/words';
import { PenContext, type Pen } from '../stage2d/Ink';
import { skinFor } from '../stage2d/skins';
import { DrawOnce } from '../DrawOnce';
import type { EngineProps } from '../types';
import { blockingOf, lensOf, spaceOf, type Lens } from './camera3d';
import { Effects3D } from './Effects3D';
import { LookContext, type Finish, type Look3D, type RigKind } from './kit';
import { finishShader, type Shader } from './materials/finishes';
import { skyTexture } from './materials/pixelAtlas';
import { softSky } from './materials/softAtlas';
import { CONSOLES, retroCompiler } from './materials/retroShader';
import { ACTOR_GAIN, airMood, packMood } from './packs/moods';
import { isPackWorld, packStyleFor } from './packs/recipes';
import { WorldPack3D } from './packs/WorldPack3D';
import { StageProps3D } from './props/StageProps3D';
import { Actor3D } from './rigs/Actor3D';
import { Vfx3DLayer } from './Vfx3DLayer';
import { worldFor } from './worlds/WorldSet3D';
import { CONSOLE_STREETS, STREET_MOODS, WorldStreet3D } from './worlds/WorldStreet3D';
import { VOXEL_MOODS, WorldVoxel3D } from './worlds/WorldVoxel3D';
import { STUDIO_MOODS, WorldStudioAnatomy3D } from './worlds/WorldStudioAnatomy3D';
import type { Mood3D, World3DProps } from './worlds/shared';
import { THEMES } from './worlds/themes';

interface Archetype {
  kind: RigKind;
  finish: Finish;
  figure?: Look3D['figure'];
  /** Pixels da tela por pixel desenhado: a baixa resolução faz parte do estilo de console. */
  down?: number;
  world: React.FC<World3DProps>;
  moods: Record<string, Mood3D>;
  shader?: Shader;
  bodyShader?: Shader;
  /** Cristal de humor sobre a cabeça do protagonista. */
  crystal?: boolean;
}

const themed = (theme: keyof typeof THEMES) => ({ world: worldFor(theme), moods: THEMES[theme].moods });
const SCAN: [string, string, string] = ['#2C7FE0', '#FFC457', '#030A16'];

/** Acabamentos que não têm cor nem luz próprias usam o cenário equivalente do estilo no lugar do pacote. */
const UNPAINTED: Finish[] = ['holo', 'points', 'glass'];
const STAND_IN: Record<string, string> = { nocturnal_alley: 'dark_reveal', retro_bedroom: 'room', dim_corridor: 'dark_reveal' };

/** Corpo, material e cenário por estilo do registro. */
const ARCHETYPES: Record<string, Archetype> = {
  ps1: { kind: 'poly', finish: 'texel', down: 3, world: WorldStreet3D, moods: STREET_MOODS },
  ps2: { kind: 'poly', finish: 'texel', down: 2, world: WorldStreet3D, moods: STREET_MOODS },
  minecraft: { kind: 'voxel', finish: 'texel', world: WorldVoxel3D, moods: VOXEL_MOODS },
  roblox: { kind: 'toy', finish: 'plastic', ...themed('toy') },
  brick_toy: { kind: 'toy', finish: 'plastic', figure: 'brick', ...themed('brick') },
  sims: { kind: 'slim', finish: 'soft', crystal: true, bodyShader: finishShader({ rim: ['#FFF3DC', 0.28] }), ...themed('home') },
  low_poly: { kind: 'facet', finish: 'facet', ...themed('facet') },
  stylized_3d: {
    kind: 'hero', finish: 'stylized', shader: finishShader({ shade: ['#E4DCF4', '#FFFFFF'] }),
    bodyShader: finishShader({ shade: ['#B9B4E4', '#FFF6E8'], rim: ['#CFE6FF', 1.1] }), ...themed('stylized'),
  },
  zach_3d_films: { kind: 'anatomy', finish: 'soft', bodyShader: finishShader({ rim: ['#E4F1FF', 0.5] }), world: WorldStudioAnatomy3D, moods: STUDIO_MOODS },
  claymation: { kind: 'hero', finish: 'clay', figure: 'mitten', shader: finishShader({ clay: true }), bodyShader: finishShader({ clay: true, rim: ['#FFE2C8', 0.22] }), ...themed('clay') },
  glass_product: { kind: 'slim', finish: 'glass', shader: finishShader({ glass: 0.42, rim: ['#FFFFFF', 0.4] }), bodyShader: finishShader({ glass: 0.8, rim: ['#FFFFFF', 0.6] }), ...themed('glass') },
  hologram_hud: { kind: 'slim', finish: 'holo', shader: finishShader({ holo: ['#125A78', 0.5, 0.14] }), bodyShader: finishShader({ holo: ['#5FE6FF', 0.066, 0.55] }), ...themed('holo') },
  lidar_survey: { kind: 'slim', finish: 'points', shader: finishShader({ points: SCAN }), bodyShader: finishShader({ points: SCAN, dense: true }), ...themed('scan') },
};

const Camera: React.FC<{ lens: Lens; W: number; H: number }> = ({ lens, W, H }) => {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  useLayoutEffect(() => {
    camera.fov = lens.fov;
    camera.position.set(...lens.position);
    camera.lookAt(...lens.target);
    camera.rotateZ(lens.roll);
    camera.setViewOffset(W, H, lens.offset[0], lens.offset[1], W, H);
    camera.updateProjectionMatrix();
  });
  return null;
};

const BACKDROP_PITCH = 0.12;

/** Palco 3D: o mesmo roteiro, linha do tempo e poses do palco 2D, com atores, cenário e câmera em profundidade real. */
export const Stage3DEngine: React.FC<EngineProps> = (props) => {
  const { style, layout, frame, words } = props;
  const { W, H, vertical } = layout;
  const { kind, finish, figure, down: scale = 1, world: World, moods, shader, bodyShader, crystal } = ARCHETYPES[style.id] || ARCHETYPES.stylized_3d;
  const view = useStage(props, crystal ? 140 : undefined);
  const { plan, sec, split, half, free, wet, spec, cam } = view;
  const retro = CONSOLES[style.id];
  // Deitado, a imagem do console antigo tem 270 linhas; em pé, 640.
  const down = scale > 2 && !vertical ? scale + 1 : scale;
  const viewH = split ? Math.floor(half) - 8 : H;
  const look: Look3D = useMemo(
    () => ({ kind, finish, figure, bodyShader, shader: retro ? { key: retro.id, apply: retroCompiler(W / down, viewH / down, retro) } : shader }),
    [kind, finish, figure, shader, bodyShader, retro, W, viewH, down]
  );
  const pen: Pen = useMemo(() => ({ skin: { ...skinFor(style), line: '#15121F' }, take: 0, draw: 1 }), [style]);

  const space = spaceOf(view, W);
  // Com cenário pintado ao fundo, a câmera não olha de cima a ponto de só sobrar chão no quadro.
  const lens = lensOf(spec.backdrop && !split ? { ...view, cam: { ...cam, pitch: Math.min(cam.pitch, BACKDROP_PITCH) } } : view, space, W, H);
  const blocking = blockingOf(view, space, lens, W);
  const packed = isPackWorld(plan.world) && !UNPAINTED.includes(finish);
  const pack = usePack(plan.world, packed ? `${plan.world}-${packStyleFor(style.id)}` : null);
  const models = usePropModels([...new Set(plan.props.flatMap((p) => (p.spec.glb ? [p.spec.glb] : [])))].sort());
  const without = useMemo(() => plan.props.flatMap((p) => REPLACES[p.spec.kind] || []), [plan]);
  const set = isPackWorld(plan.world) && !packed ? { ...plan, world: STAND_IN[plan.world] } : plan;
  const air = packed ? packMood(plan.world, style.id) : (set.world === 'street' && CONSOLE_STREETS[style.id]) || airMood(moods[set.world] || moods.studio_paper, set.world, style.id);
  // Com imagem própria, névoa e luz ambiente puxam as cores dela.
  const backdrop = split ? undefined : spec.backdrop;
  const scenery = useBackdrop(backdrop?.image || null, kind === 'voxel' || finish === 'texel');
  const mood = backdrop
    ? {
        ...air,
        sky: backdrop.fog_color ? [backdrop.fog_color, backdrop.fog_color] : air.sky,
        fog: [backdrop.fog_color || air.fog[0], air.fog[1], air.fog[2]] as typeof air.fog,
        ambient: [backdrop.ambient_color || air.ambient[0], air.ambient[1], air.ambient[2]] as typeof air.ambient,
      }
    : air;
  const gain = packed ? ACTOR_GAIN[plan.world] : 1;
  const lit = findActor(plan, plan.fx.find((f) => f.type === 'glowing_handprints')?.anchor) || plan.actors[0];
  const light = space.X(actorAt(plan.actors, lit, sec).x);
  const mouth = mouthAt(words, frame);
  const lead = plan.actors.find((a) => a.spec.role === 'hero') || plan.actors[0];
  // O cristal some antes de encostar na manchete ou nos painéis, quando a câmera fecha no ator.
  const crownY = split ? plan.geo.ground - 126 * lead.u : cam.vy + (plan.geo.ground - 126 * lead.u - cam.cy) * cam.zoom;
  const crystalOpacity = crystal ? clamp01((crownY - free) / 36) : 0;

  const canvas = (side?: 'alpha' | 'gamma') => {
    const active = side && (fxAt(plan, side === 'alpha' ? 'particles_bounce' : 'beam_pierce', sec) || !spec.fx.some((f) => f.type === (side === 'alpha' ? 'particles_bounce' : 'beam_pierce')));
    const xray = plan.world === 'xray_dark' || Boolean(side === 'gamma' && active);
    const w = Math.round(W / down);
    const h = Math.round(viewH / down);
    return (
      <div style={{ width: w, height: h, transform: `scale(${down})`, transformOrigin: '0 0', imageRendering: retro ? 'pixelated' : 'auto' }}>
        <ThreeCanvas flat frameloop="never" width={w} height={h} dpr={1} gl={{ antialias: !retro, preserveDrawingBuffer: true }} camera={{ fov: lens.fov, near: 0.1, far: 90, position: lens.position }}>
          <primitive attach="background" object={(finish === 'texel' ? skyTexture : softSky)(mood.sky)} />
          {retro?.dense ? <fogExp2 attach="fog" args={[mood.fog[0], 1.35 / Math.min(24, mood.fog[2])]} /> : <fog attach="fog" args={mood.fog} />}
          <Camera lens={lens} W={W} H={viewH} />
          <hemisphereLight args={[mood.ambient[0], mood.ambient[1], mood.ambient[2] * gain]} />
          <directionalLight color={mood.sun[0]} intensity={mood.sun[1] * gain} position={[mood.sun[2], mood.sun[3], mood.sun[4]]} />
          <LookContext.Provider value={look}>
            {backdrop
              ? scenery ? <Backdrop3D texture={scenery} floor={backdrop.floor_color || mood.ambient[1]} lens={lens} aspect={W / viewH} /> : null
              : pack
                ? <WorldPack3D look={retro} world={plan.world} pack={pack} styleId={style.id} mood={mood} vertical={vertical} sec={sec} without={without} />
                : <World plan={set} space={space} sec={sec} vertical={vertical} wet={wet} light={light} hazard={plan.fx.some((f) => f.type === 'alert_banner')} />}
            {models && !side ? <StageProps3D plan={plan} space={space} sec={sec} models={models} /> : null}
            {plan.actors.map((actor) => <Actor3D key={actor.spec.id} actor={actor} plan={plan} space={space} sec={sec} style={style} mouth={mouth} xray={xray} place={blocking[actor.spec.id]} crystal={actor === lead ? crystalOpacity : undefined} />)}
            {side ? null : <Vfx3DLayer spec={spec} plan={plan} space={space} sec={sec} width={W / space.ppu} />}
            {side && !active ? null : <Effects3D plan={plan} space={space} sec={sec} side={side} />}
          </LookContext.Provider>
          <DrawOnce />
        </ThreeCanvas>
      </div>
    );
  };

  return (
    <PenContext.Provider value={pen}>
      <div style={{ position: 'absolute', inset: 0, overflow: 'hidden', backgroundColor: mood.sky[0] }}>
        {(packed && !pack && !backdrop) || (backdrop && !scenery) || !models ? null : split
          ? SPLIT_FX.map(({ type, tint }, i) => (
              <div key={type} style={{ position: 'absolute', left: 0, top: free + i * half, width: W, height: viewH, overflow: 'hidden', boxShadow: `0 0 0 5px ${tint}` }}>{canvas(i ? 'gamma' : 'alpha')}</div>
            ))
          : canvas()}
      </div>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
        <StageHud {...props} view={view} back={mood.sky[0]} dark band={Boolean(retro)} />
      </svg>
    </PenContext.Provider>
  );
};
