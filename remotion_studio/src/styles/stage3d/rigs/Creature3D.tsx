import React from 'react';
import { mix } from '../../primitives/color';
import type { StageActorSpec } from '../../../types';
import type { Wear } from '../../stage/appearance';
import { COAT_EDGE, COAT_WHITE, buckTeethAt, hasTrait, type Creature, BODY_SPOTS, BODY_STRIPES } from '../../stage/creature';
import { mouthOffset, mouthScale, type QuadPose, type QuadShape } from '../../stage/quadruped';
import { Ball, Block, Bone, Mat, useLook, type V3 } from '../kit';
import type { QuadSkeleton, Skeleton3D } from '../skeleton3d';

const INK = '#17131A';

/** Volume arredondado no acabamento do estilo; no mundo de blocos, caixa. */
const Lump: React.FC<{ at: V3; size: V3; color: string; turn?: V3; glow?: boolean }> = ({ at, size: [w, h, d], color, turn, glow }) => {
  const voxel = useLook().kind === 'voxel';
  const mat = <Mat color={color} solid={glow} />;
  if (voxel) return <mesh position={at} rotation={turn || [0, 0, 0]}><boxGeometry args={[w, h, d]} />{mat}</mesh>;
  return <Ball at={at} r={1} squash={[w / 2, h / 2, d / 2]} turn={turn}>{mat}</Ball>;
};

const Stroke: React.FC<{ a: V3; b: V3; r: number; r1?: number; color: string }> = ({ a, b, r, r1 = r, color }) => {
  const voxel = useLook().kind === 'voxel';
  return <Bone a={a} b={b} r0={r} r1={r1} sides={voxel ? 4 : 8}><Mat color={color} /></Bone>;
};

/** Olhos na profundidade `z`: pontos pequenos ou duas pálpebras fechadas, sem nunca arregalar. */
const Eyes: React.FC<{ r: number; y: number; z: number; shut: boolean }> = ({ r, y, z, shut }) => (
  <>
    {[-1, 1].map((s) => {
      const x = s * r * 0.34;
      if (shut) {
        return (
          <group key={s}>
            {[[-0.22, 0.08], [-0.09, -0.05], [0.09, -0.05]].map(([from, dy], i) => (
              <Stroke key={i} a={[x + r * from, y + r * dy, z]} b={[x + r * [-0.09, 0.09, 0.22][i], y + r * [-0.05, -0.05, 0.08][i], z]} r={r * 0.048} color={INK} />
            ))}
          </group>
        );
      }
      return (
        <group key={s}>
          <Lump at={[x, y, z]} size={[r * 0.19, r * 0.22, r * 0.1]} color={INK} />
          <Block at={[x + r * 0.035, y + r * 0.045, z + r * 0.06]} size={[r * 0.06, r * 0.06, r * 0.02]} color="#FFFFFF" solid />
        </group>
      );
    })}
  </>
);

const DarkGlasses: React.FC<{ r: number; y: number; z: number }> = ({ r, y, z }) => (
  <>
    {[-1, 1].map((s) => (
      <group key={s}>
        <Block at={[s * r * 0.35, y, z]} size={[r * 0.56, r * 0.36, r * 0.08]} color="#0E0E14" solid />
        <Block at={[s * r * 0.44, y + r * 0.08, z + r * 0.05]} size={[r * 0.14, r * 0.05, r * 0.02]} color="#8FA6C8" solid />
        <Stroke a={[s * r * 0.62, y + r * 0.08, z]} b={[s * r * 1.02, y + r * 0.1, z - r * 0.75]} r={r * 0.04} color="#0E0E14" />
      </group>
    ))}
    <Block at={[0, y + r * 0.08, z]} size={[r * 0.2, r * 0.06, r * 0.06]} color="#0E0E14" solid />
  </>
);

/** Faixa de curativo na testa, com a marca vermelha. */
export const Bandage3D: React.FC<{ r: number }> = ({ r }) => (
  <group rotation={[0, 0, 0.16]}>
    <Block at={[0, r * 0.62, r * 0.02]} size={[r * 2.12, r * 0.26, r * 2.12]} color="#F4F1E8" />
    <Block at={[r * 0.36, r * 0.62, r * 1.09]} size={[r * 0.26, r * 0.2, r * 0.03]} color="#C8322B" solid />
  </group>
);

