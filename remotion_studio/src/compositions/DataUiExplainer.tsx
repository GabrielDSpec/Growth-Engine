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

export const DataUiExplainer: React.FC<VideoProps> = ({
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

  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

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
  const scene: SceneItem | undefined = safeScenes[activeIdx] || safeScenes[safeScenes.length - 1];
  const localFrame = scene ? Math.max(0, frame - scene.start_frame) : frame;

  const winSpring = spring({
    frame: localFrame,
    fps,
    config: { damping: 16, stiffness: 150 },
  });

  const brollSrc =
    (scene?.broll_tag && brollMap?.[scene.broll_tag]) ||
    (scene?.visual_type === 'gameplay' && brollMap?.default) ||
    undefined;

  const chartData: ChartItem[] = Array.isArray(scene?.chart_data) ? scene.chart_data : [];
  const maxVal = Math.max(1, ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0))));
  const activeCue = (captions || []).find((c) => rawFrame >= c.start_frame && rawFrame <= c.end_frame);

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      {brollSrc ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={brollSrc}
            muted
            style={{ width: '100%', height: '100%', objectFit: 'cover', opacity: 0.28, filter: 'blur(2px) brightness(0.6)' }}
          />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 20% 20%, ${pal.accent}1E 0%, ${pal.bg} 62%)`,
          }}
        />
      )}

      {/* Painel estilo janela/UI flutuante */}
      <AbsoluteFill
        style={{
          padding: isVertical ? '160px 52px 300px' : '90px 110px 180px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          zIndex: 15,
        }}
      >
        <div
          style={{
            background: `${pal.surface}EE`,
            border: `1.5px solid ${pal.accent}44`,
            borderRadius: 24,
            boxShadow: '0 28px 70px rgba(0,0,0,0.52)',
            overflow: 'hidden',
            transform: `translateY(${interpolate(winSpring, [0, 1], [32, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px) scale(${interpolate(winSpring, [0, 1], [0.96, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })})`,
            opacity: winSpring,
          }}
        >
          {/* Barra superior da janela UI */}
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              padding: '16px 24px',
              borderBottom: '1px solid rgba(255,255,255,0.08)',
              background: 'rgba(255,255,255,0.03)',
            }}
          >
            <div style={{ display: 'flex', gap: 9 }}>
              <span style={{ width: 13, height: 13, borderRadius: '50%', background: '#EF4444' }} />
              <span style={{ width: 13, height: 13, borderRadius: '50%', background: '#F59E0B' }} />
              <span style={{ width: 13, height: 13, borderRadius: '50%', background: '#22C55E' }} />
            </div>
            <span style={{ fontFamily: bodyFont, fontSize: 16, color: `${pal.text}AA` }}>
              {`${channelName || 'Growth Engine'} — ${title}`}
            </span>
            <span style={{ fontFamily: bodyFont, fontSize: 15, color: pal.accent }}>
              {`STEP ${activeIdx + 1}/${Math.max(1, safeScenes.length)}`}
            </span>
          </div>

          <div style={{ padding: isVertical ? '32px 28px' : '38px 44px', display: 'flex', flexDirection: 'column', gap: 22 }}>
            <h1 style={{ margin: 0, fontFamily: headingFont, fontSize: isVertical ? 54 : 52, fontWeight: 800, lineHeight: 1.1, color: pal.text }}>
              {scene?.headline || title}
            </h1>
            {scene?.subheadline ? (
              <p style={{ margin: 0, fontFamily: headingFont, fontSize: isVertical ? 28 : 25, color: `${pal.text}CC`, lineHeight: 1.35 }}>
                {scene.subheadline}
              </p>
            ) : null}

            {/* Contadores numéricos progressivos + barras */}
            {chartData.length > 0 ? (
              <div style={{ display: 'grid', gridTemplateColumns: isVertical ? '1fr' : 'repeat(3, minmax(0, 1fr))', gap: 18, marginTop: 6 }}>
                {chartData.slice(0, 3).map((item, idx) => {
                  const prog = spring({
                    frame: Math.max(0, localFrame - 6 - idx * 5),
                    fps,
                    config: { damping: 16, stiffness: 110 },
                  });
                  const animatedNum = Math.round(
                    interpolate(prog, [0, 1], [0, Number(item.value || 0)], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
                  );
                  const pct = Math.min(100, Math.max(5, (Number(item.value || 0) / maxVal) * 100)) * prog;
                  const c = item.color || pal.accent;
                  return (
                    <div
                      key={`${item.label}-${idx}`}
                      style={{
                        background: 'rgba(255,255,255,0.04)',
                        border: '1px solid rgba(255,255,255,0.09)',
                        borderRadius: 16,
                        padding: '20px 22px',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 10,
                      }}
                    >
                      <span style={{ fontFamily: bodyFont, fontSize: 17, color: `${pal.text}BB` }}>{item.label}</span>
                      <strong style={{ fontFamily: headingFont, fontSize: isVertical ? 48 : 46, color: c, lineHeight: 1 }}>
                        {`${animatedNum}${item.unit || ''}`}
                      </strong>
                      <div style={{ height: 10, borderRadius: 999, background: 'rgba(255,255,255,0.1)', overflow: 'hidden' }}>
                        <div style={{ width: `${pct}%`, height: '100%', background: c, borderRadius: 999 }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              /* Bullets passo a passo extraídos das frases da narração */
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {(scene?.narration || '')
                  .split(/[.!?]+/)
                  .map((s) => s.trim())
                  .filter(Boolean)
                  .slice(0, 3)
                  .map((line, idx) => {
                    const enter = spring({
                      frame: Math.max(0, localFrame - idx * 7),
                      fps,
                      config: { damping: 15, stiffness: 140 },
                    });
                    return (
                      <div
                        key={idx}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 14,
                          padding: '14px 18px',
                          borderRadius: 12,
                          background: 'rgba(255,255,255,0.04)',
                          borderLeft: `4px solid ${pal.accent}`,
                          opacity: enter,
                          transform: `translateX(${interpolate(enter, [0, 1], [-18, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px)`,
                          fontFamily: headingFont,
                          fontSize: isVertical ? 26 : 24,
                          color: pal.text,
                        }}
                      >
                        <strong style={{ fontFamily: bodyFont, color: pal.accent }}>{`0${idx + 1}`}</strong>
                        <span>{line}</span>
                      </div>
                    );
                  })}
              </div>
            )}
          </div>
        </div>
      </AbsoluteFill>

      {/* Lower third limpo + legendas */}
      {activeCue ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 48 : 140,
            right: isVertical ? 48 : 140,
            bottom: isVertical ? 140 : 54,
            display: 'flex',
            justifyContent: 'center',
            zIndex: 22,
          }}
        >
          <div
            style={{
              background: `${pal.surface}EE`,
              border: `1.5px solid ${pal.accent}66`,
              borderRadius: 14,
              padding: '14px 28px',
              fontFamily: headingFont,
              fontSize: isVertical ? 36 : 32,
              fontWeight: 700,
              color: pal.text,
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
