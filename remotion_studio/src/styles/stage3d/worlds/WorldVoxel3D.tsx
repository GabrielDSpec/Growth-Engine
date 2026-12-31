import React, { useMemo } from 'react';
import { easeOut, hash, progress } from '../../primitives/timing';
import { doorZones, placeDressing, ROOMS, type DoorZone } from '../../stage/doorway';
import { Block, Halo, Mat, Swarm, VoxelField, type Bit, type VoxelCell } from '../kit';
import { haloTexture, texel, type TexelName } from '../materials/pixelAtlas';
import { LightCone } from './WorldStreet3D';
import { HeightRuler3D, Vestibule, type Mood3D, type World3DProps } from './shared';

export const VOXEL_MOODS: Record<string, Mood3D> = {
  street: { sky: ['#3F83E0', '#6BA8F2', '#A4CCF9', '#E3F1FD'], fog: ['#BBD9F8', 16, 48], ambient: ['#FFFFFF', '#8A8F7A', 2], sun: ['#FFF4DC', 2, 5, 9, 6] },
  room: { sky: ['#6B4527', '#6B4527'], fog: ['#6B4527', 14, 40], ambient: ['#FFF3E0', '#8A6A50', 2.1], sun: ['#FFE3B0', 1.7, -4, 7, 6] },
  xray_dark: { sky: ['#020814', '#061D33'], fog: ['#04121F', 7, 20], ambient: ['#9BE4FF', '#0B2740', 1.5], sun: ['#7FDBFF', 0.8, 2, 5, 4] },
  split_diagram: { sky: ['#1A1D28', '#2A2F40'], fog: ['#1A1D28', 9, 24], ambient: ['#F4F0FF', '#4A4658', 2.2], sun: ['#FFFFFF', 1.7, 3, 5, 6] },
  dark_reveal: { sky: ['#05060C', '#0A0C16'], fog: ['#05060C', 7, 22], ambient: ['#7E8BC8', '#14151F', 0.75], sun: ['#8FA6EA', 0.45, -3, 6, 5] },
  studio_paper: { sky: ['#3F83E0', '#74AEF3', '#B4D5FA', '#EAF4FE'], fog: ['#CFE6FC', 16, 46], ambient: ['#FFFFFF', '#8A8F7A', 2], sun: ['#FFF4DC', 2, -5, 9, 6] },
};

type Put = (x: number, y: number, z: number, t: TexelName) => void;

function build(fill: (put: Put) => void): VoxelCell[] {
  const cells = new Map<string, VoxelCell>();
  // O último bloco posto vence. A face de cima do chão fica em y = 0.
  fill((x, y, z, t) => cells.set(`${x},${y},${z}`, { x, y: y - 0.5, z, t }));
  const list = [...cells.values()];
  const solid = (x: number, y: number, z: number) => cells.has(`${x},${y},${z}`);
  // Só fica o que a câmera pode ver, e do mais perto para o mais longe: o teste de profundidade descarta
  // o resto antes de pintar, o que pesa muito sem placa de vídeo.
  return list
    .filter((c) => !(solid(c.x, c.y + 1.5, c.z) && solid(c.x + 1, c.y + 0.5, c.z) && solid(c.x - 1, c.y + 0.5, c.z) && solid(c.x, c.y + 0.5, c.z + 1)))
    .sort((a, b) => b.z - a.z);
}

function tree(put: Put, x: number, base: number, z: number, h: number) {
  for (let y = 1; y <= h; y += 1) put(x, base + y, z, 'log');
  for (let dy = 0; dy < 4; dy += 1) {
    const r = dy < 2 ? 2 : 1;
    for (let dx = -r; dx <= r; dx += 1) for (let dz = -r; dz <= r; dz += 1) {
      const corner = Math.abs(dx) === r && Math.abs(dz) === r;
      if (corner && (dy > 1 || hash(x + dx * 3 + dy, z + dz) > 0.5)) continue;
      if (dx || dz || dy > 1) put(x + dx, base + h - 1 + dy, z + dz, 'leaves');
    }
  }
}

