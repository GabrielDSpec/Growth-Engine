import React from 'react';
import { SvgText, clamp01, easeOut, fontStack, inset, lerp, mix, numberFont, popOut, progress, readable, rectPath } from '../primitives';
import { aura, bounce, drops, dust, jitter, wavePath } from '../stage/particles';
import { actorAt, findActor, fxAt, type ActorPlan, type StagePlan } from '../stage/timeline';
import type { Box, StyleDefinition } from '../types';
import { usePen } from './Ink';
import { HAZARD, HazardBag, PropGlyph } from './Puppet2D';

const HOT = '#E5342B';
const TOXIC = '#39FF6A';

// ---------------------------------------------------------------------------
// Efeitos presos ao palco (acompanham os atores e a câmera)
// ---------------------------------------------------------------------------

interface WorldFxProps {
  plan: StagePlan;
  sec: number;
  fps: number;
}

/** Ator que o efeito acompanha: o indicado, senão o que brilha (ou o primeiro). */
function anchorOf(plan: StagePlan, id: string | undefined, prefer: 'source' | 'target'): ActorPlan {
  const source = plan.actors.find((a) => a.spec.glow_color) || plan.actors.find((a) => a.spec.role === 'short') || plan.actors[0];
  return findActor(plan, id) || (prefer === 'source' ? source : plan.actors.find((a) => a !== source) || source);
}

/** Efeitos desenhados atrás dos atores. */
export const FxBehind: React.FC<WorldFxProps> = ({ plan, sec }) => {
  const { ground } = plan.geo;
  const glow = fxAt(plan, 'radiation_aura', sec);
  if (!glow) return null;
  const actor = anchorOf(plan, glow.cue.anchor, 'source');
  const { x } = actorAt(plan.actors, actor, sec);
  const color = actor.spec.glow_color || TOXIC;
  const r = 52 * actor.u;
  const cy = ground - 50 * actor.u;
  return (
    <g opacity={glow.enter}>
      <radialGradient id="vf-aura"><stop offset="0" stopColor={color} stopOpacity={0.75} /><stop offset="0.55" stopColor={color} stopOpacity={0.28} /><stop offset="1" stopColor={color} stopOpacity={0} /></radialGradient>
      <ellipse cx={x} cy={cy} rx={r * 1.25} ry={r * 1.45 * (1 + Math.sin(sec * 4) * 0.05)} fill="url(#vf-aura)" />
      {[0, 1, 2].map((i) => {
        const k = (sec * 0.6 + i / 3) % 1;
        return <ellipse key={i} cx={x} cy={cy} rx={r * (0.6 + k)} ry={r * (0.8 + k)} fill="none" stroke={color} strokeWidth={5 * (1 - k) + 1} opacity={(1 - k) * 0.7} />;
      })}
    </g>
  );
};

const Hand: React.FC<{ x: number; y: number; size: number; flip: number; color: string }> = ({ x, y, size, flip, color }) => (
  <g transform={`translate(${x},${y}) scale(${(size * flip) / 10},${size / 10}) rotate(-12)`} stroke={color} strokeLinecap="round">
    {[1, 0].map((halo) => (
      <g key={halo} opacity={halo ? 0.3 : 1} strokeWidth={halo ? 7 : 2.7}>
        <ellipse cx={0} cy={3} rx={4.2} ry={4.6} fill={color} strokeWidth={halo ? 6 : 0} />
        <path d="M-3.3,-1 L-4.8,-7 M-1.2,-2 L-1.6,-9.4 M1.2,-2 L1.7,-9.2 M3.3,-1 L4.8,-6.6 M4,4 L8,1" fill="none" />
      </g>
    ))}
  </g>
);

