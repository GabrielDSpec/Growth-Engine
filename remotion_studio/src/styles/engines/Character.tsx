import React from 'react';
import type { EngineProps } from '../types';
import {
  EdgeFilter, Mark, SceneVisual, SvgText, circlePath, clamp01, easeOut, fitText, inset, mix, popOut, progress, readable, rectPath, sceneData,
} from '../primitives';
import { poseAt, Rig } from './rig';

/** Personagem 2D que encena a fala e apresenta o dado da cena num quadro ou balão. */
export const CharacterEngine: React.FC<EngineProps> = ({ scene, index, style, layout, frame, fps, beats }) => {
  const { W, H, vertical, content: c } = layout;
  const p = style.palette;
  const data = sceneData(scene);
  const v = style.variant;
  const ink = readable(p.ink, p.bg);
  const boardInk = readable(p.ink, p.surface);
  const seed = index * 11 + 2;
  const move = data.pose === 'walk' || data.pose === 'run';
  const pose = poseAt(data.pose || (data.kind === 'icon' ? 'explain' : 'point'), frame + index * 7, fps, easeOut(beats.title));
  const expr = data.expression || (data.pose === 'celebrate' ? 'happy' : data.pose === 'scared' ? 'scared' : data.pose === 'sad' ? 'sad' : data.pose === 'think' ? 'thinking' : 'neutral');

  const titleBox = vertical ? { x: c.x, y: c.y, w: c.w, h: 220 } : { x: c.x, y: c.y, w: c.w, h: 170 };
  const fit = fitText(data.headline, style.fonts.heading, titleBox.w, titleBox.h, vertical ? 88 : 84);
  const ground = vertical ? c.y + c.h - 6 : c.y + c.h - 10;
  const size = vertical ? 420 : 500;
  const board = vertical
    ? { x: c.x, y: titleBox.y + titleBox.h + 34, w: c.w, h: ground - size - titleBox.y - titleBox.h - 34 - 74 }
    : { x: c.x + 640, y: titleBox.y + titleBox.h + 30, w: c.w - 640, h: ground - titleBox.y - titleBox.h - 60 };
  const heroX = (vertical ? c.x + 200 : c.x + 290) + (move ? (1 - easeOut(progress(frame, 0, fps * 1.6))) * -420 : 0);
  const rise = popOut(progress(beats.build, 0, 0.25));
  const tail = vertical
    ? `M${c.x + 190},${board.y + board.h - 4} L${c.x + 215},${board.y + board.h + 38} L${c.x + 270},${board.y + board.h - 4}`
    : `M${board.x + 4},${board.y + board.h * 0.42} L${board.x - 54},${board.y + board.h * 0.5} L${board.x + 4},${board.y + board.h * 0.56}`;
  const noteW = vertical ? c.w - 400 : 0;
  const skin = v === 'stick' ? '#FFFFFF' : '#F2C49B';
  const dark = v === 'silhouette';

  return (
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      <defs><EdgeFilter id="vf-px" edge="pixel" W={W} H={H} /></defs>
      <path d={`M0,${ground - 6} Q${W / 2},${ground - 40} ${W},${ground - 6} L${W},${H} L0,${H} Z`} fill={dark ? p.accent2 : mix(p.accent2, p.bg, 0.12)} />
      {v === 'stick' ? <path d={`M0,${ground - 6} Q${W / 2},${ground - 40} ${W},${ground - 6}`} stroke={p.ink} strokeWidth={8} fill="none" /> : null}
      {dark ? null : [0.06, 0.93].map((u, i) => (
        <g key={u} transform={`translate(${W * u},${ground - 12}) scale(${vertical ? 1 : 1.2})`} stroke={v === 'stick' ? p.ink : 'none'} strokeWidth={7} filter={v === 'pixel' ? 'url(#vf-px)' : undefined}>
          <rect x={-12} y={-130} width={24} height={134} fill="#8A5A3B" />
          <circle cy={-185} r={78 + i * 14} fill={mix(p.accent2, '#ffffff', 0.12)} />
        </g>
      ))}

      <g filter={v === 'pixel' ? 'url(#vf-px)' : undefined}>
        <Rig
          x={heroX} y={ground + 6} height={size} pose={pose} expression={expr} frame={frame}
          look={v === 'stick' ? 'stick' : dark ? 'silhouette' : 'flat'} prop={(data.kind !== 'icon' && ['explain', 'point', 'walk', 'idle', undefined].includes(data.pose)) || data.pose === 'hold' ? data.icon : undefined}
          colors={{ line: v === 'stick' || dark ? p.ink : mix(p.ink, '#101010', 0.85), skin, shirt: p.accent, pants: mix(p.accent2, '#101030', 0.45) }}
        />
      </g>

      <g transform={`translate(${board.x + board.w * 0.3} ${board.y + board.h}) scale(${rise}) translate(${-(board.x + board.w * 0.3)} ${-(board.y + board.h)})`} opacity={clamp01(rise * 3)}>
        <path d={rectPath(board.x, board.y, board.w, board.h, v === 'pixel' ? 0 : 34)} fill={p.surface} stroke={boardInk} strokeWidth={v === 'stick' || v === 'pixel' ? 8 : 4} />
        <path d={tail} fill={p.surface} stroke={boardInk} strokeWidth={v === 'stick' || v === 'pixel' ? 8 : 4} strokeLinejoin="round" />
        <SceneVisual data={data} box={inset(board, 44, 30)} t={progress(beats.build, 0.15, 1)} pulse={beats.emphasis} look={{ style, on: p.surface, sketch: 0, stroke: 8, seed }} />
      </g>

      {data.callout ? (
        <g opacity={beats.payoff}>
          {vertical ? (
            <>
              <path d={rectPath(c.x + 400, ground - 290, noteW, 170, 20)} fill={p.accent} stroke={readable(p.ink, p.accent)} strokeWidth={6} />
              <SvgText text={data.callout} box={{ x: c.x + 424, y: ground - 278, w: noteW - 48, h: 146 }} family={style.fonts.body} maxSize={46} color={readable(p.ink, p.accent)} align="center" valign="middle" />
            </>
          ) : (
            <>
              <path d={rectPath(board.x + 60, board.y + board.h - 26, board.w - 120, 84, 20)} fill={p.accent} stroke={readable(p.ink, p.accent)} strokeWidth={6} />
              <SvgText text={data.callout} box={{ x: board.x + 84, y: board.y + board.h - 20, w: board.w - 168, h: 72 }} family={style.fonts.body} maxSize={42} color={readable(p.ink, p.accent)} align="center" valign="middle" />
            </>
          )}
        </g>
      ) : null}
      {data.pose === 'think' ? <Mark d={circlePath(heroX + 90, ground - size - 10, 12)} stroke={ink} width={5} progress={beats.build} /> : null}

      <SvgText
        text={data.headline} box={{ ...titleBox, h: fit.height + 4 }} family={style.fonts.heading} maxSize={fit.size} color={ink} align="center"
        highlight={data.highlights} highlightColor={readable(p.ink, p.accent)} marker={p.accent} markerProgress={progress(beats.build, 0, 0.35)} reveal={beats.title}
      />
    </svg>
  );
};
