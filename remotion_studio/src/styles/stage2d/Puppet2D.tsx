import React from 'react';
import { clamp01, easeInOut, hash, iconPath, lerp, mix, readable } from '../primitives';
import type { ActorPlan, ActorState, StagePlan } from '../stage/timeline';
import { dress, fabrics } from '../stage/appearance';
import { moodOf } from '../stage/mood';
import { calmMood, eyesShut, hasTrait } from '../stage/creature';
import { quadPose } from '../stage/quadruped';
import { Apron2D, Cane2D, CreatureHead2D, Quadruped2D, CreatureTail2D, LabCoat2D, Unsupported2D } from './Creature2D';
import { usePen } from './Ink';
import { HairBack2D, HeadGear2D, TorsoWear2D } from './Wardrobe2D';
import { shake } from './wobble';
import { BODY, poseAt2D, reach, skeletonOf, type HugAim, type Pt } from './pose';
import { handleOnStage } from '../stage/camera';
import { HeldProp2D, heldShape } from './AnimatedProp2D';
import { BlueprintProp2D } from './BlueprintProp2D';
import { project2DDepth } from '../stage/depth';
import { doorPose } from '../stage/door';
import { propMotion } from '../stage/propMotion';

export const HAZARD = 'M0,-9 A9,9 0 0 1 7.8,-4.5 L2.6,-1.5 A3,3 0 0 0 0,-3 Z M7.8,4.5 A9,9 0 0 1 0,9 L0,3 A3,3 0 0 0 2.6,1.5 Z M-7.8,4.5 A9,9 0 0 1 -7.8,-4.5 L-2.6,-1.5 A3,3 0 0 0 -2.6,1.5 Z M-1.6,0 A1.6,1.6 0 1 1 1.6,0 A1.6,1.6 0 1 1 -1.6,0 Z';
const SHIRT = 'M-7,-9 L-3,-10 Q0,-7 3,-10 L7,-9 L13,-3 L9,1 L7,-1 L7,11 L-7,11 L-7,-1 L-9,1 L-13,-3 Z';

/** Objeto solto ou na mão, em unidades do ator. */
export const PropGlyph: React.FC<{ id: string; color: string; line: string; paper: string }> = ({ id, color, line, paper }) => {
  if (id === 'shirt') return <path d={SHIRT} fill={color} stroke={line} strokeWidth={1.4} strokeLinejoin="round" />;
  if (id === 'hazard_bag') return <HazardBag line={line} open={0} />;
  return (
    <g transform="scale(0.2) translate(-50,-50)" fill="none" strokeLinecap="round" strokeLinejoin="round">
      {/* Só a forma do objeto: contorno escuro por fora e a cor por dentro, sem moldura. */}
      <path d={iconPath(id)} stroke={line} strokeWidth={19} />
      <path d={iconPath(id)} stroke={paper} strokeWidth={8} />
    </g>
  );
};

/** Saco amarelo de risco, com a base em y = 0. `open` 1 = boca aberta. */
export const HazardBag: React.FC<{ line: string; open: number }> = ({ line, open }) => (
  <g strokeLinejoin="round">
    <path d={`M-12,0 Q-17,-14 ${lerp(-4, -11, open)},-27 L${lerp(4, 11, open)},-27 Q17,-14 12,0 Q0,3 -12,0 Z`} fill="#FFD21F" stroke={line} strokeWidth={1.6} />
    {open > 0.5 ? <ellipse cy={-27} rx={11} ry={2.6} fill="#8A6A00" stroke={line} strokeWidth={1.4} /> : <path d="M-7,-31 L-3,-27 L3,-27 L7,-31" stroke={line} strokeWidth={1.8} fill="none" />}
    <path d={HAZARD} transform="translate(0,-12) scale(0.95)" fill={line} />
  </g>
);