function house(put: Put, x: number, z: number, wall: TexelName) {
  for (let dx = 0; dx < 5; dx += 1) for (let dz = 0; dz < 4; dz += 1) for (let y = 1; y <= 3; y += 1) {
    const edgeX = dx === 0 || dx === 4;
    const edgeZ = dz === 0 || dz === 3;
    if (!edgeX && !edgeZ) continue;
    put(x + dx, y, z + dz, edgeX && edgeZ ? 'log' : y === 1 ? 'cobble' : wall);
  }
  // Fachada voltada para a câmera: porta e janelas.
  for (const y of [1, 2]) put(x + 2, y, z + 3, 'dark_planks');
  put(x + 1, 2, z + 3, 'glass');
  put(x + 3, 2, z + 3, 'glass');
  for (let level = 0; level < 3; level += 1) for (let dx = -1; dx <= 5; dx += 1) for (let dz = -1 + level; dz <= 4 - level; dz += 1) put(x + dx, 4 + level, z + dz, 'brick');
}

/** Morros só no fundo: perto dos atores o chão é plano. */
const hill = (x: number, z: number) => {
  const far = Math.max(0, -z - 15);
  return Math.floor(far * 0.24 + hash(Math.floor(x / 3), Math.floor(z / 3)) * Math.min(2.6, far * 0.4));
};

function village(put: Put, vertical: boolean, houses: boolean) {
  const reach = vertical ? 12 : 18;
  for (let x = -reach; x <= reach; x += 1) for (let z = -28; z <= 6; z += 1) {
    const rise = hill(x, z);
    const road = houses && (Math.abs(x + Math.round(Math.sin(z * 0.4) * 0.8)) <= 1 ? z < -1 : z >= -1 && z <= 0);
    put(x, rise, z, road && !rise ? 'path' : 'grass_top');
    for (let y = rise - 1; y >= Math.max(0, rise - 2); y -= 1) put(x, y, z, 'dirt');
  }
  if (houses) {
    house(put, vertical ? -7 : -10, -12, 'planks');
    house(put, vertical ? 3 : 6, -15, 'stone');
  }
  const trees: [number, number, number][] = vertical ? [[4, -8, 4], [-9, -9, 5], [-4, -19, 5], [9, -20, 5], [1, -24, 5]] : [[-7, -6, 4], [8, -8, 4], [-14, -11, 5], [15, -13, 5], [-3, -20, 5], [4, -23, 5], [-12, -22, 5], [12, -21, 4]];
  // Arbustos, feno, cerca e postes de lampião: perto da trilha, fora do caminho dos atores.
  const side = vertical ? 4 : 8;
  for (const [x, z] of [[-side, -3], [side + 1, -5], [-side - 2, -6], [side - 1, -10]]) put(x, 1, z, 'leaves');
  if (houses) {
    const post = vertical ? 2 : 3;
    for (const [x, z] of [[-post, -9], [post, -12]]) {
      for (let y = 1; y <= 3; y += 1) put(x, y, z, 'log');
      put(x, 4, z, 'glowstone');
    }
    for (const [x, y, z] of [[side + 2, 1, -7], [side + 3, 1, -7], [side + 2, 2, -7]]) put(x, y, z, 'log_top');
    for (let i = 0; i < 4; i += 1) put(-side - 1 - i, 1, -4, i % 2 ? 'planks' : 'log');
  }
  trees.forEach(([x, z, h]) => tree(put, x, hill(x, z), z, h));
}

function cave(put: Put, half: number) {
  for (let x = -half - 2; x <= half + 2; x += 1) for (let z = -6; z <= 6; z += 1) {
    put(x, 0, z, hash(x, z) > 0.7 ? 'cobble' : 'deepslate');
    const wall = Math.abs(x) + (z < -3 ? (-3 - z) * 1.5 : 0) > half + hash(z, 4) || z < -4 - hash(x, 9);
    // Fendas de lava no chão, só junto às paredes.
    if (!wall && z < -1 && Math.abs(x) > half - 2 && hash(x + 40, z) > 0.8) put(x, 0, z, 'glowstone');
    if (!wall || z > 2) continue;
    for (let y = 1; y <= 8; y += 1) {
      const vein = hash(x * 5 + y, z * 3 + y * 7);
      put(x, y, z, vein > 0.95 ? 'emerald' : vein > 0.87 ? 'coal' : hash(x + y, z) > 0.6 ? 'cobble' : 'deepslate');
    }
  }
}

/** Colunas de blocos tiradas da parede para abrir o vão: `[esquerda, direita]` em X. */
const cutOf = (zone: DoorZone): [number, number] => [Math.floor(zone.x - zone.w / 2 + 0.5) - 0.5, Math.ceil(zone.x + zone.w / 2 - 0.5) + 0.5];
/** Altura, em blocos, do recorte: a verga completa o que sobra acima da porta. */
const CUT_ROWS = 3;

