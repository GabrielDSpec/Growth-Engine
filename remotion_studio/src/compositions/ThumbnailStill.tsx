import React from 'react';
import { AbsoluteFill, Img } from 'remotion';
import { MoodleCircleBadge, normalizeMoodle, type CanonicalMoodle } from '../components/PzMoodles';
import { ScreenShaderOverlay } from '../shaders/ScreenShaderOverlay';
import type { ThumbnailStillProps } from '../types';

function computeHeadlineFontSize(text: string, isVertical: boolean): number {
  const len = text.length;
  if (isVertical) {
    if (len <= 22) return 102;
    if (len <= 32) return 88;
    if (len <= 44) return 76;
    if (len <= 56) return 66;
    return 58;
  }
  if (len <= 22) return 86;
  if (len <= 34) return 74;
  if (len <= 48) return 64;
  if (len <= 60) return 56;
  return 48;
}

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
    bg: '#0E161C',
    surface: '#142028',
    primary: '#1E312B',
    accent: '#B7F34D',
    text: '#F8FAFC',
    fog: '#0E161C',
  };
  const headingFont = visualPreset?.typography?.headingFont || 'Plus Jakarta Sans, Segoe UI, sans-serif';
  const bodyFont = visualPreset?.typography?.bodyFont || 'DM Mono, Consolas, monospace';
  const isLight =
    visualPreset?.id === 'vox_editorial_collage' ||
    visualPreset?.id === 'paper_comic_risograph';

  const displayHeadline = String(headline || 'GUIA DEFINITIVO').trim().toUpperCase();
  const headlineFontSize = computeHeadlineFontSize(displayHeadline, isVertical);

  const normalizedMoodles = (moodles || [])
    .map(normalizeMoodle)
    .filter((m): m is CanonicalMoodle => m !== null)
    .slice(0, 4);

  // Distribui os moodles dos dois lados (pares à esquerda, ímpares à direita)
  const leftMoodles = normalizedMoodles.filter((_, idx) => idx % 2 === 0);
  const rightMoodles = normalizedMoodles.filter((_, idx) => idx % 2 === 1);

  const circleSize = isVertical ? 112 : 94;
  const iconSize = isVertical ? 54 : 44;
  const labelSize = isVertical ? 20 : 16;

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
              filter: 'contrast(1.14) saturate(1.16) brightness(0.95)',
              transform: 'scale(1.03)',
            }}
          />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 50% 56%, ${pal.accent}40 0%, ${pal.primary} 48%, ${pal.bg} 100%)`,
          }}
        />
      )}

      {/* Gradiente escuro concentrado no TOPO (0% -> 42%), deixando centro/base limpos */}
      <AbsoluteFill
        style={{
          background: isVertical
            ? 'linear-gradient(180deg, rgba(6,10,14,0.96) 0%, rgba(6,10,14,0.84) 24%, rgba(6,10,14,0.22) 42%, rgba(6,10,14,0.08) 76%, rgba(6,10,14,0.44) 100%)'
            : 'linear-gradient(180deg, rgba(6,10,14,0.94) 0%, rgba(6,10,14,0.72) 28%, rgba(6,10,14,0.16) 44%, rgba(6,10,14,0.18) 100%)',
        }}
      />

      {/* Faixas editoriais finas no topo e base */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: isVertical ? 10 : 8,
          background: `linear-gradient(90deg, ${pal.accent}, #EF4444)`,
          zIndex: 30,
        }}
      />
      <div
        style={{
          position: 'absolute',
          bottom: 0,
          left: 0,
          right: 0,
          height: isVertical ? 10 : 8,
          background: `linear-gradient(90deg, #EF4444, ${pal.accent})`,
          zIndex: 30,
        }}
      />

      {/* TÍTULO NO TOPO */}
      <AbsoluteFill
        style={{
          padding: isVertical ? '88px 58px 0' : '42px 68px 0',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'flex-start',
          alignItems: isVertical ? 'center' : 'flex-start',
          textAlign: isVertical ? 'center' : 'left',
          gap: isVertical ? 22 : 16,
          zIndex: 22,
        }}
      >
        <span
          style={{
            background: pal.accent,
            color: '#090D10',
            padding: isVertical ? '10px 26px' : '8px 20px',
            borderRadius: 10,
            fontFamily: bodyFont,
            fontSize: isVertical ? 28 : 22,
            fontWeight: 900,
            letterSpacing: '0.09em',
            textTransform: 'uppercase',
            boxShadow: '0 8px 24px rgba(0,0,0,0.55)',
          }}
        >
          {subBadge || channelName || 'DESTAQUE'}
        </span>

        <h1
          style={{
            margin: 0,
            maxWidth: isVertical ? '98%' : '88%',
            fontFamily: headingFont,
            fontSize: headlineFontSize,
            fontWeight: 900,
            lineHeight: 1.04,
            letterSpacing: '-0.02em',
            color: isLight && !bgFrameSrc ? pal.text : '#FFFFFF',
            WebkitTextStroke: '2px rgba(0,0,0,0.72)',
            textShadow: `0 12px 34px rgba(0,0,0,0.95), 0 0 28px ${pal.accent}44`,
            overflowWrap: 'break-word',
            textWrap: 'balance',
          }}
        >
          {displayHeadline}
        </h1>
      </AbsoluteFill>

      {/* MOODLES NAS LATERAIS (dos dois lados, faixa média ~38%–58% no 9:16; longe do canto inferior direito no 16:9) */}
      {leftMoodles.length > 0 ? (
        <div
          style={{
            position: 'absolute',
            left: isVertical ? 34 : 52,
            top: isVertical ? '41%' : '36%',
            display: 'flex',
            flexDirection: 'column',
            gap: isVertical ? 34 : 26,
            zIndex: 24,
          }}
        >
          {leftMoodles.map((m, idx) => (
            <div key={`left-${m}-${idx}`} style={{ transform: `rotate(${idx % 2 === 0 ? -4 : 3}deg)` }}>
              <MoodleCircleBadge
                moodle={m}
                circleSize={circleSize}
                iconSize={iconSize}
                labelFontSize={labelSize}
                fontFamily={bodyFont}
                labelPosition="bottom"
                borderWidth={4}
              />
            </div>
          ))}
        </div>
      ) : null}

      {rightMoodles.length > 0 ? (
        <div
          style={{
            position: 'absolute',
            right: isVertical ? 34 : 52,
            top: isVertical ? '41%' : '36%',
            display: 'flex',
            flexDirection: 'column',
            gap: isVertical ? 34 : 26,
            zIndex: 24,
          }}
        >
          {rightMoodles.map((m, idx) => (
            <div key={`right-${m}-${idx}`} style={{ transform: `rotate(${idx % 2 === 0 ? 4 : -3}deg)` }}>
              <MoodleCircleBadge
                moodle={m}
                circleSize={circleSize}
                iconSize={iconSize}
                labelFontSize={labelSize}
                fontFamily={bodyFont}
                labelPosition="bottom"
                borderWidth={4}
              />
            </div>
          ))}
        </div>
      ) : null}

      <ScreenShaderOverlay shader={visualPreset?.shader} subtleForHud isVertical={isVertical} />
    </AbsoluteFill>
  );
};