/** Efeitos desenhados na frente dos atores. */
export const FxFront: React.FC<WorldFxProps> = ({ plan, sec, fps }) => {
  const { skin } = usePen();
  const { ground, w } = plan.geo;
  const at = (a: ActorPlan) => actorAt(plan.actors, a, sec);
  const parts: React.ReactNode[] = [];

  const glow = fxAt(plan, 'radiation_aura', sec);
  if (glow) {
    const a = anchorOf(plan, glow.cue.anchor, 'source');
    const { x } = at(a);
    const color = a.spec.glow_color || TOXIC;
    const r = 60 * a.u;
    parts.push(
      <g key="aura" opacity={glow.enter} fill={color}>
        {aura(22, sec, 5).map((q, i) =>
          i % 5 === 0
            ? <path key={i} d={HAZARD} transform={`translate(${x + q.x * r},${ground - 52 * a.u + q.y * r}) scale(${0.8 + q.r * 1.1}) rotate(${sec * 60 + i * 40})`} opacity={q.alpha} stroke="#0D3B1C" strokeWidth={0.8} />
            : <circle key={i} cx={x + q.x * r} cy={ground - 52 * a.u + q.y * r} r={4 + q.r * 5} opacity={q.alpha * 0.9} />
        )}
      </g>
    );
  }

  const prints = fxAt(plan, 'glowing_handprints', sec);
  if (prints) {
    const a = anchorOf(plan, prints.cue.anchor, 'target');
    const { x } = at(a);
    const grow = popOut(progress(sec, prints.first, prints.first + 0.45));
    const pulse = 0.82 + Math.sin(sec * 6) * 0.18;
    parts.push(
      <g key="prints" opacity={pulse}>
        <ellipse cx={x} cy={ground - 55 * a.u} rx={22 * a.u * grow} ry={16 * a.u * grow} fill={TOXIC} opacity={0.16} />
        {[-1, 1].map((d) => <Hand key={d} x={x + d * 5.2 * a.u} y={ground - (55 + d) * a.u} size={7.2 * a.u * grow} flip={d} color={TOXIC} />)}
      </g>
    );
  }

  const target = fxAt(plan, 'heat_target', sec);
  if (target) {
    const a = anchorOf(plan, target.cue.anchor, 'target');
    const { x } = at(a);
    const y = ground - 50 * a.u;
    const lock = easeOut(target.enter);
    const r = lerp(34, 15, lock) * a.u;
    parts.push(
      <g key="target" opacity={target.enter} stroke={HOT} fill="none">
        <circle cx={x} cy={y} r={r * 0.95} fill={HOT} opacity={0.2 + 0.12 * Math.sin(sec * 8)} stroke="none" />
        <circle cx={x} cy={y} r={r * (1 + 0.05 * Math.sin(sec * 8))} strokeWidth={7} strokeDasharray={`${r * 0.9} ${r * 0.35}`} transform={`rotate(${sec * 50} ${x} ${y})`} />
        <circle cx={x} cy={y} r={r * 0.5} strokeWidth={5} />
        <path d={`M${x - r * 1.35},${y} h${r * 0.6} M${x + r * 0.75},${y} h${r * 0.6} M${x},${y - r * 1.35} v${r * 0.6} M${x},${y + r * 0.75} v${r * 0.6}`} strokeWidth={6} />
      </g>
    );
  }

  const puff = fxAt(plan, 'dust', sec);
  const runners = plan.actors.filter((a) => {
    const st = at(a);
    return st.seg.travel > 0 && st.t < st.seg.travel && ['run_to', 'hug_cling'].includes(st.seg.do);
  });
  const dusty = new Set(runners);
  if (puff) {
    const a = anchorOf(plan, puff.cue.anchor, 'source');
    const st = at(a);
    if ((st.seg.travel > 0 && st.t < st.seg.travel) || sec - puff.cue.start < 1.4) dusty.add(a);
  }
  dusty.forEach((a) => {
    const st = at(a);
    const back = st.seg.do === 'step_back' ? 1 : -1;
    parts.push(
      <g key={`dust-${a.spec.id}`} fill={mix(skin.ground, '#FFFFFF', 0.6)} stroke={skin.line} strokeWidth={2}>
        {dust(9, sec, a.index + 2).map((q, i) => <circle key={i} cx={st.x + back * (st.dir || 1) * (6 + q.x) * a.u} cy={ground + q.y * a.u} r={q.r * a.u} opacity={q.alpha} />)}
      </g>
    );
  });

  // Banho: a ação `shower` monta o chuveiro; `water_drops` sozinho faz só as gotas.
  const bather = plan.actors.find((a) => at(a).seg.do === 'shower');
  const wet = fxAt(plan, 'water_drops', sec);
  if (bather || wet) {
    const a = bather || anchorOf(plan, wet?.cue.anchor, 'target');
    const { x } = at(a);
    const top = ground - 122 * a.u;
    const spread = 25 * a.u;
    parts.push(
      <g key="water">
        {bather ? (
          <g stroke={skin.line} strokeWidth={5} strokeLinejoin="round">
            <path d={`M${x + 42 * a.u},${ground - 40 * a.u} V${top - 7 * a.u} Q${x + 42 * a.u},${top - 13 * a.u} ${x + 34 * a.u},${top - 13 * a.u} H${x}`} fill="none" stroke={skin.line} strokeWidth={22} />
            <path d={`M${x + 42 * a.u},${ground - 40 * a.u} V${top - 7 * a.u} Q${x + 42 * a.u},${top - 13 * a.u} ${x + 34 * a.u},${top - 13 * a.u} H${x}`} fill="none" stroke="#C9D3DA" strokeWidth={12} />
            <circle cx={x + 42 * a.u} cy={ground - 40 * a.u} r={4.5 * a.u} fill="#E5484D" />
            <path d={`M${x - 6 * a.u},${top - 14 * a.u} h${12 * a.u} l${9 * a.u},${11 * a.u} h${-30 * a.u} Z`} fill="#C9D3DA" />
          </g>
        ) : null}
        <g stroke="#3FA9E0" strokeWidth={7} strokeLinecap="round">
          {drops(46, sec, 3).map((q, i) => {
            const y = lerp(top, ground, q.y);
            return <path key={i} d={`M${x + q.x * spread},${y} l${q.x * 3},${20 * q.r + q.y * 14}`} opacity={0.85} />;
          })}
        </g>
        <ellipse cx={x} cy={ground + 6} rx={spread * 1.5} ry={13} fill="#7FD0F2" opacity={0.65} />
        {[0, 1, 2, 3, 4].map((i) => {
          const k = (sec * 2.2 + i * 0.37) % 1;
          return <ellipse key={i} cx={x + Math.sin(i * 2.4) * spread} cy={ground + 5} rx={30 * k} ry={8 * k} fill="none" stroke="#FFFFFF" strokeWidth={3} opacity={1 - k} />;
        })}
      </g>
    );
  }

  // Arremesso: o objeto sai da mão em arco e cai no saco amarelo.
  plan.actors.forEach((a) => {
    const seg = a.segs.find((s) => s.do === 'toss_prop' && sec >= s.start - 0.6);
    if (!seg) return;
    const t = sec - seg.start;
    const enter = popOut(progress(t, -0.6, -0.25));
    const flight = progress(t, 0.48, 1.05);
    const size = 1.25 * a.u;
    const from: [number, number] = [actorAt(plan.actors, a, seg.start).x + seg.dir * 30 * a.u, ground - 80 * a.u];
    const mouthY = ground - 27 * size;
    const fx = lerp(from[0], seg.aim, flight);
    const fy = lerp(from[1], mouthY, flight) - Math.sin(flight * Math.PI) * 34 * a.u;
    const prop = a.spec.prop_in_hand || 'shirt';
    const squash = 1 + Math.sin(progress(t, 1.05, 1.35) * Math.PI) * 0.14;
    parts.push(
      <g key={`toss-${a.spec.id}`}>
        {flight > 0 && flight < 1 ? <g transform={`translate(${fx},${fy}) scale(${a.u}) rotate(${flight * 420 * seg.dir})`}><PropGlyph id={prop} color={a.spec.shirt_color || skin.shirts[a.index % skin.shirts.length]} line={skin.line} paper={skin.paper} /></g> : null}
        <g transform={`translate(${seg.aim},${ground + 4}) scale(${size * enter * squash},${(size * enter) / squash})`}><HazardBag line={skin.line} open={t < 1.1 ? 1 : 0} /></g>
      </g>
    );
  });

  const alpha = plan.world === 'split_diagram' ? null : fxAt(plan, 'particles_bounce', sec);
  const gamma = plan.world === 'split_diagram' ? null : fxAt(plan, 'beam_pierce', sec);
  if (alpha || gamma) {
    parts.push(<Rays key="rays" plan={plan} sec={sec} alpha={Boolean(alpha)} gamma={Boolean(gamma)} reach={w * 1.6} fps={fps} />);
  }
  return <>{parts}</>;
};