/** Alvenaria fina que fecha o recorte dos blocos até a largura e a altura exatas da porta. */
const DoorFill: React.FC<{ zone: DoorZone; wall: TexelName; base: TexelName }> = ({ zone, wall, base }) => {
  const [left, right] = cutOf(zone);
  const [a, b] = [zone.x - zone.w / 2 + 0.02, zone.x + zone.w / 2 - 0.02];
  const fill = (from: number, to: number, y: number, top: number, tex: TexelName) => (to - from > 0.01
    ? <Block key={`${from}${y}`} at={[(from + to) / 2, (y + top) / 2, -4.25]} size={[to - from, top - y, 1]} tex={tex} repeat={[to - from, top - y]} />
    : null);
  return (
    <>
      {[[left, a], [b, right]].flatMap(([from, to]) => [fill(from, to, 0, 1, base), fill(from, to, 1, CUT_ROWS, wall)])}
      {fill(a, b, zone.h - 0.02, CUT_ROWS, wall)}
    </>
  );
};

function room(put: Put, half: number, wet: boolean, deep = false, zones: DoorZone[] = [], spots: Record<string, number | null> = {}) {
  // Com peça presa, a parede do fundo recua: a face passa de -2,5 para -3,75.
  const back = deep ? -1.25 : 0;
  const rear: Put = (x, y, z, t) => put(x, y, z + back, t);
  const wall: TexelName = wet ? 'tile' : 'planks';
  for (let x = -half; x <= half; x += 1) {
    for (let z = deep ? -4 : -2; z <= 6; z += 1) put(x, 0, z, wet ? 'sea_tile' : (x + z) % 2 ? 'dark_planks' : 'planks');
    const open = zones.some((zone) => { const [left, right] = cutOf(zone); return x > left && x < right; });
    for (let y = open ? CUT_ROWS + 1 : 1; y <= 7; y += 1) rear(x, y, -3, Math.abs(x) === half && !wet ? 'log' : y === 1 ? (wet ? 'sea_tile' : 'cobble') : wall);
  }
  for (let z = -2; z <= 3; z += 1) for (let y = 1; y <= 7; y += 1) for (const d of [-1, 1]) put(d * (half + 1), y, z, wall);
  if (spots.window !== null) for (const x of [half - 2, half - 1]) for (const y of [3, 4]) rear(x, y, -3, 'glass');
  if (spots.shelfLeft !== null) {
    rear(-half, 1, -2, wet ? 'metal' : 'shelf');
    rear(-half, 2, -2, wet ? 'glass' : 'shelf');
  }
  if (spots.shelfRight !== null) rear(half, 1, -2, wet ? 'water' : 'shelf');
  rear(half, 5, -2, 'glowstone');
  rear(-half, 5, -2, 'glowstone');
}

/** Estúdio de blocos: piso de tábua, parede lisa e bancadas nas bordas, sem céu nem vila. */
function studio(put: Put, half: number) {
  for (let x = -12; x <= 12; x += 1) {
    for (let z = -4; z <= 6; z += 1) put(x, 0, z, 'planks');
    for (let y = 1; y <= 9; y += 1) put(x, y, -4, y === 1 ? 'dark_planks' : 'concrete');
  }
  for (const d of [-1, 1]) {
    put(d * (half + 1), 1, -3, 'shelf');
    put(d * (half + 2), 1, -3, 'shelf');
    put(d * half, 5, -3, 'glowstone');
  }
}

const lab = (put: Put) => {
  for (let x = -12; x <= 12; x += 1) {
    for (let z = -4; z <= 5; z += 1) put(x, 0, z, 'grid');
    for (let y = 1; y <= 9; y += 1) put(x, y, -5, 'grid');
  }
};

const Torch: React.FC<{ x: number; y: number; z: number; sec: number }> = ({ x, y, z, sec }) => {
  const flicker = 1 + Math.sin(sec * 13 + x) * 0.08 + Math.sin(sec * 21 + x * 2) * 0.05;
  return (
    <group position={[x, y, z]}>
      <Block at={[0, 0, 0]} size={[0.13, 0.62, 0.13]} tex="torch" emissive="#FFB040" glow={0.5} />
      <mesh position={[0, 0.36, 0.1]}><planeGeometry args={[2.4 * flicker, 2.4 * flicker]} /><Mat solid additive map={haloTexture('#FF9A3C')} fog={false} /></mesh>
      <pointLight position={[0, 0.4, 0.6]} color="#FFA64D" intensity={7 * flicker} distance={7} decay={1.5} />
    </group>
  );
};

