import React, { useMemo } from 'react';
import { easeInOut, hash, lerp, mix, popOut, progress } from '../../primitives';
import { moodOf } from '../../stage/mood';
import { actorAt, anchorOf, fxAt, laneAt, type ActorPlan, type StagePlan } from '../../stage/timeline';
import { dress } from '../../stage/appearance';
import { calmMood, eyesShut } from '../../stage/creature';
import { HeadFrame } from './CharacterParts3D';
import { CreatureBody, Quadruped3D, Unsupported3D } from './Creature3D';
import { quadPose } from '../../stage/quadruped';
import { PROP_ACTIONS } from '../../stage/contract';
import { doorPose, handle3D } from '../../stage/door';
import { propMotion } from '../../stage/propMotion';
import type { StyleDefinition } from '../../types';
import { poseAt2D, waistAim } from '../../stage2d/pose';
import { Block, Halo, LookContext, Mat, useLook, type RigKind } from '../kit';
import { softShadow } from '../materials/softAtlas';
import type { Blocking, Space } from '../camera3d';
import { ANATOMY_SHAPE, FACET_SHAPE, HERO_SHAPE, POLY_SHAPE, SEAT_HEIGHT, SLIM_SHAPE, TOY_SHAPE, VOXEL_SHAPE, aimArms, quadSkeleton, skeleton3D, type RigShape } from '../skeleton3d';
import { RigAnatomy } from './RigAnatomy';
import { RigFacet } from './RigFacet';
import { RigHero } from './RigHero';
import { RigLowPoly } from './RigLowPoly';
import { MoodCrystal, RigSlim } from './RigSlim';
import { RigToy } from './RigToy';
import { RigVoxel } from './RigVoxel';
import { GlbActor3D, wearsModel } from './GlbActor3D';
import { Bones, type RigProps, type Scan, HandModel, Prop3D } from './shared';

const HAIR = ['#4A2E1C', '#C96A2B', '#22202A', '#D9B45A'];
/** Aparência fixa por papel: o mesmo personagem não troca de cabelo nem de calça entre as cenas. */
const LOOKS = ['hero', 'short', 'partner', 'extra'];
const PANTS = ['#26355E', '#5A4030', '#3A3A46', '#4C5A3A'];
const SKIN = '#EDB98F';
const DEG = Math.PI / 180;

/** Corpo, medidas e giro (em graus) de cada tipo de personagem. */
const RIGS: Record<RigKind, { Rig: React.FC<RigProps>; shape: RigShape; profile: number }> = {
  poly: { Rig: RigLowPoly, shape: POLY_SHAPE, profile: 74 },
  voxel: { Rig: RigVoxel, shape: VOXEL_SHAPE, profile: 62 },
  toy: { Rig: RigToy, shape: TOY_SHAPE, profile: 62 },
  slim: { Rig: RigSlim, shape: SLIM_SHAPE, profile: 70 },
  facet: { Rig: RigFacet, shape: FACET_SHAPE, profile: 68 },
  hero: { Rig: RigHero, shape: HERO_SHAPE, profile: 64 },
  anatomy: { Rig: RigAnatomy, shape: ANATOMY_SHAPE, profile: 62 },
};

/** Preenchimento frontal dos atores em cenário escuro: separa pelo e roupa do fundo sem clarear o lugar. */
const DARK_FILL: Record<string, { color: string; k: number }> = { dim_industrial: { color: '#FFDDB5', k: 0.032 } };

/** Efeitos que abrem o corte de raio-X em quem é atingido, e a cor que a região ganha. */
const SCAN_FX: [type: string, color: string][] = [['heat_target', '#FF4A30'], ['glowing_handprints', '#39FF6A'], ['beam_pierce', '#C77DFF'], ['particles_bounce', '#FFB020']];

/** Quanto o corpo do ator está aberto agora: inteiro no raio-X, só o tronco quando um efeito o atinge. */
function scanOf(plan: StagePlan, actor: ActorPlan, sec: number, full: boolean): Scan {
  const beat = Math.max(0, Math.sin(sec * 7)) ** 3;
  const hits = SCAN_FX.map(([type, color]) => ({ color, cue: fxAt(plan, type, sec), type })).filter(({ type, cue }) => cue && !(plan.world === 'split_diagram' && type !== (full ? 'beam_pierce' : '')) && anchorOf(plan, cue.cue.anchor, 'target') === actor);
  const hit = hits[0];
  const enter = hit?.cue ? easeInOut(progress(sec, hit.cue.first, hit.cue.first + 0.5)) : 0;
  return { open: full ? 1 : enter, full, heat: enter * (0.8 + 0.2 * Math.sin(sec * 6)), color: hit?.color || '#FF4A30', beat };
}

