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

export const ScreenShaderOverlay: React.FC<{
  shader?: ShaderParams;
  cutGlitch?: number;
  subtleForHud?: boolean;
}> = ({ shader, cutGlitch = 0, subtleForHud = false }) => {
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
  const timeSec = frame / Math.max(1, fps);

  // Deslocamento determinístico por frame para grão/glitch
  const grainShiftX = (frame * 37) % 120;
  const grainShiftY = (frame * 53) % 120;
  const spotX = 50 + Math.sin(timeSec * 0.65) * 16;
  const spotY = 46 + Math.cos(timeSec * 0.45) * 10;

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', zIndex: 40, overflow: 'hidden' }}>
      {/* Halftone / Papel tátil (Vox Editorial) */}
      {halftone > 0.01 ? (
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
      {dithering > 0.05 ? (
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
      {scanlines > 0.01 ? (
        <AbsoluteFill
          style={{
            backgroundImage:
              'repeating-linear-gradient(0deg, rgba(0,0,0,0.42) 0px, rgba(0,0,0,0.42) 1px, transparent 1px, transparent 4px)',
            opacity: scanlines * 0.85,
          }}
        />
      ) : null}

      {/* Holofote tungstênio animado (Noir) */}
      {spotlight > 0.01 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at ${spotX}% ${spotY}%, rgba(255, 224, 178, ${
              spotlight * 0.16
            }) 0%, transparent 45%, rgba(0,0,0,${spotlight * 0.52}) 100%)`,
          }}
        />
      ) : null}

      {/* Film grain determinístico via SVG feTurbulence */}
      {grain > 0.01 ? (
        <AbsoluteFill style={{ opacity: grain * 0.34, mixBlendMode: 'overlay' }}>
          <svg
            width="120%"
            height="120%"
            style={{
              transform: `translate(-${grainShiftX}px, -${grainShiftY}px)`,
            }}
          >
            <filter id={`vf-grain-${frame % 12}`}>
              <feTurbulence
                type="fractalNoise"
                baseFrequency="0.82"
                numOctaves="2"
                seed={(frame % 97) + 1}
              />
            </filter>
            <rect
              width="100%"
              height="100%"
              filter={`url(#vf-grain-${frame % 12})`}
            />
          </svg>
        </AbsoluteFill>
      ) : null}

      {/* Pulso de aberração cromática / glitch nos cortes */}
      {cutGlitch > 0.01 || chroma > 0.25 ? (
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
      {crt > 0.01 ? (
        <AbsoluteFill
          style={{
            borderRadius: `${Math.round(crt * 68)}px`,
            boxShadow: `inset 0 0 ${Math.round(40 + crt * 90)}px rgba(0,0,0,0.75)`,
          }}
        />
      ) : null}

      {/* Vinheta */}
      {vignette > 0.01 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at center, transparent 44%, rgba(0,0,0,${
              vignette * 0.78
            }) 100%)`,
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};
