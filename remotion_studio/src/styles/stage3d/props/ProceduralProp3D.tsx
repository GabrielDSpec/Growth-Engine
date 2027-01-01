import React from 'react';
import * as THREE from 'three';
import { mix } from '../../primitives/color';
import { hash } from '../../primitives/timing';
import { HANDLE_ANGLE, HANDLE_Y, LEAF_ANGLE } from '../../stage/door';
import { PROP_SHAPES, SUPPORT_COLORS, type PropShape, type SupportKind } from '../../stage/props';
import { Block, Mat, Slab, useLook, type V3 } from '../kit';
import { labelTexture } from '../materials/pixelAtlas';
import { IconMesh3D } from './IconMesh3D';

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
  /** Porta: maçaneta abaixada (0..1) e se há um lugar de verdade atrás dela. */
  handle?: number;
  portal?: boolean;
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
  door: ({ w, h, d, open, handle = 0, portal }) => {
    // Folha mais estreita que o vão; a maçaneta fica onde `handle3D` diz que a mão pega.
    const leaf = w - 0.26;
    const [plateX, plateY] = [leaf * 0.88, (HANDLE_Y * h) / 2.2];
    return (
      <group>
        {each([-1, 1], (s) => <Part at={[s * (w / 2 - 0.06), h / 2, 0]} size={[0.12, h, d]} color="#5B3A24" tex="dark_planks" />)}
        <Part at={[0, h - 0.06, 0]} size={[w, 0.12, d]} color="#5B3A24" tex="dark_planks" />
        {portal ? null : <Part at={[0, h / 2 - 0.06, -d * 0.3]} size={[w - 0.2, h - 0.12, 0.02]} color="#05060A" glow="#05060A" />}
        <group position={[-(w / 2 - 0.12), 0, d * 0.2]} rotation={[0, LEAF_ANGLE * open, 0]}>
          <Part at={[(w - 0.24) / 2, h / 2 - 0.07, 0]} size={[leaf, h - 0.16, 0.07]} color="#9A6436" tex="planks" />
          {each([0.72, 0.3], (y) => <Part at={[(w - 0.24) / 2, h * y, 0.04]} size={[w * 0.52, h * 0.27, 0.02]} color="#7A4B28" />)}
          {/* Espelho de metal e alavanca, que gira para baixo em torno do pino. */}
          <Part at={[plateX, plateY, 0.048]} size={[0.07, 0.22, 0.026]} color="#C9D0D8" />
          <group position={[plateX, plateY + 0.03, 0.09]} rotation={[0, 0, HANDLE_ANGLE * handle]}>
            <Round at={[0, 0, -0.01]} r={0.034} h={0.07} color="#8B95A3" turn={FLAT} />
            <Part at={[-0.09, 0, 0.025]} size={[0.2, 0.042, 0.034]} color="#E9EEF4" />
          </group>
        </group>
      </group>
    );
  },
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

const HULL = new Map<string, THREE.ExtrudeGeometry>();

/** Casco de madeira: o perfil (proa subindo) puxado na largura, com borda, bancos e mastro. */
export const Boat3D: React.FC<{ w: number; h: number; d: number }> = ({ w, h, d }) => {
  const key = [w, h, d].join();
  let hull = HULL.get(key);
  if (!hull) {
    const side = new THREE.Shape();
    side.moveTo(-w * 0.44, h * 0.42);
    side.lineTo(-w * 0.34, 0);
    side.lineTo(w * 0.26, 0);
    side.lineTo(w * 0.5, h * 0.56);
    side.lineTo(w * 0.3, h * 0.42);
    hull = new THREE.ExtrudeGeometry(side, { depth: d * 0.8, bevelEnabled: true, bevelThickness: d * 0.1, bevelSize: h * 0.04, bevelSegments: 1 });
    hull.translate(0, 0, -d * 0.4);
    HULL.set(key, hull);
  }
  return (
    <group>
      <mesh geometry={hull}><Mat color="#7A4B2C" /></mesh>
      {each([-1, 1], (s) => <Part at={[-w * 0.05, h * 0.46, s * d * 0.47]} size={[w * 0.82, h * 0.09, d * 0.1]} color="#C08A52" tex="planks" />)}
      {each([-0.24, 0.12], (x) => <Part at={[w * x, h * 0.47, 0]} size={[w * 0.09, h * 0.07, d * 0.86]} color="#A8713E" tex="planks" />)}
      <Part at={[-w * 0.06, h * 0.95, 0]} size={[0.05, h * 1.05, 0.05]} color="#5B3A24" tex="dark_planks" />
      <Part at={[w * 0.03, h * 1.36, 0]} size={[w * 0.17, h * 0.2, 0.02]} color="#C8443A" />
    </group>
  );
};