const Ears: React.FC<{ c: Creature; r: number }> = ({ c: sheet, r }) => {
  // Cor de orelha da ficha; nas espécies malhadas, a da mancha.
  const tint = sheet.ear || (sheet.patched ? sheet.patternColor : '');
  const c = tint ? { ...sheet, fur: tint, muzzle: mix(tint, '#FFFFFF', 0.18) } : sheet;
  return (
  <>
    {[-1, 1].map((s) => {
      if (c.ears === 'round_side') {
        return (
          <group key={s}>
            <Lump at={[s * r * 1.08, r * 0.08, 0]} size={[r * 0.62, r * 0.78, r * 0.36]} color={c.fur} />
            <Lump at={[s * r * 1.12, r * 0.08, r * 0.16]} size={[r * 0.36, r * 0.5, r * 0.14]} color={c.muzzle} />
          </group>
        );
      }
      if (c.ears === 'round_top') {
        return (
          <group key={s}>
            <Lump at={[s * r * 0.72, r * 0.86, 0]} size={[r * 0.62, r * 0.62, r * 0.36]} color={c.fur} />
            <Lump at={[s * r * 0.72, r * 0.84, r * 0.18]} size={[r * 0.32, r * 0.32, r * 0.12]} color={c.muzzle} />
          </group>
        );
      }
      if (c.ears === 'pointed') {
        return (
          <group key={s}>
            <Stroke a={[s * r * 0.58, r * 0.66, 0]} b={[s * r * 0.86, r * 1.62, 0]} r={r * 0.38} r1={r * 0.02} color={c.fur} />
            <Stroke a={[s * r * 0.62, r * 0.8, r * 0.2]} b={[s * r * 0.8, r * 1.36, r * 0.12]} r={r * 0.17} r1={r * 0.01} color={mix(c.muzzle, '#E27A8A', 0.45)} />
            <Lump at={[s * r * 0.85, r * 1.54, 0]} size={[r * 0.13, r * 0.24, r * 0.13]} color={mix(c.fur, INK, 0.75)} />
          </group>
        );
      }
      if (c.ears === 'long_upright') {
        return (
          <group key={s} position={[s * r * 0.42, r * 0.8, 0]} rotation={[0, 0, -s * 0.16]}>
            <Lump at={[0, r * 0.72, 0]} size={[r * 0.46, r * 1.7, r * 0.28]} color={c.fur} />
            <Lump at={[0, r * 0.72, r * 0.13]} size={[r * 0.22, r * 1.3, r * 0.1]} color="#E8A0A8" />
          </group>
        );
      }
      if (c.ears === 'floppy') {
        return (
          <group key={s} position={[s * r * 0.9, r * 0.52, 0]} rotation={[0, 0, s * 0.24]}>
            <Lump at={[s * r * 0.16, -r * 0.6, 0]} size={[r * 0.46, r * 1.42, r * 0.76]} color={mix(c.fur, INK, 0.28)} />
          </group>
        );
      }
      if (c.ears === 'large_flat') {
        return (
          <group key={s} position={[s * r * 1.28, r * 0.02, -r * 0.2]} rotation={[0, s * 0.34, 0]}>
            <Lump at={[0, 0, 0]} size={[r * 1.36, r * 1.9, r * 0.22]} color={c.fur} />
            <Lump at={[s * r * 0.04, -r * 0.04, r * 0.1]} size={[r * 0.9, r * 1.36, r * 0.1]} color={c.muzzle} />
          </group>
        );
      }
      if (c.ears === 'antennae') {
        return (
          <group key={s}>
            <Block at={[s * r * 1.06, 0, 0]} size={[r * 0.2, r * 0.5, r * 0.5]} color={mix(c.fur, INK, 0.35)} />
            <Stroke a={[s * r * 0.5, r * 0.88, 0]} b={[s * r * 0.82, r * 1.55, 0]} r={r * 0.055} color={mix(c.fur, INK, 0.45)} />
            <Lump at={[s * r * 0.84, r * 1.62, 0]} size={[r * 0.26, r * 0.26, r * 0.26]} color="#FF5A4E" glow />
          </group>
        );
      }
      return <Lump key={s} at={[s * r, 0, 0]} size={[r * 0.24, r * 0.36, r * 0.2]} color={c.fur} />;
    })}
  </>
  );
};

