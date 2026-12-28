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

export const KineticShorts: React.FC<VideoProps> = ({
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
  const scene: SceneItem | undefined = safeScenes[activeIdx] || safeScenes[safeScenes.length - 1];
  const localFrame = scene ? Math.max(0, frame - scene.start_frame) : frame;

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

  const brollSrc =
    (scene?.broll_tag && brollMap?.[scene.broll_tag]) ||
    brollMap?.default ||
    undefined;

  const activeCue: CaptionCue | undefined = (captions || []).find(
    (c) => rawFrame >= c.start_frame && rawFrame <= c.end_frame
  );
  const chartData: ChartItem[] = Array.isArray(scene?.chart_data) ? scene.chart_data : [];
  const maxVal = Math.max(1, ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0))));

  const progressPct = interpolate(rawFrame, [0, Math.max(1, durationInFrames - 1)], [0, 100], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      {/* Fundo dinâmico com punch-in zoom ou B-roll */}
      <AbsoluteFill style={{ transform: `scale(${bgScale})` }}>
        {brollSrc ? (
          <OffthreadVideo
            src={brollSrc}
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              filter: 'contrast(1.12) saturate(0.9) brightness(0.55)',
            }}
          />
        ) : (
          <AbsoluteFill
            style={{
              background: `radial-gradient(circle at 50% 30%, ${pal.accent}33 0%, ${pal.primary} 48%, ${pal.bg} 100%)`,
            }}
          />
        )}
      </AbsoluteFill>

      {/* Vinheta de contraste para leitura em telas mobile */}
      <AbsoluteFill
        style={{
          background:
            'linear-gradient(180deg, rgba(0,0,0,0.62) 0%, rgba(0,0,0,0.28) 42%, rgba(0,0,0,0.78) 100%)',
        }}
      />

      {/* Safe Zone Container (em 9:16 respeita topo, barra direita de curtidas e rodapé de apps) */}
      <AbsoluteFill
        style={{
          padding: isVertical ? '210px 128px 340px 56px' : '96px 120px 140px 120px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          gap: 24,
          zIndex: 15,
        }}
      >
        {/* Badge superior de impacto */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div
            style={{
              alignSelf: 'flex-start',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 10,
              padding: '10px 20px',
              borderRadius: 999,
              background: pal.accent,
              color: '#090D10',
              fontFamily: bodyFont,
              fontSize: isVertical ? 24 : 20,
              fontWeight: 800,
              letterSpacing: '0.07em',
              textTransform: 'uppercase',
              transform: `scale(${interpolate(punchZoom, [0, 1], [0.85, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })})`,
            }}
          >
            <span>{channelName || 'GROWTH ENGINE'}</span>
            <span>·</span>
            <span>{`${activeIdx + 1}/${Math.max(1, safeScenes.length)}`}</span>
          </div>

          {scene?.headline ? (
            <h1
              style={{
                margin: 0,
                fontFamily: headingFont,
                fontSize: isVertical ? 68 : 66,
                fontWeight: 900,
                lineHeight: 1.06,
                color: pal.text,
                textTransform: 'uppercase',
                textShadow: '0 8px 28px rgba(0,0,0,0.8)',
                transform: `translateY(${interpolate(punchZoom, [0, 1], [22, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px)`,
              }}
            >
              {scene.headline}
            </h1>
          ) : null}

          {scene?.subheadline ? (
            <p
              style={{
                margin: 0,
                fontFamily: headingFont,
                fontSize: isVertical ? 32 : 28,
                fontWeight: 600,
                color: `${pal.text}DD`,
                textShadow: '0 4px 16px rgba(0,0,0,0.8)',
              }}
            >
              {scene.subheadline}
            </p>
          ) : null}
        </div>

        {/* Gráfico opcional compacto para retenção */}
        {chartData.length > 0 ? (
          <div
            style={{
              background: `${pal.surface}DC`,
              border: `2px solid ${pal.accent}88`,
              borderRadius: 20,
              padding: isVertical ? '22px 24px' : '22px 28px',
              display: 'flex',
              flexDirection: 'column',
              gap: 14,
            }}
          >
            {chartData.slice(0, 4).map((item, idx) => {
              const barGrow = spring({
                frame: Math.max(0, localFrame - 4 - idx * 4),
                fps,
                config: { damping: 14, stiffness: 160 },
              });
              const pct = Math.min(100, Math.max(6, (Number(item.value || 0) / maxVal) * 100));
              const w = interpolate(barGrow, [0, 1], [0, pct], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
              const c = item.color || pal.accent;
              return (
                <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      fontFamily: bodyFont,
                      fontSize: isVertical ? 26 : 22,
                      fontWeight: 700,
                      color: pal.text,
                    }}
                  >
                    <span>{item.label}</span>
                    <span style={{ color: c }}>{`${item.value}${item.unit || ''}`}</span>
                  </div>
                  <div style={{ height: 18, borderRadius: 999, background: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
                    <div style={{ width: `${w}%`, height: '100%', background: c, borderRadius: 999 }} />
                  </div>
                </div>
              );
            })}
          </div>
        ) : null}

        {/* Legendas gigantes palavra-por-palavra dentro da safe zone */}
        <div style={{ display: 'flex', justifyContent: 'center', minHeight: isVertical ? 200 : 120, alignItems: 'center' }}>
          {activeCue ? (
            <div
              style={{
                background: 'rgba(5, 8, 12, 0.84)',
                border: `2.5px solid ${pal.accent}`,
                borderRadius: 24,
                padding: isVertical ? '24px 28px' : '18px 32px',
                textAlign: 'center',
                fontFamily: headingFont,
                fontSize: isVertical ? 58 : 48,
                fontWeight: 900,
                lineHeight: 1.18,
                color: pal.text,
                boxShadow: `0 18px 46px rgba(0,0,0,0.65), 0 0 24px ${pal.accent}33`,
                maxWidth: '100%',
              }}
            >
              {activeCue.words && activeCue.words.length > 0
                ? activeCue.words.map((w, idx) => {
                    const active = rawFrame >= w.start_frame && rawFrame <= w.end_frame;
                    return (
                      <span
                        key={`${w.word}-${idx}`}
                        style={{
                          display: 'inline-block',
                          margin: '0 7px',
                          padding: active ? '2px 12px' : '2px 2px',
                          borderRadius: 12,
                          background: active ? pal.accent : 'transparent',
                          color: active ? '#070A0D' : pal.text,
                          transform: active ? 'scale(1.12)' : 'scale(1)',
                        }}
                      >
                        {w.word}
                      </span>
                    );
                  })
                : activeCue.text}
            </div>
          ) : (
            <span style={{ opacity: 0.01 }}>{title}</span>
          )}
        </div>
      </AbsoluteFill>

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