const Clouds: React.FC<{ sec: number }> = ({ sec }) => {
  const bits: Bit[] = Array.from({ length: 9 }, (_, i) => ({ p: [((i * 7.3 + sec * 0.35) % 52) - 26, 13 + (i % 3), -26 - (i % 4) * 2], s: [5 + (i % 3) * 2, 0.9, 3] }));
  return <Swarm bits={bits} shape="cube"><Mat solid map={texel('cloud', 4, 1)} fog={false} /></Swarm>;
};

/** Mundo em blocos: vila, sala, caverna com tochas ou laboratório, conforme o `world` do roteiro. */
export const WorldVoxel3D: React.FC<World3DProps> = ({ plan, space, sec, vertical, wet, light, hazard }) => {
  const { world } = plan;
  const half = vertical ? 2 : 4;
  const deep = plan.props.some((p) => p.wall);
  const zones = world === 'room' ? doorZones(plan) : [];
  const spots = placeDressing(ROOMS.voxel(half, wet), zones, half + 0.5);
  const cells = useMemo(() => build((put) => {
    if (world === 'room') room(put, half, wet, deep, zones, spots);
    else if (world === 'dark_reveal') cave(put, vertical ? 3 : 5);
    else if (world === 'xray_dark' || world === 'split_diagram') lab(put);
    else if (world === 'studio_paper') studio(put, half);
    else village(put, vertical, true);
  }), [world, vertical, wet, half, deep, JSON.stringify(zones)]);
  const open = world === 'street';
  return (
    <>
      <group position={[space.screenX, 0, 0]}>
        <VoxelField cells={cells} />
        {open ? (
          <>
            <Clouds sec={sec} />
            <mesh position={[vertical ? 5 : 11, 13, -34]}><planeGeometry args={[3.6, 3.6]} /><Mat solid map={texel('sun')} fog={false} /></mesh>
            {Array.from({ length: 8 }, (_, i) => {
              const x = Math.round((hash(i, 2) - 0.5) * (vertical ? 7 : 14)) + 0.2;
              return [0, Math.PI / 2].map((turn) => <mesh key={`${i}${turn}`} position={[x, 0.3, -2.3 - hash(i, 5) * 3]} rotation={[0, turn + 0.7, 0]}><planeGeometry args={[0.6, 0.6]} /><Mat cutout map={texel('flower')} side={2} /></mesh>);
            })}
          </>
        ) : null}
        {world === 'dark_reveal' ? <><Torch x={vertical ? -1.9 : -3.6} y={2.1} z={-2.6} sec={sec} /><Torch x={vertical ? 1.9 : 3.6} y={2.1} z={-2.6} sec={sec} /><Halo at={[0, 0.6, -3.2]} size={vertical ? 6 : 10} color="#8A3F12" opacity={0.55} /></> : null}
        {world === 'room' && typeof spots.chest === 'number' ? <Block at={[spots.chest, 0.42, -1.9]} size={[0.84, 0.84, 0.84]} tex="chest" /> : null}
        {zones.map((zone) => <React.Fragment key={zone.x}><DoorFill zone={zone} wall={wet ? 'tile' : 'planks'} base={wet ? 'sea_tile' : 'cobble'} /><Vestibule zone={zone} face={-3.75} /></React.Fragment>)}
        {hazard && open ? [-1, 1].map((d) => (
          <group key={d} position={[d * (vertical ? 1.1 : 2.2), 0, -1.6]}>
            <Block at={[0, 0.75, 0]} size={[1.5, 0.25, 0.12]} tex="stripes" repeat={[5, 1]} />
            {[-0.65, 0.65].map((p) => <Block key={p} at={[p, 0.5, 0]} size={[0.2, 1, 0.2]} tex="log" />)}
          </group>
        )) : null}
        {world === 'xray_dark' ? <group position={[-space.screenX, 0, 0]}><HeightRuler3D plan={plan} space={space} grow={easeOut(progress(sec, 0.2, 1))} /></group> : null}
      </group>
      {world === 'dark_reveal' ? <LightCone x={light} color="#7C88C8" /> : null}
    </>
  );
};
