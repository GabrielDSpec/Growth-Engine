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
import type { ChartItem, SceneItem, VideoProps } from '../types';

export const CollageStorytelling: React.FC<VideoProps> = ({
  title,
  channelName,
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
  const { fps } = useVideoConfig();
  const isVertical = videoFormat === 'short_9_16' || aspectRatio === '9:16';

  // Cadência tátil stop-motion (padrão 12 fps se o preset não especificar)
  const posterizeFps = visualPreset?.motion?.posterizeFps || 12;
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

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
  const scene: SceneItem | undefined = safeScenes[activeIdx] || safeScenes[safeScenes.length - 1];
  const localFrame = scene ? Math.max(0, frame - scene.start_frame) : frame;

  const pop = spring({
    frame: localFrame,
    fps,
    config: { damping: 14, stiffness: 170 },
  });
  const highlightSweep = interpolate(localFrame, [4, 20], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const tiltDeg = activeIdx % 2 === 0 ? -1.4 : 1.4;

  const brollSrc =
    (scene?.broll_tag && brollMap?.[scene.broll_tag]) ||
    (scene?.visual_type === 'gameplay' && brollMap?.default) ||
    undefined;

  const chartData: ChartItem[] = Array.isArray(scene?.chart_data) ? scene.chart_data : [];
  const maxVal = Math.max(1, ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0))));
  const activeCue = (captions || []).find((c) => rawFrame >= c.start_frame && rawFrame <= c.end_frame);

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      {/* Textura de papel + grade editorial sutil */}
      <AbsoluteFill
        style={{
          backgroundImage:
            'linear-gradient(rgba(23,23,23,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(23,23,23,0.06) 1px, transparent 1px)',
          backgroundSize: '48px 48px',
        }}
      />

      {brollSrc ? (
        <AbsoluteFill style={{ padding: isVertical ? '160px 60px' : '90px 100px' }}>
          <div
            style={{
              width: '100%',
              height: '100%',
              border: '4px solid #171717',
              boxShadow: '12px 12px 0 rgba(23,23,23,0.85)',
              transform: 'rotate(1.2deg)',
              overflow: 'hidden',
              opacity: 0.32,
            }}
          >
            <OffthreadVideo src={brollSrc} muted style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
          </div>
        </AbsoluteFill>
      ) : null}

      {/* Etiqueta editorial superior */}
      <div
        style={{
          position: 'absolute',
          top: isVertical ? 96 : 48,
          left: isVertical ? 48 : 80,
          right: isVertical ? 48 : 80,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontFamily: bodyFont,
          zIndex: 15,
        }}
      >
        <span
          style={{
            background: '#171717',
            color: pal.surface,
            padding: '8px 16px',
            fontSize: isVertical ? 22 : 18,
            fontWeight: 700,
            transform: 'rotate(-1deg)',
          }}
        >
          {(channelName || 'EDITORIAL').toUpperCase()}
        </span>
        <span style={{ color: pal.text, fontWeight: 700, fontSize: isVertical ? 20 : 18 }}>{title}</span>
      </div>

      {/* Cartão recorte de papel rasgado com marca-texto animado */}
      <AbsoluteFill
        style={{
          padding: isVertical ? '210px 56px 320px' : '120px 130px 200px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          zIndex: 18,
        }}
      >
        <div
          style={{
            position: 'relative',
            background: pal.surface,
            border: '3px solid #171717',
            padding: isVertical ? '38px 32px' : '42px 48px',
            boxShadow: '14px 14px 0 rgba(23,23,23,0.92)',
            transform: `rotate(${tiltDeg}deg) scale(${interpolate(pop, [0, 1], [0.9, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })})`,
            opacity: pop,
            display: 'flex',
            flexDirection: 'column',
            gap: 20,
            clipPath:
              'polygon(0% 2%, 3% 0%, 10% 1%, 22% 0%, 38% 1.5%, 54% 0%, 71% 1%, 88% 0%, 100% 1.5%, 99% 98%, 91% 100%, 74% 98.5%, 56% 100%, 37% 98.5%, 18% 100%, 1% 98.5%)',
          }}
        >
          <span
            style={{
              alignSelf: 'flex-start',
              background: pal.accent,
              color: '#171717',
              padding: '6px 14px',
              fontFamily: bodyFont,
              fontSize: 18,
              fontWeight: 800,
              border: '2px solid #171717',
            }}
          >
            {`NOTA #${activeIdx + 1}`}
          </span>

          <div style={{ position: 'relative', display: 'inline-block' }}>
            {/* Marca-texto amarelo/acento varrendo por baixo */}
            <div
              style={{
                position: 'absolute',
                left: -6,
                bottom: 6,
                height: 24,
                width: `${highlightSweep}%`,
                background: `${pal.accent}BB`,
                zIndex: 0,
              }}
            />
            <h1
              style={{
                position: 'relative',
                zIndex: 1,
                margin: 0,
                fontFamily: headingFont,
                fontSize: isVertical ? 58 : 56,
                fontWeight: 900,
                lineHeight: 1.08,
                color: pal.text,
              }}
            >
              {scene?.headline || title}
            </h1>
          </div>

          {scene?.subheadline ? (
            <p style={{ margin: 0, fontFamily: headingFont, fontSize: isVertical ? 30 : 26, color: '#3F3F46', lineHeight: 1.35 }}>
              {scene.subheadline}
            </p>
          ) : null}

          {chartData.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginTop: 6 }}>
              {chartData.slice(0, 4).map((item, idx) => {
                const w = interpolate(pop, [0, 1], [0, Math.min(100, (Number(item.value || 0) / maxVal) * 100)], {
                  extrapolateLeft: 'clamp',
                  extrapolateRight: 'clamp',
                });
                return (
                  <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontFamily: bodyFont, fontSize: 20, fontWeight: 700, color: pal.text }}>
                      <span>{item.label}</span>
                      <span>{`${item.value}${item.unit || ''}`}</span>
                    </div>
                    <div style={{ height: 18, border: '2px solid #171717', background: '#EDE5D4' }}>
                      <div style={{ width: `${w}%`, height: '100%', background: item.color || pal.accent }} />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>

      {/* Legenda estilo recorte editorial */}
      {activeCue ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 48 : 130,
            right: isVertical ? 48 : 130,
            bottom: isVertical ? 140 : 54,
            display: 'flex',
            justifyContent: 'center',
            zIndex: 22,
          }}
        >
          <div
            style={{
              background: '#171717',
              color: pal.surface,
              border: `3px solid ${pal.accent}`,
              padding: '14px 26px',
              boxShadow: '6px 6px 0 rgba(23,23,23,0.4)',
              fontFamily: headingFont,
              fontSize: isVertical ? 36 : 32,
              fontWeight: 800,
              textAlign: 'center',
            }}
          >
            {activeCue.text}
          </div>
        </div>
      ) : null}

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
