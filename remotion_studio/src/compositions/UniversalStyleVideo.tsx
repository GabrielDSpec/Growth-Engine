import React from 'react';
import { AbsoluteFill, Audio, Sequence, useCurrentFrame, useVideoConfig } from 'remotion';
import { BoardEngine } from '../styles/engines/Board';
import { CharacterEngine } from '../styles/engines/Character';
import { CinemaEngine } from '../styles/engines/Cinema';
import { CollageEngine } from '../styles/engines/Collage';
import { DataEngine } from '../styles/engines/Data';
import { WebGLEngine } from '../styles/engines/WebGL';
import {
  Background, SafeAreaOverlay, SceneTransition, StyleCaptions, getStageLayout, numberFont, sceneBeats, stepFrame, useStyleFonts,
} from '../styles/primitives';
import { resolveStyle } from '../styles/registry';
import type { EngineId, EngineProps, StageLayout, StyleDefinition } from '../styles/types';
import type { SceneItem, VideoProps } from '../types';

const ENGINES: Record<EngineId, React.FC<EngineProps>> = {
  collage: CollageEngine,
  board: BoardEngine,
  character: CharacterEngine,
  data: DataEngine,
  webgl: WebGLEngine,
  cinema: CinemaEngine,
};

const StyledScene: React.FC<{ scene: SceneItem; index: number; duration: number; style: StyleDefinition; layout: StageLayout }> = ({
  scene, index, duration, style, layout,
}) => {
  const raw = useCurrentFrame();
  const { fps } = useVideoConfig();
  // A primeira cena já abre com a manchete entrando: o quadro 0 é o gancho e a capa do Short.
  const now = index === 0 ? raw + Math.round(fps * 0.7) : raw;
  const frame = stepFrame(now, fps, style.motion_fps);
  const Engine = ENGINES[style.engine];
  return (
    <SceneTransition kind={style.transition} frame={raw} fps={fps} W={layout.W} H={layout.H} first={index === 0} color={style.palette.accent}>
      <Engine scene={scene} index={index} style={style} layout={layout} frame={frame} duration={duration} fps={fps} beats={sceneBeats(frame, duration, fps)} />
    </SceneTransition>
  );
};

/** Composição única dos estilos 2D/WebGL: roteiro, áudio, legendas e `styleId` definem o vídeo inteiro. */
export const UniversalStyleVideo: React.FC<VideoProps> = ({ scenes, captions, audioSrc, sfxEvents, styleId, showSafeArea }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const style = resolveStyle(styleId);
  const layout = getStageLayout(height > width);
  const ready = useStyleFonts([...new Set([style.fonts.heading, style.fonts.body, numberFont(style.fonts.heading)])]);

  return (
    <AbsoluteFill style={{ backgroundColor: style.palette.bg, overflow: 'hidden' }}>
      <Background style={style} layout={layout} frame={stepFrame(frame, fps, style.motion_fps)} fps={fps} />
      {ready
        ? (scenes || []).map((scene, index) => {
            const duration = Math.max(1, Math.round(scene.duration_frames || 60));
            return (
              <Sequence key={scene.id || index} from={Math.max(0, Math.round(scene.start_frame || 0))} durationInFrames={duration} name={scene.id}>
                <StyledScene scene={scene} index={index} duration={duration} style={style} layout={layout} />
              </Sequence>
            );
          })
        : null}
      {ready ? <StyleCaptions captions={captions || []} frame={frame} style={style} layout={layout} /> : null}
      {showSafeArea ? <SafeAreaOverlay layout={layout} /> : null}
      {audioSrc ? <Audio src={audioSrc} /> : null}
      {(sfxEvents || []).map((ev) => (
        <Sequence key={ev.id} from={Math.max(0, Math.round(ev.fromFrame))} durationInFrames={Math.max(5, Math.round(ev.durationInFrames || 30))}>
          <Audio src={ev.src} volume={ev.volume ?? 0.25} loop={Boolean(ev.loop)} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
