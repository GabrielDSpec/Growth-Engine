import React from 'react';
import { AbsoluteFill, Img } from 'remotion';
import { ScreenShaderOverlay } from '../shaders/ScreenShaderOverlay';
import type { ThumbnailStillProps } from '../types';

const MOODLE_PT_MAP: Record<string, { label: string; bg: string; ring: string }> = {
  panic: { label: 'PÂNICO', bg: 'rgba(127, 29, 29, 0.94)', ring: '#EF4444' },
  exhausted: { label: 'EXAUSTÃO', bg: 'rgba(30, 58, 95, 0.94)', ring: '#38BDF8' },
  bleeding: { label: 'SANGRAMENTO', bg: 'rgba(136, 19, 55, 0.94)', ring: '#FB7185' },
  infected: { label: 'INFECÇÃO', bg: 'rgba(20, 83, 45, 0.94)', ring: '#84CC16' },
  hunger: { label: 'FOME', bg: 'rgba(120, 53, 15, 0.94)', ring: '#F59E0B' },
  heavy_load: { label: 'SOBRECARGA', bg: 'rgba(76, 29, 149, 0.94)', ring: '#C084FC' },
};

function translateMoodleBadge(raw: string): { label: string; bg: string; ring: string } {
  const key = String(raw || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  if (key.includes('panic')) return MOODLE_PT_MAP.panic;
  if (key.includes('exaust') || key.includes('exhaust') || key.includes('cans') || key.includes('tired')) return MOODLE_PT_MAP.exhausted;
  if (key.includes('sangr') || key.includes('bleed')) return MOODLE_PT_MAP.bleeding;
  if (key.includes('infec') || key.includes('zumb')) return MOODLE_PT_MAP.infected;
  if (key.includes('fome') || key.includes('hung')) return MOODLE_PT_MAP.hunger;
  if (key.includes('sobrec') || key.includes('heavy')) return MOODLE_PT_MAP.heavy_load;
  return { label: String(raw || '').trim().toUpperCase(), bg: 'rgba(127, 29, 29, 0.92)', ring: '#EF4444' };
}

function computeHeadlineFontSize(text: string, isVertical: boolean): number {
  const len = text.length;
  if (isVertical) {
    if (len <= 22) return 102;
    if (len <= 32) return 88;
    if (len <= 44) return 76;
    return 64;
  }
  if (len <= 22) return 90;
  if (len <= 34) return 78;
  if (len <= 48) return 66;
  return 56;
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

  // Exibe a headline completa já limpa pelo backend (sem cortar palavras no meio da frase)
  const displayHeadline = String(headline || 'GUIA DEFINITIVO').trim().toUpperCase();
  const headlineFontSize = computeHeadlineFontSize(displayHeadline, isVertical);
  const translatedMoodles = (moodles || []).slice(0, 3).map(translateMoodleBadge);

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
              filter: 'contrast(1.14) saturate(1.16) brightness(0.92)',
              transform: 'scale(1.03)',
            }}
          />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 65% 32%, ${pal.accent}44 0%, ${pal.primary} 48%, ${pal.bg} 100%)`,
          }}
        />
      )}

      {/* Gradiente cinematográfico focado na zona de texto (mantém o diorama 3D nítido no topo/centro) */}
      <AbsoluteFill
        style={{
          background: isVertical
            ? 'linear-gradient(180deg, rgba(6,10,14,0.22) 0%, rgba(6,10,14,0.12) 38%, rgba(6,10,14,0.78) 68%, rgba(6,10,14,0.96) 100%)'
            : 'linear-gradient(95deg, rgba(6,10,14,0.94) 0%, rgba(6,10,14,0.68) 48%, rgba(6,10,14,0.12) 100%)',
        }}
      />

      {/* Faixa de acento editorial sutil no topo e base (sem moldura neon grossa) */}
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

      <AbsoluteFill
        style={{
          padding: isVertical ? '120px 68px 200px' : '64px 74px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: isVertical ? 'flex-end' : 'center',
          gap: isVertical ? 26 : 20,
          zIndex: 20,
        }}
      >
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <span
            style={{
              background: pal.accent,
              color: '#090D10',
              padding: isVertical ? '10px 22px' : '8px 18px',
              borderRadius: 10,
              fontFamily: bodyFont,
              fontSize: isVertical ? 28 : 22,
              fontWeight: 900,
              letterSpacing: '0.08em',
              textTransform: 'uppercase',
              boxShadow: '0 8px 24px rgba(0,0,0,0.55)',
            }}
          >
            {subBadge || channelName || 'DESTAQUE'}
          </span>

          {translatedMoodles.map((m, idx) => (
            <span
              key={`${m.label}-${idx}`}
              style={{
                background: m.bg,
                border: `2px solid ${m.ring}`,
                color: '#FEF2F2',
                padding: isVertical ? '9px 18px' : '7px 14px',
                borderRadius: 999,
                fontFamily: bodyFont,
                fontSize: isVertical ? 22 : 18,
                fontWeight: 800,
                letterSpacing: '0.05em',
                textTransform: 'uppercase',
                boxShadow: `0 0 14px ${m.ring}55`,
              }}
            >
              {m.label}
            </span>
          ))}
        </div>

        <h1
          style={{
            margin: 0,
            maxWidth: isVertical ? '100%' : '76%',
            fontFamily: headingFont,
            fontSize: headlineFontSize,
            fontWeight: 900,
            lineHeight: 1.04,
            letterSpacing: '-0.02em',
            color: isLight && !bgFrameSrc ? pal.text : '#FFFFFF',
            WebkitTextStroke: '2px rgba(0,0,0,0.72)',
            textShadow: `0 12px 34px rgba(0,0,0,0.94), 0 0 28px ${pal.accent}44`,
            overflowWrap: 'break-word',
          }}
        >
          {displayHeadline}
        </h1>
      </AbsoluteFill>

      <ScreenShaderOverlay shader={visualPreset?.shader} subtleForHud isVertical={isVertical} />
    </AbsoluteFill>
  );
};