/** Cabeça de quem não é gente, inteira: substitui a do rig para nenhum rosto humano aparecer por trás. */
export const CreatureHead: React.FC<{ creature: Creature; wear: Wear; r: number }> = ({ creature: c, wear, r }) => {
  const voxel = useLook().kind === 'voxel';
  const shut = Boolean(wear.closed);
  const glasses = Boolean(wear.face.glasses);
  const bandage = wear.bandage ? <Bandage3D r={r} /> : null;
  if (c.head === 'angular_bot') {
    return (
      <group>
        <Block at={[0, 0, 0]} size={[r * 2.1, r * 1.9, r * 1.8]} color={c.fur} />
        <Block at={[0, r * 0.08, r * 0.91]} size={[r * 1.72, r * 0.72, r * 0.06]} color="#152033" solid />
        {shut
          ? [-1, 1].map((s) => <Block key={s} at={[s * r * 0.4, r * 0.04, r * 0.96]} size={[r * 0.46, r * 0.08, r * 0.04]} color={c.muzzle} solid />)
          : [-1, 1].map((s) => <Block key={s} at={[s * r * 0.4, r * 0.08, r * 0.96]} size={[r * 0.32, r * 0.32, r * 0.04]} color={c.muzzle} solid />)}
        {[-0.36, -0.12, 0.12, 0.36].map((x) => <Block key={x} at={[x * r, -r * 0.58, r * 0.92]} size={[r * 0.13, r * 0.22, r * 0.05]} color="#3A4252" />)}
        <Ears c={c} r={r} />
        {glasses ? <DarkGlasses r={r} y={r * 0.08} z={r * 1.02} /> : null}
        {bandage}
      </group>
    );
  }
  const primate = c.head === 'primate';
  // Plano dos olhos: à frente da máscara do primata, senão a pálpebra afunda no rosto.
  const front = voxel ? r + (primate ? 0.8 : 0) : primate ? r * 1.14 : r * 0.94;
  const eyeY = primate ? r * 0.16 : r * 0.2;
  const nose = mix(c.fur, INK, 0.8);
  // Focinho: centro, tamanho e onde fica a ponta.
  const snoutZ = voxel ? r * 1.16 : r * (c.snout === 'muzzle' ? 0.98 : 1);
  const broad = c.snout === 'broad';
  return (
    <group>
      <Lump at={[0, 0, 0]} size={voxel ? [r * 2, r * 2, r * 2] : [r * 2.04, r * 2.02, r * 1.96]} color={c.fur} />
      {c.patched ? [-1, 1].map((s) => (voxel
        ? <Block key={s} at={[s * r * 0.38, eyeY - r * 0.04, r + 0.15]} size={[r * 0.52, r * 0.5, 0.4]} color={mix(c.patternColor, '#FFFFFF', 0.1)} />
        : <Lump key={s} at={[s * r * 0.38, eyeY - r * 0.04, front - r * 0.13]} size={[r * 0.52, r * 0.56, r * 0.22]} color={mix(c.patternColor, '#FFFFFF', 0.1)} />)) : null}
      {primate ? (voxel ? (
        <Block at={[0, -r * 0.14, r + 0.35]} size={[r * 1.5, r * 1.36, 0.7]} color={c.muzzle} />
      ) : (
        <>
          {[-1, 1].map((s) => <Lump key={s} at={[s * r * 0.34, r * 0.14, r * 0.66]} size={[r * 0.82, r * 0.9, r * 0.82]} color={c.muzzle} />)}
          <Lump at={[0, -r * 0.3, r * 0.6]} size={[r * 1.5, r * 1.04, r * 0.96]} color={c.muzzle} />
        </>
      )) : null}
      {c.faceMarkings === 'eye_patches' || c.faceMarkings === 'bandit_mask' ? [-1, 1].map((s) => {
        const mask = c.faceMarkings === 'bandit_mask';
        const size: V3 = mask ? [r * 0.92, r * 0.52, r * 0.24] : [r * 0.56, r * 0.72, r * 0.24];
        const at: V3 = [s * r * (mask ? 0.44 : 0.4), eyeY - r * 0.04, voxel ? r + 0.2 : front - r * 0.12];
        return (
          <group key={s}>
            {voxel ? <Block at={at} size={[size[0], size[1], 0.4]} color={c.patternColor} /> : <Lump at={at} size={size} color={c.patternColor} turn={[0, s * 0.3, mask ? -s * 0.12 : s * 0.5]} />}
            {/* Aro claro: sem ele o olho escuro some dentro da mancha. */}
            <Lump at={[s * r * 0.34, eyeY, front + r * 0.01]} size={[r * 0.31, r * 0.33, r * 0.08]} color="#F4F2EC" />
          </group>
        );
      }) : null}
      {c.snout === 'muzzle' ? <Lump at={[0, -r * 0.4, snoutZ]} size={[r * 1.04, r * 0.7, r * 0.6]} color={c.muzzle} /> : null}
      {c.snout === 'short_snout' ? <Lump at={[0, -r * 0.34, snoutZ]} size={[r * 0.9, r * 0.66, r * 0.8]} color={c.muzzle} /> : null}
      {c.snout === 'long_snout' ? (
        <>
          {[-1, 1].map((s) => <Lump key={s} at={[s * r * 0.44, -r * 0.34, r * 0.68]} size={[r * 0.86, r * 0.62, r * 0.7]} color={c.muzzle} />)}
          <Stroke a={[0, -r * 0.3, r * 0.66]} b={[0, -r * 0.4, r * 1.82]} r={r * 0.46} r1={r * 0.17} color={c.muzzle} />
        </>
      ) : null}
      {broad ? (
        <>
          <Lump at={[0, -r * 0.52, r * 1.08]} size={[r * 1.24, r * 0.98, r * 1.2]} color={c.muzzle} />
          {[-1, 1].map((s) => <Lump key={s} at={[s * r * 0.28, -r * 0.42, r * 1.68]} size={[r * 0.2, r * 0.24, r * 0.1]} color={nose} />)}
        </>
      ) : null}
      {/* Depois do focinho: os dentes saem da borda de cima da boca. */}
      {c.faceMarkings === 'buck_teeth' ? (() => {
        const teeth = buckTeethAt(c.snout, r, snoutZ, voxel);
        return [-1, 1].map((s) => <Block key={s} at={[s * teeth.gap, teeth.y, teeth.z]} size={teeth.size} color="#FFF6DA" solid />);
      })() : null}
      {c.trunk ? [[-0.2, 0.9, -0.85, 1.35], [-0.85, 1.35, -1.6, 1.42], [-1.6, 1.42, -2.15, 1.75], [-2.15, 1.75, -2.05, 2.15]].map(([y0, z0, y1, z1], i) => (
        <Stroke key={i} a={[0, r * y0, r * z0]} b={[0, r * y1, r * z1]} r={r * (0.36 - i * 0.055)} r1={r * (0.31 - i * 0.055)} color={c.fur} />
      )) : null}
      {c.trunk ? [-1, 1].map((s) => <Stroke key={s} a={[s * r * 0.42, -r * 0.46, r * 0.82]} b={[s * r * 0.58, -r * 1.2, r * 1.42]} r={r * 0.11} r1={r * 0.02} color="#F6F0DC" />) : null}
      {c.horns ? [-1, 1].map((s) => <Stroke key={s} a={[s * r * 0.5, r * 0.82, r * 0.1]} b={[s * r * 1.02, r * 1.4, r * 0.18]} r={r * 0.17} r1={r * 0.03} color="#EFE3C4" />) : null}
      {c.mane === 'ruff' ? (
        <>
          <Lump at={[0, -r * 0.08, -r * 0.5]} size={[r * 3, r * 3, r * 1.3]} color={mix(c.fur, INK, 0.38)} />
          <Lump at={[0, -r * 0.08, -r * 0.18]} size={[r * 2.5, r * 2.5, r * 0.9]} color={mix(c.fur, INK, 0.2)} />
        </>
      ) : null}
      {c.mane === 'crest' ? <Block at={[0, r * 0.98, r * 0.15]} size={[r * 0.36, r * 0.36, r * 1.2]} color={mix(c.fur, INK, 0.65)} /> : null}
      {c.snout !== 'none' && !broad ? (() => {
        const tip = c.snout === 'long_snout' ? r * 1.84 : c.snout === 'short_snout' ? snoutZ + r * 0.38 : snoutZ + r * 0.28;
        const y = c.snout === 'long_snout' ? -r * 0.36 : -r * 0.22;
        // Com dentes à mostra, a linha da boca é a borda de onde eles saem.
        const teeth = c.faceMarkings === 'buck_teeth' ? buckTeethAt(c.snout, r, snoutZ, voxel) : null;
        const mouthY = teeth ? teeth.lip : -r * 0.6;
        const mouthZ = teeth ? teeth.z + r * 0.04 : tip - r * (c.snout === 'long_snout' ? 0.55 : 0.04);
        return (
          <>
            <Lump at={[0, y, tip]} size={[r * 0.32, r * 0.22, r * 0.16]} color={nose} />
            <Stroke a={[-r * 0.22, mouthY, mouthZ]} b={[r * 0.22, mouthY, mouthZ]} r={r * 0.032} color={nose} />
          </>
        );
      })() : null}
      {glasses ? <DarkGlasses r={r} y={eyeY} z={front + r * 0.12} /> : <Eyes r={r} y={eyeY} z={front + r * 0.07} shut={shut} />}
      {wear.elder ? [-1, 1].map((s) => <Block key={s} at={[s * r * 0.34, eyeY + r * 0.24, front + r * 0.04]} size={[r * 0.4, r * 0.1, r * 0.06]} color="#EDEDF0" turn={[0, 0, -s * 0.2]} />) : null}
      {c.pattern === 'spotted' ? <Lump at={[-r * 0.52, r * 0.34, front * 0.82]} size={[r * 0.82, r * 0.88, r * 0.34]} color={c.patternColor} /> : null}
      <Ears c={c} r={r} />
      {bandage}
    </group>
  );
};

