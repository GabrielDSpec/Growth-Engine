import React from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import type { ShaderParams } from '../types';

export function getPosterizedFrame(
  frame: number,
  fps: number,
  posterizeFps?: number
): number {
  if (!posterizeFps || posterizeFps <= 0 || posterizeFps >= fps) {
    return frame;
  }
  const step = Math.max(1, Math.round(fps / posterizeFps));
  return Math.floor(frame / step) * step;
}

// Textura leve de grão estática (substitui SVG feTurbulence dinâmico que sobrecarrega o Chromium)
const STATIC_GRAIN_DATA_URI =
  "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='128' height='128'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='128' height='128' filter='url(%23n)' opacity='0.9'/%3E%3C/svg%3E\")";

export const ScreenShaderOverlay: React.FC<{
  shader?: ShaderParams;
  cutGlitch?: number;
  subtleForHud?: boolean;
  isVertical?: boolean;
  zIndex?: number;
  hudOnly?: boolean;
}> = ({ shader, cutGlitch = 0, subtleForHud = false, isVertical = false, zIndex = 40, hudOnly = false }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  if (!shader || shader.mode === 'none') {
    return null;
  }

  const mult = subtleForHud ? 0.45 : 1.0;
  const grain = Math.min(1, Math.max(0, Number(shader.grain || 0))) * mult;
  const vignette = Math.min(1, Math.max(0, Number(shader.vignette || 0))) * mult;
  const scanlines = Math.min(1, Math.max(0, Number(shader.scanlines || 0))) * mult;
  const halftone = Math.min(1, Math.max(0, Number(shader.halftone || 0))) * mult;
  const dithering = Math.min(1, Math.max(0, Number(shader.dithering || 0))) * mult;
  const spotlight = Math.min(1, Math.max(0, Number(shader.spotlight || 0))) * mult;
  const crt = Math.min(1, Math.max(0, Number(shader.crtCurvature || 0))) * mult;
  const chroma = Math.min(1, Math.max(0, Number(shader.chromaticAberration || 0))) * mult;
  const tealOrange = Math.min(1, Math.max(0, Number(shader.tealOrange || 0))) * mult;
  const nightVision = Math.min(1, Math.max(0, Number(shader.nightVision || 0))) * mult;
  const letterbox = Number(shader.letterbox || 0) > 0.5 && !isVertical;
  const cctvHud = Number(shader.cctvHud || 0) > 0.5;
  const timeSec = frame / Math.max(1, fps);
  const totalSecs = Math.floor(timeSec);
  const mm = String(Math.floor(totalSecs / 60)).padStart(2, '0');
  const ss = String(totalSecs % 60).padStart(2, '0');
  const ff = String(frame % Math.max(1, Math.round(fps))).padStart(2, '0');
  const recOn = Math.floor(frame / Math.max(1, Math.round(fps / 2))) % 2 === 0;

  // Deslocamento determinístico por frame para grão/glitch
  const grainShiftX = (frame * 37) % 120;
  const grainShiftY = (frame * 53) % 120;
  const spotX = 50 + Math.sin(timeSec * 0.65) * 16;
  const spotY = 46 + Math.cos(timeSec * 0.45) * 10;

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', zIndex, overflow: 'hidden' }}>
      {/* Halftone / Papel tátil (Vox Editorial) */}
      {!hudOnly && halftone > 0.01 ? (
        <AbsoluteFill
          style={{
            backgroundImage:
              'radial-gradient(rgba(20, 20, 18, 0.24) 1.2px, transparent 1.2px)',
            backgroundSize: '8px 8px',
            opacity: halftone * 0.65,
            mixBlendMode: 'multiply',
          }}
        />
      ) : null}

      {/* Grade Bayer/Pixel para 2D */}
      {!hudOnly && dithering > 0.05 ? (
        <AbsoluteFill
          style={{
            backgroundImage:
              'repeating-conic-gradient(rgba(0,0,0,0.16) 0% 25%, transparent 0% 50%)',
            backgroundSize: '6px 6px',
            opacity: dithering * 0.48,
          }}
        />
      ) : null}

      {/* Scanlines CRT / Tech */}
      {!hudOnly && scanlines > 0.01 ? (
        <AbsoluteFill
          style={{
            backgroundImage:
              'repeating-linear-gradient(0deg, rgba(0,0,0,0.42) 0px, rgba(0,0,0,0.42) 1px, transparent 1px, transparent 4px)',
            opacity: scanlines * 0.85,
          }}
        />
      ) : null}

      {/* Holofote tungstênio animado (Noir) */}
      {!hudOnly && spotlight > 0.01 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at ${spotX}% ${spotY}%, rgba(255, 224, 178, ${
              spotlight * 0.16
            }) 0%, transparent 45%, rgba(0,0,0,${spotlight * 0.52}) 100%)`,
          }}
        />
      ) : null}

      {/* Film grain leve determinístico por deslocamento CSS (zero rasterização SVG/frame) */}
      {!hudOnly && grain > 0.01 ? (
        <AbsoluteFill
          style={{
            backgroundImage: STATIC_GRAIN_DATA_URI,
            backgroundRepeat: 'repeat',
            backgroundSize: '128px 128px',
            backgroundPosition: `${grainShiftX}px ${grainShiftY}px`,
            opacity: Math.min(0.16, grain * 0.24),
            mixBlendMode: 'overlay',
          }}
        />
      ) : null}

      {/* Pulso de aberração cromática / glitch nos cortes */}
      {!hudOnly && (cutGlitch > 0.01 || chroma > 0.25) ? (
        <AbsoluteFill
          style={{
            boxShadow: `inset ${Math.round((chroma * 6 + cutGlitch * 14))}px 0 0 rgba(255,0,72,${
              Math.min(0.45, chroma * 0.22 + cutGlitch * 0.35)
            }), inset -${Math.round((chroma * 6 + cutGlitch * 14))}px 0 0 rgba(0,224,255,${
              Math.min(0.45, chroma * 0.22 + cutGlitch * 0.35)
            })`,
            background:
              cutGlitch > 0.01
                ? `repeating-linear-gradient(0deg, transparent 0px, transparent 18px, rgba(255,255,255,${
                    cutGlitch * 0.14
                  }) 18px, rgba(255,255,255,${cutGlitch * 0.14}) 22px)`
                : 'none',
          }}
        />
      ) : null}

      {/* Moldura CRT sutil */}
      {!hudOnly && crt > 0.01 ? (
        <AbsoluteFill
          style={{
            borderRadius: `${Math.round(crt * 68)}px`,
            boxShadow: `inset 0 0 ${Math.round(40 + crt * 90)}px rgba(0,0,0,0.75)`,
          }}
        />
      ) : null}

      {/* Teal & Orange cinematic grading */}
      {!hudOnly && tealOrange > 0.01 ? (
        <AbsoluteFill
          style={{
            background:
              'linear-gradient(135deg, rgba(14, 116, 144, 0.16) 0%, transparent 50%, rgba(249, 115, 22, 0.16) 100%)',
            mixBlendMode: 'soft-light',
            opacity: tealOrange,
          }}
        />
      ) : null}

      {/* Night Vision / CCTV green tint */}
      {!hudOnly && nightVision > 0.01 ? (
        <AbsoluteFill
          style={{
            background: 'rgba(22, 163, 74, 0.14)',
            mixBlendMode: 'color',
            opacity: nightVision,
          }}
        />
      ) : null}

      {/* Vinheta */}
      {!hudOnly && vignette > 0.01 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at center, transparent 44%, rgba(0,0,0,${
              vignette * 0.78
            }) 100%)`,
          }}
        />
      ) : null}

      {/* Letterbox cinematográfico sutil em 16:9 */}
      {letterbox ? (
        <>
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: 42, background: '#000' }} />
          <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: 42, background: '#000' }} />
        </>
      ) : null}

      {/* HUD ● REC + timecode CCTV animado */}
      {cctvHud ? (
        <div
          style={{
            position: 'absolute',
            top: isVertical ? 64 : 26,
            left: isVertical ? 36 : 36,
            right: isVertical ? 36 : 36,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            fontFamily: 'DM Mono, Consolas, monospace',
            fontSize: isVertical ? 22 : 18,
            fontWeight: 700,
            color: '#DCFCE7',
            textShadow: '0 2px 10px rgba(0,0,0,0.85)',
          }}
        >
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}>
            <span
              style={{
                width: 14,
                height: 14,
                borderRadius: '50%',
                background: '#EF4444',
                opacity: recOn ? 1 : 0.2,
                boxShadow: '0 0 12px #EF4444',
              }}
            />
            REC · CAM-04
          </span>
          <span>{`00:${mm}:${ss}:${ff}`}</span>
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