const BROWS: Record<string, string> = {
  angry: 'M-8,-6.5 L-2.5,-4 M8,-6.5 L2.5,-4', sad: 'M-8,-4.5 L-2.5,-7 M8,-4.5 L2.5,-7', scared: 'M-8,-6 L-2.5,-8.5 M8,-6 L2.5,-8.5',
  surprised: 'M-7.5,-8 Q-5,-10 -2.5,-8 M7.5,-8 Q5,-10 2.5,-8', thinking: 'M-8,-6 L-2.5,-6 M2.5,-8 L8,-7', happy: 'M-7.5,-6 Q-5,-7.5 -2.5,-6 M7.5,-6 Q5,-7.5 2.5,-6', neutral: 'M-7.5,-6 L-2.5,-6 M7.5,-6 L2.5,-6',
};
const MOUTHS: Record<string, string> = {
  neutral: 'M-3.5,6 L3.5,6', happy: 'M-5,4.5 Q0,10.5 5,4.5', sad: 'M-4.5,8 Q0,3.5 4.5,8', angry: 'M-4.5,7.5 Q0,4.5 4.5,7.5', thinking: 'M-3,6.5 L3.5,5', scared: 'M-4.5,7 L-2.2,5 L0,7 L2.2,5 L4.5,7',
};

export interface PuppetProps {
  actor: ActorPlan;
  state: ActorState;
  sec: number;
  ground: number;
  hug: HugAim | null;
  mouth: { open: number; wide: number } | null;
  mode?: 'normal' | 'xray';
  /** Objeto que já saiu da mão (arremesso). */
  emptyHand?: boolean;
  glow?: string;
  /** Palco resolvido, para alcançar a maçaneta. */
  plan?: StagePlan;
  /** Contorno de luz em volta do corpo: na noite o traço escuro continua escuro e ainda se destaca. */
  rim?: string;
}

