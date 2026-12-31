import React from 'react';
import { SceneVisual, SvgText, clamp01, fitText, inset, popOut, progress, readable, rectPath } from '../primitives';
import type { EngineProps } from '../types';
import { usePen } from '../stage2d/Ink';
import { LottieMark } from '../stage2d/LottieMark';
import { AlertBanner, HudFx } from '../stage2d/PropsAndFx2D';
import { fxAt } from './timeline';
import type { StageView } from './useStage';

/** Rótulos das metades do palco dividido. */
export const SPLIT_FX = [
  { type: 'particles_bounce', label: 'Alfa', tint: '#FFB020', back: '#2B2414' },
  { type: 'beam_pierce', label: 'Gama', tint: '#C77DFF', back: '#22133F' },
] as const;

/**
 * Manchete, tarja, painéis e rótulos: fixos na tela e dentro da área segura.
 * Fica fora do grupo da câmera nos dois motores, então zoom e pan nunca movem estes elementos.
 */
export const StageHud: React.FC<EngineProps & { view: StageView; back: string; dark: boolean; band?: boolean }> = ({ view, back, dark, band = false, style, layout, index, beats }) => {
  const { skin } = usePen();
  const p = style.palette;
  const { content: c } = layout;
  const { data, plan, sec, title, fit, banner, bannerText, split, free, half } = view;
  const reveal = progress(sec, plan.delay, plan.delay + 0.5);
  const alert = fxAt(plan, 'alert_banner', sec);
  const hazard = plan.fx.some((f) => f.type === 'alert_banner');
  const alertAt = hazard ? alert?.enter ?? 0 : plan.delay ? progress(sec, plan.delay + 0.6, plan.delay + 0.95) : beats.payoff;
  const titleReveal = plan.delay ? reveal : beats.title;
  // Contorno sempre no tom oposto ao da letra: a manchete passa por cima de porta, parede e céu.
  const ink = dark ? '#FFFFFF' : readable(p.ink, back || skin.sky);
  return (
    <>
      {split ? SPLIT_FX.map((side, i) => {
        const label = plan.fx.find((f) => f.type === side.type)?.label || side.label;
        const y = free + i * half;
        const tag = fitText(label, style.fonts.heading, c.w - 60, 50, 40);
        return (
          <g key={side.type}>
            <path d={rectPath(c.x, y + 14, tag.width + 52, 58, 29)} fill={side.tint} />
            <SvgText text={label} box={{ x: c.x + 26, y: y + 18, w: tag.width + 4, h: 50 }} family={style.fonts.heading} maxSize={tag.size} color="#15121F" valign="middle" />
          </g>
        );
      }) : null}

      {view.panels.map((type, i) => {
        const box = view.panelBoxes[i];
        if (type !== 'visual') return <HudFx key={type} type={type} box={box} style={style} plan={plan} sec={sec} />;
        const rise = popOut(progress(beats.build, 0, 0.25)) * (plan.delay ? reveal : 1);
        const cx = box.x + box.w / 2;
        return (
          <g key={type} opacity={clamp01(rise * 3)} transform={`translate(${cx} ${box.y + box.h}) scale(${rise}) translate(${-cx} ${-(box.y + box.h)})`}>
            <path d={rectPath(box.x, box.y, box.w, box.h, 28)} fill={p.surface} stroke={skin.line} strokeWidth={6} />
            <SceneVisual data={data} box={inset(box, 40, 24)} t={progress(beats.build, 0.15, 1)} pulse={beats.emphasis} look={{ style, on: p.surface, sketch: skin.sketch, stroke: 8, seed: index * 11 + 2 }} />
          </g>
        );
      })}

      {bannerText ? <AlertBanner box={banner} text={bannerText} enter={alertAt} sec={sec} style={style} hazard={hazard} /> : null}
      {hazard && bannerText && alertAt > 0 ? <LottieMark id={data.lottie || 'alert_pulse'} x={banner.x + 66} y={banner.y + banner.h / 2} size={124} sec={sec} opacity={clamp01(alertAt * 3)} /> : null}
      {/* Gancho e loop sem tarja: a marca do roteador fica abaixo da manchete. */}
      {!hazard && data.lottie ? <LottieMark id={data.lottie} x={c.x + c.w - 80} y={title.y + fit.height + (bannerText ? banner.h : 0) + 90} size={120} sec={sec} opacity={clamp01(titleReveal * 3)} /> : null}
      {band && data.headline ? (
        <g opacity={clamp01(titleReveal * 4)}>
          <rect y={title.y - 12} width={layout.W} height={fit.height + 22} fill="#05040F" opacity={0.72} />
          <path d={`M0,${title.y - 12} H${layout.W} M0,${title.y + fit.height + 10} H${layout.W}`} stroke={p.accent} strokeWidth={5} />
        </g>
      ) : null}
      <SvgText
        text={data.headline} box={{ ...title, h: fit.height + 4 }} family={style.fonts.heading} maxSize={fit.size} color={ink} align="center"
        highlight={data.highlights} highlightColor={dark ? '#FFD21F' : readable(p.ink, p.accent)} marker={dark ? undefined : p.accent}
        markerProgress={progress(beats.build, 0, 0.35)} reveal={titleReveal}
        stroke={dark ? '#05070F' : readable('#FFFFFF', ink)} strokeWidth={fit.size * (dark ? 0.18 : 0.16)}
      />
    </>
  );
};
