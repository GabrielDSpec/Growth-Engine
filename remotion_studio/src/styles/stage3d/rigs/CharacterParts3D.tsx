import React from 'react';
import { Bandage3D, CreatureHead } from './Creature3D';
import { mix } from '../../primitives/color';
import type { Wear } from '../../stage/appearance';
import { Ball, Block, Mat, Slab, useLook, useSurface, type V3 } from '../kit';
import { align } from './shared';

/** Cor lisa, ou com trama nos estilos pixelados. */
const Tint: React.FC<{ color: string }> = ({ color }) => <Mat {...useSurface()(undefined, color)} />;

/** Peça de roupa: placa macia, ou bloco com trama nos pixelados. */
const Piece: React.FC<{ at: V3; size: V3; color: string; turn?: V3 }> = ({ at, size, color, turn }) =>
  useLook().finish === 'texel' ? <Block at={at} size={size} color={color} turn={turn} /> : <Slab at={at} size={size} color={color} turn={turn} r={Math.min(...size) * 0.4} />;

/** Corpo com a largura da ficha; a cabeça desfaz a escala em `HeadAt`. */
export const Physique: React.FC<{ wear?: Wear; children: React.ReactNode }> = ({ wear, children }) => <group scale={[wear?.girth ?? 1, 1, wear?.girth ?? 1]}>{children}</group>;

/** Centro e raio da cabeça do esqueleto, para a ficha desenhar por cima de qualquer rig. */
export const HeadFrame = React.createContext<{ center: V3; r: number } | null>(null);

export const HeadAt: React.FC<{ at: V3; nod: number; turn: number; wear?: Wear; children: React.ReactNode }> = ({ at, nod, turn, wear, children }) => {
  const frame = React.useContext(HeadFrame);
  const { kind } = useLook();
  const offset: V3 = frame ? [frame.center[0] - at[0], frame.center[1] - at[1], frame.center[2] - at[2]] : [0, 0, 0];
  const r = frame ? frame.r * (kind === 'voxel' ? 1 : 1.08) : 12;
  const creature = wear?.creature;
  return (
    <group position={at} scale={[1 / (wear?.girth ?? 1), 1, 1 / (wear?.girth ?? 1)]}>
      <group rotation={[nod, turn, 0]}>
        {creature && wear ? <group position={offset}><CreatureHead creature={creature} wear={wear} r={r} /></group> : children}
        {!creature && wear?.bandage ? <group position={offset}><Bandage3D r={r} /></group> : null}
      </group>
    </group>
  );
};

export interface HeadShape {
  r: number;
  /** Achatamento da cabeça do estilo. */
  squash: V3;
  /** Olho em frações do raio: afastamento e altura. */
  eye: [x: number, y: number];
  /** Cabeça em cubo (blocos) ou em cilindro (brinquedo). */
  form?: 'cube' | 'drum';
}

const CURLS: V3[] = [[0, 0.95, 0.35], [-0.5, 0.82, 0.4], [0.5, 0.82, 0.4], [-0.82, 0.5, 0.05], [0.82, 0.5, 0.05], [-0.35, 1.02, -0.2], [0.4, 1, -0.2], [-0.72, 0.42, -0.5], [0.72, 0.42, -0.5], [0, 0.6, -0.8], [-0.42, 0.05, -0.85], [0.42, 0.05, -0.85]];

