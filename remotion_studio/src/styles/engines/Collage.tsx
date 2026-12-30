import React from 'react';
import type { EngineProps } from '../types';
import {
  EdgeFilter, Halftone, easeOut, linePath, Mark, SceneVisual, SvgText, center, circlePath, clamp01, fitText, hash, inset, lerp, mix, popOut, progress,
  readable, rectPath, sceneData, spokenAt, splitContent, useGsapFrame,
} from '../primitives';

/** Retalhos do fundo: x, y, largura e altura em fração da tela, e giro. */
const SCRAPS: [number, number, number, number, number][] = [
  [-0.08, 0.02, 0.42, 0.24, -7], [0.72, -0.03, 0.4, 0.2, 9], [0.62, 0.34, 0.46, 0.26, -5], [-0.12, 0.62, 0.4, 0.24, 6], [0.7, 0.74, 0.4, 0.2, -10], [0.2, 0.8, 0.36, 0.18, 4],
];

/** Pedaço de papel rasgado: bordas irregulares, sempre iguais para a mesma semente. */
function tornPath(w: number, h: number, seed: number): string {
  const n = Math.max(6, Math.round(w / 60));
  const edge = (y: number, salt: number) => Array.from({ length: n + 1 }, (_, i) => [(w * i) / n, y + (hash(seed + salt, i) - 0.5) * 34] as [number, number]);
  return `${linePath([...edge(0, 1), ...edge(h, 2).reverse()])} Z`;
}

