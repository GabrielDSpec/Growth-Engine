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
  SAFE_ZONES,
  SceneTransitionFrame,
  SubLayoutRenderer,
  resolveLayoutVariant,
  resolveSceneMood,
} from '../components/SceneKit';
import type { VideoProps } from '../types';

export const DocMapTimeline: React.FC<VideoProps> = ({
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
  const { durationInFrames } = useVideoConfig();
  const isVertical = videoFormat === 'short_9_16' || aspectRatio === '9:16';

  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 2;

  const pal = visualPreset?.palette || {
    bg: '#08141A',
    surface: '#0E222B',
    primary: '#123442',
    accent: '#F97316',
    text: '#F8FAFC',
    fog: '#091820',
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

  const routeProgress = interpolate(rawFrame, [0, Math.max(1, durationInFrames - 1)], [0, 1], {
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

  const mapPins = [
    { x: 180, y: 540, label: 'SETOR A' },
    { x: 520, y: 380, label: 'PONTO B' },
    { x: 960, y: 460, label: 'ZONA C' },
    { x: 1380, y: 300, label: 'ALVO D' },
    { x: 1700, y: 490, label: 'EXTRAÇÃO' },
  ];
  const safe = isVertical ? SAFE_ZONES.vertical : SAFE_ZONES.horizontal;

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      <CinematicMotionLayer
        bgColor={pal.bg}
        primaryColor={pal.primary}
        accentColor={pal.accent}
        mood={activeMood}
        showGrid={false}
      >
        {/* Mapa tático cartográfico SVG animado com rota progressiva */}
        <AbsoluteFill style={{ opacity: 0.72 }}>
          <svg viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice" style={{ width: '100%', height: '100%' }}>
            <defs>
              <pattern id="doc-grid" width="80" height="80" patternUnits="userSpaceOnUse">
                <path d="M 80 0 L 0 0 0 80" fill="none" stroke={`${pal.accent}22`} strokeWidth="1.2" />
              </pattern>
            </defs>
            <rect width="1920" height="1080" fill="url(#doc-grid)" />
            <path d="M -100 720 Q 420 560 880 680 T 2020 580" fill="none" stroke={`${pal.text}1A`} strokeWidth="2" />
            <path d="M -100 320 Q 560 180 1120 340 T 2020 260" fill="none" stroke={`${pal.text}15`} strokeWidth="2" />
            <path
              d="M 180 540 L 520 380 L 960 460 L 1380 300 L 1700 490"
              fill="none"
              stroke={pal.accent}
              strokeWidth="5"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray="1900"
              strokeDashoffset={Math.round(1900 * (1 - routeProgress))}
            />
            {mapPins.map((pin, idx) => {
              const unlocked = routeProgress >= idx / (mapPins.length - 1) - 0.05;
              const pulse = 14 + Math.sin(rawFrame * 0.16 + idx) * 6;
              return (
                <g key={pin.label} opacity={unlocked ? 1 : 0.25}>
                  {unlocked ? <circle cx={pin.x} cy={pin.y} r={pulse} fill={`${pal.accent}33`} /> : null}
                  <circle cx={pin.x} cy={pin.y} r="8" fill={pal.accent} stroke={pal.bg} strokeWidth="3" />
                  <text x={pin.x + 14} y={pin.y - 12} fill={pal.text} fontSize="18" fontFamily="DM Mono, Consolas, monospace" fontWeight="700">
                    {pin.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </AbsoluteFill>
      </CinematicMotionLayer>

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
            key={scene.id || `dscene-${index}`}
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
                      opacity: layout === 'clean_broll' ? 0.72 : 0.28,
                      filter: 'contrast(1.15) saturate(0.75)',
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
                styleVariant="dossier"
                posterizeFps={posterizeFps}
              />
            </SceneTransitionFrame>
          </Sequence>
        );
      })}

      {/* Mini linha do tempo cronológica acima das legendas */}
      <div
        style={{
          position: 'absolute',
          left: safe.left,
          right: isVertical ? safe.rightLower : safe.right,
          bottom: isVertical ? safe.bottomCaption + 106 : safe.bottomCaption + 86,
          zIndex: 18,
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          pointerEvents: 'none',
        }}
      >
        {safeScenes.map((s, idx) => {
          const isPast = idx <= activeIdx;
          const isNow = idx === activeIdx;
          return (
            <div key={s.id || idx} style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 5, opacity: isPast ? 1 : 0.36 }}>
              <div style={{ height: isNow ? 7 : 4, borderRadius: 999, background: isPast ? pal.accent : 'rgba(255,255,255,0.22)' }} />
              {!isVertical ? (
                <span style={{ fontFamily: bodyFont, fontSize: 13, color: pal.text, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {`${String(idx + 1).padStart(2, '0')} · ${s.headline}`}
                </span>
              ) : null}
            </div>
          );
        })}
      </div>

      <KineticCaptionBar
        captions={captions || []}
        highlightWords={activeScene?.highlight_words}
        accentColor={pal.accent}
        textColor={pal.text}
        surfaceColor="#060A0E"
        fontFamily={headingFont}
        isVertical={isVertical}
        posterizeFps={posterizeFps}
      />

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
