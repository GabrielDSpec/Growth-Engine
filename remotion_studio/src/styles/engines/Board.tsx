import React from 'react';
import type { Box, EngineProps } from '../types';
import { Doodles } from './Doodles';
import { MindMap, mindNodes } from './MindMap';
import {
  EdgeFilter, TipContext, WritingHand, Mark, SceneVisual, SvgText, clamp01, easeOut, fitText, linePath, markColor, mix, progress, readable, rectPath, sceneData, splitContent, type Tip,
} from '../primitives';

/** Quadro: lousa, caderno, planta ou linha mínima. Tudo aparece como traço sendo desenhado. */
export const BoardEngine: React.FC<EngineProps> = (props) => {
  const { scene, index, style, layout, frame, fps, duration, beats } = props;
  const { W, H, vertical } = layout;
  const p = style.palette;
  const ink = readable(p.ink, p.bg);
  const hot = markColor(p, p.bg);
  const data = sceneData(scene);
  const { title, stage } = splitContent(layout, 0.28);
  const minimal = style.variant !== 'rough';
  const sketch = minimal ? 0 : style.edge === 'hairline' ? 0.5 : 1.7;
  const stroke = minimal ? 4 : style.edge === 'chalk' ? 9 : 7;
  const boil = style.edge === 'boil' ? Math.floor(frame / 5) % 4 : 0;
  const seed = index * 13 + 5 + boil;
  const look = { style, on: p.bg, sketch, stroke, seed };

  const nodes = data.points.length >= 2
    ? data.points.map((pt) => ({ label: pt.label, note: `${pt.value.toLocaleString('pt-BR')}${pt.unit && !/^[%°x]/i.test(pt.unit) ? ' ' : ''}${pt.unit || ''}` }))
    : data.highlights.slice(0, 4).map((label) => ({ label, note: '' }));
  const mind = style.variant === 'tree' && !data.map;
  const asTree = minimal && !mind && !data.map && !data.metric && nodes.length >= 2;

  const align = minimal && vertical ? 'center' : 'left';
  const titleBox: Box = { ...title, h: title.h - 60 };
  const fit = fitText(data.headline, style.fonts.heading, titleBox.w, titleBox.h, minimal ? 80 : 104);
  const ty = vertical ? titleBox.y + titleBox.h - fit.height : title.y + (title.h - fit.height) / 2 - 30;
  const under = ty + fit.height + 16;
  const ux = align === 'center' ? title.x + (title.w - fit.width) / 2 : title.x;

  // Uma mão só: título, sublinhado, visual, cenário e fechamento são desenhados um depois do outro.
  const s = frame / fps;
  const total = duration / fps;
  const u = Math.min(1, total / 4.5);
  const drawn = Math.max(2 * u, Math.min(total * 0.42, 2.8));
  const done = Math.max(drawn + 0.8 * u, Math.min(total * 0.7, drawn + 3.2));
  const at = minimal
    ? { title: beats.title, line: progress(beats.title, 0.4, 1), visual: beats.build, art: 0, callout: beats.payoff }
    : { title: progress(s, 0.08 * u, 0.9 * u), line: progress(s, 0.9 * u, 1.1 * u), visual: progress(s, 1.1 * u, drawn), art: progress(s, drawn, done), callout: progress(s, done, done + 0.7 * u) };
  const tips: Tip[] = [];

  const calloutH = data.callout ? 120 : 0;
  const box: Box = { x: stage.x + 10, y: stage.y + 34, w: stage.w - 20, h: stage.h - 44 - calloutH };

  const art = !minimal && data.kind === 'icon';
  const k = Math.min(box.w / 880, box.h / 620);
  const middle: Box = { x: box.x + box.w / 2 - 210 * k, y: box.y + box.h / 2 - 240 * k, w: 420 * k, h: 420 * k };
  const mindTop = vertical ? under + 24 : layout.content.y;

  return (
    <TipContext.Provider value={tips}>
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
      <defs><EdgeFilter id="vf-ink" edge={style.edge === 'torn' ? 'rough' : style.edge} W={W} H={H} seed={3 + boil} /></defs>
      <g filter={['chalk', 'boil', 'torn'].includes(style.edge) ? 'url(#vf-ink)' : undefined}>
        <SvgText
          text={data.headline} box={{ ...titleBox, y: ty, h: fit.height + 2 }} family={style.fonts.heading} maxSize={fit.size} color={ink} align={align}
          highlight={data.highlights} highlightColor={minimal ? undefined : readable(p.accent, p.bg, 3)} reveal={at.title}
        />
        <Mark d={`M${ux},${under} Q${ux + fit.width / 2},${under - (minimal ? 0 : 12)} ${ux + fit.width},${under}`} stroke={hot} width={stroke} sketch={sketch} seed={seed} progress={at.line} />

        {art || (!minimal && data.kind === 'metric') ? (
          <Doodles icon={data.icon} accents={!art} box={box} t={at.art} palette={p} ink={ink} width={stroke * 0.8} sketch={sketch * 0.8} seed={seed} />
        ) : null}
        {mind ? (
          <MindMap nodes={mindNodes(data)} box={{ x: stage.x, y: mindTop, w: stage.w, h: layout.content.y + layout.content.h - mindTop }} ink={ink} W={W} style={style} frame={frame} fps={fps} duration={duration} words={props.words} />
        ) : asTree ? (
          <Tree nodes={nodes} box={box} t={beats.build} pulse={beats.emphasis} style={style} from={vertical ? [title.x + title.w / 2, under + 14] : [stage.x - 40, H * 0.41]} ink={ink} vertical={vertical} steps={style.variant === 'steps'} />
        ) : (
          <SceneVisual data={data} box={art ? middle : box} t={at.visual} pulse={beats.emphasis} look={look} />
        )}

        {data.callout && !mind ? (
          <g>
            <Mark d={rectPath(stage.x + 14, stage.y + stage.h - 108, stage.w - 28, 100, minimal ? 50 : 14)} stroke={minimal ? ink : hot} width={stroke} sketch={sketch} seed={seed + 2} progress={progress(at.callout, minimal ? 0 : 0.55, 1)} />
            <SvgText text={data.callout} box={{ x: stage.x + 50, y: stage.y + stage.h - 100, w: stage.w - 100, h: 84 }} family={style.fonts.body} maxSize={minimal ? 40 : 58} color={ink} align="center" valign="middle" reveal={minimal ? at.callout : progress(at.callout, 0, 0.55)} />
          </g>
        ) : null}
      </g>
      {style.id === 'whiteboard' ? <WritingHand tips={tips} color={hot} scale={vertical ? 0.85 : 0.8} maxY={layout.content.y + layout.content.h} /> : null}
    </svg>
    </TipContext.Provider>
  );
};