/** Cabelo, chapéu, óculos e volume da barba, na origem da cabeça. O que é pintado no rosto fica nas texturas. */
export const HeadParts3D: React.FC<{ shape: HeadShape; hair: string; wear: Wear }> = ({ shape, hair, wear }) => {
  const { r, squash, form } = shape;
  const { hat, hatColor, face } = wear;
  const style = wear.hair;
  const sides = useLook().finish === 'texel' || useLook().finish === 'facet' ? 10 : 24;
  const mat = <Tint color={style === 'buzz' ? mix(hair, '#C89A78', 0.25) : hair} />;
  if (form === 'cube') return <CubeParts r={r} hair={hair} wear={wear} />;
  const drum = form === 'drum';
  const cap = (grow: number, reach: number, tilt = -0.4) =>
    drum ? (
      <mesh position={[0, r * 0.62, 0]} scale={[grow, 1, grow]}><cylinderGeometry args={[r * 0.92, r * 1.04, r * 0.6, sides]} />{mat}</mesh>
    ) : (
      <mesh rotation={[tilt, 0, 0]} scale={[grow, grow * 1.02, grow]}><sphereGeometry args={[r, sides, 8, 0, Math.PI * 2, 0, Math.PI * reach]} />{mat}</mesh>
    );
  const lump = (at: V3, size: number, flat: V3 = [1, 1, 1], turn?: V3, key?: number) => <Ball key={key} at={[at[0] * r, at[1] * r, at[2] * r]} r={r * size} squash={flat} turn={turn}>{mat}</Ball>;
  const covered = Boolean(hat);
  return (
    <group scale={squash}>
      {style && style !== 'bald' ? (
        <>
          {style === 'buzz' ? cap(1.025, 0.44) : style === 'curly' ? null : cap(1.07, 0.47)}
          {style !== 'buzz' && style !== 'curly' && drum ? lump([0, 0.2, -0.42], 0.8, [1.18, 1, 0.8]) : null}
          {style === 'short' && !covered ? <>{lump([-0.3, 0.9, 0.42], 0.42, [1.3, 0.6, 0.9], [0.4, 0, 0.35])}{lump([0.34, 0.88, 0.4], 0.38, [1.1, 0.6, 0.9], [0.4, 0, -0.4])}</> : null}
          {style === 'medium' || style === 'long' ? <>{lump([0, 0.05, -0.42], 0.86, [1.16, 1.12, 0.8])}{[-1, 1].map((d) => <React.Fragment key={d}>{lump([d * 0.92, -0.12, 0], 0.4, [0.55, 1.7, 1.05])}</React.Fragment>)}</> : null}
          {style === 'long' ? <>{lump([0, -0.85, -0.62], 0.8, [1.05, 1.35, 0.42])}{[-1, 1].map((d) => <React.Fragment key={d}>{lump([d * 0.86, -0.95, 0.02], 0.36, [0.6, 1.9, 0.8])}</React.Fragment>)}</> : null}
          {style === 'curly' ? CURLS.filter((c) => !covered || c[1] < 0.55).map((c, i) => lump(c, 0.44, [1, 1, 1], [i, i * 2, 0], i)) : null}
          {style === 'bun' ? <>{lump([0, 0.1, -0.3], 0.86, [1.08, 1, 0.92])}{lump(covered ? [0, 0.1, -1.2] : [0, 0.95, -0.72], 0.42)}</> : null}
          {style === 'ponytail' ? (
            <>
              {lump([0, 0.12, -0.3], 0.86, [1.08, 0.98, 0.92])}
              {lump([0, 0.38, -1.12], 0.3)}
              <mesh position={[0, -0.42 * r, -1.28 * r]} rotation={[0.16, 0, 0]}><cylinderGeometry args={[r * 0.3, r * 0.1, r * 1.6, 7]} />{mat}</mesh>
            </>
          ) : null}
        </>
      ) : null}
      {face.beard === 'full_beard' || face.beard === 'goatee' ? <Ball at={[0, -r * 0.8, r * 0.44]} r={r * (face.beard === 'goatee' ? 0.26 : 0.5)} squash={[1.05, 0.72, 0.8]}><Tint color={face.beardColor || hair} /></Ball> : null}
      {face.glasses ? <Spectacles shape={shape} kind={face.glasses} /> : null}
      {hat ? <Hat r={drum ? r * 1.06 : r} sides={sides} kind={hat} color={hatColor} /> : null}
    </group>
  );
};

const Spectacles: React.FC<{ shape: HeadShape; kind: string }> = ({ shape: { r, eye, form }, kind }) => {
  const dark = kind === 'sunglasses';
  const frame = <Mat color={dark ? '#15151A' : '#2A2320'} />;
  const [x, y] = [eye[0] * r, eye[1] * r];
  const z = r * (form === 'drum' ? 1.1 : 1.04);
  const s = r * 0.25;
  return (
    <group>
      {[-1, 1].map((d) => (
        <group key={d} position={[d * x * 1.04, y, z * 0.95]} rotation={[0, d * 0.3, 0]}>
          {dark ? <mesh><boxGeometry args={[s * 2.3, s * 1.6, r * 0.07]} />{frame}</mesh>
            : <mesh rotation={[0, 0, kind === 'square' ? Math.PI / 4 : 0]}><torusGeometry args={[s * (kind === 'square' ? 1.25 : 1.1), r * 0.045, 5, kind === 'square' ? 4 : 14]} />{frame}</mesh>}
        </group>
      ))}
      <mesh position={[0, y + s * 0.1, z]}><boxGeometry args={[x * 0.75, r * 0.07, r * 0.07]} />{frame}</mesh>
      {[-1, 1].map((d) => <mesh key={d} position={[d * r * 0.97, y, r * 0.34]}><boxGeometry args={[r * 0.06, r * 0.08, r * 0.95]} />{frame}</mesh>)}
    </group>
  );
};

