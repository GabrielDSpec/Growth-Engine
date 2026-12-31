import React from 'react';
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { getPosterizedFrame } from '../shaders/ScreenShaderOverlay';
import type {
  CaptionCue,
  ChartItem,
  LayoutVariant,
  SceneItem,
  SceneMood,
} from '../types';

export interface SafeZoneConfig {
  top: number;
  left: number;
  right: number;
  rightLower: number;
  bottomCaption: number;
  bottomContent: number;
}

/** Safe zones rigorosas para 9:16 (Shorts/Reels/TikTok/Kwai) e 16:9 (YouTube/Facebook). */
export const SAFE_ZONES: Record<'vertical' | 'horizontal', SafeZoneConfig> = {
  vertical: {
    top: 136,
    left: 52,
    right: 52,
    rightLower: 172,
    bottomCaption: 368,
    bottomContent: 520,
  },
  horizontal: {
    top: 64,
    left: 96,
    right: 96,
    rightLower: 140,
    bottomCaption: 58,
    bottomContent: 185,
  },
};

export function getSafeZone(isVertical: boolean): SafeZoneConfig {
  return isVertical ? SAFE_ZONES.vertical : SAFE_ZONES.horizontal;
}

export function normalizeTextToken(raw: string): string {
  return String(raw || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9%+\-]/g, '');
}

export function isHighlightMatch(word: string, highlightWords?: string[]): boolean {
  if (!highlightWords || highlightWords.length === 0) return false;
  const target = normalizeTextToken(word);
  if (!target) return false;
  return highlightWords.some((hw) => {
    const h = normalizeTextToken(hw);
    return h.length > 0 && (target === h || (h.length >= 4 && target.includes(h)));
  });
}

export function pickSafeColor(value: string | undefined, fallback: string): string {
  if (!value || typeof value !== 'string') return fallback;
  const trimmed = value.trim();
  return /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(trimmed)
    ? trimmed
    : fallback;
}

export function resolveSceneMood(scene?: SceneItem): SceneMood {
  const m = scene?.scene_mood;
  if (m === 'tense' || m === 'calm' || m === 'urgent' || m === 'revelation') return m;
  if (scene?.visual_type === 'alert' || scene?.visual_type === 'hook') return 'urgent';
  if (scene?.visual_type === 'chart' || scene?.stat_callout) return 'revelation';
  return 'calm';
}

/** Layout de dado só com o dado na cena: sem ele, a tela inventaria um número. */
export function resolveLayoutVariant(scene: SceneItem | undefined, index: number): LayoutVariant {
  const picked = pickLayoutVariant(scene, index);
  const points = Array.isArray(scene?.chart_data) ? scene.chart_data.length : 0;
  if (picked === 'big_stat' && !scene?.stat_callout && !points) return 'hero_text';
  if (picked === 'split_compare' && points < 2) return 'dossier_card';
  return picked;
}

function pickLayoutVariant(scene: SceneItem | undefined, index: number): LayoutVariant {
  const lv = scene?.layout_variant;
  if (
    lv === 'hero_text' ||
    lv === 'split_compare' ||
    lv === 'big_stat' ||
    lv === 'timeline_step' ||
    lv === 'dossier_card' ||
    lv === 'clean_broll'
  ) {
    return lv;
  }
  const chartLen = Array.isArray(scene?.chart_data) ? scene.chart_data.length : 0;
  if (scene?.stat_callout) return 'big_stat';
  if (chartLen === 2) return 'split_compare';
  if (chartLen >= 3) return 'big_stat';
  if (scene?.visual_type === 'alert') return 'dossier_card';
  if (scene?.chapter_title) return 'timeline_step';
  const cycle: LayoutVariant[] = ['hero_text', 'dossier_card', 'split_compare', 'timeline_step', 'big_stat', 'clean_broll'];
  return cycle[index % cycle.length];
}

export const MOOD_LABELS_PT: Record<SceneMood, string> = {
  urgent: 'ALERTA',
  tense: 'TENSÃO',
  revelation: 'DESTAQUE',
  calm: 'ANÁLISE',
};

export const MOOD_ACCENT_HINTS: Record<SceneMood, string> = {
  urgent: '#EF4444',
  tense: '#F59E0B',
  revelation: '#38BDF8',
  calm: '#4ADE80',
};

export type StyleVariant = 'modern' | 'kinetic' | 'dossier' | 'window' | 'collage';