/** Cauda anelada: cada trecho vira metade pelagem, metade anel. */
const Rings: React.FC<{ points: V3[]; radii: number[]; fur: string; ring: string }> = ({ points, radii, fur, ring }) => (
  <>
    {points.slice(1).map((b, i) => {
      const a = points[i];
      const mid: V3 = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
      const half = (radii[i] + radii[i + 1]) / 2;
      return (
        <React.Fragment key={i}>
          <Stroke a={a} b={mid} r={radii[i]} r1={half} color={fur} />
          <Stroke a={mid} b={b} r={half} r1={radii[i + 1]} color={ring} />
        </React.Fragment>
      );
    })}
  </>
);

const Tail: React.FC<{ c: Creature; hip: V3; side: number }> = ({ c, hip, side }) => {
  // Sai de trás do quadril e abre para o lado de longe da câmera, para aparecer de frente e de três quartos.
  const p = (x: number, y: number, z: number): V3 => [hip[0] + side * x, hip[1] + y, hip[2] + z];
  const chain = (points: V3[], radii: number[], tip?: string) => points.slice(1).map((b, i) => (
    <Stroke key={i} a={points[i]} b={b} r={radii[i]} r1={radii[i + 1]} color={tip && i >= points.length - 2 ? tip : c.fur} />
  ));
  if (c.tailShape === 'flat') {
    // Remo de castor: um talo curto e a pá achatada, aberta para o lado.
    const dark = c.limb || mix(c.fur, INK, 0.35);
    return (
      <group>
        <Stroke a={p(3, -4, -6)} b={p(16, -14, -9)} r={3.6} color={c.fur} />
        <Lump at={p(25, -21, -9)} size={[19, 30, 6]} color={dark} turn={[0, 0, side * 0.75]} />
      </group>
    );
  }
  if (c.tailShape === 'ringed') return <group><Rings points={[p(3, -2, -6), p(13, -6, -11), p(24, 3, -12), p(29, 17, -11)]} radii={[3.4, 7, 6.6, 2.2]} fur={c.fur} ring={c.patternColor} /></group>;
  if (c.tail === 'long_curled') return <group>{chain([p(2, -1, -6), p(14, -9, -11), p(24, -5, -11), p(29, 6, -10), p(27, 16, -9), p(20, 19, -9), p(17, 13, -9)], [2.9, 2.7, 2.5, 2.3, 2.1, 1.9, 1.7])}</group>;
  if (c.tail === 'cat_long') return <group>{chain([p(2, -1, -6), p(13, -7, -10), p(22, 0, -10), p(23, 14, -9), p(27, 24, -9)], [2.6, 2.4, 2.2, 2, 1.8])}</group>;
  if (c.tail === 'bushy') return <group>{chain([p(3, -2, -6), p(13, -6, -11), p(24, 3, -12), p(29, 17, -11)], [3.4, 8, 7.4, 1], c.muzzle)}</group>;
  if (c.tail === 'wagging') return <group>{chain([p(2, 0, -6), p(12, 2, -10), p(19, 11, -10), p(22, 20, -9)], [2.8, 2.4, 2, 1.3])}</group>;
  if (c.tail === 'tufted') return <group>{chain([p(2, -2, -6), p(10, -10, -10), p(13, -24, -9)], [2, 1.6, 1.4])}<Lump at={p(13, -27, -9)} size={[6, 10, 6]} color={mix(c.fur, INK, 0.6)} /></group>;
  if (c.tail === 'short_round') return <Lump at={p(13, -2, -8)} size={[10, 10, 10]} color={mix(c.fur, c.muzzle, 0.35)} />;
  return null;
};

