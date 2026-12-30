import React from 'react';
import type { EngineProps } from '../types';
import {
  EdgeFilter, Halftone, Mark, SceneVisual, SvgText, center, circlePath, clamp01, fitText, hash, inset, lerp, mix, popOut, progress,
  readable, rectPath, sceneData, splitContent, useGsapFrame,
} from '../primitives';

/** Colagem editorial: papel recortado que salta, marca-texto e linha vermelha ligando manchete e prova. */
export const CollageEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, beats }) => {
  const { W, H, vertical } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const { title, stage } = splitContent(layout, 0.32);
  const variant = style.variant;
  const seed = index * 17 + 3;
  const sway = Math.sin(frame / 38) * 0.35;
  const drop = useGsapFrame({ y: -90, turn: -7 }, (tl, s) => {
    tl.to(s, { y: 0, turn: 0, duration: 0.55, ease: 'back.out(1.5)' });
  });
  const settle = index === 0 ? { y: 0, turn: 0 } : drop;

  const pad = 34;
  const fit = fitText(data.headline, style.fonts.heading, title.w - pad * 2 - 10, title.h - 90, vertical ? 92 : 88);
  const cardH = fit.height + pad * 2;
  const cardW = variant === 'sticker' ? Math.max(fit.width + pad * 2, 420) : title.w;
  const ty = vertical ? title.y + 26 : title.y + (title.h - cardH) / 2 - (data.sub || data.callout ? 60 : 0);
  const card = { x: title.x, y: ty, w: cardW, h: cardH };
  const pic = inset(stage, 14, vertical ? 26 : 34);
  const inner = inset(pic, variant === 'map' && data.kind === 'map' ? 22 : 48, variant === 'map' && data.kind === 'map' ? 22 : 40);
  const noteH = data.callout ? 118 : 0;
  const visual = { ...inner, h: inner.h - noteH };
  const rise = popOut(progress(beats.build, 0, 0.3));
  const tilt = (hash(seed) - 0.5) * 2.4;
  const c = center(pic);
  const round = variant === 'sticker' ? 44 : 0;
  const outline = variant === 'sticker' ? { stroke: '#FFFFFF', strokeWidth: 14 } : {};
  const kicker = scene.chapter_title || (vertical ? '' : data.sub);

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      <defs>
        <EdgeFilter id="vf-cut" edge={style.edge} W={W} H={H} seed={seed} shadow tight />
        <Halftone id="vf-tone" color={mix(p.surface, p.ink, 0.2)} />
      </defs>

      {variant === 'shapes'
        ? [0, 1, 2].map((i) => (
            <path key={i} filter="url(#vf-cut)" d={circlePath(lerp(0, W, hash(seed, i)), lerp(H * 0.15, H * 0.9, hash(seed, i + 4)), W * (0.16 + 0.1 * hash(i, 8)))} fill={[p.accent, p.accent2, p.muted][i]} opacity={beats.hook} />
          ))
        : null}

      <g transform={`rotate(${tilt + sway} ${c.x} ${c.y})`} opacity={clamp01(rise * 4)}>
        <g transform={variant === 'popup' ? `translate(0 ${pic.y + pic.h}) scale(1 ${Math.max(0.02, rise)}) translate(0 ${-(pic.y + pic.h)})` : `translate(${c.x} ${c.y}) scale(${0.72 + 0.28 * rise}) translate(${-c.x} ${-c.y})`}>
          {variant === 'sticker' ? null : (
            <path filter="url(#vf-cut)" transform={`rotate(-2.6 ${c.x} ${c.y})`} d={rectPath(pic.x + 6, pic.y + 14, pic.w - 12, pic.h - 6, 0)} fill={variant === 'map' ? p.accent2 : p.accent} />
          )}
          <path filter="url(#vf-cut)" d={rectPath(pic.x, pic.y, pic.w, pic.h, round)} fill={p.surface} {...outline} />
          {variant === 'map' && data.kind !== 'map' ? <rect x={pic.x + 20} y={pic.y + 20} width={pic.w - 40} height={pic.h - 40} fill="url(#vf-tone)" opacity={0.35} /> : null}
          <SceneVisual data={data} box={visual} t={beats.build} pulse={beats.emphasis} look={{ style, on: p.surface, sketch: 0, stroke: 8, seed }} />
        </g>
        {data.callout ? (
          <g opacity={beats.payoff} transform={`translate(0 ${(1 - popOut(beats.payoff)) * 40})`}>
            <path filter="url(#vf-cut)" d={rectPath(inner.x, inner.y + inner.h - 92, inner.w, 104, round / 2)} fill={p.ink} />
            <SvgText text={data.callout} box={{ x: inner.x + 28, y: inner.y + inner.h - 84, w: inner.w - 56, h: 88 }} family={style.fonts.body} maxSize={42} color={readable(p.surface, p.ink)} align="center" valign="middle" />
          </g>
        ) : null}
        {variant === 'map' ? <rect x={c.x - 95} y={pic.y - 20} width={190} height={44} fill={p.accent} opacity={0.75} transform={`rotate(-3 ${c.x} ${pic.y})`} /> : null}
      </g>

      <g transform={`translate(0 ${settle.y}) rotate(${settle.turn - tilt * 0.5} ${card.x} ${card.y})`} opacity={beats.hook}>
        <path filter="url(#vf-cut)" d={rectPath(card.x, card.y, card.w, card.h, round)} fill={p.surface} {...outline} />
        {kicker ? (
          <g>
            <path d={rectPath(card.x + 20, card.y - 34, Math.min(card.w - 40, fitText(kicker, style.fonts.body, card.w - 90, 34, 28).width + 40), 50)} fill={p.accent2} />
            <SvgText text={kicker} box={{ x: card.x + 40, y: card.y - 27, w: card.w - 90, h: 36 }} family={style.fonts.body} maxSize={28} color={readable(p.surface, p.accent2)} />
          </g>
        ) : null}
        <SvgText
          text={data.headline} box={{ x: card.x + pad, y: card.y + pad, w: title.w - pad * 2 - 10, h: title.h - 90 }} family={style.fonts.heading}
          maxSize={fit.size} color={readable(p.ink, p.surface)} highlight={data.highlights} highlightColor={readable(p.ink, p.accent)}
          marker={p.accent} markerProgress={progress(beats.build, 0, 0.35)} reveal={beats.title}
        />
      </g>
      {variant === 'map' ? (
        <Mark
          d={vertical
            ? `M${card.x + 60},${card.y + card.h + 6} C${card.x + 20},${card.y + card.h + 70} ${card.x + 200},${pic.y - 40} ${card.x + 150},${pic.y + 34}`
            : `M${card.x + card.w - 30},${card.y + card.h + 8} C${card.x + card.w + 40},${card.y + card.h + 90} ${pic.x - 80},${pic.y + pic.h * 0.75} ${pic.x + 20},${pic.y + pic.h * 0.7}`}
          stroke={p.accent2} width={9} progress={progress(beats.build, 0.1, 0.6)}
        />
      ) : null}
    </svg>
  );
};
