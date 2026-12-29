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

export const DataUiExplainer: React.FC<VideoProps> = ({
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
  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;

  const pal = visualPreset?.palette || {
    bg: '#0D1117',
    surface: '#161D27',
    primary: '#1F2937',
    accent: '#38BDF8',
    text: '#F8FAFC',
    fog: '#0D1117',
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

        return (
          <Sequence
            key={scene.id || `uscene-${index}`}
            from={Math.max(0, Math.round(scene.start_frame || 0))}
            durationInFrames={durFrames}
          >
            <SceneTransitionFrame durationFrames={durFrames} mood={mood} posterizeFps={posterizeFps}>
              {brollSrc ? (
                <AbsoluteFill>
                  <OffthreadVideo
                    src={brollSrc}
                    muted
                    style={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      opacity: layout === 'clean_broll' ? 0.8 : 0.28,
                      filter: 'blur(1px) brightness(0.62)',
                    }}
                  />
                  <ContrastScrim mood={mood} layoutVariant={layout} />
                </AbsoluteFill>
              ) : null}

              <ChapterBanner
                chapterTitle={scene.chapter_title}
                accentColor={pal.accent}
                textColor={pal.text}
                surfaceColor={pal.surface}
                fontFamily={bodyFont}
                isVertical={isVertical}
              />

              {/* Decoração sutil de janela UI nos cantos em vídeos 16:9 */}
              {!isVertical && layout !== 'clean_broll' ? (
                <div
                  style={{
                    position: 'absolute',
                    top: 60,
                    right: 96,
                    display: 'flex',
                    gap: 8,
                    opacity: 0.72,
                    zIndex: 20,
                  }}
                >
                  <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#EF4444' }} />
                  <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#F59E0B' }} />
                  <span style={{ width: 12, height: 12, borderRadius: '50%', background: '#22C55E' }} />
                </div>
              ) : null}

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
                styleVariant="window"
                posterizeFps={posterizeFps}
              />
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