/** Jaleco aberto até o meio da coxa, com debrum escuro para não sumir em parede clara. */
const LabCoat: React.FC<{ hip: V3; neck: V3; half: number; deep: number; shirt: string }> = ({ hip, neck, half, deep, shirt }) => {
  const length = Math.hypot(neck[0] - hip[0], neck[1] - hip[1], neck[2] - hip[2]);
  const lean = Math.atan2(neck[2] - hip[2], neck[1] - hip[1]);
  const front = deep + 0.6;
  const drop = 15;
  return (
    <group position={hip} rotation={[lean, 0, 0]}>
      <Block at={[0, (length - drop) / 2, -deep - 0.2]} size={[half * 2 + 1, length + drop - 1, 1.2]} color={COAT_WHITE} />
      <Block at={[0, length * 0.62, deep - 0.3]} size={[half * 0.7, length * 0.72, 1]} color={shirt} />
      {[-1, 1].map((s) => (
        <group key={s}>
          <Block at={[s * half * 0.64, (length - drop) / 2, front]} size={[half * 0.74, length + drop - 1, 1.3]} color={COAT_WHITE} />
          <Block at={[s * half * 0.27, (length - drop) / 2, front + 0.75]} size={[1.1, length + drop - 1, 0.4]} color={COAT_EDGE} />
          <Block at={[s * half * 1.01, (length - drop) / 2, front]} size={[0.9, length + drop - 1, 1.5]} color={COAT_EDGE} />
          <Block at={[s * half * 0.4, length * 0.82, front + 0.9]} size={[half * 0.22, length * 0.3, 0.5]} color={COAT_WHITE} turn={[0, 0, -s * 0.34]} />
          <Block at={[s * half * 0.64, -drop + 0.4, front + 0.2]} size={[half * 0.78, 1, 1.4]} color={COAT_EDGE} />
          <Block at={[s * half * 0.68, 1, front + 0.75]} size={[half * 0.42, 0.9, 0.4]} color={COAT_EDGE} />
        </group>
      ))}
      {[0.16, 0.34, 0.52].map((k) => <Block key={k} at={[half * 0.42, length * k, front + 0.85]} size={[1.4, 1.4, 0.5]} color={COAT_EDGE} />)}
    </group>
  );
};