/** Radiação entre dois atores: alfa bate na pele e volta; gama atravessa o corpo e segue. */
export const Rays: React.FC<WorldFxProps & { alpha: boolean; gamma: boolean; reach: number }> = ({ plan, sec, alpha, gamma, reach }) => {
  const { ground } = plan.geo;
  const source = anchorOf(plan, undefined, 'source');
  const target = anchorOf(plan, undefined, 'target');
  const sx = actorAt(plan.actors, source, sec).x;
  const alone = target === source;
  const tx = alone ? sx + reach * 0.4 : actorAt(plan.actors, target, sec).x;
  const dir = Math.sign(tx - sx) || 1;
  const y = ground - 46 * Math.min(source.u * 1.2, target.u);
  const x0 = sx + dir * 14 * source.u;
  const skinX = tx - dir * 15 * target.u;
  const tall = 46 * target.u;
  return (
    <g>
      {alpha ? (
        <g>
          <path d={`M${skinX},${ground - tall * 1.9} Q${skinX + dir * 16},${y} ${skinX},${ground - 4}`} stroke="#FFC9A3" strokeWidth={15} fill="none" strokeLinecap="round" />
          <path d={`M${skinX},${ground - tall * 1.9} Q${skinX + dir * 16},${y} ${skinX},${ground - 4}`} stroke="#B5623A" strokeWidth={3} fill="none" strokeDasharray="10 9" />
          {bounce(9, sec, 11).map((q, i) => {
            const cx = lerp(x0, skinX - dir * 16, q.x);
            const cy = y + q.y * tall * 0.55;
            return (
              <g key={i} opacity={q.alpha}>
                {q.hit > 0 ? <circle cx={skinX - dir * 8} cy={cy} r={12 + 30 * (1 - q.hit)} fill="none" stroke="#FFF1B8" strokeWidth={5} opacity={q.hit} /> : null}
                <circle cx={cx} cy={cy} r={15 * q.r} fill="#FFB020" stroke="#5B2B00" strokeWidth={4} />
                <path d={`M${cx - 6 * q.r},${cy} h${12 * q.r} M${cx},${cy - 6 * q.r} v${12 * q.r}`} stroke="#5B2B00" strokeWidth={3.5} />
              </g>
            );
          })}
        </g>
      ) : null}
      {gamma ? (
        <g fill="none" strokeLinecap="round">
          {[-0.34, 0, 0.34].map((k) => {
            const d = wavePath(Math.min(x0, x0 + dir * reach), Math.max(x0, x0 + dir * reach), y + k * tall, 12, 74, sec * dir);
            return <g key={k}><path d={d} stroke="#C77DFF" strokeWidth={17} opacity={0.25} /><path d={d} stroke="#E9C8FF" strokeWidth={5.5} /></g>;
          })}
          <circle cx={tx} cy={y} r={(24 + Math.sin(sec * 14) * 4) * target.u * 0.7} fill="#C77DFF" opacity={0.3} />
        </g>
      ) : null}
    </g>
  );
};