/** Capa, miolo de papel, lombada e fecho: livro ou diário de pé. */
const Volume: React.FC<PropShape & { cover: string; clasp?: boolean }> = ({ w, h, d, cover, clasp }) => (
  <group rotation={[-0.14, -0.42, 0]}>
    <Part at={[0.015, h / 2, 0]} size={[w * 0.92, h * 0.92, d * 0.72]} color="#EFE4C8" />
    {each([-1, 1], (s) => <Part at={[0, h / 2, s * d * 0.44]} size={[w, h, d * 0.18]} color={cover} />)}
    <Part at={[-w * 0.47, h / 2, 0]} size={[w * 0.1, h, d * 1.02]} color={cover} />
    <Part at={[w * 0.04, h * 0.66, d * 0.55]} size={[w * 0.5, h * 0.14, 0.012]} color="#E9C24A" />
    {clasp ? <Part at={[w * 0.24, h * 0.38, d * 0.56]} size={[w * 0.56, h * 0.07, 0.02]} color="#3A2015" /> : null}
    {clasp ? <Round at={[w * 0.46, h * 0.38, d * 0.58]} r={h * 0.05} h={0.03} color="#E9C24A" turn={FLAT} /> : null}
  </group>
);

const Flame: React.FC<{ at: V3; r: number; sec: number }> = ({ at, r, sec }) => {
  const tall = r * (2.6 + hash(Math.floor(sec * 12), 4) * 0.9);
  return (
    <group position={at}>
      <Round at={[0, tall / 2, 0]} r={r} r2={0.005} h={tall} color="#FF9A2F" glow="#FF9A2F" />
      <Round at={[0, tall * 0.28, r * 0.55]} r={r * 0.55} r2={0.004} h={tall * 0.55} color="#FFE27A" glow="#FFE27A" />
    </group>
  );
};