const Apron: React.FC<{ hip: V3; neck: V3; half: number; deep: number }> = ({ hip, neck, half, deep }) => {
  const length = neck[1] - hip[1];
  return (
    <group position={hip}>
      <Block at={[0, length * 0.16, deep + 0.9]} size={[half * 1.5, length * 0.72, 1]} color="#C4512F" />
      <Block at={[0, length * 0.66, deep + 0.9]} size={[half * 0.9, length * 0.34, 1]} color="#C4512F" />
    </group>
  );
};

/** Camadas por cima de qualquer rig: cauda, barriga, jaleco, avental e bengala. */
export const CreatureBody: React.FC<{ sk: Skeleton3D; wear: Wear; half: number; deep: number; near: number }> = ({ sk, wear, half, deep, near }) => {
  const c = wear.creature;
  const dressed = Boolean(wear.coat || wear.apron || wear.top);
  const { hip, neck } = sk;
  const belly: V3 = [0, hip[1] + (neck[1] - hip[1]) * 0.46, hip[2] + (neck[2] - hip[2]) * 0.46 + deep * 0.72];
  const hand = sk.arms[0].end;
  return (
    <>
      {c ? <Tail c={c} hip={hip} side={-near} /> : null}
      {c && !dressed && c.head !== 'angular_bot' ? <Lump at={belly} size={[half * 1.15, (neck[1] - hip[1]) * 0.66, deep * 0.8]} color={c.muzzle} /> : null}
      {c && !dressed && c.head === 'angular_bot' ? (
        <>
          <Block at={[0, belly[1] + 3, hip[2] + deep + 0.8]} size={[half * 1.1, 13, 1]} color="#152033" />
          {[-1, 0, 1].map((i) => <Block key={i} at={[i * half * 0.3, belly[1] + 3, hip[2] + deep + 1.5]} size={[2.6, 2.6, 0.5]} color={['#FF5A4E', '#FFC857', '#5BE38A'][i + 1]} solid />)}
        </>
      ) : null}
      {wear.coat ? <LabCoat hip={hip} neck={neck} half={half} deep={deep} shirt={wear.coatShirt || '#3F7FBF'} /> : null}
      {wear.apron ? <Apron hip={hip} neck={neck} half={half} deep={deep} /> : null}
      {wear.cane ? (
        <group>
          <Stroke a={hand} b={[hand[0] * 1.15, 12, hand[2] + 14]} r={1.1} color="#F4F4F6" />
          <Stroke a={[hand[0] * 1.15, 12, hand[2] + 14]} b={[hand[0] * 1.2, 0.5, hand[2] + 16]} r={1.2} color="#D8362E" />
        </group>
      ) : null}
    </>
  );
};