// ---------------------------------------------------------------------------
// Painéis fixos na tela, sempre dentro da área segura
// ---------------------------------------------------------------------------

interface HudProps {
  box: Box;
  style: StyleDefinition;
  plan: StagePlan;
  sec: number;
}

const Plate: React.FC<{ box: Box; enter: number; children: React.ReactNode }> = ({ box, enter, children }) => {
  const { skin } = usePen();
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  return (
    <g opacity={clamp01(enter * 3)} transform={`translate(${cx} ${cy}) scale(${popOut(enter)}) translate(${-cx} ${-cy})`}>
      <path d={rectPath(box.x, box.y, box.w, box.h, 24)} fill={skin.paper} stroke={skin.line} strokeWidth={6} />
      {children}
    </g>
  );
};

/** Intensidade relativa pela distância real entre os dois primeiros atores: 100% no ponto mais próximo da cena. */
function inverseSquare(plan: StagePlan, sec: number): number {
  const [a, b] = plan.actors;
  if (!a || !b) return 100;
  const gap = (t: number) => Math.max(1, Math.abs(actorAt(plan.actors, a, t).x - actorAt(plan.actors, b, t).x));
  let nearest = Infinity;
  for (let t = 0; t <= plan.duration; t += 0.1) nearest = Math.min(nearest, gap(t));
  return 100 * (nearest / gap(sec)) ** 2;
}