export interface Actor3DProps {
  actor: ActorPlan;
  plan: StagePlan;
  space: Space;
  sec: number;
  style: StyleDefinition;
  mouth: { open: number; wide: number } | null;
  xray?: boolean;
  /** Opacidade do cristal de humor sobre a cabeça; sem valor, o ator não tem cristal. */
  crystal?: number;
  /** Posição e giro impostos pela câmera (plano sobre o ombro). */
  place?: Blocking;
}

/** Um ator do roteiro no mundo 3D: a mesma linha do tempo e as mesmas poses do palco 2D, com corpo de verdade. */
export const Actor3D: React.FC<Actor3DProps> = ({ actor, plan, space, sec, style, mouth, xray = false, crystal, place }) => {
  const look = useLook();
  const voxel = look.kind === 'voxel';
  // O modelo didático tem o próprio interior: pele translúcida e órgãos no lugar da casca de raio-X.
  const didactic = look.kind === 'anatomy';
  const ghosted = xray && !didactic;
  const { Rig, shape, profile } = RIGS[look.kind];
  const { spec, index, scale } = actor;
  const state = actorAt(plan.actors, actor, sec);
  const pose = poseAt2D(actor, state, sec, waistAim(plan, actor, state, sec));
  // Quem age mostra o gesto para a câmera; quem anda ou abraça fica quase de perfil.
  let yaw = place ? place.yaw : state.dir * lerp(profile, 34, pose.side) * DEG;
  const { seg } = state;
  // Bicho de quatro patas fica de três quartos parado e quase de perfil andando: de frente, as patas somem.
  if (actor.quad && !place) {
    const walkingNow = seg.travel > 0 && state.t < seg.travel;
    yaw = Math.abs(state.dir) < 0.05 ? (space.X(state.x) > space.screenX ? -48 : 48) * DEG : state.dir * (walkingNow ? 80 : 58) * DEG;
  }
  if (!place && seg.travel > 0 && Math.abs(seg.z1 - seg.z0) > 0.3) {
    // Andando em profundidade, o corpo aponta para onde vai: de três quartos de costas rumo ao fundo.
    const heading = Math.atan2((seg.x1 - seg.x0) / space.ppu, seg.z1 - seg.z0);
    const turned = Math.sign(heading || state.dir || 1) * Math.min(158 * DEG, Math.abs(heading));
    // Quem entrou pela porta continua virado para dentro.
    yaw = lerp(yaw, turned, easeInOut(state.t / 0.3) * (seg.do === 'step_through' ? 1 : 1 - easeInOut((state.t - seg.travel) / 0.4)));
  }
  // Diante do objeto, o corpo mira a posição real dele, inclusive a profundidade, sem dar as costas à câmera.
  const { prop: aimed, travel } = state.seg;
  if (!place && aimed && PROP_ACTIONS.includes(state.seg.do) && state.t > travel) {
    const angle = Math.atan2(space.X(aimed.x) - space.X(state.x), (aimed.wall?.z ?? aimed.spec.z ?? aimed.shape.z) - state.z);
    // Porta na parede pede as costas quase inteiras para a câmera.
    const face = Math.sign(angle || state.dir || 1) * Math.min((aimed.wall ? 150 : 108) * DEG, Math.max(55 * DEG, Math.abs(angle)));
    yaw = lerp(yaw, face, easeInOut((state.t - travel) / 0.3));
  }
  // A mão que age é a do lado da câmera.
  const near = state.dir < -0.05 ? 1 : -1;
  const p = style.palette;
  const slot = LOOKS.indexOf(spec.role || '');
  // Dois atores com o mesmo papel não podem sair iguais.
  const twin = plan.actors.slice(0, index).some((a) => a.spec.role === spec.role);
  const wardrobe = slot < 0 || twin ? (Math.max(0, slot) + index) % LOOKS.length : slot;
  const outfit = dress(spec, {
    skin: look.figure === 'brick' ? '#F7C52B' : SKIN, shirt: [p.accent, p.accent2, p.muted, mix(p.accent2, p.muted, 0.5)][wardrobe], pants: PANTS[wardrobe], hair: HAIR[wardrobe],
  });
  const { wear } = outfit;
  const fitted = wear ? { ...shape, shoulder: shape.shoulder * wear.shoulders } : shape;
  let sk = skeleton3D(pose, near, scale, fitted);
  const k = actor.u / space.ppu;
  const z = place ? place.z : state.z + laneAt(plan, actor, sec) + (state.seg.do === 'hug_cling' ? 0.2 : scale < 0.8 ? 0.12 : 0);
  // Abrindo a porta, a mão vai à maçaneta e acompanha o arco da folha; depois solta.
  if (!place && seg.do === 'open_door' && seg.prop?.wall && seg.beat !== undefined) {
    const door = doorPose(sec - seg.beat);
    const [hx, hy, hz] = handle3D(seg.prop.shape.w, seg.prop.shape.h, propMotion(plan, seg.prop, sec).open);
    // A mão voxel é grossa: segura um pouco abaixo e atrás do eixo, para a alavanca continuar visível girando.
    const dx = space.X(seg.prop.x) + hx + (voxel ? 0.07 : 0.02) - space.X(state.x);
    const dz = seg.prop.wall.z + hz - z;
    const local: [number, number, number] = [(dx * Math.cos(yaw) - dz * Math.sin(yaw)) / k, hy / k, (dx * Math.sin(yaw) + dz * Math.cos(yaw)) / k];
    sk = aimArms(sk, [local[0], local[1] - (voxel ? 0.1 / k : 0.02 / k), local[2]], door.reach * (1 - easeInOut((door.t - 0.85) / 0.35)), fitted);
  }

  const acting = state.resting ? '' : state.seg.do;
  const mood = moodOf(acting, spec.expression);
  const wide = mood === 'surprised' || mood === 'scared';
  const shut = eyesShut(spec);
  const blink = shut || (!wide && (sec + index * 0.9) % (2.7 + hash(index, 3) * 1.6) < 0.12);
  const tossed = actor.segs.some((s) => s.do === 'toss_prop' && sec - s.start > 0.48);
  const talking = spec.speaking && mouth && !['shock', 'panic', 'fall', 'collapse'].includes(acting);
  const walking = travel > 0 && state.t < travel;
  // O clipe acompanha o que o corpo faz: caminhada até o objeto primeiro, gesto depois.
  const beat = walking
    ? { name: state.seg.do === 'run_to' || state.seg.do === 'hug_cling' ? 'run_to' : state.seg.do === 'step_back' ? 'step_back' : 'walk_to', t: state.t }
    : { name: !acting || ['walk_to', 'run_to', 'step_back', 'step_through'].includes(acting) ? 'idle' : acting, t: state.t - travel };
  // Quem atende o telefone o segura mesmo sem ter vindo com ele na mão.
  const onCall = acting === 'answer_phone' || (acting === 'listen_closely' && state.prev?.do === 'answer_phone');
  const held = onCall && !walking ? 'phone_ear' : tossed ? undefined : spec.prop_in_hand;

  const inHand = held && held === spec.prop_in_hand && spec.hand_blueprint ? { id: held, blueprint: spec.hand_blueprint }
    : held && spec.hand_glb && spec.hand_size ? { id: held, glb: spec.hand_glb, size: spec.hand_size } : null;
  const cue = fxAt(plan, 'glowing_handprints', sec);
  const prints = cue && anchorOf(plan, cue.cue.anchor, 'target') === actor ? popOut(progress(sec, cue.first, cue.first + 0.45)) : 0;
  const glow = spec.glow_color;
  const ghost = glow || '#8FE3FF';
  const fill = DARK_FILL[plan.set?.lighting || ''];
  const body = useMemo(
    () => ({ ...look, shader: look.bodyShader || look.shader, xray: ghosted ? ghost : undefined, tint: glow ? { color: glow, k: plan.world === 'dark_reveal' ? 0.22 : 0.07 } : fill }),
    [look, ghosted, ghost, glow, plan.world, fill]
  );
  const body3d: RigProps = {
    sk, ...outfit, prints, bare: spec.prop_in_hand === 'shirt', prop: held,
    face: { mood: ghosted ? 'skull' : calmMood(mood, shut), blink, jaw: talking && mouth ? mouth.open : null, look: wear?.face },
    nod: (pose.tilt * 1.1 + pose.look[1] * 3) * DEG, turn: (place ? 0 : -yaw * 0.42) + pose.look[0] * near * -5 * DEG,
  };

  if (actor.quad && wear?.creature) {
    const qp = quadPose(actor, state, sec);
    const quad = actor.quad;
    const talk = talking && mouth ? mouth.open : 0;
    const top = (quad.height + quad.headR * 1.4) * k;
    return (
      <group position={[place ? place.x : space.X(state.x), 0, z]}>
        <mesh position={[0, 0.052, 0.02]} rotation={[-Math.PI / 2, 0, yaw]}>
          <planeGeometry args={[Math.max(0.3, quad.bodyX * 5 * k), Math.max(0.4, quad.half * 2.7 * k)]} />
          <LookContext.Provider value={look}><Mat solid map={softShadow()} opacity={0.92} /></LookContext.Provider>
        </mesh>
        {glow ? <Halo at={[0, quad.bodyY * k, -0.45]} size={[quad.half * 4 * k, quad.height * 2.2 * k, 1]} color={glow} opacity={0.5 + Math.sin(sec * 4) * 0.08} /> : null}
        {crystal ? <MoodCrystal mood={mood} y={top + 0.24} sec={sec} opacity={crystal} /> : null}
        <HandModel.Provider value={inHand}>
          <LookContext.Provider value={body}>
            <group rotation={[0, yaw, 0]} scale={k}>
              <Quadruped3D
                quad={quad} sk={quadSkeleton(quad, qp, near)} pose={qp} wear={wear} spec={spec}
                headTurn={place ? 0 : -yaw * (qp.walking ? 0.25 : 0.6)} nod={qp.head * 0.5 - talk * 0.16}
                mouth={held ? <Prop3D id={held} color={outfit.shirt} voxel={voxel} /> : undefined}
              />
            </group>
          </LookContext.Provider>
        </HandModel.Provider>
      </group>
    );
  }

  return (
    <group position={[place ? place.x : space.X(state.x), 0, z]}>
      <mesh position={[0, 0.052, 0.02]} rotation={[-Math.PI / 2, 0, yaw * pose.fall]} scale={[1 + pose.fall * 0.2, 1 + pose.fall * 1.6, 1]}>
        <planeGeometry args={[(voxel ? 1.5 : 1.3) * scale * (1 - pose.lift * 0.02), (voxel ? 1.25 : 1.05) * scale * (1 - pose.lift * 0.02)]} />
        <LookContext.Provider value={look}><Mat solid map={softShadow()} opacity={0.92} /></LookContext.Provider>
      </mesh>
      {glow ? (
        <Halo at={[0, 0.95 * scale, -0.45]} size={[2.5 * scale, 2.9 * scale, 1]} color={glow} opacity={0.5 + Math.sin(sec * 4) * 0.08} />
      ) : null}
      {crystal ? <MoodCrystal mood={mood} y={(sk.head[1] + sk.headR * 1.35) * k * (1 - pose.fall * 0.75) + 0.24} sec={sec} opacity={crystal} /> : null}
      <HandModel.Provider value={inHand}>
      <LookContext.Provider value={body}>
        <group rotation={[0, yaw, 0]} scale={k}>
          {acting === 'sit' ? <Block at={[0, SEAT_HEIGHT / 2, -3]} size={[voxel ? 28 : 24, SEAT_HEIGHT, 22]} tex="planks" /> : null}
          <group rotation={[-86 * DEG * pose.fall, 0, 0]} position={[0, pose.fall * 7, pose.fall * 48]}>
            {wear?.creature && !wear.creature.supported ? <Unsupported3D /> : (
              <HeadFrame.Provider value={{ center: sk.head, r: sk.headR }}>
                {spec.model_glb && wearsModel(look) && !ghosted && !wear?.creature && !wear?.coat ? <GlbActor3D spec={spec} act={beat} mouth={talking ? mouth : null} {...body3d} fallback={<Rig {...body3d} />} /> : <Rig {...body3d} scan={didactic ? scanOf(plan, actor, sec, xray) : undefined} />}
                {wear && !ghosted ? (
                  <group scale={[wear.girth, 1, wear.girth]}>
                    <CreatureBody sk={sk} wear={wear} half={voxel ? 12.8 : Math.max(10.6, shape.shoulder * 0.92)} deep={voxel ? 6.6 : look.kind === 'toy' ? 8.6 : 7.4} near={near} />
                  </group>
                ) : null}
              </HeadFrame.Provider>
            )}
            {ghosted ? <Bones sk={sk} color={ghost} sec={sec} voxel={voxel} turn={place ? 0 : -yaw * 0.42} /> : null}
          </group>
        </group>
      </LookContext.Provider>
      </HandModel.Provider>
    </group>
  );
};
