import React from 'react';
import * as THREE from 'three';
import type { PropModel } from '../../components/propLoader';
import { loadedTexture } from '../../components/textureLoader';
import type { StageSet3D } from '../../types';
import { mix } from '../primitives/color';
import { hash } from '../primitives/timing';
import { wallSpans, type DoorZone } from '../stage/doorway';
import { ANCHOR_STAND, PODIUM, PODIUM_Z, paintOf, placeAnchors, surfaceFrame, surfaceRect, type AnchorPart, type PlacedAnchor, type ScreenZone } from '../stage/places';
import { DISTANCE } from '../stage/depth';
import { ARCHITECTURE } from '../stage/headline';
import { fitModel } from '../stage/props';
import { Block, Halo, Mat, useLook } from './kit';
import { BlueprintMesh3D } from './props/BlueprintMesh3D';
import { IconMesh3D } from './props/IconMesh3D';
import type { Mood3D } from './worlds/shared';

/** Lugar por dados (`stage.set_3d.shell`): casca em geometria, luz pela paleta e âncoras nas posições nomeadas. */

/** Face da parede do fundo, um pouco atrás de onde as portas encostam. */
const WALL_Z = -3.72;

export interface PlaceView {
  /** Meia tela em unidades de mundo, na linha dos atores. */
  half0: number;
  /** Portas na parede, com `x` a partir do centro da tela. */
  doors: DoorZone[];
  /** Objetos que a cena já traz: a âncora igual não se repete. */
  props: string[];
  /** A peça desta caixa do mundo cruzaria a manchete neste plano. */
  covers?: (corners: [number, number, number][]) => boolean;
}

const LIGHTS: Record<string, { ambient: Mood3D['ambient']; sun: Mood3D['sun'] }> = {
  bright_clinical: { ambient: ['#FFFFFF', '#93AABB', 2.05], sun: ['#FFFFFF', 1.35, 3, 6, 5] },
  warm_indoor: { ambient: ['#FFF1DC', '#6B5040', 1.8], sun: ['#FFD9A8', 1.45, -3, 5, 5] },
  dim_industrial: { ambient: ['#CBE2EE', '#22323E', 1.7], sun: ['#FFD7A0', 1.25, 2, 4, 5] },
  moonlit: { ambient: ['#B9C8FF', '#2A2A48', 1.7], sun: ['#C3D4FF', 1.3, -4, 6, 5] },
  daylight: { ambient: ['#FFFFFF', '#8A8F7A', 2], sun: ['#FFF4DC', 1.9, 5, 9, 6] },
  alarm_tint: { ambient: ['#FFB4A8', '#401418', 1.75], sun: ['#FF6A4A', 1.4, 0, 4, 5] },
};

export function placeMood(set: StageSet3D): Mood3D {
  const palette = set.palette!;
  const light = LIGHTS[set.lighting || ''] || LIGHTS.warm_indoor;
  return { sky: [palette.ceiling, palette.wall], fog: [palette.wall, 14, 34], ...light };
}

const Part3D: React.FC<{ part: AnchorPart; palette: Record<string, string>; depth: number }> = ({ part, palette, depth }) => {
  const { finish, kind } = useLook();
  const [x, y, w, h, color, shape = 'box', z] = part;
  const paint = paintOf(color, palette);
  const voxel = kind === 'voxel';
  const sides = voxel ? 4 : finish === 'texel' || finish === 'facet' ? 9 : 20;
  // Detalhe de caixa ou disco (`z` > 0) vai para a face da frente da âncora: no meio, ficaria enterrado no corpo.
  const detail = z !== undefined && z > 0 && (shape === 'box' || shape === 'disc');
  const front = detail ? (z >= depth / 2 ? z : depth / 2 + z * 0.4) : z ?? 0;
  if (shape === 'disc') {
    return (
      <mesh position={[x, y + h / 2, front]} rotation={[Math.PI / 2, 0, 0]} scale={[1, 1, h / w]}>
        <cylinderGeometry args={[w / 2, w / 2, 0.06, voxel ? 8 : Math.max(sides, 14)]} />
        <Mat color={paint} />
      </mesh>
    );
  }
  if (shape === 'ball') {
    return voxel
      ? <Block at={[x, y + h / 2, front]} size={[w * 0.9, h * 0.9, w * 0.9]} color={paint} />
      : <mesh position={[x, y + h / 2, front]} scale={[w / 2, h / 2, w / 2]}><icosahedronGeometry args={[1, finish === 'texel' || finish === 'facet' ? 1 : 3]} /><Mat color={paint} /></mesh>;
  }
  if (shape === 'cyl') return <mesh position={[x, y + h / 2, front]}><cylinderGeometry args={[w / 2, w / 2, h, sides]} /><Mat color={paint} /></mesh>;
  if (shape === 'pipe') return <mesh position={[x, y + h / 2, front]} rotation={[0, 0, Math.PI / 2]}><cylinderGeometry args={[h / 2, h / 2, w, sides]} /><Mat color={paint} /></mesh>;
  // Caixa sem avanço ocupa o fundo da âncora; com avanço, é um detalhe fino na frente.
  return <Block at={[x, y + h / 2, front]} size={[w, h, z === undefined ? Math.min(depth, Math.max(0.05, Math.min(w, h) * 2.4)) : 0.05]} color={paint} />;
};

