import React, { useMemo } from 'react';
import { Img, staticFile } from 'remotion';
import { EdgeFilter, clamp01, easeOut, progress } from '../primitives';
import { cameraTransform, handleOnStage } from '../stage/camera';
import { propMotion } from '../stage/propMotion';
import { standOf } from '../stage/quadruped';
import { SPLIT_FX, StageHud } from '../stage/StageHud';
import { actorAt, findActor, fxAt, type StagePlan } from '../stage/timeline';
import { useStage } from '../stage/useStage';
import { mouthAt } from '../stage/words';
import type { EngineProps } from '../types';
import { PenContext, type Pen } from './Ink';
import { depthTransform } from './depth';
import { door2DBox } from '../stage/depth';
import { DoorFacade, Set2D, isNightSet, setFloor } from './Sets2D';
import { isPack2D } from './PackWorlds2D';
import { waistAim } from './pose';
import { StageProps2D } from './Props2D';
import { FxBehind, FxFront, Rays } from './PropsAndFx2D';
import { Puppet2D } from './Puppet2D';
import { skinFor } from './skins';
import { Foreground, World2D, backColor, floorColor, isDarkWorld } from './Worlds2D';

/** Elenco do instante: quem abraça e quem é menor fica na frente. */
const Cast: React.FC<{ plan: StagePlan; sec: number; words: EngineProps['words']; frame: number; mode?: 'normal' | 'xray'; rim?: string }> = ({ plan, sec, words, frame, mode = 'normal', rim }) => {
  const mouth = mouthAt(words, frame);
  const cast = plan.actors
    .filter((actor) => !actor.spec.hidden)
    .map((actor) => ({ actor, state: actorAt(plan.actors, actor, sec) }))
    .sort((a, b) => a.state.z - b.state.z || Number(a.state.seg.do === 'hug_cling') - Number(b.state.seg.do === 'hug_cling') || b.actor.scale - a.actor.scale);
  return (
    <>
      {cast.map(({ actor, state }) => {
        const puppet = (
          <g transform={depthTransform(plan, state.x, state.z)}>
            <Puppet2D
              actor={actor} state={state} plan={plan} sec={sec} ground={plan.geo.ground} mode={mode} glow={actor.spec.glow_color} rim={rim}
              hug={waistAim(plan, actor, state, sec)}
              mouth={actor.spec.speaking ? mouth : null}
              emptyHand={actor.segs.some((s) => s.do === 'toss_prop' && sec - s.start > 0.48)}
            />
          </g>
        );
        // Passou da folha: só aparece dentro do vão, atrás do batente e da parede.
        const door = state.seg.do === 'step_through' ? state.seg.prop : undefined;
        if (!door || state.z > (door.wall?.z ?? 0)) return <React.Fragment key={actor.spec.id}>{puppet}</React.Fragment>;
        const { opening } = door2DBox(plan, door);
        const id = `vf-enter-${actor.index}`;
        return (
          <g key={actor.spec.id}>
            <clipPath id={id}><rect {...{ x: opening.x, y: opening.y, width: opening.w, height: opening.h }} /></clipPath>
            <g clipPath={`url(#${id})`}>{puppet}</g>
          </g>
        );
      })}
    </>
  );
};

