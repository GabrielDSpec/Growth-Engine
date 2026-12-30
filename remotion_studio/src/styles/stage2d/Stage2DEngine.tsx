import React, { useMemo } from 'react';
import { EdgeFilter, SceneVisual, SvgText, clamp01, easeOut, fitText, inset, popOut, progress, readable, rectPath, sceneData } from '../primitives';
import { cameraAt, cameraTransform, type CameraRig } from '../stage/camera';
import { HUD_FX } from '../stage/contract';
import { actorAt, deriveStage, findActor, fxAt, resolveStage, speakerId, type ActorPlan, type StageGeo, type StagePlan } from '../stage/timeline';
import { mouthAt } from '../stage/words';
import type { Box, EngineProps } from '../types';
import { PenContext, type Pen } from './Ink';
import { AlertBanner, FxBehind, FxFront, HudFx, Rays } from './PropsAndFx2D';
import { Puppet2D } from './Puppet2D';
import { skinFor } from './skins';
import { Foreground, World2D, backColor, floorColor, isDarkWorld } from './Worlds2D';

const HUD_HEIGHT: Record<string, number> = { bar_graph: 300, geiger_dial: 290, stopwatch: 230, visual: 330 };

/** Elenco do instante: quem abraça e quem é menor fica na frente. */
const Cast: React.FC<{ plan: StagePlan; sec: number; words: EngineProps['words']; frame: number; mode?: 'normal' | 'xray' }> = ({ plan, sec, words, frame, mode = 'normal' }) => {
  const speaker = speakerId(plan, sec);
  const mouth = mouthAt(words, frame);
  const cast = plan.actors
    .map((actor) => ({ actor, state: actorAt(plan.actors, actor, sec) }))
    .sort((a, b) => Number(a.state.seg.do === 'hug_cling') - Number(b.state.seg.do === 'hug_cling') || b.actor.scale - a.actor.scale);
  const waist = (me: ActorPlan, x: number, dir: number, targetId?: string) => {
    const target = findActor(plan, targetId);
    if (!target) return null;
    const tx = actorAt(plan.actors, target, sec).x;
    const sign = dir < 0 ? -1 : 1;
    // Cintura do alvo vista do pescoço de quem abraça (70 unidades acima do chão).
    const local = (dx: number, up: number): [number, number] => [((tx + dx * target.u * sign - x) / me.u) * sign, 70 - (up * target.u) / me.u];
    return { near: local(5, 37), far: local(2, 41) };
  };
  return (
    <>
      {cast.map(({ actor, state }) => (
        <Puppet2D
          key={actor.spec.id} actor={actor} state={state} sec={sec} ground={plan.geo.ground} mode={mode} glow={actor.spec.glow_color}
          hug={state.seg.do === 'hug_cling' ? waist(actor, state.x, state.seg.dir, state.seg.target) : null}
          mouth={actor.spec.id === speaker ? mouth : null}
          emptyHand={actor.segs.some((s) => s.do === 'toss_prop' && sec - s.start > 0.48)}
        />
      ))}
    </>
  );
};

