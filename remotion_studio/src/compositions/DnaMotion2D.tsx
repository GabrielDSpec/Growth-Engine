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
import type { CaptionCue, ChartItem, SceneItem, VideoProps } from '../types';

function pickColor(value: string | undefined, fallback: string): string {
  if (!value || typeof value !== 'string') return fallback;
  const trimmed = value.trim();
  return /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(trimmed)
    ? trimmed
    : fallback;
}

const KineticCaptionBar: React.FC<{
  captions: CaptionCue[];
  accentColor: string;
  textColor: string;
  surfaceColor: string;
  fontFamily: string;
  isVertical: boolean;
  posterizeFps?: number;
}> = ({ captions, accentColor, textColor, surfaceColor, fontFamily, isVertical, posterizeFps }) => {
  const rawFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const activeCue = captions.find(
    (cue) => rawFrame >= cue.start_frame && rawFrame <= cue.end_frame
  );
  if (!activeCue) return null;

  const localFrame = Math.max(0, frame - activeCue.start_frame);
  const entrance = spring({
    frame: localFrame,
    fps,
    config: { damping: 16, stiffness: 200, mass: 0.7 },
  });
  const translateY = interpolate(entrance, [0, 1], [18, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const opacity = interpolate(entrance, [0, 1], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const words = activeCue.words && activeCue.words.length > 0 ? activeCue.words : null;

  return (
    <div
      style={{
        position: 'absolute',
        left: isVertical ? 56 : 120,
        right: isVertical ? 56 : 120,
        bottom: isVertical ? 140 : 68,
        display: 'flex',
        justifyContent: 'center',
        pointerEvents: 'none',
        opacity,
        transform: `translateY(${translateY}px)`,
        zIndex: 25,
      }}
    >
      <div
        style={{
          background: `${surfaceColor}E6`,
          border: `1.5px solid ${accentColor}88`,
          borderRadius: 18,
          padding: isVertical ? '18px 26px' : '16px 32px',
          maxWidth: '100%',
          textAlign: 'center',
          fontFamily,
          fontSize: isVertical ? 42 : 38,
          fontWeight: 800,
          lineHeight: 1.28,
          color: textColor,
          boxShadow: '0 14px 40px rgba(0,0,0,0.42)',
        }}
      >
        {words
          ? words.map((item, idx) => {
              const isSpoken = rawFrame >= item.start_frame && rawFrame <= item.end_frame;
              const hasPassed = rawFrame > item.end_frame;
              return (
                <span
                  key={`${item.word}-${idx}`}
                  style={{
                    color: isSpoken ? accentColor : hasPassed ? textColor : `${textColor}CC`,
                    display: 'inline-block',
                    marginRight: 10,
                    transform: isSpoken ? 'scale(1.07)' : 'scale(1)',
                  }}
                >
                  {item.word}
                </span>
              );
            })
          : activeCue.text}
      </div>
    </div>
  );
};

const Scene2DCard: React.FC<{
  scene: SceneItem;
  sceneIndex: number;
  totalScenes: number;
  brollSrc?: string;
  accentColor: string;
  secondaryColor: string;
  textColor: string;
  fontFamily: string;
  uppercase: boolean;
  isVertical: boolean;
  posterizeFps?: number;
  isLightTheme?: boolean;
}> = ({
  scene,
  sceneIndex,
  totalScenes,
  brollSrc,
  accentColor,
  secondaryColor,
  textColor,
  fontFamily,
  uppercase,
  isVertical,
  posterizeFps,
  isLightTheme = false,
}) => {
  const rawFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const enter = spring({
    frame,
    fps,
    config: { damping: 14, stiffness: 150, mass: 0.8 },
  });
  const exitFrames = 8;
  const fadeOut = interpolate(
    rawFrame,
    [Math.max(0, scene.duration_frames - exitFrames), scene.duration_frames],
    [1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );
  const scale = interpolate(enter, [0, 1], [0.92, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const slideY = interpolate(enter, [0, 1], [36, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const chartData: ChartItem[] = Array.isArray(scene.chart_data) ? scene.chart_data : [];
  const maxVal = Math.max(
    1,
    ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0)))
  );

  return (
    <AbsoluteFill style={{ opacity: fadeOut }}>
      {brollSrc ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={brollSrc}
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              opacity: 0.52,
              filter: 'contrast(1.08) saturate(0.95) brightness(0.76)',
            }}
          />
          <AbsoluteFill
            style={{
              background:
                'linear-gradient(180deg, rgba(8,12,11,0.72) 0%, rgba(8,12,11,0.58) 55%, rgba(8,12,11,0.88) 100%)',
            }}
          />
        </AbsoluteFill>
      ) : null}

      <AbsoluteFill
        style={{
          padding: isVertical ? '180px 68px 340px' : '130px 130px 210px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          gap: 28,
          fontFamily,
          transform: `translateY(${slideY}px) scale(${scale})`,
        }}
      >
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            alignSelf: 'flex-start',
            gap: 10,
            padding: '8px 18px',
            borderRadius: isLightTheme ? 6 : 999,
            background: isLightTheme ? accentColor : `${accentColor}22`,
            border: `2px solid ${isLightTheme ? '#171717' : accentColor}`,
            color: isLightTheme ? '#171717' : accentColor,
            fontSize: isVertical ? 24 : 20,
            fontWeight: 800,
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
            boxShadow: isLightTheme ? '4px 4px 0 #171717' : 'none',
          }}
        >
          <span>{`CENA ${sceneIndex + 1}/${totalScenes}`}</span>
          <span>·</span>
          <span>{scene.visual_type || 'destaque'}</span>
        </div>

        <h1
          style={{
            margin: 0,
            fontSize: isVertical ? 76 : 74,
            fontWeight: 800,
            lineHeight: 1.08,
            color: textColor,
            textTransform: uppercase ? 'uppercase' : 'none',
            textShadow: isLightTheme ? 'none' : '0 10px 32px rgba(0,0,0,0.45)',
            maxWidth: isVertical ? '100%' : '86%',
          }}
        >
          {scene.headline}
        </h1>

        {scene.subheadline ? (
          <p
            style={{
              margin: 0,
              fontSize: isVertical ? 36 : 32,
              fontWeight: 500,
              lineHeight: 1.35,
              color: isLightTheme ? '#333333' : `${textColor}D8`,
              maxWidth: isVertical ? '100%' : '76%',
            }}
          >
            {scene.subheadline}
          </p>
        ) : null}

        {chartData.length > 0 ? (
          <div
            style={{
              marginTop: 12,
              background: isLightTheme ? '#FFFBF2' : `${secondaryColor}E6`,
              border: isLightTheme ? '2.5px solid #171717' : `1.5px solid ${accentColor}40`,
              borderRadius: isLightTheme ? 10 : 24,
              padding: isVertical ? '28px 30px' : '28px 36px',
              display: 'flex',
              flexDirection: 'column',
              gap: 20,
              boxShadow: isLightTheme ? '8px 8px 0 rgba(23,23,23,0.9)' : '0 20px 48px rgba(0,0,0,0.38)',
            }}
          >
            {chartData.slice(0, 5).map((item, idx) => {
              const barSpring = spring({
                frame: Math.max(0, frame - 6 - idx * 5),
                fps,
                config: { damping: 15, stiffness: 120 },
              });
              const pct = Math.min(100, Math.max(4, (Number(item.value || 0) / maxVal) * 100));
              const animatedPct = interpolate(barSpring, [0, 1], [0, pct], {
                extrapolateLeft: 'clamp',
                extrapolateRight: 'clamp',
              });
              const barColor = pickColor(item.color, accentColor);

              return (
                <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontSize: isVertical ? 28 : 24,
                      fontWeight: 700,
                      color: textColor,
                    }}
                  >
                    <span>{item.label}</span>
                    <span style={{ color: isLightTheme ? '#171717' : barColor }}>
                      {`${item.value}${item.unit ? ` ${item.unit}` : ''}`}
                    </span>
                  </div>
                  <div
                    style={{
                      height: isVertical ? 22 : 18,
                      borderRadius: isLightTheme ? 4 : 999,
                      background: isLightTheme ? 'rgba(23,23,23,0.12)' : 'rgba(255,255,255,0.1)',
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        width: `${animatedPct}%`,
                        height: '100%',
                        borderRadius: isLightTheme ? 4 : 999,
                        background: `linear-gradient(90deg, ${barColor}CC, ${barColor})`,
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const DnaMotion2D: React.FC<VideoProps> = ({
  title,
  channelName,
  dnaConfig,
  audioSrc,
  scenes,
  captions,
  brollMap,
  aspectRatio,
  videoFormat,
  visualPreset,
  sfxEvents,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const isVertical = aspectRatio === '9:16' || videoFormat === 'short_9_16';

  const dnaPalette = dnaConfig?.paleta_cores || {};
  const typography = dnaConfig?.tipografia || {};
  const presetPal = visualPreset?.palette;
  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 0;

  const bgColor = pickColor(presetPal?.bg, pickColor(dnaPalette.fundo, '#0B0F0E'));
  const primaryColor = pickColor(presetPal?.primary, pickColor(dnaPalette.primaria, '#121A17'));
  const secondaryColor = pickColor(presetPal?.surface, pickColor(dnaPalette.secundaria, '#1B2521'));
  const accentColor = pickColor(presetPal?.accent, pickColor(dnaPalette.destaque, '#B7F34D'));
  const textColor = pickColor(presetPal?.text, pickColor(dnaPalette.texto, '#F5F7F6'));
  const isLightTheme = visualPreset?.id === 'vox_editorial_collage';

  const fontFamily =
    visualPreset?.typography?.headingFont ||
    (typeof typography.estilo === 'string' && typography.estilo.trim()) ||
    'Plus Jakarta Sans, Segoe UI, sans-serif';
  const uppercase = Boolean(typography.caixa_alta);

  // Calcula pulso de glitch nos cortes entre cenas
  const cutGlitch = (scenes || []).reduce((acc, s, idx) => {
    if (idx === 0 || cutGlitchFrames <= 0) return acc;
    const dist = frame - Math.round(s.start_frame || 0);
    if (dist >= 0 && dist < cutGlitchFrames) {
      return Math.max(acc, 1 - dist / cutGlitchFrames);
    }
    return acc;
  }, 0);

  const glowOffset = interpolate(frame, [0, Math.max(1, durationInFrames)], [-80, 80], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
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
      {/* Fundo dinâmico com gradiente e grade sutil */}
      <AbsoluteFill
        style={{
          background: isLightTheme
            ? `linear-gradient(135deg, ${bgColor} 0%, #EFE6D2 100%)`
            : `radial-gradient(circle at ${50 + glowOffset * 0.12}% 25%, ${accentColor}2A 0%, ${primaryColor} 45%, ${bgColor} 100%)`,
        }}
      />
      <AbsoluteFill
        style={{
          backgroundImage: isLightTheme
            ? 'linear-gradient(rgba(23,23,23,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(23,23,23,0.06) 1px, transparent 1px)'
            : 'linear-gradient(rgba(255,255,255,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.035) 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          transform: `translateY(${interpolate(frame, [0, Math.max(1, durationInFrames)], [0, -32], {
            extrapolateLeft: 'clamp',
            extrapolateRight: 'clamp',
          })}px)`,
        }}
      />

      {/* Cabeçalho discreto do canal */}
      <div
        style={{
          position: 'absolute',
          top: isVertical ? 54 : 36,
          left: isVertical ? 56 : 72,
          right: isVertical ? 56 : 72,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontFamily,
          color: isLightTheme ? '#171717' : `${textColor}CC`,
          fontSize: isVertical ? 24 : 20,
          fontWeight: 700,
          zIndex: 10,
        }}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
          <span
            style={{
              width: 12,
              height: 12,
              borderRadius: '50%',
              backgroundColor: accentColor,
              display: 'inline-block',
            }}
          />
          {channelName || 'Growth Engine'}
        </span>
        <span style={{ opacity: 0.72 }}>{title}</span>
      </div>

      {/* Cenas sequenciais */}
      {(scenes || []).map((scene, index) => {
        const brollSrc =
          (scene.broll_tag && brollMap?.[scene.broll_tag]) ||
          ((scene.broll_tag || scene.visual_type === 'gameplay') && brollMap?.default) ||
          undefined;
        return (
          <Sequence
            key={scene.id || `scene-${index}`}
            from={Math.max(0, Math.round(scene.start_frame || 0))}
            durationInFrames={Math.max(15, Math.round(scene.duration_frames || 60))}
          >
            <Scene2DCard
              scene={scene}
              sceneIndex={index}
              totalScenes={scenes.length}
              brollSrc={brollSrc}
              accentColor={accentColor}
              secondaryColor={secondaryColor}
              textColor={textColor}
              fontFamily={fontFamily}
              uppercase={uppercase}
              isVertical={isVertical}
              posterizeFps={posterizeFps}
              isLightTheme={isLightTheme}
            />
          </Sequence>
        );
      })}

      {/* Legendas cinéticas sincronizadas */}
      <KineticCaptionBar
        captions={captions || []}
        accentColor={accentColor}
        textColor={textColor}
        surfaceColor={isLightTheme ? '#FFFBF2' : secondaryColor}
        fontFamily={fontFamily}
        isVertical={isVertical}
        posterizeFps={posterizeFps}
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
        <div
          style={{
            width: `${progressPct}%`,
            height: '100%',
            backgroundColor: accentColor,
          }}
        />
      </div>

      {/* Overlay determinístico de shader 2D */}
      <ScreenShaderOverlay
        shader={visualPreset?.shader}
        cutGlitch={cutGlitch}
        isVertical={isVertical}
      />

      {/* Narração principal */}
      {audioSrc ? <Audio src={audioSrc} /> : null}

      {/* Eventos SFX sincronizados */}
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
