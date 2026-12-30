import React, { useLayoutEffect, useMemo } from 'react';
import { useThree } from '@react-three/fiber';
import { ThreeCanvas } from '@remotion/three';
import * as THREE from 'three';
import { StageHud, SPLIT_FX } from '../stage/StageHud';
import { actorAt, findActor, fxAt } from '../stage/timeline';
import { useStage } from '../stage/useStage';
import { mouthAt } from '../stage/words';
import { PenContext, type Pen } from '../stage2d/Ink';
import { skinFor } from '../stage2d/skins';
import type { EngineProps } from '../types';
import { lensOf, spaceOf, type Lens } from './camera3d';
import { Effects3D } from './Effects3D';
import { LookContext, type Look3D } from './kit';
import { skyTexture } from './materials/pixelAtlas';
import { retroCompiler } from './materials/retroShader';
import { Actor3D } from './rigs/Actor3D';
import { STREET_MOODS, WorldStreet3D } from './worlds/WorldStreet3D';
import { VOXEL_MOODS, WorldVoxel3D } from './worlds/WorldVoxel3D';

interface Archetype {
  kind: Look3D['kind'];
  /** Pixels da tela por pixel desenhado: a baixa resolução faz parte do estilo de console. */
  down: number;
  world: typeof WorldStreet3D;
  moods: typeof STREET_MOODS;
}

const POLY: Archetype = { kind: 'poly', down: 2, world: WorldStreet3D, moods: STREET_MOODS };
const VOXEL: Archetype = { kind: 'voxel', down: 1, world: WorldVoxel3D, moods: VOXEL_MOODS };
/** Corpo e cenário por `variant` do registro. */
const ARCHETYPES: Record<string, Archetype> = { street: POLY, blocks: VOXEL };

const Camera: React.FC<{ lens: Lens; W: number; H: number }> = ({ lens, W, H }) => {
  const camera = useThree((state) => state.camera) as THREE.PerspectiveCamera;
  useLayoutEffect(() => {
    camera.fov = lens.fov;
    camera.position.set(...lens.position);
    camera.lookAt(...lens.target);
    camera.setViewOffset(W, H, lens.offset[0], lens.offset[1], W, H);
    camera.updateProjectionMatrix();
  });
  return null;
};

/**
 * Desenha a cena uma única vez por quadro, depois que atores, partículas e câmera estão no lugar.
 * O laço contínuo do R3F repetiria o desenho dezenas de vezes por quadro, o que é caro sem placa de vídeo.
 */
const DrawOnce: React.FC = () => {
  const advance = useThree((state) => state.advance);
  // Mudança de tamanho limpa o canvas: assinar `size` refaz o desenho.
  useThree((state) => state.size);
  useLayoutEffect(() => advance(0));
  return null;
};

/** Palco 3D: o mesmo roteiro, linha do tempo e poses do palco 2D, com atores, cenário e câmera em profundidade real. */
export const Stage3DEngine: React.FC<EngineProps> = (props) => {
  const { style, layout, frame, words } = props;
  const { W, H, vertical } = layout;
  const view = useStage(props);
  const { plan, sec, split, half, free, wet, spec } = view;
  const { kind, down, world: World, moods } = ARCHETYPES[style.variant] || POLY;
  const retro = style.edge === 'retro';
  const viewH = split ? Math.floor(half) - 8 : H;
  const look: Look3D = useMemo(() => ({ kind, compile: retro ? retroCompiler(W / down, viewH / down) : undefined }), [kind, retro, W, viewH, down]);
  const pen: Pen = useMemo(() => ({ skin: { ...skinFor(style), line: '#15121F' }, take: 0, draw: 1 }), [style]);

  const space = spaceOf(view, W);
  const lens = lensOf(view, space, W, H);
  const mood = moods[plan.world] || moods.studio_paper;
  const lit = findActor(plan, plan.fx.find((f) => f.type === 'glowing_handprints')?.anchor) || plan.actors[0];
  const light = space.X(actorAt(plan.actors, lit, sec).x);
  const mouth = mouthAt(words, frame);

  const canvas = (side?: 'alpha' | 'gamma') => {
    const active = side && (fxAt(plan, side === 'alpha' ? 'particles_bounce' : 'beam_pierce', sec) || !spec.fx.some((f) => f.type === (side === 'alpha' ? 'particles_bounce' : 'beam_pierce')));
    const xray = plan.world === 'xray_dark' || Boolean(side === 'gamma' && active);
    const w = Math.round(W / down);
    const h = Math.round(viewH / down);
    return (
      <div style={{ width: w, height: h, transform: `scale(${down})`, transformOrigin: '0 0', imageRendering: retro ? 'pixelated' : 'auto' }}>
        <ThreeCanvas flat frameloop="never" width={w} height={h} dpr={1} gl={{ antialias: !retro, preserveDrawingBuffer: true }} camera={{ fov: lens.fov, near: 0.1, far: 90, position: lens.position }}>
          <primitive attach="background" object={skyTexture(mood.sky)} />
          <fog attach="fog" args={mood.fog} />
          <Camera lens={lens} W={W} H={viewH} />
          <hemisphereLight args={mood.ambient} />
          <directionalLight color={mood.sun[0]} intensity={mood.sun[1]} position={[mood.sun[2], mood.sun[3], mood.sun[4]]} />
          <LookContext.Provider value={look}>
            <World plan={plan} space={space} sec={sec} vertical={vertical} wet={wet} light={light} hazard={plan.fx.some((f) => f.type === 'alert_banner')} />
            {plan.actors.map((actor) => <Actor3D key={actor.spec.id} actor={actor} plan={plan} space={space} sec={sec} style={style} mouth={mouth} xray={xray} />)}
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
        {split
          ? SPLIT_FX.map(({ type, tint }, i) => (
              <div key={type} style={{ position: 'absolute', left: 0, top: free + i * half, width: W, height: viewH, overflow: 'hidden', boxShadow: `0 0 0 5px ${tint}` }}>{canvas(i ? 'gamma' : 'alpha')}</div>
            ))
          : canvas()}
      </div>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', inset: 0 }}>
        <StageHud {...props} view={view} back={mood.sky[0]} dark band={retro} />
      </svg>
    </PenContext.Provider>
  );
};