/** Palco 2D: atores articulados, cenário em camadas, câmera e medidores, tudo dirigido por `visual_elements.stage`. */
export const Stage2DEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, duration, fps, words, lead, beats }) => {
  const { W, H, vertical, content: c } = layout;
  const safeHeight = layout.safe.h;
  const p = style.palette;
  const data = sceneData(scene);
  const seconds = duration / fps;
  const sec = Math.max(0, (frame - lead) / fps);
  const authored = scene.visual_elements?.stage;
  const spec = useMemo(() => authored || deriveStage(scene, index, seconds), [authored, scene, index, seconds]);
  const skin = useMemo(() => skinFor(style), [style]);

  // Faixas da tela: manchete, tarja, painéis, atores e, embaixo, a legenda.
  const titleBox: Box = { x: c.x, y: c.y, w: c.w, h: vertical ? 150 : 96 };
  const fit = fitText(data.headline, style.fonts.heading, titleBox.w - 20, titleBox.h, vertical ? 74 : 72);
  const titleEnd = data.headline ? c.y + fit.height : c.y;
  const alert = spec.fx.find((f) => f.type === 'alert_banner');
  const bannerText = alert?.label || data.callout;
  const banner: Box = { x: c.x, y: titleEnd + 16, w: vertical ? c.w : Math.min(c.w, 1100), h: 84 };
  if (!vertical) banner.x = c.x + (c.w - banner.w) / 2;
  const top = (bannerText ? banner.y + banner.h : titleEnd) + 18;
  const panels = [...new Set(spec.fx.map((f) => f.type).filter((t) => (HUD_FX as string[]).includes(t)))] as string[];
  if (!panels.length && (data.kind !== 'icon' || !authored)) panels.push('visual');
  const ground = vertical ? c.y + c.h - 16 : c.y + c.h - 26;
  const strip = ground + (vertical ? 44 : 34);
  const hudH = panels.length ? Math.max(...panels.map((t) => HUD_HEIGHT[t])) : 0;
  const hud: Box = vertical ? { x: c.x, y: top, w: c.w, h: hudH } : { x: c.x + c.w * 0.6, y: top, w: c.w * 0.4, h: ground - top - 20 };
  const free = vertical ? top + (hudH ? hudH + 16 : 0) : top;
  const split = spec.world === 'split_diagram';
  const half = (strip - free) / 2;

  const wet = spec.actions.some((a) => a.do === 'shower');

  const plan = useMemo(() => {
    const tallest = Math.max(1, ...spec.actors.map((a) => a.scale || 1));
    const geo: StageGeo = split
      ? { x: c.x, w: c.w, ground: free + half - 26, actorH: ((half - 74) * 0.98) / tallest, screen: W }
      : { x: c.x, w: vertical || !panels.length ? c.w : c.w * 0.58, ground, actorH: Math.min(vertical ? 640 : 560, (ground - free) * (wet ? 0.7 : 0.9)) / tallest, screen: W };
    return resolveStage(spec, geo, words, seconds, fps, lead);
  }, [spec, words, seconds, fps, lead, split, c.x, c.w, free, half, vertical, panels.length, ground, wet, W]);

  const take = skin.boil ? Math.floor(sec * skin.boil) : 0;
  const draw = skin.drawIn ? easeOut(sec / skin.drawIn) : 1;
  const pen: Pen = { skin, take, draw };
  // No escuro o traço preto sumiria no fundo: o contorno vira uma luz fria.
  const castPen: Pen = spec.world === 'dark_reveal' ? { ...pen, skin: { ...skin, line: '#8FA6EA', pants: '#8FA6EA' } } : pen;
  const dark = isDarkWorld(spec.world);
  const back = backColor(spec.world, wet, skin);
  const floor = floorColor(spec.world, wet, skin);

  const rig: CameraRig = {
    middle: plan.geo.x + plan.geo.w / 2,
    zone: { top: free, bottom: strip },
    maxZoom: Math.max(1, (ground - free) / (Math.max(...plan.actors.map((a) => a.u)) * 114)),
    focus: (id, at) => {
      const actor = findActor(plan, id) || plan.actors[0];
      const st = actorAt(plan.actors, actor, at);
      const marked = plan.fx.some((f) => f.type === 'glowing_handprints' && f.start <= at + 0.4 && (!f.anchor || f.anchor === actor.spec.id));
      const lift = st.seg.do === 'fall' ? 12 : marked ? 62 : 76;
      return { x: st.x, y: plan.geo.ground - lift * actor.u };
    },
  };
  const cam = cameraAt(plan, rig, sec);
  const light = (() => {
    const lit = findActor(plan, plan.fx.find((f) => f.type === 'glowing_handprints')?.anchor) || plan.actors[0];
    return actorAt(plan.actors, lit, sec).x;
  })();

  const reveal = progress(sec, plan.delay, plan.delay + 0.5);
  const titleInk = dark ? '#FFFFFF' : readable(p.ink, back || skin.sky);
  const alertAt = alert ? fxAt(plan, 'alert_banner', sec)?.enter ?? 0 : plan.delay ? progress(sec, plan.delay + 0.6, plan.delay + 0.95) : beats.payoff;
  const filter = skin.filter === 'none' ? undefined : 'url(#vf-stage)';
  const paper = skin.filter === 'paper';

  return (
    <PenContext.Provider value={pen}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
        <defs>
          {skin.filter === 'boil' ? (
            <filter id="vf-stage" filterUnits="userSpaceOnUse" x={-40} y={-40} width={W + 80} height={H + 80}>
              <feTurbulence type="fractalNoise" baseFrequency={0.018} numOctaves={1} seed={(take % 4) + 2} result="n" />
              <feDisplacementMap in="SourceGraphic" in2="n" scale={skin.boilScale} xChannelSelector="R" yChannelSelector="G" />
            </filter>
          ) : null}
          {skin.filter === 'pixel' ? <EdgeFilter id="vf-stage" edge="pixel" W={W} H={H} /> : null}
          {paper ? <EdgeFilter id="vf-stage" edge="rough" seed={(take % 3) + 2} W={W} H={H} shadow /> : null}
          <clipPath id="vf-drawn"><rect x={-W} y={plan.geo.ground - (H * draw)} width={W * 3} height={H * 2} /></clipPath>
        </defs>

        {/* O filtro de traço come 1 a 2 px na borda da tela; a cor do cenário por baixo evita um risco claro. */}
        {back ? <rect width={W} height={H} fill={back} /> : null}
        {split ? (
          <g filter={paper ? undefined : filter}>
            <rect x={-40} y={-40} width={W + 80} height={H + 80} fill="#061524" />
            {(['particles_bounce', 'beam_pierce'] as const).map((type, i) => {
              const fx = fxAt(plan, type, sec);
              const y = free + i * half;
              const tint = i ? '#C77DFF' : '#FFB020';
              const idle = !spec.fx.some((f) => f.type === type);
              return (
                <g key={type}>
                  <clipPath id={`vf-half-${i}`}><rect x={-40} y={y} width={W + 80} height={half - 8} /></clipPath>
                  <g clipPath={`url(#vf-half-${i})`}>
                    <rect x={-40} y={y} width={W + 80} height={half} fill={i ? '#22133F' : '#2B2414'} />
                    <g transform={`translate(0 ${i * half})`}>
                      <rect x={-40} y={plan.geo.ground} width={W + 80} height={60} fill={tint} opacity={0.22} />
                      <path d={`M-40,${plan.geo.ground} H${W + 40}`} stroke={tint} strokeWidth={5} />
                      <FxBehind plan={plan} sec={sec} fps={fps} />
                      <Cast plan={plan} sec={sec} words={words} frame={frame} mode={i && (fx || idle) ? 'xray' : 'normal'} />
                      {fx || idle ? <Rays plan={plan} sec={sec} fps={fps} alpha={!i} gamma={Boolean(i)} reach={W} /> : null}
                    </g>
                  </g>
                </g>
              );
            })}
          </g>
        ) : (
          <>
            <g filter={paper ? undefined : filter}>
              <World2D id={spec.world} layout={layout} ground={ground} cam={cam} sec={sec} wet={wet} light={light} />
            </g>
            <g filter={filter} clipPath={skin.drawIn ? 'url(#vf-drawn)' : undefined}>
              <g transform={cameraTransform(cam, sec)}>
                <FxBehind plan={plan} sec={sec} fps={fps} />
                {spec.world === 'xray_dark' ? <HeightRuler plan={plan} sec={sec} /> : null}
                <g style={spec.world === 'dark_reveal' ? { filter: 'brightness(0.55) saturate(0.8)' } : undefined}>
                  <PenContext.Provider value={castPen}>
                    <Cast plan={plan} sec={sec} words={words} frame={frame} mode={spec.world === 'xray_dark' ? 'xray' : 'normal'} />
                  </PenContext.Provider>
                </g>
                <FxFront plan={plan} sec={sec} fps={fps} />
              </g>
            </g>
          </>
        )}

        {split ? (['particles_bounce', 'beam_pierce'] as const).map((type, i) => {
          const label = spec.fx.find((f) => f.type === type)?.label || (i ? 'Gama' : 'Alfa');
          const y = free + i * half;
          const tag = fitText(label, style.fonts.heading, c.w - 60, 50, 40);
          return (
            <g key={type}>
              <path d={rectPath(c.x, y + 14, tag.width + 52, 58, 29)} fill={i ? '#C77DFF' : '#FFB020'} />
              <SvgText text={label} box={{ x: c.x + 26, y: y + 18, w: tag.width + 4, h: 50 }} family={style.fonts.heading} maxSize={tag.size} color="#15121F" valign="middle" />
            </g>
          );
        }) : null}

        {/* O chão desce até a base e isola a legenda, mesmo com a câmera fechada no ator. */}
        <rect x={0} y={strip} width={W} height={H - strip} fill={floor} />
        {vertical ? <Foreground world={spec.world} W={W} H={H} top={c.y + safeHeight + 40} /> : null}
        <path d={`M0,${strip} H${W}`} stroke={dark ? '#7FDBFF' : skin.line} strokeWidth={6} opacity={split ? 0.8 : clamp01((cam.zoom - 1.06) * 6)} />

        {panels.map((type, i) => {
          const gap = 16;
          const n = panels.length;
          const box: Box = vertical
            ? { x: hud.x + (i * (hud.w + gap)) / n, y: hud.y, w: (hud.w - gap * (n - 1)) / n, h: hudH }
            : { x: hud.x, y: hud.y + (i * (Math.min(hud.h, 400 * n) + gap)) / n, w: hud.w, h: (Math.min(hud.h, 400 * n) - gap * (n - 1)) / n };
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

        {bannerText ? <AlertBanner box={banner} text={bannerText} enter={alertAt} sec={sec} style={style} hazard={Boolean(alert)} /> : null}
        <SvgText
          text={data.headline} box={{ ...titleBox, x: c.x + 10, w: c.w - 20, h: fit.height + 4 }} family={style.fonts.heading} maxSize={fit.size} color={titleInk} align="center"
          highlight={data.highlights} highlightColor={dark ? '#FFD21F' : readable(p.ink, p.accent)} marker={dark ? undefined : p.accent}
          markerProgress={progress(beats.build, 0, 0.35)} reveal={plan.delay ? reveal : beats.title}
          stroke={dark ? '#05070F' : undefined} strokeWidth={dark ? fit.size * 0.18 : 0}
        />
      </svg>
    </PenContext.Provider>
  );
};

/** Régua de altura do raio-X: compara os atores sem escrever medidas que o roteiro não deu. */
const HeightRuler: React.FC<{ plan: StagePlan; sec: number }> = ({ plan, sec }) => {
  const { ground, x, w, actorH } = plan.geo;
  const grow = easeOut(progress(sec, 0.2, 1));
  const left = x + 6;
  return (
    <g stroke="#7FDBFF" fill="none">
      <path d={`M${left},${ground} V${ground - actorH * 1.08 * grow}`} strokeWidth={5} />
      {Array.from({ length: 11 }, (_, i) => (i / 10 <= grow ? <path key={i} d={`M${left},${ground - (actorH * i) / 10} h${i % 5 ? 18 : 34}`} strokeWidth={4} /> : null))}
      {plan.actors.map((a) => {
        const top = ground - 103 * a.u;
        return <path key={a.spec.id} d={`M${left},${top} H${left + w * 0.97 * grow}`} strokeWidth={4} strokeDasharray="16 12" stroke={a.spec.glow_color || '#7FDBFF'} opacity={0.85} />;
      })}
    </g>
  );
};
