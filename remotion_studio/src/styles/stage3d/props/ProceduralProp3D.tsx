import React from 'react';
import * as THREE from 'three';
import { mix } from '../../primitives/color';
import { hash } from '../../primitives/timing';
import type { PropShape } from '../../stage/props';
import { Block, Mat, Slab, useLook, type V3 } from '../kit';
import { iconTexture, labelTexture } from '../materials/pixelAtlas';

interface PartProps {
  at: V3;
  size: V3;
  color: string;
  turn?: V3;
  glow?: string;
  tex?: 'metal' | 'planks' | 'dark_planks';
}

/** Peça do objeto no acabamento do estilo: textura pixelada, quina viva ou canto redondo. */
const Part: React.FC<PartProps> = ({ at, size, color, turn, glow, tex }) => {
  const { finish, kind } = useLook();
  if (glow) return <Block at={at} size={size} turn={turn} color={glow} solid />;
  if (finish === 'texel') return <Block at={at} size={size} turn={turn} color={color} tex={tex} />;
  const r = finish === 'facet' || kind === 'voxel' ? 0 : Math.min(...size) * (finish === 'clay' ? 0.42 : 0.22);
  return <Slab at={at} size={size} turn={turn} color={color} r={r} />;
};

const Round: React.FC<{ at: V3; r: number; h: number; color: string; turn?: V3; r2?: number; glow?: string }> = ({ at, r, h, color, turn, r2 = r, glow }) => {
  const { finish, kind } = useLook();
  const sides = kind === 'voxel' ? 4 : finish === 'texel' || finish === 'facet' ? 9 : 22;
  return <mesh position={at} rotation={turn || [0, 0, 0]}><cylinderGeometry args={[r2, r, h, sides]} />{glow ? <Mat solid color={glow} /> : <Mat color={color} />}</mesh>;
};

const FLAT: V3 = [Math.PI / 2, 0, 0];

/** Carretel com raios, para o giro aparecer. */
const Reel: React.FC<{ at: V3; r: number; spin: number }> = ({ at, r, spin }) => (
  <group position={at} rotation={[0, 0, -(spin * Math.PI) / 180]}>
    <Round at={[0, 0, 0]} r={r} h={0.014} color="#E8E8EE" turn={FLAT} />
    {[0, 1, 2].map((i) => <group key={i} rotation={[0, 0, (i * Math.PI * 2) / 3]}><Part at={[0, r * 0.45, 0.012]} size={[r * 0.22, r * 0.9, 0.006]} color="#23242B" /></group>)}
  </group>
);
const each = <T,>(list: T[], draw: (v: T, i: number) => React.ReactNode) => list.map((v, i) => <React.Fragment key={i}>{draw(v, i)}</React.Fragment>);

interface RecipeProps extends PropShape {
  sec: number;
  /** Folha da porta: 0 fechada, 1 aberta. */
  open: number;
  /** Luz própria (1 = normal), giro dos carretéis em graus e telefone tocando. */
  light: number;
  spin: number;
  ringing: boolean;
}

