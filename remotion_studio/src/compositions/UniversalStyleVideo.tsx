import React, { useMemo } from 'react';
import { AbsoluteFill, Audio, Sequence, useCurrentFrame, useVideoConfig } from 'remotion';
import { BoardEngine } from '../styles/engines/Board';
import { CharacterEngine } from '../styles/engines/Character';
import { CinemaEngine } from '../styles/engines/Cinema';
import { CollageEngine } from '../styles/engines/Collage';
import { DataEngine } from '../styles/engines/Data';
import { WebGLEngine } from '../styles/engines/WebGL';
import { addIcons } from '../styles/primitives/icons';
import { transitionFor } from '../styles/stage/transition';
import { sceneWords } from '../styles/stage/words';
import { Stage2DEngine } from '../styles/stage2d/Stage2DEngine';
import { Stage3DEngine } from '../styles/stage3d/Stage3D';
import {
  Background, BrollLayer, BrollScene, SafeAreaOverlay, brollFor, SceneTransition, StyleCaptions, getStageLayout, numberFont, sceneBeats, stepFrame, useStyleFonts, type BrollClip, LowFxContext } from '../styles/primitives';
import { resolveStyle } from '../styles/registry';
import type { EngineId, EngineProps, StageLayout, StyleDefinition } from '../styles/types';
import type { CaptionCue, SceneItem, VideoProps } from '../types';

const ENGINES: Record<EngineId, React.FC<EngineProps>> = {
  collage: CollageEngine,
  board: BoardEngine,
  character: CharacterEngine,
  data: DataEngine,
  webgl: WebGLEngine,
  cinema: CinemaEngine,
  stage2d: Stage2DEngine,
  stage3d: Stage3DEngine,
};

/** Motor da cena; estilos de outros motores (vox, whiteboard, hologram_hud) usam um palco só nas cenas que trazem `stage`. */
const engineFor = (scene: SceneItem, style: StyleDefinition): EngineId =>
  style.stage && scene.visual_elements?.stage ? (typeof style.stage === 'string' ? style.stage : 'stage2d') : style.engine;

/** O cenário da cena cobre a tela inteira, sem deixar ver o fundo do estilo. */
function coversScreen(scene: SceneItem, style: StyleDefinition): boolean {
  const engine = engineFor(scene, style);
  const world = scene.visual_elements?.stage?.world;
  return engine === 'stage3d' || (engine === 'stage2d' && (Boolean(scene.visual_elements?.stage?.backdrop) || (Boolean(world) && world !== 'studio_paper')));
}

/** Famílias em que o clipe é fundo vivo atrás dos elementos; nas outras ele ocupa a cena inteira. */
const BACKDROP: EngineId[] = ['cinema', 'collage'];

const StyledScene: React.FC<{ clip: BrollClip | null; scene: SceneItem; captions: CaptionCue[]; index: number; duration: number; style: StyleDefinition; layout: StageLayout; transition: string }> = ({
  clip, scene, captions, index, duration, style, layout, transition,
}) => {
  const raw = useCurrentFrame();
  const { fps } = useVideoConfig();
  // A primeira cena já abre com a manchete entrando: o quadro 0 é o gancho e a capa do Short.
  const lead = index === 0 ? Math.round(fps * 0.7) : 0;
  const frame = stepFrame(raw + lead, fps, style.motion_fps);
  const words = useMemo(() => sceneWords(captions, scene, lead), [captions, scene, lead]);
  const engine = engineFor(scene, style);
  const Engine = ENGINES[engine];
  const props: EngineProps = { scene, index, style, layout, frame, duration, fps, beats: sceneBeats(frame, duration, fps), words, lead };
  const backdrop = clip && !style.full_frame && BACKDROP.includes(engine);
  // A imagem gerada é a própria cena: o movimento usa o quadro real, não o passo do estilo.
  const motion = style.full_frame ? { t: (raw + lead) / Math.max(1, duration + lead), index } : undefined;
  return (
    <SceneTransition kind={transition} frame={raw} fps={fps} W={layout.W} H={layout.H} first={index === 0} color={style.palette.accent}>
      {backdrop ? <BrollLayer clip={clip} style={style} layout={layout} veil={engine === 'cinema' ? 0.1 : 0.4} /> : null}
      {clip && !backdrop ? <BrollScene {...props} clip={clip} motion={motion} /> : backdrop ? <AbsoluteFill><Engine {...props} broll /></AbsoluteFill> : <Engine {...props} />}
    </SceneTransition>
  );
};