/** Objetos comuns das narrativas fora do vocabulário fixo, todos em volume. */
const ITEMS: Record<string, React.FC<RecipeProps>> = {
  key: ({ w, h, d }) => {
    const gold = '#F2C14E';
    const bow = h * 0.4;
    return (
      <group position={[0, h / 2 + 0.03, 0]} rotation={[0, -0.3, 0.16]}>
        {each([-1, 1], (s) => <Part at={[-w * 0.3, s * bow * 0.8, 0]} size={[bow * 2, bow * 0.45, d]} color={gold} />)}
        {each([-1, 1], (s) => <Part at={[-w * 0.3 + s * bow * 0.8, 0, 0]} size={[bow * 0.45, bow * 2, d]} color={gold} />)}
        <Part at={[w * 0.12, 0, 0]} size={[w * 0.62, h * 0.18, d * 0.8]} color={gold} />
        <Part at={[w * 0.38, -h * 0.22, 0]} size={[w * 0.08, h * 0.34, d * 0.8]} color={gold} />
        <Part at={[w * 0.24, -h * 0.16, 0]} size={[w * 0.07, h * 0.22, d * 0.8]} color={gold} />
      </group>
    );
  },
  control_panel: ({ w, h, d, sec }) => (
    <group>
      <Part at={[0, h * 0.32, 0]} size={[w * 0.86, h * 0.64, d * 0.8]} color="#3D4A58" tex="metal" />
      <group position={[0, h * 0.76, 0.02]} rotation={[-0.5, 0, 0]}>
        <Part at={[0, 0, 0]} size={[w, h * 0.4, d * 0.45]} color="#5A6B7D" tex="metal" />
        {each([0, 1, 2, 3, 4], (i) => {
          const on = hash(Math.floor(sec * 2) + i, 11) > 0.45;
          const color = ['#FF5A4E', '#FFC857', '#5BE38A', '#5BC8FF', '#FF5A4E'][i];
          return <Part at={[(i - 2) * w * 0.17, -h * 0.11, d * 0.25]} size={[w * 0.1, w * 0.1, 0.05]} color={color} glow={on ? color : mix(color, '#1A1E26', 0.65)} />;
        })}
        <Round at={[-w * 0.24, h * 0.07, d * 0.24]} r={w * 0.14} h={0.03} color="#F4EBD0" turn={FLAT} />
        <group position={[-w * 0.24, h * 0.07, d * 0.27]} rotation={[0, 0, Math.sin(sec * 1.8) * 0.9]}><Part at={[0, w * 0.06, 0]} size={[0.018, w * 0.12, 0.012]} color="#C8302A" /></group>
        {each([0.12, 0.32], (x) => <group position={[w * x, h * 0.04, d * 0.28]} rotation={[0.5, 0, 0]}><Part at={[0, h * 0.07, 0]} size={[0.04, h * 0.14, 0.04]} color="#C9D0D8" /><Part at={[0, h * 0.15, 0]} size={[0.09, 0.07, 0.09]} color="#C8302A" /></group>)}
      </group>
    </group>
  ),
  lantern: ({ w, h, sec, light }) => (
    <group>
      <Part at={[0, h * 0.06, 0]} size={[w, h * 0.12, w]} color="#33363F" />
      <Part at={[0, h * 0.4, 0]} size={[w * 0.56, h * 0.52, w * 0.56]} color="#FFD27A" glow={mix('#8A6230', '#FFD27A', Math.min(1, light * (0.85 + 0.15 * Math.sin(sec * 13))))} />
      {each([0, 1, 2, 3], (i) => <Part at={[(i % 2 ? 1 : -1) * w * 0.38, h * 0.4, (i < 2 ? 1 : -1) * w * 0.38]} size={[w * 0.09, h * 0.58, w * 0.09]} color="#33363F" />)}
      <Part at={[0, h * 0.72, 0]} size={[w * 0.96, h * 0.1, w * 0.96]} color="#33363F" />
      <Part at={[0, h * 0.8, 0]} size={[w * 0.6, h * 0.08, w * 0.6]} color="#4A505C" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.2, h * 0.9, 0]} size={[0.028, h * 0.16, 0.028]} color="#8B95A3" />)}
      <Part at={[0, h * 0.98, 0]} size={[w * 0.46, 0.028, 0.028]} color="#8B95A3" />
    </group>
  ),
  candle: ({ w, h, sec }) => (
    <group>
      <Round at={[0, h * 0.04, 0]} r={w * 0.55} h={h * 0.08} color="#C9A24A" />
      <Round at={[0, h * 0.38, 0]} r={w * 0.2} h={h * 0.62} color="#F4EBD0" />
      <Part at={[w * 0.14, h * 0.55, w * 0.08]} size={[w * 0.11, h * 0.2, w * 0.11]} color="#F4EBD0" />
      <Part at={[0, h * 0.73, 0]} size={[0.016, h * 0.08, 0.016]} color="#2A1D14" />
      <Flame at={[0, h * 0.75, 0]} r={w * 0.14} sec={sec} />
    </group>
  ),
  test_tube: ({ w, h }) => (
    <group>
      <Round at={[0, h * 0.04, 0]} r={w * 0.22} r2={w * 0.36} h={h * 0.08} color="#3FD07A" />
      <Round at={[0, h * 0.28, 0]} r={w * 0.36} h={h * 0.4} color="#3FD07A" />
      <Round at={[0, h * 0.67, 0]} r={w * 0.33} h={h * 0.38} color="#D6F0FA" />
      <Round at={[0, h * 0.87, 0]} r={w * 0.46} h={h * 0.035} color="#9FC3D6" />
      <Round at={[0, h * 0.94, 0]} r={w * 0.3} h={h * 0.11} color="#B0793F" />
      <Part at={[-w * 0.16, h * 0.45, w * 0.34]} size={[w * 0.09, h * 0.62, 0.008]} color="#FFFFFF" glow="#FFFFFF" />
    </group>
  ),
  lab_notebook: ({ w, h, d }) => (
    // Aberto e encostado para trás, com as linhas escritas de frente para a câmera.
    <group position={[0, 0.02, d * 0.2]} rotation={[-0.42, 0, 0]}>
      <Part at={[0, h / 2, -0.03]} size={[w, h, 0.035]} color="#B3322C" />
      {each([-1, 1], (s) => <Part at={[s * w * 0.238, h / 2, 0]} size={[w * 0.455, h * 0.9, 0.03]} color="#FBF6E6" />)}
      {each([-1, 1], (s) => each([0.78, 0.64, 0.5, 0.36, 0.22], (y) => <Part at={[s * w * 0.24, h * y, 0.022]} size={[w * (y < 0.3 ? 0.22 : 0.34), h * 0.035, 0.006]} color="#3B4E7A" />))}
      <Part at={[0, h / 2, 0.02]} size={[w * 0.022, h * 0.92, 0.02]} color="#5A5048" />
      <group position={[w * 0.3, h * 0.2, 0.06]} rotation={[0, 0, -0.7]}>
        <Part at={[0, 0, 0]} size={[w * 0.06, h * 0.52, 0.035]} color="#2B86D9" />
        <Part at={[0, -h * 0.29, 0]} size={[w * 0.035, h * 0.08, 0.025]} color="#23262E" />
      </group>
    </group>
  ),
  diary: (shape) => <Volume {...shape} cover="#8A4B2C" clasp />,
  book: (shape) => <Volume {...shape} cover="#2F5C8A" />,
  bottle: ({ w, h }) => (
    <group>
      <Round at={[0, h * 0.3, 0]} r={w * 0.5} h={h * 0.6} color="#2E7D5B" />
      <Round at={[0, h * 0.68, 0]} r={w * 0.5} r2={w * 0.18} h={h * 0.16} color="#2E7D5B" />
      <Round at={[0, h * 0.85, 0]} r={w * 0.18} h={h * 0.18} color="#2E7D5B" />
      <Round at={[0, h * 0.97, 0]} r={w * 0.2} h={h * 0.08} color="#B98A52" />
      <Round at={[0, h * 0.3, 0]} r={w * 0.52} h={h * 0.24} color="#EFE4C8" />
    </group>
  ),
  knife: ({ w, h, d }) => (
    <group position={[0, h / 2 + 0.02, 0]} rotation={[0, -0.25, 0.12]}>
      <Part at={[-w * 0.32, 0, 0]} size={[w * 0.34, h * 0.46, d]} color="#5B3A24" tex="dark_planks" />
      <Part at={[-w * 0.13, 0, 0]} size={[w * 0.05, h, d * 1.3]} color="#C9A24A" />
      <Part at={[w * 0.11, h * 0.02, 0]} size={[w * 0.44, h * 0.42, d * 0.4]} color="#D7DEE6" tex="metal" />
      <mesh position={[w * 0.41, h * 0.02, 0]} rotation={[0, 0, -Math.PI / 2]} scale={[1, 1, (d * 0.4) / (h * 0.42)]}><coneGeometry args={[h * 0.21, w * 0.17, 4]} /><Mat color="#D7DEE6" /></mesh>
    </group>
  ),
  boat: (shape) => <Boat3D {...shape} />,
};