const Anchor3D: React.FC<{ placed: PlacedAnchor; palette: Record<string, string>; half0: number; model: PropModel | null | undefined }> = ({ placed, palette, half0, model }) => {
  const { shape, fx, y, z, anchor } = placed;
  const x = (fx * half0 * (DISTANCE - z)) / DISTANCE;
  const wall = anchor.slot === 'wall_mount';
  const lift = shape.stand && !wall ? ANCHOR_STAND : 0;
  const fit = model && anchor.size ? fitModel(anchor.size, shape) : null;
  const texture = placed.detail.length ? loadedTexture(anchor.texture) : null;
  const face = surfaceRect(anchor.surface_detail, shape);
  const parts = texture ? surfaceFrame(anchor.surface_detail, placed.detail) : placed.detail;
  return (
    <group position={[x, y, wall ? WALL_Z + 0.12 : z]}>
      {lift ? (
        <>
          <Block at={[0, (lift - 0.07) / 2, 0]} size={[shape.w * 1.15, lift - 0.07, shape.d]} color={palette.wall} />
          <Block at={[0, lift - 0.035, 0]} size={[shape.w * 1.3, 0.07, shape.d * 1.2]} color={palette.trim} />
        </>
      ) : null}
      <group position={[0, lift, 0]}>
        {anchor.blueprint ? (
          <BlueprintMesh3D data={anchor.blueprint} scale={placed.fit} />
        ) : model && fit ? (
          <mesh geometry={model.geometry} position={[0, fit.lift, 0]} scale={fit.scale} rotation={[fit.tilt, 0, 0]}><Mat vertexColors side={THREE.DoubleSide} /></mesh>
        ) : anchor.source === 'icon' ? (
          <IconMesh3D kind={anchor.kind} w={shape.w} h={shape.h} d={shape.d} />
        ) : (
          shape.parts.map((part, i) => <Part3D key={i} part={part} palette={palette} depth={shape.d} />)
        )}
        {texture ? (
          // Um pouco à frente do fundo do miolo (mesma conta de `Part3D` para `z` = 0,09).
          <mesh position={[0, face.y + face.h / 2, (0.09 >= shape.d / 2 ? 0.09 : shape.d / 2 + 0.036) + 0.032]} scale={[face.w, face.h, 1]}>
            {face.round ? <circleGeometry args={[0.5, 24]} /> : <planeGeometry args={[1, 1]} />}
            <Mat map={texture} color="#FFFFFF" />
          </mesh>
        ) : null}
        {parts.map((part, i) => <Part3D key={`d${i}`} part={part} palette={palette} depth={shape.d} />)}
      </group>
      {anchor.kind === 'ceiling_lamp' || anchor.kind === 'lamp_post' ? <Halo at={[0, anchor.kind === 'lamp_post' ? 2.25 : 0.05, 0.3]} size={1.9} color="#FFE7A0" opacity={0.38} /> : null}
    </group>
  );
};

