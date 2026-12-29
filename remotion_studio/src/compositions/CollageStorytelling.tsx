import React from 'react';
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  useCurrentFrame,
} from 'remotion';
import { ScreenShaderOverlay } from '../shaders/ScreenShaderOverlay';
import {
  ChapterBanner,
  CinematicMotionLayer,
  ContrastScrim,
  KineticCaptionBar,
  SceneTransitionFrame,
  SubLayoutRenderer,
  resolveLayoutVariant,
  resolveSceneMood,
} from '../components/SceneKit';
import type { VideoProps } from '../types';

export const CollageStorytelling: React.FC<VideoProps> = ({
  audioSrc,
  scenes,
  captions,
  brollMap,
  aspectRatio,
  videoFormat,
  visualPreset,
  sfxEvents,
}) => {
  const rawFrame = useCurrentFrame();
  const isVertical = videoFormat === 'short_9_16' || aspectRatio === '9:16';

  // Cadência tátil stop-motion (padrão 12 fps)
  const posterizeFps = visualPreset?.motion?.posterizeFps || 12;

  const pal = visualPreset?.palette || {
    bg: '#F5EFE2',
    surface: '#FFFBF2',
    primary: '#202124',
    accent: '#EAB308',
    text: '#171717',
    fog: '#E6DEC8',
  };
  const headingFont = visualPreset?.typography?.headingFont || 'Plus Jakarta Sans, Segoe UI, sans-serif';
  const bodyFont = visualPreset?.typography?.bodyFont || 'DM Mono, Consolas, monospace';

  const safeScenes = scenes && scenes.length > 0 ? scenes : [];
  const activeIdx = Math.max(
    0,
    safeScenes.findIndex((s) => rawFrame >= s.start_frame && rawFrame < s.start_frame + s.duration_frames)
  );
  const activeScene = safeScenes[activeIdx] || safeScenes[safeScenes.length - 1];
  const activeMood = resolveSceneMood(activeScene);

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      <CinematicMotionLayer
        bgColor={pal.bg}
        primaryColor={pal.primary}
        accentColor={pal.accent}
        mood={activeMood}
        isLightTheme
        showGrid
      />

      {safeScenes.map((scene, index) => {
        const brollSrc =
          (scene.broll_tag && brollMap?.[scene.broll_tag]) ||
          (scene.visual_type === 'gameplay' && brollMap?.default) ||
          undefined;
        const mood = resolveSceneMood(scene);
        const layout = resolveLayoutVariant(scene, index);
        const durFrames = Math.max(15, Math.round(scene.duration_frames || 60));
        const tiltDeg = index % 2 === 0 ? -0.9 : 0.9;

        return (
          <Sequence
            key={scene.id || `cscene-${index}`}
            from={Math.max(0, Math.round(scene.start_frame || 0))}
            durationInFrames={durFrames}
          >
            <SceneTransitionFrame
              durationFrames={durFrames}
              mood={mood}
              posterizeFps={posterizeFps}
            >
              <AbsoluteFill style={{ transform: `rotate(${layout === 'clean_broll' ? 0 : tiltDeg}deg)` }}>
              {brollSrc ? (
                <AbsoluteFill>
                  <OffthreadVideo
                    src={brollSrc}
                    muted
                    style={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      opacity: layout === 'clean_broll' ? 0.78 : 0.28,
                    }}
                  />
                  <ContrastScrim mood={mood} layoutVariant={layout} isLightTheme />
                </AbsoluteFill>
              ) : null}

              <ChapterBanner
                chapterTitle={scene.chapter_title}
                accentColor={pal.accent}
                textColor={pal.text}
                surfaceColor={pal.surface}
                fontFamily={bodyFont}
                isVertical={isVertical}
                isLightTheme
              />

              <SubLayoutRenderer
                scene={scene}
                sceneIndex={index}
                totalScenes={safeScenes.length}
                accentColor={pal.accent}
                secondaryColor={pal.surface}
                textColor={pal.text}
                headingFont={headingFont}
                bodyFont={bodyFont}
                isVertical={isVertical}
                styleVariant="collage"
                isLightTheme
                posterizeFps={posterizeFps}
              />
              </AbsoluteFill>
            </SceneTransitionFrame>
          </Sequence>
        );
      })}

      <KineticCaptionBar
        captions={captions || []}
        highlightWords={activeScene?.highlight_words}
        accentColor={pal.accent}
        textColor={pal.text}
        surfaceColor={pal.surface}
        fontFamily={headingFont}
        isVertical={isVertical}
        posterizeFps={posterizeFps}
        isLightTheme
      />

      <ScreenShaderOverlay shader={visualPreset?.shader} isVertical={isVertical} />

      {audioSrc ? <Audio src={audioSrc} /> : null}
      {(sfxEvents || []).map((ev, idx) =>
        ev.src ? (
          <Sequence
            key={ev.id || `sfx-${idx}`}
            from={Math.max(0, Math.round(ev.fromFrame || 0))}
            durationInFrames={Math.max(5, Math.round(ev.durationInFrames || 30))}
          >
            <Audio src={ev.src} volume={ev.volume ?? 0.25} loop={Boolean(ev.loop)} />
          </Sequence>
        ) : null
      )}
    </AbsoluteFill>
  );
};
