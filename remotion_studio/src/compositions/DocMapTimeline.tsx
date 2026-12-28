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

export const DocMapTimeline: React.FC<VideoProps> = ({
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
  const scene: SceneItem | undefined = safeScenes[activeIdx] || safeScenes[safeScenes.length - 1];
  const localFrame = scene ? Math.max(0, frame - scene.start_frame) : frame;

  const cardEnter = spring({
    frame: localFrame,
    fps,
    config: { damping: 16, stiffness: 140 },
  });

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

  const brollSrc =
    (scene?.broll_tag && brollMap?.[scene.broll_tag]) ||
    (scene?.visual_type === 'gameplay' && brollMap?.default) ||
    undefined;

  const activeCue = (captions || []).find((c) => rawFrame >= c.start_frame && rawFrame <= c.end_frame);
  const chartData: ChartItem[] = Array.isArray(scene?.chart_data) ? scene.chart_data : [];
  const maxVal = Math.max(1, ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0))));

  const mapPins = [
    { x: 180, y: 540, label: 'SETOR A' },
    { x: 520, y: 380, label: 'PONTO B' },
    { x: 960, y: 460, label: 'ZONA C' },
    { x: 1380, y: 300, label: 'ALVO D' },
    { x: 1700, y: 490, label: 'EXTRAÇÃO' },
  ];

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      {/* B-roll opcional com tonalidade documental */}
      {brollSrc ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={brollSrc}
            muted
            style={{ width: '100%', height: '100%', objectFit: 'cover', opacity: 0.34, filter: 'contrast(1.15) saturate(0.75)' }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Mapa tático cartográfico SVG animado com rota progressiva */}
      <AbsoluteFill style={{ opacity: 0.92 }}>
        <svg viewBox="0 0 1920 1080" preserveAspectRatio="xMidYMid slice" style={{ width: '100%', height: '100%' }}>
          <defs>
            <pattern id="doc-grid" width="80" height="80" patternUnits="userSpaceOnUse">
              <path d="M 80 0 L 0 0 0 80" fill="none" stroke={`${pal.accent}22`} strokeWidth="1.2" />
            </pattern>
          </defs>
          <rect width="1920" height="1080" fill="url(#doc-grid)" />
          {/* Curvas topográficas estilizadas */}
          <path
            d="M -100 720 Q 420 560 880 680 T 2020 580"
            fill="none"
            stroke={`${pal.text}18`}
            strokeWidth="2"
          />
          <path
            d="M -100 320 Q 560 180 1120 340 T 2020 260"
            fill="none"
            stroke={`${pal.text}14`}
            strokeWidth="2"
          />
          {/* Rota traçada progressivamente */}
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
          {/* Pins pulsantes */}
          {mapPins.map((pin, idx) => {
            const unlocked = routeProgress >= idx / (mapPins.length - 1) - 0.05;
            const pulse = 14 + Math.sin(rawFrame * 0.16 + idx) * 6;
            return (
              <g key={pin.label} opacity={unlocked ? 1 : 0.25}>
                {unlocked ? <circle cx={pin.x} cy={pin.y} r={pulse} fill={`${pal.accent}33`} /> : null}
                <circle cx={pin.x} cy={pin.y} r="8" fill={pal.accent} stroke={pal.bg} strokeWidth="3" />
                <text
                  x={pin.x + 14}
                  y={pin.y - 12}
                  fill={pal.text}
                  fontSize="18"
                  fontFamily="DM Mono, Consolas, monospace"
                  fontWeight="700"
                >
                  {pin.label}
                </text>
              </g>
            );
          })}
        </svg>
      </AbsoluteFill>

      {/* Cabeçalho estilo Dossiê / Arquivo */}
      <div
        style={{
          position: 'absolute',
          top: isVertical ? 96 : 56,
          left: isVertical ? 48 : 72,
          right: isVertical ? 48 : 72,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          fontFamily: bodyFont,
          color: pal.text,
          zIndex: 16,
        }}
      >
        <div
          style={{
            background: `${pal.surface}E6`,
            border: `1.5px solid ${pal.accent}`,
            padding: '10px 18px',
            borderRadius: 8,
            fontSize: isVertical ? 22 : 18,
            fontWeight: 700,
            letterSpacing: '0.08em',
          }}
        >
          {`DOSSIÊ #${String(activeIdx + 1).padStart(2, '0')} · ${(channelName || 'INVESTIGAÇÃO').toUpperCase()}`}
        </div>
        <div style={{ fontSize: isVertical ? 20 : 17, opacity: 0.8 }}>{title}</div>
      </div>

      {/* Card principal do capítulo / evidência */}
      {scene ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 48 : 72,
            right: isVertical ? 48 : 'auto',
            top: isVertical ? 230 : 170,
            maxWidth: isVertical ? '100%' : '56%',
            background: `${pal.surface}EA`,
            borderLeft: `6px solid ${pal.accent}`,
            borderRadius: '4px 16px 16px 4px',
            padding: isVertical ? '28px 30px' : '28px 34px',
            boxShadow: '0 22px 54px rgba(0,0,0,0.55)',
            transform: `translateY(${interpolate(cardEnter, [0, 1], [28, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px)`,
            opacity: cardEnter,
            zIndex: 18,
            display: 'flex',
            flexDirection: 'column',
            gap: 14,
          }}
        >
          <span style={{ fontFamily: bodyFont, fontSize: 16, color: pal.accent, letterSpacing: '0.1em', textTransform: 'uppercase' }}>
            {`CAPÍTULO ${activeIdx + 1} DE ${Math.max(1, safeScenes.length)} · ${(scene.visual_type || 'registro').toUpperCase()}`}
          </span>
          <h1 style={{ margin: 0, fontFamily: headingFont, fontSize: isVertical ? 52 : 50, fontWeight: 800, lineHeight: 1.1, color: pal.text }}>
            {scene.headline}
          </h1>
          {scene.subheadline ? (
            <p style={{ margin: 0, fontFamily: headingFont, fontSize: isVertical ? 26 : 23, color: `${pal.text}CC`, lineHeight: 1.38 }}>
              {scene.subheadline}
            </p>
          ) : null}

          {chartData.length > 0 ? (
            <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 10 }}>
              {chartData.slice(0, 4).map((item, idx) => {
                const w = interpolate(cardEnter, [0, 1], [0, Math.min(100, (Number(item.value || 0) / maxVal) * 100)], {
                  extrapolateLeft: 'clamp',
                  extrapolateRight: 'clamp',
                });
                return (
                  <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontFamily: bodyFont, fontSize: 18, color: pal.text }}>
                      <span>{item.label}</span>
                      <strong style={{ color: item.color || pal.accent }}>{`${item.value}${item.unit || ''}`}</strong>
                    </div>
                    <div style={{ height: 12, borderRadius: 4, background: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
                      <div style={{ width: `${w}%`, height: '100%', background: item.color || pal.accent }} />
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Linha do tempo cronológica inferior */}
      <div
        style={{
          position: 'absolute',
          left: isVertical ? 48 : 72,
          right: isVertical ? 48 : 72,
          bottom: isVertical ? 290 : 152,
          zIndex: 18,
          display: 'flex',
          alignItems: 'center',
          gap: 12,
        }}
      >
        {safeScenes.map((s, idx) => {
          const isPast = idx <= activeIdx;
          const isNow = idx === activeIdx;
          return (
            <div
              key={s.id || idx}
              style={{
                flex: 1,
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
                opacity: isPast ? 1 : 0.4,
              }}
            >
              <div
                style={{
                  height: isNow ? 8 : 5,
                  borderRadius: 999,
                  background: isPast ? pal.accent : 'rgba(255,255,255,0.2)',
                }}
              />
              <span
                style={{
                  fontFamily: bodyFont,
                  fontSize: isVertical ? 16 : 14,
                  color: pal.text,
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}
              >
                {`${String(idx + 1).padStart(2, '0')} · ${s.headline}`}
              </span>
            </div>
          );
        })}
      </div>

      {/* Legendas sincronizadas */}
      {activeCue ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 48 : 140,
            right: isVertical ? 48 : 140,
            bottom: isVertical ? 140 : 62,
            display: 'flex',
            justifyContent: 'center',
            zIndex: 22,
          }}
        >
          <div
            style={{
              background: 'rgba(6, 10, 14, 0.88)',
              border: `1.5px solid ${pal.accent}88`,
              borderRadius: 14,
              padding: '14px 28px',
              fontFamily: headingFont,
              fontSize: isVertical ? 36 : 32,
              fontWeight: 800,
              color: pal.text,
              textAlign: 'center',
            }}
          >
            {activeCue.text}
          </div>
        </div>
      ) : null}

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