/** Medidas dos objetos de `ITEMS` (mesma unidade de `PROP_SHAPES`). */
export const ITEM_SHAPES: Record<string, PropShape> = {
  key: { w: 0.5, h: 0.24, d: 0.06, z: -0.5, stand: true },
  control_panel: { w: 0.9, h: 1.2, d: 0.42, z: -0.75 },
  lantern: { w: 0.3, h: 0.54, d: 0.3, z: -0.5, stand: true, glow: '#FFC873' },
  candle: { w: 0.26, h: 0.46, d: 0.26, z: -0.5, stand: true, glow: '#FFB95A' },
  diary: { w: 0.36, h: 0.46, d: 0.12, z: -0.5, stand: true },
  book: { w: 0.36, h: 0.46, d: 0.12, z: -0.5, stand: true },
  bottle: { w: 0.18, h: 0.5, d: 0.18, z: -0.5, stand: true },
  knife: { w: 0.54, h: 0.16, d: 0.06, z: -0.45, stand: true },
  boat: { w: 1.5, h: 0.55, d: 0.6, z: -0.9 },
  test_tube: PROP_SHAPES.test_tube,
  lab_notebook: PROP_SHAPES.lab_notebook,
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

/** Caixote de madeira com as ripas. */
const Crate: React.FC<PropShape> = ({ w, h, d }) => (
  <group>
    <Part at={[0, h / 2, 0]} size={[w, h, d]} color="#A8713E" tex="planks" />
    {each([0.06, 0.94], (y) => <Part at={[0, h * y, 0]} size={[w * 1.04, 0.07, d * 1.04]} color="#7A4B28" tex="dark_planks" />)}
    <Part at={[0, h / 2, d / 2 + 0.01]} size={[w * 0.09, h * 1.08, 0.03]} color="#7A4B28" turn={[0, 0, 0.72]} tex="dark_planks" />
  </group>
);

/** Objeto montado com primitivas no acabamento do estilo: sem rede, sem arquivo e igual em qualquer máquina. */
export const ProceduralProp3D: React.FC<{ kind: string; shape: PropShape; sec: number; open?: number; light?: number; spin?: number; ringing?: boolean; label?: string; handle?: number; portal?: boolean }> = ({ kind, shape, sec, open = 0, light = 1, spin = 0, ringing = false, label, handle = 0, portal = false }) => {
  if (kind === 'comment_card' && label) return <WrittenCard {...shape} label={label} />;
  const Recipe = RECIPES[kind] || ITEMS[kind];
  if (Recipe) return <Recipe {...shape} sec={sec} open={open} light={light} spin={spin} ringing={ringing} handle={handle} portal={portal} />;
  if (kind === 'crate') return <Crate {...shape} />;
  return <IconMesh3D kind={kind} w={shape.w} h={shape.h} d={shape.d} />;
};

/** Apoio das coisas pequenas. */
export const PropStand: React.FC<{ w: number; h: number; kind?: SupportKind }> = ({ w, h, kind = 'wood' }) => {
  const wide = Math.max(0.62, w + 0.16);
  if (kind !== 'wood') {
    const [cap, body, edge] = SUPPORT_COLORS[kind];
    // Console metálico numa coluna só; gelo e pedra em bloco maciço.
    const metal = kind === 'metal';
    return (
      <group>
        <Part at={[0, h - 0.04, 0]} size={[wide, 0.08, 0.46]} color={cap} />
        <Part at={[0, (h - 0.08) / 2, 0]} size={[metal ? 0.26 : wide * 0.88, h - 0.08, metal ? 0.24 : 0.4]} color={body} />
        {metal ? <Part at={[0, 0.04, 0]} size={[wide * 0.7, 0.08, 0.4]} color={body} /> : null}
        <Part at={[0, h * 0.45, metal ? 0.125 : 0.205]} size={[metal ? 0.05 : wide * 0.5, metal ? h * 0.55 : 0.05, 0.012]} color={edge} />
      </group>
    );
  }
  return (
  <group>
    <Part at={[0, h - 0.03, 0]} size={[Math.max(0.62, w + 0.16), 0.06, 0.46]} color="#8A5A34" tex="planks" />
    {each([0, 1, 2, 3], (i) => <Part at={[(i % 2 ? 1 : -1) * 0.25, h * 0.47, (i < 2 ? 1 : -1) * 0.17]} size={[0.055, h * 0.94, 0.055]} color="#5B3A24" tex="dark_planks" />)}
    <Part at={[0, h * 0.34, 0]} size={[0.52, 0.04, 0.36]} color="#6B4527" tex="dark_planks" />
  </group>
  );
};

/** Receitas próprias: o que não está aqui é o ícone extrudado em 3D. */
export const PROP_RECIPES = [...Object.keys(RECIPES), ...Object.keys(ITEMS)];