/** Cauda de quatro patas, a partir da anca, em frações da altura; `swing` é o balanço do quadro. */
const QuadTail: React.FC<{ c: Creature; quad: QuadShape; at: V3; swing: number }> = ({ c, quad, at, swing }) => {
  const h = quad.height;
  const p = (y: number, z: number, side: number): V3 => [at[0] + swing * side * h, at[1] + y * h, at[2] - z * h];
  const chain = (points: V3[], radii: number[], tip?: string) => points.slice(1).map((b, i) => (
    <Stroke key={i} a={points[i]} b={b} r={radii[i] * h} r1={radii[i + 1] * h} color={tip && i === points.length - 2 ? tip : c.fur} />
  ));
  if (c.tailShape === 'flat') {
    return (
      <group>
        <Stroke a={p(0, 0, 0)} b={p(-0.08, 0.12, 0.04)} r={0.055 * h} color={c.fur} />
        <Lump at={p(-0.14, 0.27, 0.09)} size={[h * 0.24, h * 0.09, h * 0.42]} color={c.limb || mix(c.fur, INK, 0.35)} turn={[-0.3, 0, 0]} />
      </group>
    );
  }
  if (c.tailShape === 'ringed') return <group><Rings points={[p(0, 0, 0), p(-0.02, 0.17, 0.05), p(0.04, 0.36, 0.1), p(0.12, 0.5, 0.15)]} radii={[0.055 * h, 0.1 * h, 0.09 * h, 0.03 * h]} fur={c.fur} ring={c.patternColor} /></group>;
  if (c.tail === 'cat_long' || c.tail === 'long_curled') return <group>{chain([p(0, 0, 0), p(0.06, 0.18, 0.04), p(0.26, 0.24, 0.1), p(0.46, 0.18, 0.18)], [0.05, 0.045, 0.04, 0.032])}</group>;
  if (c.tail === 'wagging') return <group>{chain([p(0, 0, 0), p(0.12, 0.14, 0.09), p(0.28, 0.2, 0.22)], [0.05, 0.038, 0.022])}</group>;
  if (c.tail === 'bushy') return <group>{chain([p(0, 0, 0), p(-0.02, 0.17, 0.05), p(0.04, 0.36, 0.1), p(0.12, 0.5, 0.15)], [0.055, 0.13, 0.11, 0.015], c.muzzle)}</group>;
  if (c.tail === 'tufted') {
    return (
      <group>
        {chain([p(0, 0, 0), p(-0.1, 0.12, 0.04), p(-0.28, 0.14, 0.1)], [0.028, 0.02, 0.018])}
        <Lump at={p(-0.33, 0.14, 0.11)} size={[h * 0.07, h * 0.12, h * 0.07]} color={mix(c.fur, INK, 0.6)} />
      </group>
    );
  }
  if (c.tail === 'short_round') return <Lump at={p(0.03, 0.04, 0.03)} size={[h * 0.14, h * 0.14, h * 0.14]} color={mix(c.fur, c.muzzle, 0.35)} />;
  return null;
};

/** Coleira vermelha com plaquinha, logo abaixo do queixo. */
const Collar: React.FC<{ r: number }> = ({ r }) => {
  // A cabeça cúbica esconderia uma argola: no mundo de blocos a coleira é uma cinta logo abaixo dela.
  const voxel = useLook().kind === 'voxel';
  return (
    <group position={[0, voxel ? -r * 1.14 : -r * 0.9, -r * 0.16]}>
      {voxel
        ? <Block at={[0, 0, r * 0.1]} size={[r * 1.6, r * 0.3, r * 1.9]} color="#D8362E" />
        : <mesh rotation={[Math.PI / 2 + 0.14, 0, 0]}><torusGeometry args={[r * 0.66, r * 0.14, 6, 18]} /><Mat color="#D8362E" /></mesh>}
      <Lump at={[0, -r * 0.2, voxel ? r * 1.08 : r * 0.76]} size={[r * 0.28, r * 0.32, r * 0.14]} color="#FFC857" glow />
    </group>
  );
};