const NO_CAPTIONS: CaptionCue[] = [];

/** A cena pediu que a imagem revele a surpresa antes do texto. */
const captionHeld = (scenes: SceneItem[], frame: number, fps: number) =>
  scenes.some((s) => frame >= s.start_frame && frame < s.start_frame + Math.min(s.duration_frames, (s.visual_elements?.stage?.caption_delay_sec || 0) * fps));

/** Composição única dos estilos 2D/WebGL: roteiro, áudio, legendas e `styleId` definem o vídeo inteiro. */
export const UniversalStyleVideo: React.FC<VideoProps> = ({ scenes, captions, audioSrc, sfxEvents, styleId, showSafeArea, brollMap, brollFramesMap, brollMode, lowFx }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const style = resolveStyle(styleId);
  const layout = getStageLayout(height > width);
  const clips = useMemo(() => (scenes || []).map((scene, i) => brollFor(scene, i, { brollMap, brollFramesMap, brollMode })), [scenes, brollMap, brollFramesMap, brollMode]);
  const cues = captions || NO_CAPTIONS;
  useMemo(() => (scenes || []).forEach((scene) => addIcons(scene.visual_elements?.icon_paths)), [scenes]);
  const now = (scenes || []).reduce((best, scene, i) => (scene.start_frame <= frame ? i : best), 0);
  const covers = (i: number) => Boolean(scenes?.[i]) && (clips[i] ? Boolean(style.full_frame) : coversScreen(scenes[i], style));
  // Um cenário que cobre a tela esconde o fundo; desenhar os dois custaria quase um terço do quadro sem placa de vídeo.
  const hidden = covers(now) && (now === 0 || covers(now - 1) || frame - scenes[now].start_frame > fps * 0.35);
  const ready = useStyleFonts([...new Set([style.fonts.heading, style.fonts.body, numberFont(style.fonts.heading)])]);

  return (
    <LowFxContext.Provider value={Boolean(lowFx)}>
    <AbsoluteFill style={{ backgroundColor: style.palette.bg, overflow: 'hidden' }}>
      {hidden && ready ? null : <Background style={style} layout={layout} frame={stepFrame(frame, fps, style.motion_fps)} fps={fps} />}
      {ready
        ? (scenes || []).map((scene, index) => {
            const from = Math.max(0, Math.round(scene.start_frame || 0));
            const next = scenes[index + 1];
            // A pausa entre as falas pertence à cena que termina; sem isso sobraria um lampejo só de fundo.
            const duration = Math.max(1, Math.round(scene.duration_frames || 60), next ? Math.round(next.start_frame) - from : 0);
            // Cenário que cobre a tela entra por cima da cena anterior, que segue viva durante a transição.
            // Corte seco não precisa segurar a cena anterior por baixo.
            const hold = next && transitionFor(style.transition, scene, next) !== 'cut' && (clips[index + 1] || coversScreen(next, style)) ? Math.round(fps * 0.3) : 0;
            return (
              <Sequence key={scene.id || index} from={from} durationInFrames={duration + hold} name={scene.id}>
                <StyledScene clip={clips[index]} scene={scene} captions={cues} index={index} duration={duration} style={style} layout={layout} transition={transitionFor(style.transition, scenes[index - 1], scene)} />
              </Sequence>
            );
          })
        : null}
      {ready && !captionHeld(scenes || [], frame, fps) ? <StyleCaptions captions={cues} frame={frame} style={style} layout={layout} /> : null}
      {showSafeArea ? <SafeAreaOverlay layout={layout} /> : null}
      {audioSrc ? <Audio src={audioSrc} /> : null}
      {(sfxEvents || []).map((ev) => (
        <Sequence key={ev.id} from={Math.max(0, Math.round(ev.fromFrame))} durationInFrames={Math.max(5, Math.round(ev.durationInFrames || 30))}>
          <Audio src={ev.src} volume={ev.volume ?? 0.25} loop={Boolean(ev.loop)} />
        </Sequence>
      ))}
    </AbsoluteFill>
    </LowFxContext.Provider>
  );
};