/** Colagem editorial: papel recortado que salta, marca-texto e linha vermelha ligando manchete e prova. */
export const CollageEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, duration, beats, words, broll }) => {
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

  // Câmera lenta: cada camada de papel anda um tanto, e a manchete quase não sai do lugar.
  const roll = clamp01(frame / Math.max(1, duration)) * 2 - 1;
  const side = index % 2 ? -1 : 1;
  const layer = (depth: number) => `translate(${W / 2 + roll * side * 26 * depth} ${H / 2 - roll * 12 * depth}) scale(${1 + 0.02 * (roll + 1) * depth}) translate(${-W / 2} ${-H / 2})`;
  // Marca-texto: cada palavra é riscada quando é dita; sem citação, junto da construção do visual.
  const swipe = (word: string) => {
    const said = spokenAt(words, word);
    return said === null ? progress(beats.build, 0, 0.35) : easeOut((frame - Math.min(said, duration * 0.6)) / (0.3 * fps));
  };
  const notes = data.kind === 'icon' && variant !== 'sticker' ? data.highlights.slice(0, 3) : [];
  const m = center(visual);
  const small = notes.length ? inset(visual, visual.w * 0.15, visual.h * 0.1) : visual;
  const spots = notes.map((note, i) => {
    const w = visual.w * 0.36;
    const x = i === 1 ? visual.x + visual.w - w : visual.x;
    const y = i === 2 ? visual.y + visual.h - 56 : visual.y + 26;
    const said = spokenAt(words, note);
    const start = Math.min(said ?? duration * 0.3 + i * 0.5 * fps, duration * 0.62);
    return { note, x, y, w, k: progress(frame, start, start + 0.45 * fps) };
  });
  const pen = readable(p.accent2, p.surface, 3);
  const loop = data.kind === 'metric' ? { x: m.x, y: visual.y + visual.h * 0.31, rx: visual.w * 0.44, ry: visual.h * 0.25 } : null;

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      <defs>
        <EdgeFilter id="vf-cut" edge={style.edge} W={W} H={H} seed={seed} shadow tight />
        <Halftone id="vf-tone" color={mix(p.surface, p.ink, 0.2)} />
      </defs>

      {variant === 'sticker' || broll ? null : (
        <g transform={layer(0.4)}>
          <g filter="url(#vf-cut)">
            {SCRAPS.map(([u, v, w, h, turn], i) => (
              <g key={i} transform={`translate(${W * u} ${H * v}) rotate(${turn + (hash(seed, i) - 0.5) * 8})`}>
                <path d={tornPath(W * w, H * h, seed + i)} fill={mix(p.bg, [p.surface, p.muted, p.accent2][i % 3], [0.6, 0.35, 0.3][i % 3])} />
                {i % 3 === 0 ? <path d={Array.from({ length: 9 }, (_, k) => `M${W * w * 0.08},${H * h * (0.12 + k * 0.09)} h${W * w * (0.78 - 0.3 * hash(k, i))}`).join(' ')} stroke={mix(p.bg, p.ink, 0.3)} strokeWidth={6} /> : null}
              </g>
            ))}
          </g>
        </g>
      )}
      {variant === 'shapes' && !broll
        ? [0, 1, 2].map((i) => (
            <path key={i} filter="url(#vf-cut)" d={circlePath(lerp(0, W, hash(seed, i)), lerp(H * 0.15, H * 0.9, hash(seed, i + 4)), W * (0.16 + 0.1 * hash(i, 8)))} fill={[p.accent, p.accent2, p.muted][i]} opacity={beats.hook} />
          ))
        : null}

      <g transform={layer(1)}>
      <g transform={`rotate(${tilt + sway} ${c.x} ${c.y})`} opacity={clamp01(rise * 4)}>
        <g transform={variant === 'popup' ? `translate(0 ${pic.y + pic.h}) scale(1 ${Math.max(0.02, rise)}) translate(0 ${-(pic.y + pic.h)})` : `translate(${c.x} ${c.y}) scale(${0.72 + 0.28 * rise}) translate(${-c.x} ${-c.y})`}>
          {variant === 'sticker' ? null : (
            <path filter="url(#vf-cut)" transform={`rotate(-2.6 ${c.x} ${c.y})`} d={rectPath(pic.x + 6, pic.y + 14, pic.w - 12, pic.h - 6, 0)} fill={variant === 'map' ? p.accent2 : p.accent} />
          )}
          <path filter="url(#vf-cut)" d={rectPath(pic.x, pic.y, pic.w, pic.h, round)} fill={p.surface} {...outline} />
          {variant === 'map' && data.kind !== 'map' ? <rect x={pic.x + 20} y={pic.y + 20} width={pic.w - 40} height={pic.h - 40} fill="url(#vf-tone)" opacity={0.35} /> : null}
          <SceneVisual data={data} box={small} t={beats.build} pulse={beats.emphasis} look={{ style, on: p.surface, sketch: 0, stroke: 8, seed }} />
          {spots.map(({ note, x, y, w, k }, i) => {
            const tip: [number, number] = [m.x + (i === 1 ? 1 : -1) * small.w * 0.27, m.y + (i === 2 ? 1 : -1) * small.h * 0.33];
            const from: [number, number] = [x + w * (i === 1 ? 0.4 : 0.6), y + (i === 2 ? -6 : 62)];
            return (
              <g key={note}>
                <Mark d={`M${from[0]},${from[1]} Q${from[0]},${tip[1]} ${tip[0]},${tip[1]}`} stroke={pen} width={5} sketch={0.8} seed={seed + i} progress={progress(k, 0.4, 1)} />
                <g opacity={clamp01(k * 3)}>
                  <SvgText text={note} box={{ x, y, w, h: 54 }} family={style.fonts.body} maxSize={36} color={readable(p.ink, p.surface)} align={'center'} valign="middle" />
                </g>
              </g>
            );
          })}
          {loop ? <Mark d={`${circlePath(loop.x, loop.y, loop.rx, loop.ry)} ${circlePath(loop.x + 6, loop.y - 4, loop.rx * 1.02, loop.ry * 0.95)}`} stroke={pen} width={6} sketch={1.4} seed={seed} progress={beats.emphasis} /> : null}
        </g>
        {data.callout ? (
          <g opacity={beats.payoff} transform={`translate(0 ${(1 - popOut(beats.payoff)) * 40})`}>
            <path filter="url(#vf-cut)" d={rectPath(inner.x, inner.y + inner.h - 92, inner.w, 104, round / 2)} fill={p.ink} />
            <SvgText text={data.callout} box={{ x: inner.x + 28, y: inner.y + inner.h - 84, w: inner.w - 56, h: 88 }} family={style.fonts.body} maxSize={42} color={readable(p.surface, p.ink)} align="center" valign="middle" />
          </g>
        ) : null}
        {variant === 'map' ? <rect x={c.x - 95} y={pic.y - 20} width={190} height={44} fill={p.accent} opacity={0.75} transform={`rotate(-3 ${c.x} ${pic.y})`} /> : null}
      </g>
      </g>

      {variant === 'sticker' ? null : (
        <g transform={layer(1.6)}>
          <g filter="url(#vf-cut)">
            <path d={tornPath(W * 1.3, H * 0.2, seed + 40)} transform={`translate(${-W * 0.15} ${vertical ? H * 0.88 : H * 0.965}) rotate(-1.5)`} fill={mix(p.bg, p.accent2, 0.55)} />
            <path d={tornPath(W * 1.3, H * 0.2, seed + 41)} transform={`translate(${-W * 0.15} ${vertical ? H * 0.92 : H * 0.985}) rotate(1.2)`} fill={p.surface} />
          </g>
        </g>
      )}

      <g transform={layer(0.45)}>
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
          marker={p.accent} markerProgress={swipe} reveal={beats.title}
        />
      </g>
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