/** Corpo de quatro patas inteiro: tronco deitado, pescoço, patas articuladas, cauda e cabeça; `mouth` é o que vai na boca. */
export const Quadruped3D: React.FC<{ quad: QuadShape; sk: QuadSkeleton; pose: QuadPose; wear: Wear; spec: StageActorSpec; headTurn: number; nod: number; mouth?: React.ReactNode }> = ({ quad, sk, pose, wear, spec, headTurn, nod, mouth }) => {
  const voxel = useLook().kind === 'voxel';
  const c = wear.creature!;
  const { chest, rump, head } = sk;
  const { bodyR, bodyX, headR: r, height } = quad;
  const dz = chest[2] - rump[2];
  const dy = chest[1] - rump[1];
  const length = Math.hypot(dy, dz) + bodyR * 1.3;
  const pitch = -Math.atan2(dy, dz);
  const middle: V3 = [0, (chest[1] + rump[1]) / 2, (chest[2] + rump[2]) / 2];
  const robust = spec.parts?.torso_ratio === 'robust';
  const thick = height * (robust ? 0.07 : 0.045);
  const shade = mix(c.fur, INK, 0.16);
  const paw = c.hoofed || robust && !c.trunk ? '#3A2E28' : c.trunk ? shade : c.muzzle;
  const neck: V3 = [0, head[1] - r * 0.35, head[2] - r * 0.55];
  const cover = wear.coat ? COAT_WHITE : wear.apron ? '#C4512F' : wear.top === 'suit' ? '#2B2F3A' : '';
  const m = mouthOffset(spec.parts?.snout);
  return (
    <group>
      {voxel
        ? <Block at={middle} size={[bodyX * 2, bodyR * 2, length]} turn={[pitch, 0, 0]} color={c.fur} />
        : <Lump at={middle} size={[bodyX * 2.06, bodyR * 2.06, length * 1.06]} turn={[pitch, 0, 0]} color={c.fur} />}
      {/* Peito e barriga claros: o bicho não vira um bloco de uma cor só. */}
      <Lump at={[0, chest[1] - bodyR * 0.28, chest[2] + bodyR * 0.34]} size={[bodyX * 1.4, bodyR * 1.3, bodyR * 0.9]} color={c.muzzle} />
      {c.pattern === 'spotted' ? BODY_SPOTS.flatMap(([k, up, rx, ry], i) => {
        const y = rump[1] + (chest[1] - rump[1]) * k + bodyR * up * 0.6;
        const z = rump[2] + (chest[2] - rump[2]) * k;
        const size: V3 = [bodyR * 0.16, bodyR * Math.min(ry, 0.9 - Math.abs(up) * 0.4) * 1.7, bodyR * rx * 1.7];
        // Nos dois flancos, rente ao corpo: caixa no voxel, calota achatada no low-poly.
        const side = bodyX * (voxel ? 1.01 : Math.sqrt(Math.max(0.2, 1 - (up * 0.6) ** 2)) * 0.99);
        return [-1, 1].map((s) => (voxel
          ? <Block key={`${i}:${s}`} at={[s * side, y, z]} size={size} color={c.patternColor} />
          : <Lump key={`${i}:${s}`} at={[s * side, y, z]} size={[size[0] * 1.6, size[1], size[2]]} color={c.patternColor} />));
      }) : null}
      {c.pattern === 'striped' ? BODY_STRIPES.map((k) => {
        const y = rump[1] + (chest[1] - rump[1]) * k + bodyR * 0.25;
        const z = rump[2] + (chest[2] - rump[2]) * k;
        return voxel
          ? <Block key={k} at={[0, y, z]} size={[bodyX * 2.06, bodyR * 1.56, bodyR * 0.2]} color={c.patternColor} />
          : <Lump key={k} at={[0, y, z]} size={[bodyX * 2.12, bodyR * 1.6, bodyR * 0.24]} color={c.patternColor} />;
      }) : null}
      {cover ? <Block at={[0, middle[1] + bodyR * 0.16, middle[2]]} size={[bodyX * 2.18, bodyR * 1.86, length * 0.58]} turn={[pitch, 0, 0]} color={cover} /> : null}
      <Stroke a={[0, chest[1] + bodyR * 0.25, chest[2]]} b={neck} r={bodyR * 0.68} r1={r * 0.55} color={c.fur} />
      {c.mane === 'crest' ? <Stroke a={[0, chest[1] + bodyR * 0.9, chest[2]]} b={[0, neck[1] + r * 0.72, neck[2] - r * 0.25]} r={r * 0.2} color={mix(c.fur, INK, 0.65)} /> : null}
      {sk.legs.map((l, i) => {
        const front = i < 2;
        const color = i % 2 ? c.limb || c.fur : c.limb ? mix(c.limb, INK, 0.16) : shade;
        return (
          <group key={i}>
            <Stroke a={l.root} b={l.joint} r={thick * (front ? 1.3 : 1.65)} r1={thick} color={color} />
            <Stroke a={l.joint} b={l.end} r={thick} r1={thick * 0.86} color={color} />
            <Lump at={[l.end[0], Math.max(thick * 0.75, l.end[1] + thick * 0.6), l.end[2] + thick * 0.4]} size={[thick * 2.3, thick * 1.5, thick * 2.8]} color={paw} />
          </group>
        );
      })}
      <QuadTail c={c} quad={quad} at={[0, rump[1] + bodyR * 0.45, rump[2] - bodyR * 0.55]} swing={pose.tail * 0.16} />
      <group position={head} rotation={[nod, headTurn, (pose.tilt * Math.PI) / 180 + pose.lie * 0.2]}>
        <CreatureHead creature={c} wear={wear} r={r} />
        {hasTrait(spec, 'collar') ? <Collar r={r} /> : null}
        {mouth ? <group position={[0, r * m.y, r * m.z]} scale={mouthScale(quad)} rotation={[0, 0, 1.3]}>{mouth}</group> : null}
      </group>
    </group>
  );
};

/** Plano corporal sem rig: um marcador explícito no lugar do boneco, nunca uma pessoa. */
export const Unsupported3D: React.FC = () => (
  <group>
    <Block at={[0, 40, 0]} size={[34, 44, 4]} color="#6B7280" />
    <Block at={[0, 40, 2.4]} size={[28, 38, 0.6]} color="#E5E7EB" />
    <Stroke a={[-7, 48, 3.4]} b={[0, 54, 3.4]} r={2} color={INK} />
    <Stroke a={[0, 54, 3.4]} b={[7, 48, 3.4]} r={2} color={INK} />
    <Stroke a={[7, 48, 3.4]} b={[0, 40, 3.4]} r={2} color={INK} />
    <Stroke a={[0, 40, 3.4]} b={[0, 35, 3.4]} r={2} color={INK} />
    <Block at={[0, 28, 3.4]} size={[4, 4, 1]} color={INK} />
  </group>
);