/** Texto adaptativo anti-overflow com destaque automático de `highlightWords`. */
export const AdaptiveText: React.FC<{
  text: string;
  baseSize: number;
  minSize?: number;
  maxLines?: number;
  color: string;
  accentColor: string;
  highlightWords?: string[];
  fontFamily: string;
  fontWeight?: number;
  lineHeight?: number;
  uppercase?: boolean;
  textAlign?: 'left' | 'center' | 'right';
  textShadow?: string;
  style?: React.CSSProperties;
}> = ({
  text,
  baseSize,
  minSize = 24,
  maxLines = 3,
  color,
  accentColor,
  highlightWords,
  fontFamily,
  fontWeight = 800,
  lineHeight = 1.12,
  uppercase = false,
  textAlign = 'left',
  textShadow,
  style,
}) => {
  const len = String(text || '').trim().length;
  const scaleFactor =
    len > 62 ? 0.68 : len > 48 ? 0.78 : len > 36 ? 0.88 : len > 24 ? 0.94 : 1.0;
  const computedSize = Math.max(minSize, Math.round(baseSize * scaleFactor));
  const computedLineHeight = len > 42 ? Math.max(1.1, lineHeight) : lineHeight;
  const tokens = String(text || '').split(/\s+/).filter(Boolean);

  return (
    <div
      style={{
        fontFamily,
        fontSize: computedSize,
        fontWeight,
        lineHeight: computedLineHeight,
        color,
        textTransform: uppercase ? 'uppercase' : 'none',
        textAlign,
        textShadow,
        wordBreak: 'break-word',
        overflowWrap: 'anywhere',
        display: '-webkit-box',
        WebkitLineClamp: maxLines,
        WebkitBoxOrient: 'vertical',
        overflow: 'hidden',
        ...style,
      }}
    >
      {tokens.map((tok, i) => {
        const isHit = isHighlightMatch(tok, highlightWords);
        return (
          <React.Fragment key={`${tok}-${i}`}>
            {isHit ? (
              <span style={{ color: accentColor }}>{tok}</span>
            ) : (
              tok
            )}
            {i < tokens.length - 1 ? ' ' : ''}
          </React.Fragment>
        );
      })}
    </div>
  );
};

/** Gradiente direcional adaptativo para manter contraste de leitura sobre B-roll ou 3D. */
export const ContrastScrim: React.FC<{
  mood?: SceneMood;
  layoutVariant?: LayoutVariant;
  isLightTheme?: boolean;
}> = ({ mood = 'calm', layoutVariant = 'hero_text', isLightTheme = false }) => {
  if (isLightTheme) {
    return (
      <AbsoluteFill
        style={{
          background:
            layoutVariant === 'clean_broll'
              ? 'linear-gradient(180deg, rgba(245,239,226,0.18) 0%, rgba(245,239,226,0.08) 55%, rgba(245,239,226,0.72) 100%)'
              : 'linear-gradient(180deg, rgba(245,239,226,0.45) 0%, rgba(245,239,226,0.22) 55%, rgba(245,239,226,0.68) 100%)',
          pointerEvents: 'none',
        }}
      />
    );
  }
  const topAlpha = layoutVariant === 'clean_broll' ? 0.34 : mood === 'urgent' ? 0.7 : 0.58;
  const midAlpha = layoutVariant === 'clean_broll' ? 0.12 : 0.34;
  const botAlpha = layoutVariant === 'clean_broll' ? 0.86 : 0.8;
  const tint = mood === 'urgent' ? '20,8,10' : mood === 'tense' ? '18,14,8' : '6,10,14';

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(180deg, rgba(${tint},${topAlpha}) 0%, rgba(${tint},${midAlpha}) 48%, rgba(${tint},${botAlpha}) 100%)`,
        pointerEvents: 'none',
      }}
    />
  );
};

/** 3 planos de micro-movimento contínuo (fundo Ken Burns, grade paralaxe, brilho por mood). */
export const CinematicMotionLayer: React.FC<{
  bgColor: string;
  primaryColor: string;
  accentColor: string;
  mood?: SceneMood;
  isLightTheme?: boolean;
  showGrid?: boolean;
  children?: React.ReactNode;
}> = ({
  bgColor,
  primaryColor,
  accentColor,
  mood = 'calm',
  isLightTheme = false,
  showGrid = true,
  children,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const total = Math.max(1, durationInFrames);

  const driftScale =
    mood === 'urgent'
      ? interpolate(frame, [0, total], [1.02, 1.1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
      : mood === 'tense'
        ? interpolate(frame, [0, total], [1.0, 1.07], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
        : interpolate(frame, [0, total], [1.0, 1.045], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  const driftX = Math.sin(frame * (mood === 'urgent' ? 0.025 : 0.012)) * (mood === 'urgent' ? 16 : 9);
  const gridY = interpolate(frame, [0, total], [0, -44], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const glowPulse = 0.16 + Math.sin(frame * (mood === 'urgent' ? 0.14 : 0.05)) * 0.05;
  const moodHex = mood === 'urgent' ? MOOD_ACCENT_HINTS.urgent : accentColor;

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, overflow: 'hidden' }}>
      <AbsoluteFill
        style={{
          transform: `scale(${driftScale}) translateX(${driftX}px)`,
          background: isLightTheme
            ? `linear-gradient(135deg, ${bgColor} 0%, #EBE2CC 100%)`
            : `radial-gradient(circle at ${50 + driftX * 0.5}% 26%, ${moodHex}${Math.round(glowPulse * 255).toString(16).padStart(2, '0')} 0%, ${primaryColor} 46%, ${bgColor} 100%)`,
        }}
      />
      {showGrid ? (
        <AbsoluteFill
          style={{
            backgroundImage: isLightTheme
              ? 'linear-gradient(rgba(23,23,23,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(23,23,23,0.06) 1px, transparent 1px)'
              : 'linear-gradient(rgba(255,255,255,0.038) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.038) 1px, transparent 1px)',
            backgroundSize: '64px 64px',
            transform: `translateY(${gridY}px)`,
            pointerEvents: 'none',
          }}
        />
      ) : null}
      {children}
      <AbsoluteFill
        style={{
          background: isLightTheme
            ? 'radial-gradient(circle at 82% 80%, rgba(23,23,23,0.05) 0%, transparent 60%)'
            : `radial-gradient(circle at 84% 18%, ${accentColor}16 0%, transparent 52%)`,
          pointerEvents: 'none',
        }}
      />
    </AbsoluteFill>
  );
};