const BarGraph: React.FC<HudProps> = ({ box, style, plan, sec }) => {
  const { skin } = usePen();
  const fx = fxAt(plan, 'bar_graph', sec);
  if (!fx) return null;
  const physical = fx.value === null;
  const curve = physical || /d²|d2\b|dist/i.test(fx.cue.label || '');
  const value = physical ? inverseSquare(plan, sec) : fx.value ?? 0;
  const peak = curve ? 100 : Math.max(...plan.fx.filter((f) => f.type === 'bar_graph').flatMap((f) => [Math.abs(f.value_from ?? 0), Math.abs(f.value_to ?? 0)]), 1);
  const level = clamp01(Math.abs(value) / peak);
  const ink = readable(style.palette.ink, skin.paper);
  const hot = mix('#2FA84F', HOT, clamp01((level - 0.2) / 0.6));
  const family = numberFont(style.fonts.heading);
  const b = inset(box, 34, 22);
  const barW = 84;
  const base = b.y + b.h - 8;
  const top = b.y + 50;
  const px = b.x + barW + 290;
  const pw = b.x + b.w - px;
  const d = Math.sqrt(1 / Math.max(0.08, level));
  const at = (k: number) => [px + ((k - 1) / 2) * pw, base - ((base - top) / (k * k))] as const;
  const text = `${Math.round(value).toLocaleString('pt-BR')}${curve ? '%' : ''}`;
  return (
    <Plate box={box} enter={fx.enter}>
      <SvgText text={fx.cue.label || 'Intensidade × distância'} box={{ x: b.x, y: b.y - 6, w: b.w, h: 44 }} family={style.fonts.body} maxSize={36} color={ink} />
      <path d={rectPath(b.x, top, barW, base - top, 10)} fill={mix(skin.paper, ink, 0.12)} />
      <path d={rectPath(b.x, base - (base - top) * level, barW, (base - top) * level, 10)} fill={hot} stroke={ink} strokeWidth={4} />
      <text x={b.x + barW + 24} y={(top + base) / 2 + 30} fontFamily={fontStack(family)} fontSize={92} fill={hot}>{text}</text>
      {curve ? (
        <g fill="none" stroke={ink} strokeLinecap="round">
          <path d={`M${px},${top} V${base} H${px + pw}`} strokeWidth={5} />
          <path d={Array.from({ length: 31 }, (_, i) => `${i ? 'L' : 'M'}${at(1 + i / 15).join(',')}`).join(' ')} stroke={hot} strokeWidth={8} />
          <path d={`M${at(d)[0]},${base} V${at(d)[1]}`} strokeWidth={3} strokeDasharray="8 8" />
          <circle cx={at(d)[0]} cy={at(d)[1]} r={14} fill={hot} strokeWidth={4} />
        </g>
      ) : (
        <g>
          <path d={rectPath(px, (top + base) / 2 - 26, pw, 52, 12)} fill={mix(skin.paper, ink, 0.12)} />
          <path d={rectPath(px, (top + base) / 2 - 26, pw * level, 52, 12)} fill={hot} />
        </g>
      )}
    </Plate>
  );
};