const Tree: React.FC<{
  nodes: { label: string; note: string }[]; box: Box; t: number; pulse: number; style: EngineProps['style']; from: [number, number]; ink: string; vertical: boolean; steps: boolean;
}> = ({ nodes, box, t, pulse, style, from, ink, vertical, steps }) => {
  const p = style.palette;
  const n = nodes.length;
  const row = Math.min(box.h / n, 190);
  const y0 = box.y + (box.h - row * n) / 2;
  const trunk = vertical ? box.x + 40 : from[0];
  const nx = vertical ? box.x + 150 : box.x + 70;
  const nw = box.x + box.w - nx;
  const cy = (i: number) => y0 + row * (i + 0.5);
  return (
    <g>
      <Mark
        d={vertical ? linePath([[from[0], from[1]], [from[0], from[1] + 26], [trunk, from[1] + 26], [trunk, cy(n - 1)]]) : linePath([[trunk, cy(0)], [trunk, cy(n - 1)]])}
        stroke={mix(p.bg, ink, 0.6)} width={4} progress={easeOut(progress(t, 0, 0.5))}
      />
      {nodes.map((node, i) => {
        const k = easeOut(progress(t, 0.2 + i * 0.12, 0.55 + i * 0.12));
        const focus = i === n - 1 ? pulse : 0;
        const h = Math.min(116, row * 0.72);
        const fill = focus > 0.5 ? ink : p.bg;
        const color = focus > 0.5 ? p.bg : ink;
        const noteW = node.note ? nw * 0.34 : 0;
        return (
          <g key={i}>
            <Mark d={linePath([[trunk, cy(i)], [nx, cy(i)]])} stroke={mix(p.bg, ink, 0.6)} width={4} progress={k} />
            <circle cx={trunk} cy={cy(i)} r={9 * k} fill={ink} />
            <Mark d={rectPath(nx, cy(i) - h / 2, nw, h, steps ? 6 : h / 2)} stroke={ink} fill={fill} width={3.5} progress={k} />
            {steps ? <text x={trunk + 24} y={cy(i) - 14} fontSize={30} fontFamily={`'VF ${style.fonts.body}'`} fill={ink} opacity={k}>{i + 1}</text> : null}
            <g opacity={clamp01(k * 2 - 1)}>
              <SvgText text={node.label} box={{ x: nx + 44, y: cy(i) - h / 2 + 10, w: nw - 88 - noteW, h: h - 20 }} family={style.fonts.body} maxSize={44} color={color} valign="middle" />
              {node.note ? <text x={nx + nw - 44} y={cy(i) + 15} textAnchor="end" fontSize={44} fontFamily={`'VF ${style.fonts.heading}'`} fill={color}>{node.note}</text> : null}
            </g>
          </g>
        );
      })}
    </g>
  );
};