/** Transição orgânica por cena (entrada spring guiada pelo mood + saída suave 8 frames). */
export const SceneTransitionFrame: React.FC<{
  durationFrames: number;
  mood?: SceneMood;
  posterizeFps?: number;
  children: React.ReactNode;
  style?: React.CSSProperties;
}> = ({ durationFrames, mood = 'calm', posterizeFps, children, style }) => {
  const rawFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const springCfg =
    mood === 'urgent'
      ? { damping: 12, stiffness: 220, mass: 0.6 }
      : mood === 'tense'
        ? { damping: 15, stiffness: 170, mass: 0.75 }
        : { damping: 18, stiffness: 135, mass: 0.9 };

  const enter = spring({ frame, fps, config: springCfg });
  const exitFrames = Math.min(8, Math.max(4, Math.floor(durationFrames * 0.16)));
  const fadeOut = interpolate(
    rawFrame,
    [Math.max(0, durationFrames - exitFrames), Math.max(1, durationFrames)],
    [1, 0],
    { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }
  );
  const scale = interpolate(enter, [0, 1], [mood === 'urgent' ? 0.94 : 0.97, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const translateY = interpolate(enter, [0, 1], [mood === 'urgent' ? 30 : 18, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        opacity: Math.max(0, Math.min(1, enter * fadeOut)),
        transform: `translateY(${translateY}px) scale(${scale})`,
        ...style,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

/** Divisória editorial discreta de capítulo para vídeos longos 16:9. */
export const ChapterBanner: React.FC<{
  chapterTitle?: string;
  accentColor: string;
  textColor: string;
  surfaceColor: string;
  fontFamily: string;
  isVertical: boolean;
  isLightTheme?: boolean;
}> = ({
  chapterTitle,
  accentColor,
  textColor,
  surfaceColor,
  fontFamily,
  isVertical,
  isLightTheme = false,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (isVertical || !chapterTitle) return null;
  const safe = getSafeZone(false);
  const enter = spring({ frame, fps, config: { damping: 18, stiffness: 160 } });

  return (
    <div
      style={{
        position: 'absolute',
        top: safe.top - 16,
        left: safe.left,
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        padding: '8px 18px',
        borderRadius: isLightTheme ? 4 : 999,
        background: isLightTheme ? '#171717' : `${surfaceColor}DC`,
        border: isLightTheme ? `2px solid ${accentColor}` : `1.5px solid ${accentColor}77`,
        boxShadow: '0 8px 22px rgba(0,0,0,0.32)',
        opacity: enter,
        transform: `translateX(${interpolate(enter, [0, 1], [-16, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px)`,
        zIndex: 28,
        pointerEvents: 'none',
      }}
    >
      <span style={{ width: 9, height: 9, borderRadius: '50%', background: accentColor, flexShrink: 0 }} />
      <span
        style={{
          fontFamily,
          fontSize: 16,
          fontWeight: 800,
          letterSpacing: '0.08em',
          textTransform: 'uppercase',
          color: isLightTheme ? '#FFFBF2' : textColor,
          maxWidth: 460,
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        }}
      >
        {chapterTitle}
      </span>
    </div>
  );
};

/** Barra de legendas unificada dentro das SAFE_ZONES com destaque de `highlight_words`. */
export const KineticCaptionBar: React.FC<{
  captions: CaptionCue[];
  highlightWords?: string[];
  accentColor: string;
  textColor: string;
  surfaceColor: string;
  fontFamily: string;
  isVertical: boolean;
  posterizeFps?: number;
  highImpact?: boolean;
  isLightTheme?: boolean;
}> = ({
  captions,
  highlightWords,
  accentColor,
  textColor,
  surfaceColor,
  fontFamily,
  isVertical,
  posterizeFps,
  highImpact = false,
  isLightTheme = false,
}) => {
  const rawFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);
  const safe = getSafeZone(isVertical);

  const activeCue = (captions || []).find(
    (cue) => rawFrame >= cue.start_frame && rawFrame <= cue.end_frame
  );
  if (!activeCue) return null;

  const localFrame = Math.max(0, frame - activeCue.start_frame);
  const entrance = spring({
    frame: localFrame,
    fps,
    config: { damping: 16, stiffness: 200, mass: 0.7 },
  });
  const translateY = interpolate(entrance, [0, 1], [14, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const words = activeCue.words && activeCue.words.length > 0
    ? activeCue.words
    : String(activeCue.text || '').split(/\s+/).filter(Boolean).map((word) => ({
        word,
        start_frame: -1,
        end_frame: -1,
      }));
  const hasTiming = Boolean(activeCue.words && activeCue.words.length > 0);
  const fontSize = highImpact
    ? isVertical ? 46 : 40
    : isVertical ? 38 : 33;

  return (
    <div
      style={{
        position: 'absolute',
        left: isVertical ? 88 : 96,
        right: isVertical ? 88 : 96,
        bottom: safe.bottomCaption,
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        pointerEvents: 'none',
        opacity: entrance,
        transform: `translateY(${translateY}px)`,
        zIndex: 26,
      }}
    >
      <div
        style={{
          background: isLightTheme ? '#171717' : `${surfaceColor}EB`,
          border: isLightTheme
            ? `3px solid ${accentColor}`
            : `2px solid ${accentColor}${highImpact ? 'CC' : '88'}`,
          borderRadius: isLightTheme ? 8 : highImpact ? 22 : 16,
          padding: isVertical ? '16px 24px' : '14px 28px',
          maxWidth: isVertical ? 880 : 1440,
          margin: '0 auto',
          textAlign: 'center',
          fontFamily,
          fontSize,
          fontWeight: highImpact ? 900 : 800,
          lineHeight: 1.24,
          color: isLightTheme ? '#FFFBF2' : textColor,
          boxShadow: isLightTheme
            ? '6px 6px 0 rgba(23,23,23,0.4)'
            : `0 14px 38px rgba(0,0,0,0.52)${highImpact ? `, 0 0 22px ${accentColor}30` : ''}`,
          wordBreak: 'break-word',
          overflowWrap: 'anywhere',
        }}
      >
        {words.map((item, idx) => {
          const isSpoken = hasTiming && rawFrame >= item.start_frame && rawFrame <= item.end_frame;
          const isKeyWord = isHighlightMatch(item.word, highlightWords);
          return (
            <span
              key={`${item.word}-${idx}`}
              style={{
                display: 'inline-block',
                marginRight: 8,
                padding: isSpoken && highImpact ? '1px 10px' : '1px 2px',
                borderRadius: isSpoken && highImpact ? 10 : 0,
                background: isSpoken && highImpact ? accentColor : 'transparent',
                color: isSpoken && highImpact
                  ? '#070A0D'
                  : isSpoken || isKeyWord
                    ? accentColor
                    : isLightTheme ? '#FFFBF2' : textColor,
                transform: isSpoken ? 'scale(1.06)' : isKeyWord ? 'scale(1.02)' : 'scale(1)',
              }}
            >
              {item.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};

function parseStatNumber(rawValue: string): { prefix: string; num: number; decimals: number; suffix: string } | null {
  const m = String(rawValue || '').trim().match(/^([+\-]?)\s*(\d+(?:[.,]\d+)?)\s*(.*)$/);
  if (!m) return null;
  const numStr = m[2].replace(',', '.');
  const num = Number(numStr);
  if (!Number.isFinite(num)) return null;
  const decimals = numStr.includes('.') ? numStr.split('.')[1].length : 0;
  return { prefix: m[1] || '', num, decimals, suffix: (m[3] || '').trim() };
}

function renderStyledCard(
  styleVariant: StyleVariant,
  surfaceColor: string,
  accentColor: string,
  isLightTheme: boolean
): React.CSSProperties {
  if (styleVariant === 'collage' || isLightTheme) {
    return {
      background: surfaceColor,
      border: '3px solid #171717',
      borderRadius: 6,
      boxShadow: '10px 10px 0 rgba(23,23,23,0.9)',
    };
  }
  if (styleVariant === 'dossier') {
    return {
      background: `${surfaceColor}EB`,
      border: `1.5px solid ${accentColor}44`,
      borderLeft: `6px solid ${accentColor}`,
      borderRadius: '4px 16px 16px 4px',
      boxShadow: '0 22px 52px rgba(0,0,0,0.52)',
    };
  }
  if (styleVariant === 'window') {
    return {
      background: `${surfaceColor}EE`,
      border: `1.5px solid ${accentColor}4A`,
      borderRadius: 22,
      boxShadow: '0 26px 64px rgba(0,0,0,0.5)',
    };
  }
  if (styleVariant === 'kinetic') {
    return {
      background: `${surfaceColor}E0`,
      border: `2.5px solid ${accentColor}AA`,
      borderRadius: 22,
      boxShadow: `0 18px 46px rgba(0,0,0,0.55), 0 0 28px ${accentColor}22`,
    };
  }
  return {
    background: `${surfaceColor}E4`,
    border: `1.5px solid ${accentColor}44`,
    borderRadius: 22,
    boxShadow: '0 20px 48px rgba(0,0,0,0.42)',
  };
}

/** Renderizador compartilhado dos 6 sub-layouts detalhados, adaptado ao estilo de cada template. */
export const SubLayoutRenderer: React.FC<{
  scene: SceneItem;
  sceneIndex: number;
  totalScenes: number;
  accentColor: string;
  secondaryColor: string;
  textColor: string;
  headingFont: string;
  bodyFont: string;
  isVertical: boolean;
  styleVariant?: StyleVariant;
  isLightTheme?: boolean;
  uppercase?: boolean;
  posterizeFps?: number;
}> = ({
  scene,
  sceneIndex,
  totalScenes,
  accentColor,
  secondaryColor,
  textColor,
  headingFont,
  bodyFont,
  isVertical,
  styleVariant = 'modern',
  isLightTheme = false,
  uppercase = false,
  posterizeFps,
}) => {
  const rawFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);
  const layout = resolveLayoutVariant(scene, sceneIndex);
  const mood = resolveSceneMood(scene);
  const chartData: ChartItem[] = Array.isArray(scene.chart_data) ? scene.chart_data : [];
  const maxVal = Math.max(1, ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0))));
  const highlightWords = scene.highlight_words || [];
  const safe = getSafeZone(isVertical);
  const cardCss = renderStyledCard(styleVariant, secondaryColor, accentColor, isLightTheme);
  const moodBadgeColor = mood === 'urgent' ? '#EF4444' : mood === 'tense' ? '#F59E0B' : accentColor;
  const subColor = isLightTheme ? '#3F3F46' : `${textColor}CC`;

  const containerPadding: React.CSSProperties = isVertical
    ? {
        paddingTop: safe.top + 16,
        paddingLeft: safe.left,
        paddingRight: safe.rightLower > 120 ? 110 : safe.right,
        paddingBottom: safe.bottomContent,
      }
    : {
        paddingTop: scene.chapter_title ? safe.top + 56 : safe.top + 20,
        paddingLeft: safe.left,
        paddingRight: safe.right,
        paddingBottom: safe.bottomContent,
      };

  const renderBars = (items: ChartItem[], compact = false) => (
    <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? 10 : 14 }}>
      {items.slice(0, 4).map((item, idx) => {
        const barSpring = spring({
          frame: Math.max(0, frame - 5 - idx * 4),
          fps,
          config: { damping: 15, stiffness: 135 },
        });
        const pct = Math.min(100, Math.max(5, (Number(item.value || 0) / maxVal) * 100));
        const widthPct = interpolate(barSpring, [0, 1], [0, pct], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
        const barColor = pickSafeColor(item.color, accentColor);
        return (
          <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                gap: 12,
                fontFamily: bodyFont,
                fontSize: isVertical ? 23 : compact ? 19 : 22,
                fontWeight: 700,
                color: textColor,
              }}
            >
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{item.label}</span>
              <span style={{ color: isLightTheme ? '#171717' : barColor, flexShrink: 0 }}>
                {`${item.value}${item.unit ? ` ${item.unit}` : ''}`}
              </span>
            </div>
            <div
              style={{
                height: isLightTheme ? 16 : compact ? 12 : 16,
                borderRadius: isLightTheme ? 2 : 999,
                border: isLightTheme ? '2px solid #171717' : 'none',
                background: isLightTheme ? 'rgba(23,23,23,0.12)' : 'rgba(255,255,255,0.12)',
                overflow: 'hidden',
              }}
            >
              <div style={{ width: `${widthPct}%`, height: '100%', background: barColor, borderRadius: isLightTheme ? 0 : 999 }} />
            </div>
          </div>
        );
      })}
    </div>
  );

  // 1. CLEAN B-ROLL (modo respiro visual com lower-third discreto)
  if (layout === 'clean_broll') {
    return (
      <AbsoluteFill
        style={{
          ...containerPadding,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'flex-end',
          alignItems: 'flex-start',
        }}
      >
        <div
          style={{
            ...cardCss,
            borderLeft: `6px solid ${accentColor}`,
            padding: isVertical ? '22px 26px' : '22px 32px',
            maxWidth: isVertical ? '100%' : '68%',
            display: 'flex',
            flexDirection: 'column',
            gap: 8,
          }}
        >
          <AdaptiveText
            text={scene.headline}
            baseSize={isVertical ? 48 : 44}
            minSize={28}
            maxLines={2}
            color={textColor}
            accentColor={accentColor}
            highlightWords={highlightWords}
            fontFamily={headingFont}
            fontWeight={900}
            uppercase={uppercase}
          />
          {scene.subheadline ? (
            <AdaptiveText
              text={scene.subheadline}
              baseSize={isVertical ? 26 : 23}
              minSize={18}
              maxLines={2}
              color={subColor}
              accentColor={accentColor}
              fontFamily={headingFont}
              fontWeight={500}
            />
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  // 2. BIG STAT (número/métrica gigante com contador animado)
  if (layout === 'big_stat') {
    const rawStat = scene.stat_callout || {
      value: `${chartData[chartData.length - 1].value}${chartData[chartData.length - 1].unit || ''}`,
      label: chartData[chartData.length - 1].label,
    };
    const parsed = parseStatNumber(rawStat.value);
    const countProg = interpolate(frame, [2, 24], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    const displayValue = parsed
      ? `${parsed.prefix}${(parsed.num * countProg).toFixed(parsed.decimals)}${parsed.suffix}`
      : rawStat.value;

    return (
      <AbsoluteFill
        style={{
          ...containerPadding,
          display: 'flex',
          flexDirection: isVertical ? 'column' : 'row',
          alignItems: isVertical ? 'stretch' : 'center',
          justifyContent: 'center',
          gap: isVertical ? 28 : 44,
        }}
      >
        <div
          style={{
            ...cardCss,
            padding: isVertical ? '32px 28px' : '38px 42px',
            flex: isVertical ? '0 0 auto' : '0 0 42%',
            display: 'flex',
            flexDirection: 'column',
            alignItems: isVertical ? 'center' : 'flex-start',
            textAlign: isVertical ? 'center' : 'left',
            gap: 10,
          }}
        >
          <span
            style={{
              fontFamily: bodyFont,
              fontSize: isVertical ? 18 : 16,
              fontWeight: 800,
              letterSpacing: '0.1em',
              color: moodBadgeColor,
              textTransform: 'uppercase',
            }}
          >
            {MOOD_LABELS_PT[mood]}
          </span>
          <div
            style={{
              fontFamily: headingFont,
              fontSize: isVertical ? 116 : 112,
              fontWeight: 900,
              lineHeight: 0.96,
              color: accentColor,
              letterSpacing: '-0.03em',
              wordBreak: 'keep-all',
            }}
          >
            {displayValue}
          </div>
          <AdaptiveText
            text={rawStat.label || scene.subheadline || 'Métrica principal'}
            baseSize={isVertical ? 28 : 26}
            minSize={18}
            maxLines={2}
            color={textColor}
            accentColor={accentColor}
            fontFamily={bodyFont}
            fontWeight={700}
            textAlign={isVertical ? 'center' : 'left'}
          />
        </div>

        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 18, minWidth: 0 }}>
          <AdaptiveText
            text={scene.headline}
            baseSize={isVertical ? 54 : 58}
            minSize={30}
            maxLines={3}
            color={textColor}
            accentColor={accentColor}
            highlightWords={highlightWords}
            fontFamily={headingFont}
            fontWeight={900}
            uppercase={uppercase}
            textAlign={isVertical ? 'center' : 'left'}
            textShadow={isLightTheme ? 'none' : '0 8px 24px rgba(0,0,0,0.45)'}
          />
          {scene.subheadline ? (
            <AdaptiveText
              text={scene.subheadline}
              baseSize={isVertical ? 28 : 26}
              minSize={18}
              maxLines={2}
              color={subColor}
              accentColor={accentColor}
              fontFamily={headingFont}
              fontWeight={500}
              textAlign={isVertical ? 'center' : 'left'}
            />
          ) : null}
          {chartData.length > 0 ? (
            <div style={{ ...cardCss, padding: isVertical ? '20px 22px' : '22px 26px', marginTop: 4 }}>
              {renderBars(chartData, true)}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    );
  }

  // 3. SPLIT COMPARE (esquerda vs direita em 16:9, topo vs base em 9:16)
  if (layout === 'split_compare') {
    const [leftItem, rightItem] = chartData;
    const barProg = spring({ frame: Math.max(0, frame - 4), fps, config: { damping: 16, stiffness: 120 } });
    const lPct = Math.min(100, Math.max(8, (Number(leftItem.value || 0) / maxVal) * 100)) * barProg;
    const rPct = Math.min(100, Math.max(8, (Number(rightItem.value || 0) / maxVal) * 100)) * barProg;
    const lCol = pickSafeColor(leftItem.color, '#EF4444');
    const rCol = pickSafeColor(rightItem.color, accentColor);

    const compareCard = (item: ChartItem, col: string, pct: number, tag: string) => (
      <div
        style={{
          ...cardCss,
          borderTop: `6px solid ${col}`,
          padding: isVertical ? '24px 26px' : '32px 34px',
          flex: 1,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          gap: 14,
          minWidth: 0,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
          <span style={{ fontFamily: bodyFont, fontSize: 16, fontWeight: 800, color: col, letterSpacing: '0.08em' }}>
            {tag}
          </span>
          <strong style={{ fontFamily: headingFont, fontSize: isVertical ? 54 : 58, fontWeight: 900, color: isLightTheme ? '#171717' : col, lineHeight: 1 }}>
            {`${item.value}${item.unit || ''}`}
          </strong>
        </div>
        <AdaptiveText
          text={item.label}
          baseSize={isVertical ? 32 : 30}
          minSize={20}
          maxLines={2}
          color={textColor}
          accentColor={accentColor}
          fontFamily={headingFont}
          fontWeight={800}
        />
        <div
          style={{
            height: 16,
            borderRadius: isLightTheme ? 2 : 999,
            background: isLightTheme ? 'rgba(23,23,23,0.12)' : 'rgba(255,255,255,0.12)',
            overflow: 'hidden',
          }}
        >
          <div style={{ width: `${pct}%`, height: '100%', background: col, borderRadius: isLightTheme ? 0 : 999 }} />
        </div>
      </div>
    );

    return (
      <AbsoluteFill
        style={{
          ...containerPadding,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          gap: isVertical ? 22 : 28,
        }}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <AdaptiveText
            text={scene.headline}
            baseSize={isVertical ? 52 : 56}
            minSize={28}
            maxLines={2}
            color={textColor}
            accentColor={accentColor}
            highlightWords={highlightWords}
            fontFamily={headingFont}
            fontWeight={900}
            uppercase={uppercase}
          />
          {scene.subheadline ? (
            <AdaptiveText
              text={scene.subheadline}
              baseSize={isVertical ? 26 : 24}
              minSize={18}
              maxLines={2}
              color={subColor}
              accentColor={accentColor}
              fontFamily={headingFont}
              fontWeight={500}
            />
          ) : null}
        </div>
        <div style={{ display: 'flex', flexDirection: isVertical ? 'column' : 'row', gap: isVertical ? 18 : 26 }}>
          {compareCard(leftItem, lCol, lPct, 'COMPARATIVO A')}
          {compareCard(rightItem, rCol, rPct, 'COMPARATIVO B')}
        </div>
      </AbsoluteFill>
    );
  }

  // 4. TIMELINE STEP (progresso cronológico com marcador ativo)
  if (layout === 'timeline_step') {
    const stepsCount = Math.max(2, Math.min(5, totalScenes));
    const activeStep = Math.min(stepsCount - 1, sceneIndex);
    const clauses = String(scene.narration || '')
      .split(/[.!?;]+/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 3);

    return (
      <AbsoluteFill
        style={{
          ...containerPadding,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
          gap: 24,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          {Array.from({ length: stepsCount }).map((_, idx) => {
            const done = idx <= activeStep;
            const current = idx === activeStep;
            return (
              <React.Fragment key={idx}>
                <div
                  style={{
                    width: current ? 44 : 30,
                    height: current ? 44 : 30,
                    borderRadius: '50%',
                    background: current ? accentColor : done ? `${accentColor}55` : 'rgba(255,255,255,0.14)',
                    color: current ? '#070A0D' : textColor,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    fontFamily: bodyFont,
                    fontSize: current ? 20 : 15,
                    fontWeight: 900,
                    border: current ? `3px solid ${textColor}` : 'none',
                    flexShrink: 0,
                  }}
                >
                  {idx + 1}
                </div>
                {idx < stepsCount - 1 ? (
                  <div
                    style={{
                      flex: 1,
                      height: 5,
                      borderRadius: 999,
                      background: idx < activeStep ? accentColor : 'rgba(255,255,255,0.16)',
                    }}
                  />
                ) : null}
              </React.Fragment>
            );
          })}
        </div>

        <div style={{ ...cardCss, padding: isVertical ? '28px 26px' : '34px 40px', display: 'flex', flexDirection: 'column', gap: 16 }}>
          <AdaptiveText
            text={scene.headline}
            baseSize={isVertical ? 52 : 54}
            minSize={28}
            maxLines={2}
            color={textColor}
            accentColor={accentColor}
            highlightWords={highlightWords}
            fontFamily={headingFont}
            fontWeight={900}
            uppercase={uppercase}
          />
          {scene.subheadline ? (
            <AdaptiveText
              text={scene.subheadline}
              baseSize={isVertical ? 26 : 24}
              minSize={18}
              maxLines={2}
              color={subColor}
              accentColor={accentColor}
              fontFamily={headingFont}
              fontWeight={500}
            />
          ) : null}
          {chartData.length > 0 ? renderBars(chartData, true) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {clauses.map((line, i) => {
                const enter = spring({ frame: Math.max(0, frame - i * 6), fps, config: { damping: 16, stiffness: 150 } });
                return (
                  <div
                    key={i}
                    style={{
                      display: 'flex',
                      gap: 12,
                      alignItems: 'center',
                      opacity: enter,
                      transform: `translateX(${interpolate(enter, [0, 1], [-16, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px)`,
                    }}
                  >
                    <span style={{ fontFamily: bodyFont, fontSize: 20, fontWeight: 900, color: accentColor }}>{`0${i + 1}`}</span>
                    <AdaptiveText
                      text={line}
                      baseSize={isVertical ? 26 : 24}
                      minSize={18}
                      maxLines={2}
                      color={textColor}
                      accentColor={accentColor}
                      fontFamily={headingFont}
                      fontWeight={600}
                    />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </AbsoluteFill>
    );
  }

  // 5. DOSSIER CARD (editorial/arquivo com carimbo de mood e bullets progressivos)
  if (layout === 'dossier_card') {
    const bullets = String(scene.narration || '')
      .split(/[.!?;]+/)
      .map((s) => s.trim())
      .filter(Boolean)
      .slice(0, 3);

    return (
      <AbsoluteFill
        style={{
          ...containerPadding,
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
        }}
      >
        <div
          style={{
            ...cardCss,
            borderLeft: `8px solid ${moodBadgeColor}`,
            padding: isVertical ? '30px 28px' : '38px 44px',
            maxWidth: isVertical ? '100%' : '82%',
            display: 'flex',
            flexDirection: 'column',
            gap: 18,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <span
              style={{
                fontFamily: bodyFont,
                fontSize: 16,
                fontWeight: 800,
                letterSpacing: '0.12em',
                padding: '6px 14px',
                borderRadius: isLightTheme ? 2 : 8,
                background: `${moodBadgeColor}26`,
                border: `1.5px solid ${moodBadgeColor}`,
                color: isLightTheme ? '#171717' : moodBadgeColor,
                textTransform: 'uppercase',
              }}
            >
              {`${MOOD_LABELS_PT[mood]} · REGISTRO ${String(sceneIndex + 1).padStart(2, '0')}`}
            </span>
          </div>
          <AdaptiveText
            text={scene.headline}
            baseSize={isVertical ? 54 : 56}
            minSize={28}
            maxLines={3}
            color={textColor}
            accentColor={accentColor}
            highlightWords={highlightWords}
            fontFamily={headingFont}
            fontWeight={900}
            uppercase={uppercase}
          />
          {scene.subheadline ? (
            <AdaptiveText
              text={scene.subheadline}
              baseSize={isVertical ? 28 : 25}
              minSize={18}
              maxLines={2}
              color={subColor}
              accentColor={accentColor}
              fontFamily={headingFont}
              fontWeight={500}
            />
          ) : null}
          {chartData.length > 0 ? renderBars(chartData, true) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {bullets.map((b, i) => {
                const enter = spring({ frame: Math.max(0, frame - 4 - i * 6), fps, config: { damping: 16, stiffness: 150 } });
                return (
                  <div
                    key={i}
                    style={{
                      padding: '12px 16px',
                      borderRadius: isLightTheme ? 4 : 10,
                      background: isLightTheme ? 'rgba(23,23,23,0.06)' : 'rgba(255,255,255,0.05)',
                      borderLeft: `3px solid ${accentColor}`,
                      opacity: enter,
                    }}
                  >
                    <AdaptiveText
                      text={b}
                      baseSize={isVertical ? 24 : 22}
                      minSize={17}
                      maxLines={2}
                      color={textColor}
                      accentColor={accentColor}
                      highlightWords={highlightWords}
                      fontFamily={headingFont}
                      fontWeight={600}
                    />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </AbsoluteFill>
    );
  }

  // 6. HERO TEXT (impacto tipográfico central com linha animada + highlight_words)
  const lineGrow = spring({ frame: Math.max(0, frame - 2), fps, config: { damping: 16, stiffness: 140 } });
  return (
    <AbsoluteFill
      style={{
        ...containerPadding,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        alignItems: isVertical ? 'center' : 'flex-start',
        gap: 20,
      }}
    >
      <div
        style={{
          height: 8,
          width: `${Math.round(interpolate(lineGrow, [0, 1], [0, isVertical ? 44 : 26], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }))}%`,
          borderRadius: 999,
          background: accentColor,
        }}
      />
      <AdaptiveText
        text={scene.headline}
        baseSize={isVertical ? 76 : 78}
        minSize={36}
        maxLines={3}
        color={textColor}
        accentColor={accentColor}
        highlightWords={highlightWords}
        fontFamily={headingFont}
        fontWeight={900}
        uppercase={uppercase}
        textAlign={isVertical ? 'center' : 'left'}
        textShadow={isLightTheme ? 'none' : '0 10px 30px rgba(0,0,0,0.52)'}
        style={{ maxWidth: isVertical ? '100%' : '84%' }}
      />
      {scene.subheadline ? (
        <AdaptiveText
          text={scene.subheadline}
          baseSize={isVertical ? 34 : 32}
          minSize={20}
          maxLines={2}
          color={subColor}
          accentColor={accentColor}
          highlightWords={highlightWords}
          fontFamily={headingFont}
          fontWeight={600}
          textAlign={isVertical ? 'center' : 'left'}
          style={{ maxWidth: isVertical ? '100%' : '74%' }}
        />
      ) : null}
      {chartData.length > 0 ? (
        <div style={{ ...cardCss, width: '100%', maxWidth: isVertical ? '100%' : 820, padding: '22px 26px', marginTop: 6 }}>
          {renderBars(chartData, true)}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
