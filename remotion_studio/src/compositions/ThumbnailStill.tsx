import React from 'react';
import { AbsoluteFill, Img } from 'remotion';
import { ScreenShaderOverlay } from '../shaders/ScreenShaderOverlay';
import type { ThumbnailStillProps } from '../types';

export const ThumbnailStill: React.FC<ThumbnailStillProps> = ({
  headline,
  subBadge,
  channelName,
  bgFrameSrc,
  visualPreset,
  moodles,
  videoFormat,
}) => {
  const isVertical = videoFormat === 'short_9_16';
  const pal = visualPreset?.palette || {
    bg: '#080C0E',
    surface: '#0E1519',
    primary: '#1B2823',
    accent: '#B7F34D',
    text: '#F8FAFC',
    fog: '#080C0E',
  };
  const headingFont = visualPreset?.typography?.headingFont || 'Plus Jakarta Sans, Segoe UI, sans-serif';
  const bodyFont = visualPreset?.typography?.bodyFont || 'DM Mono, Consolas, monospace';
  const isLight =
    visualPreset?.id === 'vox_editorial_collage' ||
    visualPreset?.id === 'paper_comic_risograph';

  // Limita a headline de capa para alto CTR (máx ~6 palavras)
  const shortHeadline = String(headline || 'GUIA DEFINITIVO')
    .trim()
    .split(/\s+/)
    .slice(0, 7)
    .join(' ')
    .toUpperCase();

  return (
    <AbsoluteFill style={{ backgroundColor: pal.bg, overflow: 'hidden' }}>
      {bgFrameSrc ? (
        <AbsoluteFill>
          <Img
            src={bgFrameSrc}
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              filter: 'contrast(1.18) saturate(1.12) brightness(0.76)',
              transform: 'scale(1.04)',
            }}
          />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 70% 35%, ${pal.accent}44 0%, ${pal.primary} 48%, ${pal.bg} 100%)`,
          }}
        />
      )}

      {/* Gradiente dramático lateral/inferior para alto contraste de CTR */}
      <AbsoluteFill
        style={{
          background: isVertical
            ? 'linear-gradient(180deg, rgba(0,0,0,0.45) 0%, rgba(0,0,0,0.22) 38%, rgba(0,0,0,0.88) 100%)'
            : 'linear-gradient(95deg, rgba(0,0,0,0.88) 0%, rgba(0,0,0,0.56) 52%, rgba(0,0,0,0.20) 100%)',
        }}
      />

      {/* Moldura de impacto */}
      <AbsoluteFill
        style={{
          border: `10px solid ${pal.accent}`,
          boxSizing: 'border-box',
          opacity: 0.9,
          pointerEvents: 'none',
          zIndex: 30,
        }}
      />

      <AbsoluteFill
        style={{
          padding: isVertical ? '160px 72px 240px' : '64px 74px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: isVertical ? 'flex-end' : 'center',
          gap: isVertical ? 28 : 22,
          zIndex: 20,
        }}
      >
        <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
          <span
            style={{
              background: pal.accent,
              color: '#090D10',
              padding: isVertical ? '12px 24px' : '9px 20px',
              borderRadius: 10,
              fontFamily: bodyFont,
              fontSize: isVertical ? 30 : 24,
              fontWeight: 900,
              letterSpacing: '0.08em',
              textTransform: 'uppercase',
              boxShadow: '0 8px 24px rgba(0,0,0,0.55)',
            }}
          >
            {subBadge || channelName || 'DESTAQUE'}
          </span>

          {(moodles || []).slice(0, 3).map((m, idx) => (
            <span
              key={`${m}-${idx}`}
              style={{
                background: 'rgba(127, 29, 29, 0.92)',
                border: '2px solid #EF4444',
                color: '#FEF2F2',
                padding: isVertical ? '10px 18px' : '7px 14px',
                borderRadius: 999,
                fontFamily: bodyFont,
                fontSize: isVertical ? 22 : 18,
                fontWeight: 800,
                textTransform: 'uppercase',
              }}
            >
              {m}
            </span>
          ))}
        </div>

        <h1
          style={{
            margin: 0,
            maxWidth: isVertical ? '100%' : '78%',
            fontFamily: headingFont,
            fontSize: isVertical ? 104 : 88,
            fontWeight: 900,
            lineHeight: 0.98,
            color: isLight && !bgFrameSrc ? pal.text : '#FFFFFF',
            WebkitTextStroke: '3px rgba(0,0,0,0.82)',
            textShadow: `0 12px 34px rgba(0,0,0,0.92), 0 0 26px ${pal.accent}44`,
          }}
        >
          {shortHeadline}
        </h1>
      </AbsoluteFill>

      <ScreenShaderOverlay shader={visualPreset?.shader} subtleForHud isVertical={isVertical} />
    </AbsoluteFill>
  );
};