const Hat: React.FC<{ r: number; sides: number; kind: string; color: string }> = ({ r, sides, kind, color }) => {
  const mat = <Tint color={color} />;
  const trim = <Tint color={mix(color, '#000000', 0.35)} />;
  const ring = (y: number, r0: number, r1: number, h: number, m: React.ReactNode, at: V3 = [0, 0, 0]) => <mesh position={[at[0], y * r, at[2]]}><cylinderGeometry args={[r1 * r, r0 * r, h * r, sides]} />{m}</mesh>;
  if (kind === 'fedora') return <group rotation={[-0.08, 0, 0]}>{ring(0.58, 1.72, 1.66, 0.09, mat)}{ring(0.94, 1.08, 0.88, 0.7, mat)}{ring(0.72, 1.11, 1.07, 0.2, trim)}</group>;
  const dome = <mesh position={[0, r * 0.36, 0]} scale={[1.13, kind === 'beanie' ? 1.02 : 0.86, 1.13]}><sphereGeometry args={[r, sides, 6, 0, Math.PI * 2, 0, Math.PI / 2]} />{mat}</mesh>;
  if (kind === 'beanie') return <group rotation={[-0.14, 0, 0]}>{dome}{ring(0.42, 1.19, 1.17, 0.34, trim)}</group>;
  return (
    <group rotation={[-0.06, 0, 0]}>
      {dome}
      {ring(0.42, 1.15, 1.13, 0.14, trim)}
      <mesh position={[0, r * 0.4, r * 1.12]} rotation={[0.16, 0, 0]} scale={[1, 1, 0.9]}><cylinderGeometry args={[r * 0.82, r * 0.82, r * 0.08, sides]} />{trim}</mesh>
    </group>
  );
};

/** Camada externa da cabeça em blocos: só o volume que a textura 16×16 não dá. */
const CubeParts: React.FC<{ r: number; hair: string; wear: Wear }> = ({ r, hair, wear }) => {
  const { hat, hatColor, hair: style } = wear;
  const w = r * 2;
  const trim = mix(hatColor, '#000000', 0.35);
  return (
    <group>
      {style === 'curly' && !hat ? <Block at={[0, r * 0.82, -r * 0.05]} size={[w * 1.14, w * 0.34, w * 1.12]} color={hair} /> : null}
      {style === 'long' ? <Block at={[0, -r * 0.55, -r * 1.06]} size={[w * 1.02, w * 1.1, r * 0.3]} color={hair} /> : null}
      {style === 'bun' ? (
        <>
          {/* Coque alto e mechas ao lado do rosto: de frente, só o volume atrás da cabeça não aparecia. */}
          <Block at={[0, hat ? 0 : r * 1.2, -r * 0.7]} size={[r * 1.05, r * 0.75, r * 0.9]} color={hair} />
          {[-1, 1].map((s) => <Block key={s} at={[s * r * 1.04, -r * 0.12, r * 0.55]} size={[r * 0.16, r * 1.5, r * 0.7]} color={hair} />)}
        </>
      ) : null}
      {style === 'ponytail' ? <Block at={[0, -r * 0.3, -r * 1.25]} size={[r * 0.45, w * 0.8, r * 0.45]} color={hair} turn={[0.14, 0, 0]} /> : null}
      {hat === 'cap' ? <><Block at={[0, r * 0.86, 0]} size={[w * 1.08, w * 0.22, w * 1.08]} color={hatColor} /><Block at={[0, r * 0.7, r * 1.35]} size={[w * 0.9, r * 0.12, r * 0.8]} color={trim} /></> : null}
      {hat === 'beanie' ? <><Block at={[0, r * 0.9, 0]} size={[w * 1.08, w * 0.34, w * 1.08]} color={hatColor} /><Block at={[0, r * 0.6, 0]} size={[w * 1.14, w * 0.12, w * 1.14]} color={trim} /></> : null}
      {hat === 'fedora' ? <><Block at={[0, r * 0.78, 0]} size={[w * 1.6, r * 0.14, w * 1.6]} color={hatColor} /><Block at={[0, r * 1.12, 0]} size={[w * 0.96, r * 0.7, w * 0.96]} color={hatColor} /><Block at={[0, r * 0.92, 0]} size={[w * 1, r * 0.16, w * 1]} color={trim} /></> : null}
    </group>
  );
};

