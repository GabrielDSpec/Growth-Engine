import React from 'react';
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { ScreenShaderOverlay } from '../shaders/ScreenShaderOverlay';
import {
  ChapterBanner,
  CinematicMotionLayer,
  ContrastScrim,
  KineticCaptionBar,
  SceneTransitionFrame,
  SubLayoutRenderer,
  pickSafeColor,
  resolveLayoutVariant,
  resolveSceneMood,
} from '../components/SceneKit';
import type { VideoProps } from '../types';

export const DnaMotion2D: React.FC<VideoProps> = ({
  dnaConfig,
  audioSrc,
  scenes,
  captions,
  brollMap,
  aspectRatio,
  videoFormat,
  visualPreset,
  sfxEvents,
  lowFx,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const isVertical = aspectRatio === '9:16' || videoFormat === 'short_9_16';

  const dnaPalette = dnaConfig?.paleta_cores || {};
  const typography = dnaConfig?.tipografia || {};
  const presetPal = visualPreset?.palette;
  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 0;

  const bgColor = pickSafeColor(presetPal?.bg, pickSafeColor(dnaPalette.fundo, '#0B0F0E'));
  const primaryColor = pickSafeColor(presetPal?.primary, pickSafeColor(dnaPalette.primaria, '#121A17'));
  const secondaryColor = pickSafeColor(presetPal?.surface, pickSafeColor(dnaPalette.secundaria, '#1B2521'));
  const accentColor = pickSafeColor(presetPal?.accent, pickSafeColor(dnaPalette.destaque, '#B7F34D'));
  const textColor = pickSafeColor(presetPal?.text, pickSafeColor(dnaPalette.texto, '#F5F7F6'));
  const isLightTheme = visualPreset?.id === 'vox_editorial_collage';

  const fontFamily =
    visualPreset?.typography?.headingFont ||
    (typeof typography.estilo === 'string' && typography.estilo.trim()) ||
    'Plus Jakarta Sans, Segoe UI, sans-serif';
  const bodyFont = visualPreset?.typography?.bodyFont || 'DM Mono, Consolas, monospace';
  const uppercase = Boolean(typography.caixa_alta);

  const safeScenes = scenes && scenes.length > 0 ? scenes : [];
  const activeIdx = Math.max(
    0,
    safeScenes.findIndex((s) => frame >= s.start_frame && frame < s.start_frame + s.duration_frames)
  );
  const activeScene = safeScenes[activeIdx] || safeScenes[safeScenes.length - 1];
  const activeMood = resolveSceneMood(activeScene);

  const cutGlitch = safeScenes.reduce((acc, s, idx) => {
    if (idx === 0 || cutGlitchFrames <= 0) return acc;
    const dist = frame - Math.round(s.start_frame || 0);
    if (dist >= 0 && dist < cutGlitchFrames) {
      return Math.max(acc, 1 - dist / cutGlitchFrames);
    }
    return acc;
  }, 0);

  const progressPct = interpolate(frame, [0, Math.max(1, durationInFrames - 1)], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const filterCss =
    visualPreset?.shader?.selectiveRed && visualPreset.shader.selectiveRed > 0.4
      ? 'contrast(1.22) saturate(0.35)'
      : 'none';

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, overflow: 'hidden', filter: filterCss }}>
      <CinematicMotionLayer
        bgColor={bgColor}
        primaryColor={primaryColor}
        accentColor={accentColor}
        mood={activeMood}
        isLightTheme={isLightTheme}
      />

      {safeScenes.map((scene, index) => {
        const brollSrc =
          (scene.broll_tag && brollMap?.[scene.broll_tag]) ||
          ((scene.broll_tag || scene.visual_type === 'gameplay' || scene.layout_variant === 'clean_broll') && brollMap?.default) ||
          undefined;
        const mood = resolveSceneMood(scene);
        const layout = resolveLayoutVariant(scene, index);
        const durFrames = Math.max(15, Math.round(scene.duration_frames || 60));

        return (
          <Sequence
            key={scene.id || `scene-${index}`}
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
                      opacity: layout === 'clean_broll' ? 0.84 : 0.48,
                      filter: 'contrast(1.08) saturate(0.95) brightness(0.76)',
                    }}
                  />
                  <ContrastScrim mood={mood} layoutVariant={layout} isLightTheme={isLightTheme} />
                </AbsoluteFill>
              ) : null}

              <ChapterBanner
                chapterTitle={scene.chapter_title}
                accentColor={accentColor}
                textColor={textColor}
                surfaceColor={secondaryColor}
                fontFamily={bodyFont}
                isVertical={isVertical}
                isLightTheme={isLightTheme}
              />

              <SubLayoutRenderer
                scene={scene}
                sceneIndex={index}
                totalScenes={safeScenes.length}
                accentColor={accentColor}
                secondaryColor={secondaryColor}
                textColor={textColor}
                headingFont={fontFamily}
                bodyFont={bodyFont}
                isVertical={isVertical}
                styleVariant={isLightTheme ? 'collage' : 'modern'}
                isLightTheme={isLightTheme}
                uppercase={uppercase}
                posterizeFps={posterizeFps}
              />
            </SceneTransitionFrame>
          </Sequence>
        );
      })}

      <KineticCaptionBar
        captions={captions || []}
        highlightWords={activeScene?.highlight_words}
        accentColor={accentColor}
        textColor={textColor}
        surfaceColor={isLightTheme ? '#FFFBF2' : secondaryColor}
        fontFamily={fontFamily}
        isVertical={isVertical}
        posterizeFps={posterizeFps}
        isLightTheme={isLightTheme}
      />

      {/* Barra de progresso inferior */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          height: 8,
          backgroundColor: isLightTheme ? 'rgba(23,23,23,0.12)' : 'rgba(255,255,255,0.1)',
          zIndex: 20,
        }}
      >
        <div style={{ width: `${progressPct}%`, height: '100%', backgroundColor: accentColor }} />
      </div>

      {lowFx ? null : <ScreenShaderOverlay shader={visualPreset?.shader} cutGlitch={cutGlitch} isVertical={isVertical} />}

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