/** Ator articulado: um esqueleto com cinemática inversa, vestido pelo estilo (palito, chapado, silhueta) ou visto em raio-X. */
export const Puppet2D: React.FC<PuppetProps> = ({ actor, state, sec, ground, hug, mouth, mode = 'normal', emptyHand, glow, plan, rim }) => {
  const { skin, take } = usePen();
  const { spec, u, index } = actor;
  const outfit = dress(spec, { skin: skin.body, shirt: skin.shirts[index % skin.shirts.length], pants: skin.pants, hair: mix(skin.pants, '#2A1712', 0.6) });
  const creature = outfit.wear?.creature;
  const asked = mode === 'normal' ? spec.rig || skin.rig : 'stick';
  // Bicho de palito vira palito sem silhueta: o boneco chapado segura a cor do pelo.
  const rig = creature && mode === 'normal' && asked === 'stick' ? 'flat' : asked;
  const stick = rig === 'stick';
  const dark = rig === 'silhouette';
  const xray = mode === 'xray';
  const pose = poseAt2D(actor, state, sec, hug);
  const sign = state.dir < -0.05 ? -1 : 1;
  const bones = skeletonOf(pose, sign, actor.scale, stick);
  const boiling = skin.boil > 0 && skin.boilScale > 0 && skin.filter === 'none';
  const boil = (p: Pt, k: number): Pt => {
    if (!boiling) return p;
    // Cada junta treme por conta própria; em unidades do ator, para o traço ter o mesmo tremor em qualquer tamanho.
    const [x, y] = shake(k * 97, index * 61, skin.boilScale * 0.42, take % 4);
    return [p[0] + (x - k * 97) / u, p[1] + (y - index * 61) / u];
  };
  const limbs = (list: typeof bones.arms, k: number) => list.map((l, i) => ({ ...l, root: boil(l.root, k + i * 3), joint: boil(l.joint, k + i * 3 + 1), end: boil(l.end, k + i * 3 + 2) })) as typeof bones.arms;
  const sk = { ...bones, hip: boil(bones.hip, 1), neck: boil(bones.neck, 2), head: boil(bones.head, 3), arms: limbs(bones.arms, 4), legs: limbs(bones.legs, 10) };
  // Abrindo a porta, a mão da frente vai até a maçaneta e acompanha a folha.
  const act = state.seg;
  if (act.do === 'open_door' && act.prop?.wall && act.beat !== undefined && plan) {
    const door = doorPose(sec - act.beat);
    // Quem vai entrar solta a alavanca antes do primeiro passo.
    const free = actor.segs.some((s) => s.do === 'step_through') ? easeInOut((door.t - 1.15) / 0.3) : easeInOut((door.t - 1.8) / 0.4);
    const k = door.reach * (1 - free);
    if (k > 0) {
      const hand = handleOnStage(plan, act.prop, propMotion(plan, act.prop, sec).open);
      // Volta a perspectiva do próprio ator para as coordenadas dele.
      const own = project2DDepth(plan.geo, state.z);
      const x = state.x + (hand.x - state.x) / own.scale;
      const y = ground + (hand.y - own.groundY) / own.scale;
      const arm = sk.arms[1];
      const goal: Pt = [lerp(arm.end[0], (x - state.x) / u, k), lerp(arm.end[1], (y - ground) / u, k)];
      sk.arms = [sk.arms[0], { root: arm.root, ...reach(arm.root, goal, BODY.arm, BODY.forearm, sign * 0.5) }] as typeof sk.arms;
    }
  }
  const line = xray ? glow || '#8FE3FF' : skin.line;
  // Na silhueta e no raio-X a ficha só muda o contorno do corpo.
  const wear = xray ? undefined : outfit.wear;
  const girth = wear?.girth ?? 1;
  const skinTone = xray || dark ? line : outfit.skin;
  const holdsShirt = spec.prop_in_hand === 'shirt';
  const shirt = dark ? line : outfit.shirt;
  const pants = dark ? line : outfit.pants;
  const cloth = fabrics({ skin: skinTone, top: shirt, pants, wear, bare: holdsShirt });
  const torsoFill = xray ? line : holdsShirt ? skinTone : shirt;
  const sw = (stick ? 3.6 : 8) * lerp(1, girth, 0.7);
  const cut = skin.filter === 'paper' && mode === 'normal';

  const limb = (l: { root: Pt; joint: Pt; end: Pt }) => {
    const c = l.joint;
    // Curva pela articulação: dobra visível sem quina de dobradiça.
    const near = (p: Pt): Pt => [lerp(c[0], p[0], 0.28), lerp(c[1], p[1], 0.28)];
    const a = near(l.root);
    const b = near(l.end);
    return `M${l.root} L${a} Q${c} ${b} L${l.end}`;
  };
  const { hip, neck, head, headR } = sk;
  const w = (stick ? 7.5 : 9.5) * girth * (wear?.shoulders ?? 1);
  const torso = `M${hip[0] - w * 0.72},${hip[1] + 1} L${neck[0] - w},${neck[1] + 2} Q${neck[0]},${neck[1] - 3} ${neck[0] + w},${neck[1] + 2} L${hip[0] + w * 0.72},${hip[1] + 1} Q${hip[0]},${hip[1] + 4} ${hip[0] - w * 0.72},${hip[1] + 1} Z`;
  const outline = [...sk.arms.map(limb), ...sk.legs.map(limb)];

  const seg = (d: string, color: string, k: string) => (
    <g key={k}>
      {!stick && !dark && !xray ? <path d={d} stroke={line} strokeWidth={sw + 2.6} /> : null}
      <path d={d} stroke={stick || dark || xray ? line : color} strokeWidth={xray ? 7.5 : sw} opacity={xray ? 0.22 : 1} />
    </g>
  );
  const foot = (l: { end: Pt; joint: Pt }, k: number) => (
    <path key={`f${k}`} d={`M${l.end[0] - sign * 1.5},${l.end[1] - 1.4} l${sign * 6},0`} stroke={(!dark && wear?.shoes) || line} strokeWidth={stick ? 3.8 : 5.4} opacity={xray ? 0.3 : 1} />
  );
  const long = cloth.fore === shirt && cloth.fore !== skinTone;
  const sleeve = (l: { root: Pt; joint: Pt; end: Pt }) => (long ? limb({ ...l, end: [lerp(l.joint[0], l.end[0], 0.82), lerp(l.joint[1], l.end[1], 0.82)] }) : `M${l.root} L${lerp(l.root[0], l.joint[0], 0.6)},${lerp(l.root[1], l.joint[1], 0.6)}`);
  const sleeved = !xray && !holdsShirt && cloth.upper !== skinTone;
  // Na bermuda e na saia, a perna de fora é redesenhada na cor da pele abaixo da barra.
  const calf = (l: { joint: Pt; end: Pt }, k: string) => (wear && !dark && cloth.shin !== pants ? <path key={k} d={`M${l.joint} L${l.end}`} stroke={cloth.shin} strokeWidth={stick ? sw * 0.9 : sw} /> : null);
  const legInk = stick && wear?.bottom && !dark ? pants : null;

  const acting = state.resting ? '' : state.seg.do;
  const shut = eyesShut(spec);
  const mood = calmMood(moodOf(acting, spec.expression), shut);
  const wide = mood === 'surprised' || mood === 'scared';
  const blinkEvery = 2.7 + hash(index, 3) * 1.6;
  const blink = !wide && (sec + index * 0.9) % blinkEvery < 0.12;
  const faceX = state.dir * 3.4;
  const lookX = pose.look[0] * (state.dir || 0.4);
  // Sem `speaking`, a boca é só a expressão: em narração off ninguém mexe os lábios.
  const talking = mouth && !['shock', 'panic', 'fall', 'collapse'].includes(acting);
  // Quem atende o telefone o segura mesmo sem ter vindo com ele na mão.
  const held = acting === 'answer_phone' && state.t >= state.seg.travel ? 'phone' : emptyHand ? undefined : spec.prop_in_hand;
  const jaw = talking ? mouth.open : mood === 'surprised' ? 0.8 : 0;
  const mouthW = talking ? lerp(2.2, 5, mouth.wide) : 3.2;
  const hand = sk.arms[1].end;

  const made = held && held === spec.prop_in_hand ? spec.hand_blueprint : undefined;
  const heldArt = held && !xray ? (made
    // Em unidades do boneco: o maior lado cabe na mão e o ponto de pega vai até ela.
    ? <g transform={`translate(${(-made.grip_point[0] * 22) / Math.max(...made.size)},${(made.grip_point[1] * 22) / Math.max(...made.size)})`}><BlueprintProp2D data={made} unit={22 / Math.max(...made.size)} line={line} weight={1.4} /></g>
    : heldShape(held)
    ? <HeldProp2D kind={held} />
    : <PropGlyph id={held} color={spec.shirt_color || shirt} line={dark ? readable('#FFFFFF', line) : line} paper={skin.paper} />) : null;

  const face = (
    <g transform={`translate(${faceX},${pose.look[1] * 0.9}) scale(${headR / 13})`}>
      {shut || blink || pose.look[1] > 2.4 ? (
        <path d="M-7,-0.6 Q-4.8,1 -2.6,-0.6 M2.6,-0.6 Q4.8,1 7,-0.6" stroke={line} strokeWidth={shut ? 2.2 : 1.5} />
      ) : (
        [-4.8, 4.8].map((x) => (
          <g key={x}>
            {wide ? <circle cx={x} cy={-1.4} r={3.5} fill="#FFFFFF" stroke={line} strokeWidth={1.1} /> : null}
            {wear?.face.eyeStyle === 'wide' && !wide ? <circle cx={x} cy={-1.2} r={2.9} fill="#FFFFFF" stroke={line} strokeWidth={0.9} /> : null}
            <ellipse cx={x + lookX} cy={-1.2 + pose.look[1] * 0.4} rx={wide ? 1.4 : 1.8} ry={wide ? 1.4 : wear?.face.eyeStyle === 'narrow' ? 1 : 1.8} fill={wear?.face.eye ? mix(wear.face.eye, line, 0.3) : line} />
          </g>
        ))
      )}
      <path d={BROWS[mood] || BROWS.neutral} stroke={line} strokeWidth={1.5} />
      {jaw > 0.08 ? (
        <g>
          <path d={`M${-mouthW},5.2 Q0,${4.4 - (mood === 'happy' ? 0 : jaw * 1.4)} ${mouthW},5.2 Q${mouthW * 0.8},${5.4 + jaw * 6.4} 0,${5.4 + jaw * 6.4} Q${-mouthW * 0.8},${5.4 + jaw * 6.4} ${-mouthW},5.2 Z`} fill="#5B1A22" stroke={line} strokeWidth={1.2} />
          {jaw > 0.5 ? <path d={`M${-mouthW * 0.55},${4.6 + jaw * 5.4} Q0,${3 + jaw * 5} ${mouthW * 0.55},${4.6 + jaw * 5.4}`} stroke="#E46A75" strokeWidth={1.6} /> : null}
        </g>
      ) : (
        <path d={MOUTHS[mood] || MOUTHS.neutral} stroke={line} strokeWidth={1.6} />
      )}
    </g>
  );

  if (creature && !creature.supported) {
    return <g transform={`translate(${state.x},${ground}) scale(${u})`} fill="none" strokeLinecap="round"><Unsupported2D line={line} /></g>;
  }

  if (actor.quad && outfit.wear && creature) {
    const qp = quadPose(actor, state, sec);
    return (
      <g transform={`translate(${state.x},${ground}) scale(${u})`} fill="none" strokeLinecap="round" strokeLinejoin="round">
        {xray ? null : <ellipse cx={0} cy={1} rx={actor.quad.half * 0.95} ry={Math.max(1.6, actor.quad.half * 0.08)} fill="#000000" opacity={0.18} />}
        <Quadruped2D
          quad={actor.quad} pose={qp} creature={creature} wear={outfit.wear} line={line} sign={sign} flat={dark || xray} shut={shut} blink={blink} mouthOpen={jaw}
          collar={hasTrait(spec, 'collar') && !xray} rim={cut || rim ? rim || '#FFFDF6' : undefined} glow={glow} snout={spec.parts?.snout} robust={spec.parts?.torso_ratio === 'robust'} held={heldArt} heldKind={held}
        />
      </g>
    );
  }

  return (
    <g transform={`translate(${state.x},${ground}) scale(${u})`} fill="none" strokeLinecap="round" strokeLinejoin="round">
      {xray ? null : (
        <g fill="#000000">
          <ellipse cx={0} cy={1.2} rx={lerp(21, 13, clamp01(pose.lift / 12)) + pose.fall * 27} ry={3.6} opacity={0.1} />
          <ellipse cx={0} cy={1} rx={lerp(14, 8, clamp01(pose.lift / 12)) + pose.fall * 25} ry={2.1} opacity={0.2} />
        </g>
      )}
      <g transform={pose.fall ? `translate(0,${-7 * pose.fall}) rotate(${-86 * pose.fall * sign})` : undefined}>
        {glow ? (
          <g stroke={glow}>
            {[13, 8.5].map((extra) => (
              <g key={extra} opacity={(extra > 10 ? 0.16 : 0.3) * (0.75 + Math.sin(sec * 5 + index) * 0.2)} strokeWidth={sw + extra}>
                <path d={outline.join(' ')} />
                <path d={torso} strokeWidth={extra} />
                <circle cx={head[0]} cy={head[1]} r={headR} strokeWidth={extra} />
              </g>
            ))}
          </g>
        ) : null}
        {cut || rim ? (
          <g stroke={rim || '#FFFDF6'} strokeWidth={sw + 7}>
            {outline.map((d, i) => <path key={i} d={d} />)}
            <path d={torso} strokeWidth={7} />
            <circle cx={head[0]} cy={head[1]} r={headR} strokeWidth={7} />
          </g>
        ) : null}

        {creature ? <CreatureTail2D creature={creature} hip={hip} side={-sign} line={line} flat={dark || xray} /> : null}
        {seg(limb(sk.legs[0]), pants, 'l0')}
        {legInk ? <path d={limb(sk.legs[0])} stroke={legInk} strokeWidth={sw + 1.6} /> : null}
        {calf(sk.legs[0], 'c0')}
        {foot(sk.legs[0], 0)}
        {state.seg.do !== 'hug_cling' ? seg(limb(sk.arms[0]), skinTone, 'a0') : null}
        {sleeved && outfit.wear?.coat ? <path d={sleeve(sk.arms[0])} stroke={line} strokeWidth={(stick ? 5.4 : 8.4) * lerp(1, girth, 0.7) + 2.2} /> : null}
        {sleeved ? <path d={sleeve(sk.arms[0])} stroke={shirt} strokeWidth={(stick ? 5.4 : 8.4) * lerp(1, girth, 0.7)} /> : null}
        {seg(limb(sk.legs[1]), pants, 'l1')}
        {legInk ? <path d={limb(sk.legs[1])} stroke={legInk} strokeWidth={sw + 1.6} /> : null}
        {calf(sk.legs[1], 'c1')}
        {foot(sk.legs[1], 1)}
        <path d={`M${neck} L${lerp(neck[0], head[0], 0.7)},${lerp(neck[1], head[1], 0.7)}`} stroke={stick || dark ? line : skinTone} strokeWidth={stick ? 3.6 : 7} opacity={xray ? 0.3 : 1} />
        <path d={torso} fill={torsoFill} fillOpacity={xray ? 0.2 : 1} stroke={line} strokeWidth={xray ? 1 : 2} />
        {wear && !dark ? <TorsoWear2D hip={hip} neck={neck} w={w} top={shirt} pants={pants} skin={skinTone} line={line} wear={wear} bare={holdsShirt} /> : null}
        {creature && !dark && !wear?.coat && !wear?.apron && creature.head !== 'angular_bot' ? <ellipse cx={(hip[0] + neck[0]) / 2 + sign} cy={(hip[1] + neck[1]) / 2 + 2} rx={w * 0.55} ry={(hip[1] - neck[1]) * 0.34} fill={creature.muzzle} /> : null}
        {wear?.coat && !dark ? <LabCoat2D hip={hip} neck={neck} w={w} /> : null}
        {wear?.apron && !dark ? <Apron2D hip={hip} neck={neck} w={w} line={line} /> : null}
        {xray ? <Bones sk={sk} color={line} beat={0.6 + Math.sin(sec * 7) * 0.4} /> : null}

        <g transform={`translate(${head}) rotate(${(pose.lean * 0.5 + pose.tilt) * sign})`}>
          {creature && outfit.wear ? (
            <CreatureHead2D creature={creature} wear={outfit.wear} r={headR} line={line} shift={faceX} shut={shut} blink={blink} lookX={lookX * 0.5} mouthOpen={jaw} flat={dark || xray} />
          ) : (
            <>
          {wear ? <HairBack2D r={headR} hair={dark ? line : outfit.hair} line={line} wear={wear} side={sign} /> : null}
          <circle r={headR} transform={boiling ? `rotate(${(take % 4) * 47}) scale(${1.012},${0.988})` : undefined} fill={skinTone} fillOpacity={xray ? 0.2 : 1} stroke={line} strokeWidth={xray ? 1 : 2.4} />
          {xray ? <Skull r={headR} color={line} shift={faceX} /> : dark ? (wear ? <HeadGear2D r={headR} hair={line} line={line} wear={{ ...wear, hatColor: line, face: {} }} faceX={faceX} side={sign} skin={line} layer="over" /> : null) : (
            <>
              {wear?.hair ? null : rig === 'flat' ? (
                <path d={`M${-headR},-1 C${-headR},${-headR * 1.4} ${headR},${-headR * 1.4} ${headR},-1 C${headR * 0.6},${-headR * 0.7} ${-headR * 0.4},${-headR * 0.75} ${-headR},-1 Z`} fill={outfit.hair} stroke={line} strokeWidth={1.4} />
              ) : (
                <path d={[-3, 0, 3].map((x, i) => `M${x},${-headR + 0.5} q${(index % 2 ? -1 : 1) * (2 + i)},${-4 - (i === 1 ? 2.5 : 0)} ${(index % 2 ? -1 : 1) * (4 + i)},${-3.5}`).join(' ')} stroke={line} strokeWidth={1.7} />
              )}
              {wear ? <HeadGear2D r={headR} hair={outfit.hair} line={line} wear={wear} faceX={faceX} side={sign} skin={skinTone} layer="under" /> : null}
              {face}
              {wear ? <HeadGear2D r={headR} hair={outfit.hair} line={line} wear={wear} faceX={faceX} side={sign} skin={skinTone} layer="over" /> : null}
            </>
          )}
              {wear?.bandage && !dark ? <path d={`M${-headR},${-headR * 0.62} Q0,${-headR * 0.9} ${headR},${-headR * 0.5}`} stroke="#F4F1E8" strokeWidth={headR * 0.34} /> : null}
            </>
          )}
        </g>

        {state.seg.do === 'hug_cling' ? seg(limb(sk.arms[0]), skinTone, 'a0') : null}
        {seg(limb(sk.arms[1]), skinTone, 'a1')}
        {sleeved && outfit.wear?.coat ? <path d={sleeve(sk.arms[1])} stroke={line} strokeWidth={(stick ? 5.4 : 8.4) * lerp(1, girth, 0.7) + 2.2} /> : null}
        {sleeved ? <path d={sleeve(sk.arms[1])} stroke={shirt} strokeWidth={(stick ? 5.4 : 8.4) * lerp(1, girth, 0.7)} /> : null}
        {!xray && !dark ? sk.arms.map((a, i) => <circle key={i} cx={a.end[0]} cy={a.end[1]} r={stick ? 2.9 : 4.3} fill={skinTone} stroke={line} strokeWidth={1.4} />) : null}
        {wear?.cane ? <Cane2D hand={sk.arms[0].end} side={-sign} line={line} /> : null}
        {held && !xray ? (
          <g transform={`translate(${hand[0] + sign * 5},${hand[1] - 3}) scale(${held === 'hazard_bag' ? 0.6 : 1})`}>
            {heldArt}
          </g>
        ) : null}
      </g>
    </g>
  );
};