/** Gola, lapela, capuz, bolso e saia por cima do tronco liso do estilo. `w` e `d` são meia largura e frente do peito. */
export const TorsoParts3D: React.FC<{ hip: V3; neck: V3; w: number; d: number; top: string; pants: string; skin: string; wear?: Wear; bare?: boolean }> = ({ hip, neck, w, d, top, pants, skin, wear, bare }) => {
  if (!wear || (!wear.top && !wear.bottom)) return null;
  const h = Math.hypot(neck[0] - hip[0], neck[1] - hip[1], neck[2] - hip[2]);
  const deep = mix(top, '#000000', 0.28);
  const kind = bare ? undefined : wear.top;
  const front = (x: number, y: number, size: V3, color: string, lift = 0, turn?: V3) => <Piece at={[x * w, h * y, d + lift]} size={size} color={color} turn={turn} />;
  const lapels = (color: string) => [-1, 1].map((s) => <React.Fragment key={s}>{front(s * 0.3, 0.78, [w * 0.3, h * 0.42, 1], color, 0.7, [0, 0, s * -0.32])}</React.Fragment>);
  return (
    <group position={hip} quaternion={align(hip, neck)}>
      {kind === 'hoodie' ? (
        <>
          {front(0, 0.26, [w * 1.15, h * 0.24, 1.4], deep)}
          {[-1, 1].map((s) => <React.Fragment key={s}>{front(s * 0.22, 0.76, [0.9, h * 0.26, 0.9], mix(top, '#FFFFFF', 0.7), 0.3)}</React.Fragment>)}
          <mesh position={[0, h * 0.98, -1.4]} rotation={[Math.PI / 2 - 0.2, 0, 0]} scale={[1, 0.95, 1.2]}><torusGeometry args={[w * 0.56, w * 0.2, 6, 12]} /><Tint color={deep} /></mesh>
        </>
      ) : null}
      {kind === 'jacket' ? <>{front(0, 0.5, [w * 0.42, h * 0.92, 1], '#D9D4CA', -0.2)}{lapels(deep)}{[-1, 1].map((s) => <React.Fragment key={s}>{front(s * 0.55, 0.24, [w * 0.4, 1.1, 1], deep, 0.2)}</React.Fragment>)}</> : null}
      {kind === 'suit' ? <>{front(0, 0.74, [w * 0.5, h * 0.48, 1], '#F4F2EC', -0.1)}{front(0, 0.7, [w * 0.15, h * 0.44, 1], '#8E2A33', 0.5)}{lapels(deep)}{front(0, 0.36, [1.3, 1.3, 1], '#15151A', 0.3)}</> : null}
      {kind === 'shirt' ? <>{front(0, 0.46, [1, h * 0.86, 0.7], deep)}{[-1, 1].map((s) => <React.Fragment key={s}>{front(s * 0.24, 0.94, [w * 0.36, h * 0.1, 1.3], mix(top, '#FFFFFF', 0.35), 0, [0, 0, s * 0.45])}</React.Fragment>)}{front(0.5, 0.66, [w * 0.34, h * 0.15, 0.7], deep)}</> : null}
      {kind === 'tank' ? front(0, 0.93, [w * 0.7, h * 0.16, 1], skin) : null}
      {wear.bottom === 'skirt' ? <mesh position={[0, -8, 0]} scale={[1, 1, 0.82]}><cylinderGeometry args={[w * 0.82, w * 1.32, 23, 12]} /><Tint color={pants} /></mesh> : null}
    </group>
  );
};
