import React from 'react';
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { ScreenShaderOverlay, getPosterizedFrame } from '../shaders/ScreenShaderOverlay';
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

export const KineticShorts: React.FC<VideoProps> = ({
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
  const { fps, durationInFrames } = useVideoConfig();
  const isVertical = videoFormat === 'short_9_16' || aspectRatio === '9:16';

  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 2;
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const pal = visualPreset?.palette || {
    bg: '#070B14',
    surface: '#0F172A',
    primary: '#162447',
    accent: '#22D3EE',
    text: '#F8FAFC',
    fog: '#070B14',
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
  const localFrame = activeScene ? Math.max(0, frame - activeScene.start_frame) : frame;

  const punchZoom = spring({
    frame: localFrame,
    fps,
    config: { damping: 12, stiffness: 220, mass: 0.6 },
  });
  const bgScale = interpolate(punchZoom, [0, 1], [1.14, 1.02], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const cutGlitch = safeScenes.reduce((acc, s, idx) => {
    if (idx === 0 || cutGlitchFrames <= 0) return acc;
    const dist = rawFrame - Math.round(s.start_frame || 0);
    if (dist >= 0 && dist < cutGlitchFrames) {
      return Math.max(acc, 1 - dist / cutGlitchFrames);
    }
    return acc;
  }, 0);

  const progressPct = interpolate(rawFrame, [0, Math.max(1, durationInFrames - 1)], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      <AbsoluteFill style={{ transform: `scale(${bgScale})` }}>
        <CinematicMotionLayer
          bgColor={pal.bg}
          primaryColor={pal.primary}
          accentColor={pal.accent}
          mood={activeMood}
          showGrid
        />
      </AbsoluteFill>

      {safeScenes.map((scene, index) => {
        const brollSrc = (scene.broll_tag && brollMap?.[scene.broll_tag]) || brollMap?.default || undefined;
        const mood = resolveSceneMood(scene);
        const layout = resolveLayoutVariant(scene, index);
        const durFrames = Math.max(15, Math.round(scene.duration_frames || 60));

        return (
          <Sequence
            key={scene.id || `kscene-${index}`}
            from={Math.max(0, Math.round(scene.start_frame || 0))}
            durationInFrames={durFrames}
          >
            <SceneTransitionFrame durationFrames={durFrames} mood={mood} posterizeFps={posterizeFps}>
              {brollSrc ? (
                <AbsoluteFill style={{ transform: `scale(${bgScale})` }}>
                  <OffthreadVideo
                    src={brollSrc}
                    muted
                    style={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      filter: 'contrast(1.12) saturate(0.9) brightness(0.6)',
                    }}
                  />
                </AbsoluteFill>
              ) : null}

              <ContrastScrim mood={mood} layoutVariant={layout} />

              <ChapterBanner
                chapterTitle={scene.chapter_title}
                accentColor={pal.accent}
                textColor={pal.text}
                surfaceColor={pal.surface}
                fontFamily={bodyFont}
                isVertical={isVertical}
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
                styleVariant="kinetic"
                uppercase
                posterizeFps={posterizeFps}
              />
            </SceneTransitionFrame>
          </Sequence>
        );
      })}

      {/* Legenda unificada de alto impacto dentro das SAFE_ZONES */}
      <KineticCaptionBar
        captions={captions || []}
        highlightWords={activeScene?.highlight_words}
        accentColor={pal.accent}
        textColor={pal.text}
        surfaceColor="#060A10"
        fontFamily={headingFont}
        isVertical={isVertical}
        posterizeFps={posterizeFps}
        highImpact
      />

      {/* Barra de retenção no topo */}
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 10, background: 'rgba(255,255,255,0.12)', zIndex: 30 }}>
        <div style={{ width: `${progressPct}%`, height: '100%', background: pal.accent }} />
      </div>

      <ScreenShaderOverlay shader={visualPreset?.shader} cutGlitch={cutGlitch} isVertical={isVertical} />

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