/** Âncoras resolvidas do lugar, nas posições que o 2D também usa. */
export const Anchors3D: React.FC<{ set: StageSet3D; view: PlaceView; models: Map<string, PropModel | null> }> = ({ set, view, models }) => {
  const { half0, doors, props } = view;
  const wall = DISTANCE / (DISTANCE - WALL_Z);
  const zones: ScreenZone[] = doors.map((d) => ({ fx: (d.x * wall) / half0, half: (d.w * wall) / 2 / half0 }));
  const placed = placeAnchors(set.anchors || [], half0, zones, set.shell || 'room', props);
  const clear = placed.filter((p) => {
    if (!view.covers || ARCHITECTURE.includes(p.anchor.kind)) return true;
    const wallMounted = p.anchor.slot === 'wall_mount';
    const x = (p.fx * half0 * (DISTANCE - p.z)) / DISTANCE;
    const z = (wallMounted ? WALL_Z + 0.12 : p.z) + p.shape.d / 2;
    const top = p.y + p.shape.h + (p.shape.stand && !wallMounted ? ANCHOR_STAND : 0);
    return !view.covers([-1, 1].flatMap((s): [number, number, number][] => [[x + (s * p.shape.w) / 2, p.y, z], [x + (s * p.shape.w) / 2, top, z]]));
  });
  return <>{clear.map((p) => <Anchor3D key={p.anchor.id} placed={p} palette={set.palette!} half0={half0} model={p.anchor.glb ? models.get(p.anchor.glb) : null} />)}</>;
};

const HEIGHT = 3.5;
const WIDE = 22;