const Skull: React.FC<{ r: number; color: string; shift: number }> = ({ r, color, shift }) => (
  <g transform={`scale(${r / 13})`} stroke={color} strokeWidth={1.3}>
    <path d="M-9,1 C-10,-13 10,-13 9,1 L6,5 L5.5,10 L-5.5,10 L-6,5 Z" fill={color} fillOpacity={0.35} />
    <g transform={`translate(${shift * 0.6},0)`} fill="#04121F"><circle cx={-4} cy={-0.5} r={2.6} /><circle cx={4} cy={-0.5} r={2.6} /><path d="M0,3 L-1.2,5 L1.2,5 Z M-3,7 L-3,9.6 M0,7 L0,9.6 M3,7 L3,9.6" /></g>
  </g>
);

/** Ossos presos às articulações: acompanham qualquer pose do ator. */
const Bones: React.FC<{ sk: ReturnType<typeof skeletonOf>; color: string; beat: number }> = ({ sk, color, beat }) => {
  const { hip, neck } = sk;
  const along = (t: number): Pt => [lerp(neck[0], hip[0], t), lerp(neck[1], hip[1], t)];
  return (
    <g stroke={color}>
      {[...sk.arms, ...sk.legs].map((l, i) => (
        <g key={i}>
          <path d={`M${l.root} L${l.joint} M${l.joint} L${l.end}`} strokeWidth={2} />
          {[l.root, l.joint, l.end].map((p, k) => <circle key={k} cx={p[0]} cy={p[1]} r={1.7} fill={color} />)}
        </g>
      ))}
      <path d={`M${neck} L${hip}`} strokeWidth={2.4} strokeDasharray="2 1.6" />
      {[0.14, 0.28, 0.42, 0.56].map((t, i) => {
        const [x, y] = along(t);
        const r = 7.5 - i * 0.7;
        return <path key={t} d={`M${x},${y} C${x - r},${y - 2} ${x - r},${y + 3} ${x - r * 0.45},${y + 4} M${x},${y} C${x + r},${y - 2} ${x + r},${y + 3} ${x + r * 0.45},${y + 4}`} strokeWidth={1.3} />;
      })}
      <path d={`M${hip[0] - 6},${hip[1] - 4} Q${hip[0]},${hip[1] + 6} ${hip[0] + 6},${hip[1] - 4} Q${hip[0]},${hip[1] - 1} ${hip[0] - 6},${hip[1] - 4} Z`} fill={color} fillOpacity={0.4} strokeWidth={1.3} />
      <circle cx={along(0.32)[0] + 2.5} cy={along(0.32)[1]} r={2.2 + beat} fill="#FF5A6E" stroke="none" opacity={0.85} />
    </g>
  );
};