/** Receitas em unidades de mundo, com a base em y = 0 e a frente para a câmera. */
const RECIPES: Record<string, React.FC<RecipeProps>> = {
  payphone: ({ w, h, d, sec, ringing }) => (
    <group>
      <Part at={[0, 0.05, 0]} size={[w * 0.55, 0.1, d]} color="#4A505C" tex="metal" />
      <Part at={[0, h * 0.3, -d * 0.1]} size={[0.12, h * 0.6, 0.12]} color="#8B95A3" tex="metal" />
      <Part at={[0, h * 0.66, -d * 0.42]} size={[w, h * 0.46, 0.06]} color="#1F6FB8" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.48, h * 0.66, 0]} size={[0.06, h * 0.46, d * 0.86]} color="#2B86D9" />)}
      <Part at={[0, h * 0.94, 0]} size={[w * 1.06, h * 0.12, d * 1.05]} color="#2B86D9" />
      <Part at={[0, h * 0.94, d * 0.54]} size={[w * 0.86, h * 0.07, 0.03]} color="#EAF8FF" glow={Math.sin(sec * 9) > -0.9 ? '#EAF8FF' : '#9FC4D6'} />
      <Part at={[w * 0.06, h * 0.64, -d * 0.1]} size={[w * 0.46, h * 0.3, d * 0.42]} color="#C9D0D8" tex="metal" />
      <Part at={[w * 0.06, h * 0.72, d * 0.13]} size={[w * 0.3, h * 0.045, 0.03]} color="#0E2B1B" glow="#6BF0A2" />
      {each([0, 1, 2, 3, 4, 5, 6, 7, 8], (i) => <Part at={[w * 0.06 + ((i % 3) - 1) * 0.075, h * 0.66 - Math.floor(i / 3) * 0.075, d * 0.13]} size={[0.05, 0.05, 0.03]} color="#23262E" />)}
      <group position={ringing ? [Math.sin(sec * 58) * 0.025, Math.abs(Math.sin(sec * 47)) * 0.03, 0.02] : [0, 0, 0]}>
        <Part at={[-w * 0.3, h * 0.66, d * 0.12]} size={[0.07, h * 0.17, 0.07]} color="#15171D" />
        {each([-1, 1], (s) => <Part at={[-w * 0.3, h * 0.66 + s * h * 0.08, d * 0.16]} size={[0.12, 0.09, 0.13]} color="#15171D" />)}
      </group>
      <Part at={[-w * 0.24, h * 0.53, d * 0.08]} size={[0.025, h * 0.12, 0.025]} color="#8B95A3" turn={[0, 0, 0.5]} />
    </group>
  ),
  vhs_tape: ({ w, h, d, spin }) => (
    <group rotation={[-0.35, 0.18, 0]} position={[0, 0.03, 0]}>
      <Part at={[0, h / 2, 0]} size={[w, h, d]} color="#23242B" />
      <Part at={[0, h * 0.78, d / 2]} size={[w * 0.82, h * 0.22, 0.012]} color="#F4EBD0" />
      <Part at={[-w * 0.1, h * 0.78, d / 2 + 0.008]} size={[w * 0.5, h * 0.04, 0.008]} color="#B3322C" />
      <Part at={[0, h * 0.4, d / 2]} size={[w * 0.7, h * 0.36, 0.012]} color="#0F1014" />
      {each([-1, 1], (s) => <Reel at={[s * w * 0.2, h * 0.4, d / 2 + 0.01]} r={h * 0.14} spin={spin} />)}
    </group>
  ),
  tv: ({ w, h, d, sec, light }) => (
    <group>
      <Part at={[0, h * 0.44, 0]} size={[w, h * 0.8, d]} color="#6B4A30" tex="dark_planks" />
      <Part at={[-w * 0.1, h * 0.46, d / 2]} size={[w * 0.7, h * 0.64, 0.04]} color="#1A1B20" />
      <Part at={[-w * 0.1, h * 0.46, d / 2 + 0.03]} size={[w * 0.6, h * 0.54, 0.02]} color="#9CC4FF" glow={mix('#2A3A55', mix('#7FA9E8', '#E6F1FF', hash(Math.floor(sec * 12), 3)), Math.min(1, light))} />
      {each([0, 1, 2, 3], (i) => <Part at={[-w * 0.1, h * (0.26 + i * 0.13), d / 2 + 0.045]} size={[w * 0.6, h * 0.022, 0.006]} color="#39506E" glow={mix('#39506E', '#C4DAF6', hash(Math.floor(sec * 12) + i, 7))} />)}
      {each([0.62, 0.42], (y) => <Round at={[w * 0.38, h * y, d / 2 + 0.03]} r={h * 0.055} h={0.05} color="#D9CDB4" turn={FLAT} />)}
      {each([-1, 1], (s) => <Part at={[s * w * 0.14, h * 0.98, 0]} size={[0.018, h * 0.36, 0.018]} color="#C9D0D8" turn={[0, 0, -s * 0.5]} />)}
    </group>
  ),
  tape_player: ({ w, h, d, spin }) => (
    <group>
      <Part at={[0, h / 2, 0]} size={[w, h, d]} color="#33363F" />
      <Part at={[0, h * 0.62, d / 2]} size={[w * 0.5, h * 0.44, 0.02]} color="#15171C" />
      {each([-1, 1], (s) => <Reel at={[s * w * 0.12, h * 0.62, d / 2 + 0.015]} r={h * 0.12} spin={spin} />)}
      {each([0, 1, 2, 3, 4], (i) => <Part at={[(i - 2) * w * 0.17, h * 0.2, d / 2 + 0.01]} size={[w * 0.12, h * 0.16, 0.04]} color={i ? '#C9D0D8' : '#D8362E'} />)}
      <Part at={[0, h * 1.12, 0]} size={[w * 0.7, 0.03, 0.04]} color="#8B95A3" />
    </group>
  ),
  radio: ({ w, h, d }) => (
    <group>
      <Part at={[0, h * 0.44, 0]} size={[w, h * 0.86, d]} color="#8A4F2A" tex="planks" />
      <Part at={[-w * 0.18, h * 0.44, d / 2]} size={[w * 0.5, h * 0.6, 0.02]} color="#E3CFA0" />
      {each([0, 1, 2, 3], (i) => <Part at={[-w * 0.18, h * (0.24 + i * 0.13), d / 2 + 0.014]} size={[w * 0.46, h * 0.03, 0.01]} color="#6B4A30" />)}
      <Part at={[w * 0.28, h * 0.62, d / 2 + 0.01]} size={[w * 0.28, h * 0.14, 0.02]} color="#FFC873" glow="#FFC873" />
      <Round at={[w * 0.28, h * 0.3, d / 2 + 0.03]} r={h * 0.1} h={0.05} color="#2B221C" turn={FLAT} />
    </group>
  ),
  door: ({ w, h, d, open }) => (
    <group>
      {each([-1, 1], (s) => <Part at={[s * (w / 2 - 0.06), h / 2, 0]} size={[0.12, h, d]} color="#5B3A24" tex="dark_planks" />)}
      <Part at={[0, h - 0.06, 0]} size={[w, 0.12, d]} color="#5B3A24" tex="dark_planks" />
      <Part at={[0, h / 2 - 0.06, -d * 0.3]} size={[w - 0.2, h - 0.12, 0.02]} color="#05060A" glow="#05060A" />
      <group position={[-(w / 2 - 0.12), 0, d * 0.2]} rotation={[0, -1.25 * open, 0]}>
        <Part at={[(w - 0.24) / 2, h / 2 - 0.07, 0]} size={[w - 0.26, h - 0.16, 0.07]} color="#9A6436" tex="planks" />
        {each([0.72, 0.3], (y) => <Part at={[(w - 0.24) / 2, h * y, 0.04]} size={[w * 0.52, h * 0.27, 0.02]} color="#7A4B28" />)}
        <Round at={[w - 0.36, h * 0.48, 0.08]} r={0.045} h={0.07} color="#E9C24A" turn={FLAT} />
      </group>
    </group>
  ),
  flashlight: ({ w, h }) => (
    <group rotation={[0, 0.35, 0]} position={[0, h / 2, 0]}>
      <Round at={[-w * 0.12, 0, 0]} r={h * 0.3} h={w * 0.66} color="#2B2E36" turn={[0, 0, Math.PI / 2]} />
      <Round at={[w * 0.3, 0, 0]} r={h * 0.5} r2={h * 0.32} h={w * 0.24} color="#D9A928" turn={[0, 0, Math.PI / 2]} />
      <Round at={[w * 0.43, 0, 0]} r={h * 0.44} h={0.02} color="#FFF6D0" turn={[0, 0, Math.PI / 2]} glow="#FFF6D0" />
      <mesh position={[w * 1.5, 0, 0]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[h * 0.4, h * 2.2, w * 2.1, 14, 1, true]} /><Mat solid additive color="#FFE9A8" opacity={0.2} side={THREE.DoubleSide} fog={false} /></mesh>
    </group>
  ),
  chair: ({ w, h, d }) => (
    <group>
      {each([0, 1, 2, 3], (i) => <Part at={[(i % 2 ? 1 : -1) * w * 0.42, h * 0.22, (i < 2 ? 1 : -1) * d * 0.42]} size={[0.06, h * 0.45, 0.06]} color="#7A4B28" tex="dark_planks" />)}
      <Part at={[0, h * 0.46, 0]} size={[w, 0.07, d]} color="#A8713E" tex="planks" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.42, h * 0.74, -d * 0.44]} size={[0.06, h * 0.52, 0.06]} color="#7A4B28" tex="dark_planks" />)}
      {each([0.66, 0.92], (y) => <Part at={[0, h * y, -d * 0.44]} size={[w * 0.8, h * 0.12, 0.05]} color="#A8713E" tex="planks" />)}
    </group>
  ),
  table: ({ w, h, d }) => (
    <group>
      <Part at={[0, h - 0.04, 0]} size={[w, 0.08, d]} color="#A8713E" tex="planks" />
      {each([0, 1, 2, 3], (i) => <Part at={[(i % 2 ? 1 : -1) * w * 0.43, h * 0.46, (i < 2 ? 1 : -1) * d * 0.4]} size={[0.08, h * 0.92, 0.08]} color="#7A4B28" tex="dark_planks" />)}
    </group>
  ),
  suitcase: ({ w, h, d }) => (
    <group>
      <Part at={[0, h * 0.44, 0]} size={[w, h * 0.84, d]} color="#8A4B2C" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.3, h * 0.44, 0]} size={[0.07, h * 0.86, d * 1.03]} color="#5B2F1B" />)}
      {each([-1, 1], (s) => <Part at={[s * w * 0.3, h * 0.7, d / 2 + 0.02]} size={[0.09, 0.07, 0.03]} color="#E9C24A" />)}
      <Part at={[0, h * 0.94, 0]} size={[w * 0.3, 0.05, 0.06]} color="#3A2015" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.14, h * 0.9, 0]} size={[0.04, 0.09, 0.05]} color="#3A2015" />)}
    </group>
  ),
  letter: ({ w, h, d }) => (
    <group rotation={[-0.55, 0.15, 0]} position={[0, 0.04, 0]}>
      <Part at={[0, h / 2, 0]} size={[w, h, d]} color="#F4EBD0" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.24, h * 0.7, d / 2 + 0.006]} size={[w * 0.56, 0.014, 0.008]} color="#B7A887" turn={[0, 0, s * 0.62]} />)}
      <Round at={[0, h * 0.5, d / 2 + 0.01]} r={h * 0.13} h={0.02} color="#B3322C" turn={FLAT} />
    </group>
  ),
  photo: ({ w, h, d }) => (
    <group rotation={[-0.2, 0.15, 0]}>
      <Part at={[0, h / 2, 0]} size={[w, h, d]} color="#6B4527" />
      <Part at={[0, h / 2, d / 2]} size={[w * 0.8, h * 0.82, 0.01]} color="#D9CBAA" />
      <Round at={[0, h * 0.6, d / 2 + 0.008]} r={h * 0.13} h={0.01} color="#5A5048" turn={FLAT} />
      <Part at={[0, h * 0.28, d / 2 + 0.008]} size={[w * 0.46, h * 0.28, 0.01]} color="#5A5048" />
    </group>
  ),
  lamp: ({ w, h, light }) => (
    <group>
      <Round at={[0, 0.03, 0]} r={w * 0.36} h={0.06} color="#3A3E48" />
      <Round at={[0, h * 0.42, 0]} r={0.028} h={h * 0.8} color="#8B95A3" />
      <Round at={[0, h * 0.88, 0]} r={w * 0.5} r2={w * 0.32} h={h * 0.22} color="#FFE2A8" glow={mix('#6E5A36', '#FFD890', Math.min(1, light))} />
    </group>
  ),
  mirror: ({ w, h, d }) => (
    <group rotation={[-0.07, 0, 0]}>
      <Part at={[0, h / 2, 0]} size={[w, h, 0.08]} color="#7A4B28" tex="dark_planks" />
      <Part at={[0, h / 2, 0.045]} size={[w * 0.82, h * 0.9, 0.02]} color="#B9D8E6" />
      {each([-0.12, 0.06], (x) => <Part at={[w * x, h * 0.6, 0.058]} size={[w * 0.06, h * 0.5, 0.006]} color="#EAF8FF" turn={[0, 0, -0.35]} />)}
      {each([-1, 1], (s) => <Part at={[s * w * 0.42, h * 0.3, -d * 0.4]} size={[0.05, h * 0.62, 0.05]} color="#5B3A24" turn={[0.3, 0, 0]} />)}
    </group>
  ),
  bed: ({ w, h, d }) => (
    <group>
      <Part at={[0, h * 0.24, 0]} size={[w, h * 0.24, d]} color="#7A4B28" tex="dark_planks" />
      <Part at={[0, h * 0.44, 0]} size={[w * 0.95, h * 0.2, d * 0.95]} color="#F1ECE4" />
      <Part at={[w * 0.14, h * 0.5, 0.02]} size={[w * 0.68, h * 0.16, d]} color="#4E6FB0" />
      <Part at={[-w * 0.36, h * 0.6, 0]} size={[w * 0.2, h * 0.14, d * 0.7]} color="#FFFFFF" />
      <Part at={[-w * 0.5, h * 0.5, 0]} size={[0.08, h, d]} color="#7A4B28" tex="dark_planks" />
    </group>
  ),
  clock: ({ w, h, d, sec }) => (
    <group position={[0, h / 2, 0]}>
      <Round at={[0, 0, 0]} r={w / 2} h={d} color="#7A4B28" turn={FLAT} />
      <Round at={[0, 0, d / 2 + 0.005]} r={w * 0.4} h={0.01} color="#FFF6E0" turn={FLAT} />
      {each([[0.34, 360, 0.03], [0.24, 30, 0.045]], ([length, speed, thick]) => (
        <group position={[0, 0, d / 2 + 0.02]} rotation={[0, 0, -(Math.floor(sec * 2) / 2) * (speed * Math.PI) / 180]}>
          <Part at={[0, (w * length) / 2, 0]} size={[thick, w * length, 0.012]} color="#23262E" />
        </group>
      ))}
    </group>
  ),
  fire: ({ w, h, d, sec }) => (
    <group>
      {each([-0.6, 0.6], (turn) => <Part at={[0, 0.07, 0]} size={[w, 0.11, d * 0.22]} color="#7A4B28" turn={[0, turn, 0]} tex="dark_planks" />)}
      {each([[0, 0.34, '#FF7A1F'], [-0.22, 0.2, '#FF9A2F'], [0.22, 0.24, '#FF9A2F'], [0, 0.16, '#FFD21F']], ([x, r, color], i) => {
        const tall = h * (i ? 0.55 : 0.85) * (0.82 + 0.3 * hash(Math.floor(sec * 12), i));
        return <Round at={[w * (x as number), 0.1 + tall / 2, i === 3 ? d * 0.2 : 0]} r={w * (r as number)} r2={0.01} h={tall} color={color as string} glow={color as string} />;
      })}
    </group>
  ),
  comment_card: ({ w, h, d, sec }) => (
    <group position={[0, h / 2, 0]}>
      <Part at={[0, 0, 0]} size={[w, h, d]} color="#FFFFFF" />
      <Round at={[-w * 0.32, h * 0.28, d / 2 + 0.01]} r={h * 0.11} h={0.012} color="#2B86D9" turn={FLAT} />
      <Part at={[w * 0.1, h * 0.28, d / 2 + 0.008]} size={[w * 0.5, h * 0.07, 0.01]} color="#8B95A3" />
      {each([-1, 0, 1], (s) => <Round at={[s * w * 0.18, -h * 0.14 + Math.max(0, Math.sin(sec * 6 - s * 1.4)) * h * 0.08, d / 2 + 0.01]} r={h * 0.065} h={0.012} color="#2B86D9" turn={FLAT} />)}
    </group>
  ),
};