const Stopwatch: React.FC<HudProps> = ({ box, style, plan, sec }) => {
  const { skin } = usePen();
  const fx = fxAt(plan, 'stopwatch', sec);
  if (!fx) return null;
  const value = fx.value ?? sec - fx.first;
  const whole = Math.floor(value + 1e-3);
  const ink = readable(style.palette.ink, skin.paper);
  const r = Math.min(box.h * 0.36, box.w * 0.2);
  const cx = box.x + 34 + r;
  const cy = box.y + box.h / 2 + 10;
  const angle = value * 72 - 90;
  const tx = cx + r + 26;
  const tw = box.x + box.w - tx - 20;
  const tick = 1 + 0.08 * Math.exp(-((value + 1e-3) % 1) * 9);
  const size = Math.min(96, tw / 3.1);
  return (
    <Plate box={box} enter={fx.enter}>
      <path d={`M${cx - 13},${cy - r - 20} h26 M${cx},${cy - r - 20} v18`} stroke={ink} strokeWidth={9} strokeLinecap="round" />
      <circle cx={cx} cy={cy} r={r} fill="#FFFFFF" stroke={ink} strokeWidth={9} />
      <path d={`M${cx},${cy} L${cx},${cy - r + 9} A${r - 9},${r - 9} 0 ${(value * 72) % 360 > 180 ? 1 : 0} 1 ${cx + Math.cos((angle * Math.PI) / 180) * (r - 9)},${cy + Math.sin((angle * Math.PI) / 180) * (r - 9)} Z`} fill={HOT} opacity={0.3} />
      {Array.from({ length: 12 }, (_, i) => <path key={i} d={`M${cx},${cy - r + 8} v9`} transform={`rotate(${i * 30} ${cx} ${cy})`} stroke={ink} strokeWidth={4} />)}
      <path d={`M${cx},${cy} L${cx + Math.cos((angle * Math.PI) / 180) * r * 0.76},${cy + Math.sin((angle * Math.PI) / 180) * r * 0.76}`} stroke={HOT} strokeWidth={9} strokeLinecap="round" />
      <circle cx={cx} cy={cy} r={9} fill={ink} />
      <g transform={`translate(${tx} ${cy + 14}) scale(${tick})`}>
        <text fontFamily={fontStack('JetBrains Mono')} fontSize={size} fontWeight={700} fill={ink}>{`${String(Math.floor(whole / 60)).padStart(2, '0')}:${String(whole % 60).padStart(2, '0')}`}</text>
      </g>
      {fx.cue.label ? <SvgText text={fx.cue.label} box={{ x: tx, y: cy + 34, w: tw, h: 64 }} family={style.fonts.body} maxSize={32} color={ink} /> : null}
    </Plate>
  );
};

