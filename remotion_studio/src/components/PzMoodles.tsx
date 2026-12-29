import React from 'react';

export type CanonicalMoodle =
  | 'panic'
  | 'hunger'
  | 'thirst'
  | 'bleeding'
  | 'pain'
  | 'infected'
  | 'exhausted'
  | 'heavy_load';

export interface MoodleMeta {
  key: CanonicalMoodle;
  label: string;
  bg: string;
  ring: string;
}

export const MOODLE_CATALOG: Record<CanonicalMoodle, MoodleMeta> = {
  panic: { key: 'panic', label: 'PÂNICO', bg: '#7F1D1D', ring: '#EF4444' },
  hunger: { key: 'hunger', label: 'FOME', bg: '#78350F', ring: '#F59E0B' },
  thirst: { key: 'thirst', label: 'SEDE', bg: '#0C4A6E', ring: '#38BDF8' },
  bleeding: { key: 'bleeding', label: 'SANGRAMENTO', bg: '#881337', ring: '#FB7185' },
  pain: { key: 'pain', label: 'DOR', bg: '#7C2D12', ring: '#FB923C' },
  infected: { key: 'infected', label: 'INFECÇÃO', bg: '#14532D', ring: '#84CC16' },
  exhausted: { key: 'exhausted', label: 'EXAUSTÃO', bg: '#1E3A5F', ring: '#38BDF8' },
  heavy_load: { key: 'heavy_load', label: 'SOBRECARGA', bg: '#4C1D95', ring: '#C084FC' },
};

export function normalizeMoodle(raw: string): CanonicalMoodle | null {
  const key = String(raw || '')
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  if (key.includes('panic')) return 'panic';
  if (key.includes('fome') || key.includes('hung')) return 'hunger';
  if (key.includes('sede') || key.includes('thirst')) return 'thirst';
  if (key.includes('sangr') || key.includes('bleed')) return 'bleeding';
  if (key === 'dor' || key.includes('pain')) return 'pain';
  if (key.includes('infec') || key.includes('doenc') || key.includes('sick') || key.includes('zumb')) return 'infected';
  if (key.includes('exaust') || key.includes('exhaust') || key.includes('cans') || key.includes('tired')) return 'exhausted';
  if (key.includes('sobrec') || key.includes('peso') || key.includes('heavy')) return 'heavy_load';
  return null;
}

export const MoodleSvgIcon: React.FC<{ moodle: CanonicalMoodle; size?: number }> = ({
  moodle,
  size = 46,
}) => {
  const stroke = '#F8FAFC';
  switch (moodle) {
    case 'panic':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path d="M16 4L29 26.5H3L16 4Z" stroke={stroke} strokeWidth="2.5" strokeLinejoin="round" />
          <path d="M16 11.5V19" stroke={stroke} strokeWidth="2.8" strokeLinecap="round" />
          <circle cx="16" cy="23" r="1.7" fill={stroke} />
        </svg>
      );
    case 'hunger':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path d="M10 5.5V16M13 5.5V16M11.5 16V26.5" stroke={stroke} strokeWidth="2.3" strokeLinecap="round" />
          <path d="M21 5.5C23.8 8.2 23.8 13.2 21 15.8V26.5" stroke={stroke} strokeWidth="2.3" strokeLinecap="round" />
        </svg>
      );
    case 'thirst':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path d="M9 6H23L20.5 26H11.5L9 6Z" stroke={stroke} strokeWidth="2.3" strokeLinejoin="round" />
          <path d="M10.4 15H21.6" stroke="#7DD3FC" strokeWidth="2.5" />
        </svg>
      );
    case 'pain':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path d="M16 4L19 12L27 10L21 17L26 25L17 21L12 28L12 19L4 17L12 12L16 4Z" stroke={stroke} strokeWidth="2.1" strokeLinejoin="round" fill="#FDBA74" />
        </svg>
      );
    case 'bleeding':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path
            d="M16 4.5C16 4.5 7.5 14.5 7.5 20A8.5 8.5 0 0 0 24.5 20C24.5 14.5 16 4.5 16 4.5Z"
            fill="#FDA4AF"
            stroke={stroke}
            strokeWidth="2.3"
          />
        </svg>
      );
    case 'infected':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <circle cx="16" cy="16" r="4.2" stroke={stroke} strokeWidth="2.3" />
          <circle cx="16" cy="8.2" r="3.1" stroke={stroke} strokeWidth="2.1" />
          <circle cx="9.2" cy="20.6" r="3.1" stroke={stroke} strokeWidth="2.1" />
          <circle cx="22.8" cy="20.6" r="3.1" stroke={stroke} strokeWidth="2.1" />
        </svg>
      );
    case 'exhausted':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path
            d="M18.5 4L8.5 18H16L13.5 28L23.5 14H16L18.5 4Z"
            fill="#BAE6FD"
            stroke={stroke}
            strokeWidth="2.1"
            strokeLinejoin="round"
          />
        </svg>
      );
    case 'heavy_load':
      return (
        <svg viewBox="0 0 32 32" width={size} height={size} fill="none">
          <path d="M11 11V8.5A5 5 0 0 1 21 8.5V11" stroke={stroke} strokeWidth="2.3" />
          <path d="M6.5 11H25.5L27.5 26H4.5L6.5 11Z" stroke={stroke} strokeWidth="2.3" strokeLinejoin="round" />
        </svg>
      );
  }
};

export const MoodleCircleBadge: React.FC<{
  moodle: CanonicalMoodle;
  circleSize: number;
  iconSize: number;
  labelFontSize: number;
  fontFamily: string;
  labelPosition?: 'left' | 'bottom';
  borderWidth?: number;
}> = ({
  moodle,
  circleSize,
  iconSize,
  labelFontSize,
  fontFamily,
  labelPosition = 'left',
  borderWidth = 4,
}) => {
  const meta = MOODLE_CATALOG[moodle];
  const circle = (
    <div
      style={{
        width: circleSize,
        height: circleSize,
        borderRadius: '50%',
        background: `radial-gradient(circle at 34% 28%, ${meta.ring}66, ${meta.bg})`,
        border: `${borderWidth}px solid ${meta.ring}`,
        boxShadow: `0 8px 24px rgba(0,0,0,0.65), 0 0 24px ${meta.ring}88`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        flexShrink: 0,
      }}
    >
      <MoodleSvgIcon moodle={moodle} size={iconSize} />
    </div>
  );

  const label = (
    <span
      style={{
        background: 'rgba(8, 13, 18, 0.94)',
        border: `2px solid ${meta.ring}`,
        color: '#F8FAFC',
        padding: labelPosition === 'bottom' ? '6px 14px' : '7px 14px',
        borderRadius: 10,
        fontFamily,
        fontSize: labelFontSize,
        fontWeight: 900,
        letterSpacing: '0.06em',
        whiteSpace: 'nowrap',
        boxShadow: '0 6px 18px rgba(0,0,0,0.6)',
      }}
    >
      {meta.label}
    </span>
  );

  if (labelPosition === 'bottom') {
    return (
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 10,
        }}
      >
        {circle}
        {label}
      </div>
    );
  }

  return (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'flex-end',
        gap: 12,
      }}
    >
      {label}
      {circle}
    </div>
  );
};