const WrittenCard: React.FC<PropShape & { label: string }> = ({ w, h, d, label }) => (
  <group position={[0, h / 2, 0]}>
    <Part at={[0, 0, 0]} size={[w, h, d]} color="#FFFFFF" />
    <mesh position={[0, 0, d / 2 + 0.012]}>
      <planeGeometry args={[w * 0.96, h * 0.96]} />
      <meshBasicMaterial map={labelTexture(label, w / h)} toneMapped={false} />
    </mesh>
  </group>
);

/** Caixa com o desenho do objeto na frente: serve a qualquer coisa sem receita e sem modelo. */
const Labeled: React.FC<PropShape & { kind: string }> = ({ w, h, d, kind }) => {
  const { finish, kind: rig } = useLook();
  const face = iconTexture(kind, rig === 'voxel' ? 32 : finish === 'texel' ? 64 : 128, '#F0DFB4', '#2A1D14');
  return (
    <group>
      <Part at={[0, h / 2, 0]} size={[w, h, d]} color="#A8713E" tex="planks" />
      {each([0.06, 0.94], (y) => <Part at={[0, h * y, 0]} size={[w * 1.04, 0.07, d * 1.04]} color="#7A4B28" tex="dark_planks" />)}
      {kind === 'crate' ? <Part at={[0, h / 2, d / 2 + 0.01]} size={[w * 0.09, h * 1.08, 0.03]} color="#7A4B28" turn={[0, 0, 0.72]} tex="dark_planks" /> : (
        <mesh position={[0, h / 2, d / 2 + 0.012]}><planeGeometry args={[w * 0.74, h * 0.74]} /><Mat map={face} /></mesh>
      )}
    </group>
  );
};