/** Palco 2D: atores articulados, cenário em camadas, câmera e medidores, tudo dirigido por `visual_elements.stage`. */
export const Stage2DEngine: React.FC<EngineProps> = (props) => {
  const { style, layout, frame, fps, words } = props;
  const { W, H, vertical, content: c } = layout;
  const view = useStage(props, 114, true);
  const { spec, plan, sec, cam, split, half, free, ground, strip, wet } = view;
  const skin = useMemo(() => skinFor(style), [style]);

  const take = skin.boil ? Math.floor(sec * skin.boil) : 0;
  const draw = skin.drawIn ? easeOut(sec / skin.drawIn) : 1;
  const pen: Pen = { skin, take, draw };
  const backdrop = split ? undefined : spec.backdrop;
  // Lugar com cenário próprio (bioma ou cômodo) vale mais que o fundo genérico do `world`.
  const set = !split && !backdrop && (Boolean(plan.biome) || Boolean(plan.set) || spec.world === 'room');
  // Cenário desenhado ou câmera fechada: o piso vai até a base, sem a faixa da legenda cortando o quadro.
  const band = Boolean(backdrop) || split || (!set && cam.zoom <= 1.06);
  const night = set && isNightSet(plan);
  const dim = spec.world === 'dark_reveal' && !set;
  // No escuro o traço preto sumiria no fundo: o contorno vira uma luz fria.
  const castPen: Pen = dim ? { ...pen, skin: { ...skin, line: '#8FA6EA', pants: '#8FA6EA' } } : pen;
  const dark = set ? night : isDarkWorld(spec.world);
  const back = set ? '' : backColor(spec.world, wet, skin);
  const floor = backdrop?.floor_color || (set ? setFloor(plan, wet) : floorColor(spec.world, wet, skin));

  const light = (() => {
    const lit = findActor(plan, plan.fx.find((f) => f.type === 'glowing_handprints')?.anchor) || plan.actors[0];
    return actorAt(plan.actors, lit, sec).x;
  })();

  const filter = skin.filter === 'none' ? undefined : 'url(#vf-stage)';
  const paper = skin.filter === 'paper';

  return (
    <PenContext.Provider value={pen}>
      {backdrop ? (
        // Fundo anda menos que o elenco: paralaxe discreta.
        <div style={{ position: 'absolute', left: 0, top: 0, width: W, height: strip, overflow: 'hidden' }}>
          <Img src={staticFile(backdrop.image)} style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'bottom', transform: `translate(${(W / 2 - cam.cx) * 0.08}px, 0) scale(${1.08 + (cam.zoom - 1) * 0.15})` }} />
        </div>
      ) : null}
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ position: 'absolute', left: 0, top: 0 }}>
        <defs>
          {skin.filter === 'pixel' ? <EdgeFilter id="vf-stage" edge="pixel" W={W} H={split ? H : strip + 8} /> : null}
          {paper ? <EdgeFilter id="vf-stage" edge="rough" seed={(take % 3) + 2} W={W} H={split ? H : strip + 8} /> : null}
          {/* A sombra de recorte fica só no elenco: na tela inteira ela dobrava o tempo do quadro sem placa de vídeo. */}
          {paper ? <filter id="vf-cast-shadow" x="-6%" y="-4%" width="116%" height="112%"><feDropShadow dx={7} dy={12} stdDeviation={0} floodColor="#1d1208" floodOpacity={0.34} /></filter> : null}
          <clipPath id="vf-drawn"><rect x={-W} y={plan.geo.ground - (H * draw)} width={W * 3} height={H * 2} /></clipPath>
        </defs>

        {/* O filtro de traço come 1 a 2 px na borda da tela; a cor do cenário por baixo evita um risco claro. */}
        {back && !backdrop ? <rect width={W} height={H} fill={back} /> : null}
        {split ? (
          <g filter={paper ? undefined : filter}>
            <rect x={-40} y={-40} width={W + 80} height={H + 80} fill="#061524" />
            {SPLIT_FX.map(({ type, tint, back: tone }, i) => {
              const fx = fxAt(plan, type, sec);
              const y = free + i * half;
              const idle = !spec.fx.some((f) => f.type === type);
              return (
                <g key={type}>
                  <clipPath id={`vf-half-${i}`}><rect x={-40} y={y} width={W + 80} height={half - 8} /></clipPath>
                  <g clipPath={`url(#vf-half-${i})`}>
                    <rect x={-40} y={y} width={W + 80} height={half} fill={tone} />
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
            {backdrop ? (
              <g transform={cameraTransform(cam, sec)}>
                <rect x={-W} y={plan.geo.ground - 24} width={W * 3} height={H} fill={floor} opacity={0.94} />
              </g>
            ) : (
              <g filter={paper ? undefined : filter}>
                {set ? <Set2D plan={plan} layout={layout} ground={ground} cam={cam} sec={sec} wet={wet} light={light} guard={view.guard} /> : (
                  <>
                    <World2D id={spec.world} layout={layout} ground={ground} cam={cam} sec={sec} wet={wet} light={light} />
                    <DoorFacade plan={plan} cam={cam} sec={sec} />
                  </>
                )}
              </g>
            )}
            <g filter={filter} clipPath={skin.drawIn ? 'url(#vf-drawn)' : undefined}>
              <g transform={cameraTransform(cam, sec)}>
                <FxBehind plan={plan} sec={sec} fps={fps} />
                <StageProps2D plan={plan} sec={sec} font={style.fonts.body} />
                {spec.world === 'xray_dark' ? <HeightRuler plan={plan} sec={sec} /> : null}
                <g style={dim ? { filter: 'brightness(0.55) saturate(0.8)' } : undefined}>
                  <PenContext.Provider value={castPen}>
                    <g filter={paper ? 'url(#vf-cast-shadow)' : undefined}>
                    <Cast plan={plan} sec={sec} words={words} frame={frame} mode={spec.world === 'xray_dark' ? 'xray' : 'normal'} rim={night ? '#DCE6FF' : undefined} />
                    </g>
                  </PenContext.Provider>
                </g>
                <FxFront plan={plan} sec={sec} fps={fps} />
                {cam.detail > 0.5 ? <ActionLines plan={plan} sec={sec} door={cam.detailOn} color={skin.line} /> : null}
              </g>
            </g>
          </>
        )}

        {/* O chão desce até a base e isola a legenda, mesmo com a câmera fechada no ator. */}
        {band ? <rect x={0} y={strip} width={W} height={H - strip} fill={floor} /> : null}
        {band && vertical && !backdrop && !set ? <Foreground world={spec.world} W={W} H={H} top={c.y + layout.safe.h + 40} /> : null}
        {split || backdrop ? <path d={`M0,${strip} H${W}`} stroke={dark ? '#7FDBFF' : skin.line} strokeWidth={6} opacity={split ? 0.8 : clamp01((cam.zoom - 1.06) * 6)} /> : null}

        <StageHud {...props} view={view} back={back} dark={Boolean(backdrop) || dark || isPack2D(spec.world)} />
      </svg>
    </PenContext.Provider>
  );
};

/** Riscos de ação em volta da maçaneta no close, no traço do estilo. */
const ActionLines: React.FC<{ plan: StagePlan; sec: number; door?: string; color: string }> = ({ plan, sec, door, color }) => {
  const prop = plan.props.find((p) => p.spec.id === door);
  if (!prop) return null;
  const motion = propMotion(plan, prop, sec);
  const hand = handleOnStage(plan, prop, motion.open);
  const size = plan.geo.actorH * 0.075 * hand.k;
  return (
    <g stroke={color} strokeWidth={size * 0.09} strokeLinecap="round" opacity={0.35 + 0.65 * motion.handle}>
      {[150, 190, 230, 270].map((turn) => <path key={turn} d={`M${size * 0.75},0 H${size * (1.05 + 0.25 * motion.handle)}`} transform={`translate(${hand.x} ${hand.y}) rotate(${turn})`} />)}
    </g>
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
        const top = ground - 103 * standOf(a) * (a.u / a.scale);
        return <path key={a.spec.id} d={`M${left},${top} H${left + w * 0.97 * grow}`} strokeWidth={4} strokeDasharray="16 12" stroke={a.spec.glow_color || '#7FDBFF'} opacity={0.85} />;
      })}
    </g>
  );
};