const GeigerDial: React.FC<HudProps> = ({ box, style, plan, sec }) => {
  const { skin } = usePen();
  const fx = fxAt(plan, 'geiger_dial', sec);
  if (!fx) return null;
  const cues = plan.fx.filter((f) => f.type === 'geiger_dial');
  const peak = Math.max(...cues.flatMap((f) => [f.value_from ?? 0, f.value_to ?? 0]), 0);
  // Sem número no roteiro, o ponteiro só ilustra a subida; nenhum valor é escrito.
  const raw = fx.value === null ? lerp(0.08, 0.9, easeOut(fx.run)) : peak ? (fx.value / Math.max(peak, 100)) * 0.95 : 0;
  const level = clamp01(raw + jitter(sec, 2) * (0.012 + 0.05 * clamp01((raw - 0.45) * 2)));
  const ink = readable(style.palette.ink, skin.paper);
  const r = Math.min(box.h * 0.66, box.w * 0.4);
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h - 56;
  const on = (k: number, q: number) => { const a = Math.PI * (1 - k); return [cx + Math.cos(a) * r * q, cy - Math.sin(a) * r * q] as const; };
  const arc = (a: number, b: number) => `M${on(a, 0.9).join(',')} A${r * 0.9},${r * 0.9} 0 0 1 ${on(b, 0.9).join(',')}`;
  const alarm = level > 0.66;
  return (
    <Plate box={box} enter={fx.enter}>
      <g fill="none" strokeWidth={r * 0.18}>
        <path d={arc(0, 0.4)} stroke="#38B25A" /><path d={arc(0.4, 0.66)} stroke="#FFC83D" /><path d={arc(0.66, 1)} stroke={HOT} opacity={alarm ? 0.75 + 0.25 * Math.sin(sec * 22) : 1} />
      </g>
      {Array.from({ length: 11 }, (_, i) => <path key={i} d={`M${on(i / 10, 0.8).join(',')} L${on(i / 10, 0.7).join(',')}`} stroke={ink} strokeWidth={4} />)}
      <path d={`M${cx},${cy} L${on(level, 0.8).join(',')}`} stroke={ink} strokeWidth={9} strokeLinecap="round" />
      <circle cx={cx} cy={cy} r={16} fill={ink} />
      <path d={HAZARD} transform={`translate(${box.x + 50},${box.y + 48}) scale(${2.6 + (alarm ? Math.sin(sec * 18) * 0.3 : 0)})`} fill={alarm ? HOT : ink} />
      {[0, 1, 2].map((i) => alarm && (sec * 9 + i * 0.4) % 1 < 0.5 ? <path key={i} d={`M${box.x + box.w - 40 - i * 24},${box.y + 34} v${26}`} stroke={HOT} strokeWidth={8} strokeLinecap="round" /> : null)}
      <SvgText text={fx.value === null ? fx.cue.label || 'Radiação' : `${Math.round(fx.value).toLocaleString('pt-BR')} ${fx.cue.label || ''}`} box={{ x: box.x + 20, y: box.y + box.h - 36, w: box.w - 40, h: 32 }} family={style.fonts.body} maxSize={28} color={ink} align="center" />
    </Plate>
  );
};

const HUD: Record<string, React.FC<HudProps>> = { bar_graph: BarGraph, stopwatch: Stopwatch, geiger_dial: GeigerDial };
export const HudFx: React.FC<HudProps & { type: string }> = ({ type, ...props }) => {
  const Panel = HUD[type];
  return Panel ? <Panel {...props} /> : null;
};

/** Tarja de alerta com faixas diagonais em movimento. */
export const AlertBanner: React.FC<{ box: Box; text: string; enter: number; sec: number; style: StyleDefinition; hazard: boolean }> = ({ box, text, enter, sec, style, hazard }) => {
  const { skin } = usePen();
  const fill = hazard ? '#FFD21F' : style.palette.accent;
  const slide = popOut(enter);
  return (
    <g opacity={clamp01(enter * 4)} transform={`translate(${(1 - slide) * -box.w * 0.5} 0)`}>
      <clipPath id="vf-banner"><path d={rectPath(box.x, box.y, box.w, box.h, 14)} /></clipPath>
      <g clipPath="url(#vf-banner)">
        <rect {...{ x: box.x, y: box.y, width: box.w, height: box.h }} fill={fill} />
        {hazard ? Array.from({ length: Math.ceil(box.w / 44) + 3 }, (_, i) => {
          const x = box.x - 88 + i * 44 + ((sec * 40) % 44);
          return <path key={i} d={`M${x},${box.y + box.h} l14,-14 h22 l-14,14 Z M${x + 14},${box.y + 14} l14,-14 h22 l-14,14 Z`} fill="#15121F" />;
        }) : null}
      </g>
      <path d={rectPath(box.x, box.y, box.w, box.h, 14)} fill="none" stroke={skin.line} strokeWidth={6} />
      <SvgText text={text} box={inset(box, 24, hazard ? 17 : 10)} family={style.fonts.heading} maxSize={44} color={readable('#15121F', fill)} align="center" valign="middle" />
    </g>
  );
};