/** Objeto montado com primitivas no acabamento do estilo: sem rede, sem arquivo e igual em qualquer máquina. */
export const ProceduralProp3D: React.FC<{ kind: string; shape: PropShape; sec: number; open?: number; light?: number; spin?: number; ringing?: boolean; label?: string }> = ({ kind, shape, sec, open = 0, light = 1, spin = 0, ringing = false, label }) => {
  if (kind === 'comment_card' && label) return <WrittenCard {...shape} label={label} />;
  const Recipe = RECIPES[kind];
  return Recipe ? <Recipe {...shape} sec={sec} open={open} light={light} spin={spin} ringing={ringing} /> : <Labeled {...shape} kind={kind} />;
};

/** Apoio das coisas pequenas. */
export const PropStand: React.FC<{ w: number; h: number }> = ({ w, h }) => (
  <group>
    <Part at={[0, h - 0.03, 0]} size={[Math.max(0.62, w + 0.16), 0.06, 0.46]} color="#8A5A34" tex="planks" />
    {each([0, 1, 2, 3], (i) => <Part at={[(i % 2 ? 1 : -1) * 0.25, h * 0.47, (i < 2 ? 1 : -1) * 0.17]} size={[0.055, h * 0.94, 0.055]} color="#5B3A24" tex="dark_planks" />)}
    <Part at={[0, h * 0.34, 0]} size={[0.52, 0.04, 0.36]} color="#6B4527" tex="dark_planks" />
  </group>
);

/** Receitas próprias: o que não está aqui usa a caixa com o ícone. */
export const PROP_RECIPES = Object.keys(RECIPES);