/** Casca interior: sala, casco de submarino ou salão com estrado. */
export const Shell3D: React.FC<{ set: StageSet3D; view: PlaceView; sec: number }> = ({ set, view, sec }) => {
  const palette = set.palette!;
  const shell = set.shell || 'room';
  const { half0, doors } = view;
  const halfAt = (z: number) => (half0 * (DISTANCE - z)) / DISTANCE;
  const spans = wallSpans(-WIDE / 2, WIDE / 2, doors);
  const band = (y: number, h: number, color: string, z = WALL_Z, thick = 0.16) => spans.map(([l, r]) => <Block key={`${y}-${l}`} at={[(l + r) / 2, y + h / 2, z]} size={[r - l, h, thick]} color={color} />);
  const dark = (color: string, k: number) => mix(color, '#0B1218', k);
  const steel = shell === 'hull_tunnel';
  return (
    <group>
      {band(0, HEIGHT, palette.wall)}
      {doors.map((d) => <Block key={d.x} at={[d.x, d.h + (HEIGHT - d.h) / 2, WALL_Z]} size={[d.w, Math.max(0.01, HEIGHT - d.h), 0.16]} color={palette.wall} />)}
      <Block at={[0, HEIGHT + 1.6, WALL_Z]} size={[WIDE, 3.2, 0.2]} color={palette.ceiling} />
      {/* Piso em placas: as juntas mostram a profundidade. No casco, grade metálica. */}
      <Block at={[0, -0.09, 0]} size={[WIDE, 0.14, 9]} color={dark(palette.floor, steel ? 0.45 : 0.18)} />
      {Array.from({ length: steel ? 22 : 9 }, (_, i) => {
        const d = steel ? 0.3 : 0.78;
        return <Block key={i} at={[0, -0.02, WALL_Z + d * (i + 0.5)]} size={[WIDE, 0.02, d - (steel ? 0.08 : 0.04)]} color={!steel && i % 2 ? mix(palette.floor, '#FFFFFF', 0.08) : palette.floor} />;
      })}
      {shell === 'room' ? (
        <>
          {band(0, 0.9, mix(palette.wall, palette.trim, 0.28), WALL_Z + 0.09, 0.03)}
          {band(0.9, 0.07, palette.accent, WALL_Z + 0.1, 0.03)}
          {band(0, 0.13, palette.trim, WALL_Z + 0.12, 0.05)}
          {[-1, 1].map((s) => <Block key={s} at={[s * (halfAt(WALL_Z) + 0.45), HEIGHT / 2, WALL_Z + 2]} size={[0.14, HEIGHT, 4]} color={mix(palette.wall, palette.trim, 0.16)} />)}
        </>
      ) : null}
      {shell === 'hall_podium' ? (
        <>
          {spans.map(([l, r]) => (
            <group key={l}>
              <Block at={[(l + r) / 2, PODIUM / 2, (WALL_Z + PODIUM_Z) / 2]} size={[r - l, PODIUM, PODIUM_Z - WALL_Z]} color={mix(palette.floor, '#FFFFFF', 0.2)} />
              <Block at={[(l + r) / 2, PODIUM - 0.035, PODIUM_Z + 0.015]} size={[r - l, 0.07, 0.04]} color={palette.accent} />
            </group>
          ))}
          {[-2, -1, 0, 1, 2].map((i) => i * 1.15).filter((x) => !doors.some((d) => Math.abs(x - d.x) < d.w / 2 + 0.5)).map((x) => (
            <group key={x} position={[x, 1.65, WALL_Z + 0.1]}>
              <Block at={[0, 0, 0]} size={[0.86, 2.4, 0.04]} color={palette.trim} />
              <Block at={[0, 0, 0.03]} size={[0.72, 2.26, 0.03]} color={mix(palette.wall, palette.trim, 0.18)} />
            </group>
          ))}
          {[-1, 1].map((s) => <Block key={s} at={[s * (halfAt(-2.9) + 0.05), HEIGHT / 2, -2.9]} size={[0.24, HEIGHT, 0.24]} color={palette.ceiling} />)}
          {band(HEIGHT - 0.22, 0.22, palette.accent, WALL_Z + 0.12, 0.06)}
        </>
      ) : null}
      {steel ? (
        <>
          {[0.75, 1.65, 2.55].map((y) => <React.Fragment key={y}>{band(y, 0.04, dark(palette.wall, 0.4), WALL_Z + 0.09, 0.03)}</React.Fragment>)}
          {/* Casco: placas inclinadas nos cantos de cima fecham a seção em octógono. */}
          {[-1, 1].map((s) => (
            <group key={s}>
              <Block at={[s * halfAt(WALL_Z), 3.15, WALL_Z + 0.5]} size={[1.9, 0.14, 1.2]} turn={[0, 0, -s * 0.72]} color={palette.ceiling} />
              <Block at={[s * (halfAt(WALL_Z) + 0.5), 1.2, WALL_Z + 1.1]} size={[0.16, 2.6, 2.4]} turn={[0, -s * 0.1, 0]} color={dark(palette.wall, 0.22)} />
            </group>
          ))}
          {[-3.5, -2.4, -1.2].map((z, i) => {
            const edge = halfAt(z) * 0.99;
            const color = mix(palette.trim, '#0B1218', 0.32 - i * 0.1);
            return (
              <group key={z} position={[0, 0, z]}>
                {[-1, 1].map((s) => (
                  <group key={s}>
                    <Block at={[s * edge, 1.2, 0]} size={[0.15, 2.4, 0.15]} color={color} />
                    <Block at={[s * (edge - 0.26), 2.72, 0]} size={[0.15, 0.82, 0.15]} turn={[0, 0, s * 0.66]} color={color} />
                    {[0.35, 1.2, 2.05].map((y) => <Block key={y} at={[s * edge, y, 0.085]} size={[0.06, 0.06, 0.04]} color={palette.accent} />)}
                  </group>
                ))}
                <Block at={[0, 3.04, 0]} size={[(edge - 0.52) * 2, 0.15, 0.15]} color={color} />
              </group>
            );
          })}
        </>
      ) : null}
      {set.lighting === 'alarm_tint' ? <Halo at={[0, 3, WALL_Z + 0.4]} size={4} color="#FF3B30" opacity={0.25 + 0.2 * Math.abs(Math.sin(sec * 4))} /> : null}
      {set.lighting === 'dim_industrial' ? [-1, 1].map((s) => {
        const on = hash(Math.floor(sec * 7), s + 2) > 0.06;
        return (
          <group key={s} position={[s * halfAt(WALL_Z) * 0.34, 2.9, WALL_Z + 0.16]}>
            <Block at={[0, 0, 0]} size={[0.22, 0.14, 0.1]} color={on ? '#FFD890' : '#8A7A58'} solid />
            <Halo at={[0, -0.1, 0.15]} size={1.2} color="#FFC873" opacity={on ? 0.4 : 0.1} />
          </group>
        );
      }) : null}
    </group>
  );
};
