import React, { useLayoutEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import type { PropModel } from '../../components/propLoader';
import type { StageSet3D, StageSetPiece } from '../../types';
import { mix } from '../primitives/color';
import { hash } from '../primitives/timing';
import type { SetBiome, SetTime } from '../stage/contract';
import { LIGHTHOUSE_DOOR, LIGHTHOUSE_TOWER } from '../stage/props';
import { Block, Halo, Mat, Swarm, useLook, VoxelField, type Bit, type V3, type VoxelCell } from './kit';
import { Boat3D, ProceduralProp3D } from './props/ProceduralProp3D';
import { texel, type TexelName } from './materials/pixelAtlas';
import { Anchors3D, Shell3D, placeMood, type PlaceView } from './Places3D';
import type { Mood3D } from './worlds/shared';

/**
 * Cenário em geometria montado a partir de `stage.set_3d`: céu, chão, mar e marcos do bioma, mais as peças do roteiro.
 * Tudo é função de `sec`; o que se mexe (ondas, barcos, facho) sai só do tempo do quadro.
 */

interface Palette {
  skyTop: string;
  skyBottom: string;
  fog: string;
  ground: string;
  water: string;
  accent: string;
}

const SKIES: Record<SetTime, [top: string, bottom: string]> = {
  night: ['#050A1E', '#27427A'],
  dusk: ['#2A2760', '#EE8A62'],
  day: ['#3F86DE', '#CDE6FD'],
};
/** `[chão, água, destaque]`; o céu vem da hora, menos nos lugares fechados. */
const BIOMES: Record<SetBiome, { ground: string; water: string; accent: string; sky?: [string, string]; near: number; far: number }> = {
  coast_lighthouse: { ground: '#69647A', water: '#17406E', accent: '#FFE7A0', near: 16, far: 58 },
  forest: { ground: '#2F4A33', water: '#1B3B52', accent: '#BFD8FF', near: 9, far: 36 },
  ocean_boat: { ground: '#8A5F3C', water: '#14385F', accent: '#FFC873', near: 15, far: 55 },
  mountain: { ground: '#5A6152', water: '#24507A', accent: '#E8F1FF', near: 18, far: 62 },
  desert: { ground: '#C89A60', water: '#2D6E8C', accent: '#FFD27A', near: 20, far: 62 },
  cave: { ground: '#4A403A', water: '#163A48', accent: '#FFB865', sky: ['#07060A', '#141017'], near: 8, far: 26 },
  hospital: { ground: '#B9C6C8', water: '#6FA8C0', accent: '#E6FBFF', sky: ['#8FA3AC', '#B5C6CC'], near: 12, far: 32 },
  train: { ground: '#77706C', water: '#24405E', accent: '#FFD08A', near: 14, far: 50 },
};

const biomeOf = (set: StageSet3D): SetBiome => (set.biome && set.biome in BIOMES ? (set.biome as SetBiome) : 'coast_lighthouse');
const timeOf = (set: StageSet3D): SetTime => (set.time && set.time in SKIES ? (set.time as SetTime) : 'night');

export function setPalette(set: StageSet3D): Palette {
  const biome = BIOMES[biomeOf(set)];
  const [top, bottom] = biome.sky || SKIES[timeOf(set)];
  const skyBottom = set.sky_bottom || bottom;
  return {
    skyTop: set.sky_top || top, skyBottom, fog: set.fog_color || skyBottom,
    ground: set.ground_color || biome.ground, water: set.water_color || biome.water, accent: set.accent_light || biome.accent,
  };
}

/** Luz, neblina e céu do cenário, no mesmo formato dos demais mundos. */
export function setMood(set: StageSet3D): Mood3D {
  if (set.shell && !set.biome) return placeMood(set);
  const id = biomeOf(set);
  const { near, far } = BIOMES[id];
  const paint = setPalette(set);
  const sky = [paint.skyTop, paint.skyBottom];
  const fog: Mood3D['fog'] = [paint.fog, near, far];
  if (id === 'hospital') return { sky, fog, ambient: ['#F2FBFF', '#7C8A90', 2], sun: ['#FFFFFF', 1.3, 3, 6, 5] };
  if (id === 'cave') return { sky, fog, ambient: ['#C9B7A6', '#1A1410', 1.35], sun: ['#FFC58A', 1.2, -3, 4, 5] };
  const time = timeOf(set);
  if (time === 'day') return { sky, fog, ambient: ['#FFFFFF', '#8A8F7A', 2], sun: ['#FFF4DC', 2, 5, 9, 6] };
  if (time === 'dusk') return { sky, fog, ambient: ['#FFD9C0', '#3A2E4A', 1.7], sun: ['#FFB27A', 1.6, -6, 4, 5] };
  return { sky, fog, ambient: ['#A9BCF0', '#242636', 1.75], sun: ['#C3D4FF', 1.35, -4, 7, 5] };
}

interface Build {
  paint: Palette;
  /** Mundo de blocos ou de encaixe: nada de curvas. */
  blocky: boolean;
  /** Lados de um cilindro ou cone no nível de detalhe do estilo. */
  sides: number;
}

function useBuild(set: StageSet3D): Build {
  const { kind, figure, finish } = useLook();
  const blocky = kind === 'voxel' || figure === 'brick';
  return { paint: setPalette(set), blocky, sides: blocky ? 4 : finish === 'texel' || finish === 'facet' ? 7 : 20 };
}

interface Spot {
  p: V3;
  s: V3;
  turn?: number;
}

/** Muitas cópias da mesma forma num desenho só. */
const Many: React.FC<{ spots: Spot[]; children: React.ReactNode }> = ({ spots, children }) => {
  const ref = useRef<THREE.InstancedMesh>(null);
  useLayoutEffect(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const o = new THREE.Object3D();
    spots.forEach((spot, i) => {
      o.position.set(...spot.p);
      o.scale.set(...spot.s);
      o.rotation.set(0, spot.turn || 0, 0);
      o.updateMatrix();
      mesh.setMatrixAt(i, o.matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh ref={ref} key={spots.length} args={[undefined, undefined, Math.max(1, spots.length)]} frustumCulled={false}>{children}</instancedMesh>;
};

/** Pedras: dodecaedros achatados ou pilhas de blocos. */
const Rocks: React.FC<{ spots: Spot[]; color: string; blocky: boolean; tex?: TexelName }> = ({ spots, color, blocky, tex = 'stone' }) => {
  const texelled = useLook().finish === 'texel';
  if (!blocky) return <Many spots={spots}><dodecahedronGeometry args={[0.5, 0]} /><Mat color={color} /></Many>;
  const stacked = spots.flatMap(({ p, s }, i): Spot[] => [
    { p, s: [s[0] * 0.86, s[1] * 0.72, s[2] * 0.86] },
    { p: [p[0] + (hash(i, 1) - 0.5) * s[0] * 0.3, p[1] + s[1] * 0.56, p[2]], s: [s[0] * 0.52, s[1] * 0.42, s[2] * 0.52] },
  ]);
  return <Many spots={stacked}><boxGeometry args={[1, 1, 1]} /><Mat map={texelled ? texel(tex) : null} color={mix('#FFFFFF', color, 0.55)} /></Many>;
};

const DOME = 70;

/** Cúpula com o degradê do céu: é geometria, então acompanha a câmera em qualquer ângulo. */
const SkyDome: React.FC<{ top: string; bottom: string }> = ({ top, bottom }) => {
  const geometry = useMemo(() => {
    const g = new THREE.SphereGeometry(DOME, 24, 24);
    const spot = g.attributes.position;
    const [low, high, c] = [new THREE.Color(bottom), new THREE.Color(top), new THREE.Color()];
    const colors = new Float32Array(spot.count * 3);
    for (let i = 0; i < spot.count; i += 1) {
      c.copy(low).lerp(high, Math.min(1, Math.max(0, (spot.getY(i) / DOME) * 2.6)));
      colors.set([c.r, c.g, c.b], i * 3);
    }
    g.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    return g;
  }, [top, bottom]);
  return <mesh geometry={geometry} renderOrder={1}><meshBasicMaterial vertexColors side={THREE.BackSide} fog={false} depthWrite={false} toneMapped={false} /></mesh>;
};

const Heavens: React.FC<{ time: SetTime; sec: number; blocky: boolean }> = ({ time, sec, blocky }) => {
  const night = time === 'night';
  const stars: Bit[] = night
    ? Array.from({ length: 150 }, (_, i) => ({
      p: [(hash(i, 1) - 0.5) * 66, 1.5 + hash(i, 2) * 34, -48 - hash(i, 3) * 8],
      s: (blocky ? 0.17 : 0.13) * (0.5 + hash(i, 4)) * (0.8 + 0.2 * Math.sin(sec * (1 + hash(i, 5) * 3) + i)),
    }))
    : [];
  const at: V3 = night ? [-6.4, 7.4, -40] : time === 'dusk' ? [-6, 4, -44] : [7, 17, -40];
  const color = night ? '#EAF0FF' : time === 'dusk' ? '#FFD08A' : '#FFF6C8';
  return (
    <group>
      {night ? <Swarm bits={stars} shape="cube"><Mat solid color="#DDE6FF" fog={false} /></Swarm> : null}
      <mesh position={at}>
        {blocky ? <boxGeometry args={[2.4, 2.4, 0.3]} /> : <sphereGeometry args={[1.3, 20, 14]} />}
        <Mat solid color={color} fog={false} />
      </mesh>
      <Halo at={[at[0], at[1], at[2] + 1]} size={9} color={color} opacity={0.3} />
    </group>
  );
};

const swell = (x: number, z: number, sec: number) => 0.1 * Math.sin(x * 0.9 + sec * 1.4) + 0.08 * Math.sin(z * 1.25 - sec * 1.9 + x * 0.35) + 0.04 * Math.sin((x + z) * 2.1 + sec * 2.6);

const SEA_Y = -0.45;

/** Mar animado: malha que ondula, ou colunas de blocos; ao longe, a lâmina lisa some na neblina. */
const Sea: React.FC<{ sec: number; near: number; build: Build }> = ({ sec, near, build }) => {
  const { paint, blocky } = build;
  const texelled = useLook().finish === 'texel';
  const length = 30;
  const geometry = useMemo(() => {
    const g = new THREE.PlaneGeometry(70, length, 56, 40);
    g.rotateX(-Math.PI / 2);
    g.setAttribute('color', new THREE.BufferAttribute(new Float32Array(g.attributes.position.count * 3), 3));
    return g;
  }, []);
  const tones = useMemo(() => [new THREE.Color(paint.water), new THREE.Color(mix(paint.water, '#A8C8F0', 0.5)), new THREE.Color()], [paint.water]);
  useLayoutEffect(() => {
    if (blocky) return;
    const [spot, color] = [geometry.attributes.position, geometry.attributes.color];
    const [deep, crest, c] = tones;
    for (let i = 0; i < spot.count; i += 1) {
      const y = swell(spot.getX(i), spot.getZ(i) + near - length / 2, sec);
      spot.setY(i, y);
      c.copy(deep).lerp(crest, Math.max(0, y / 0.22) ** 1.5);
      color.setXYZ(i, c.r, c.g, c.b);
    }
    spot.needsUpdate = true;
    color.needsUpdate = true;
    geometry.computeVertexNormals();
  });
  const blocks: Spot[] = [];
  if (blocky) {
    for (let x = -18; x <= 18; x += 1) for (let z = 0; z < length; z += 1) {
      const wz = Math.floor(near) - z;
      blocks.push({ p: [x, SEA_Y - 0.5 + Math.round(swell(x, wz, sec) * 8) / 8, wz], s: [1, 1, 1] });
    }
  }
  // Reflexo da lua (ou do sol): riscos curtos que piscam sobre a água, na direção do astro.
  const glints: Spot[] = Array.from({ length: 34 }, (_, i) => {
    const z = near - 1.5 - hash(i, 21) * 24;
    const on = Math.max(0, Math.sin(sec * (1.6 + hash(i, 22) * 2) + i * 2.1));
    return { p: [-6.4 * (-z / 40) + (hash(i, 23) - 0.5) * 1.7, SEA_Y + 0.22, z], s: [on * (0.16 + hash(i, 24) * 0.5), 0.015, 0.06] };
  });
  return (
    <group>
      {blocky
        ? <Many spots={blocks}><boxGeometry args={[1, 1, 1]} /><Mat map={texelled ? texel('water') : null} color={texelled ? mix('#FFFFFF', paint.water, 0.7) : paint.water} /></Many>
        : <mesh geometry={geometry} position={[0, SEA_Y, near - length / 2]}><Mat vertexColors /></mesh>}
      <mesh position={[0, SEA_Y - 0.12, near - length - 18]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[150, 40]} /><Mat color={paint.water} /></mesh>
      <Many spots={glints}><boxGeometry args={[1, 1, 1]} /><Mat solid color={mix('#CFE0FF', paint.accent, 0.3)} /></Many>
    </group>
  );
};

type Height = (x: number, z: number) => number;

/** Chão do bioma: plano sob os atores, relevo atrás. Em blocos, cada coluna sobe de um em um. */
const Ground: React.FC<{ build: Build; back: number; height?: Height; top: TexelName; under?: TexelName; ragged?: boolean; front?: number }> = ({ build, back, height = () => 0, top, under = 'stone', ragged, front = 7 }) => {
  const { paint, blocky } = build;
  const { finish } = useLook();
  const rise: Height = (x, z) => (z > -2.4 ? 0 : height(x, z));
  const geometry = useMemo(() => {
    if (blocky) return null;
    const depth = front - back;
    const g = new THREE.PlaneGeometry(48, depth, 48, Math.ceil(depth));
    g.rotateX(-Math.PI / 2);
    g.translate(0, 0, (front + back) / 2);
    const spot = g.attributes.position;
    const tones = new Float32Array(spot.count * 3);
    for (let i = 0; i < spot.count; i += 1) {
      const [x, z] = [spot.getX(i), spot.getZ(i)];
      const rough = z < -1.5 ? (hash(Math.round(x), Math.round(z)) - 0.5) * 0.22 : 0;
      spot.setY(i, rise(x, z) + rough - 0.002);
      // Manchas de tom: o chão liso não vira uma cor só.
      const tone = 0.86 + hash(Math.round(x * 1.3), Math.round(z * 1.7)) * 0.2 + Math.sin(x * 0.7 + z * 0.45) * 0.06;
      tones.set([tone, tone, tone], i * 3);
    }
    g.setAttribute('color', new THREE.BufferAttribute(tones, 3));
    g.computeVertexNormals();
    return g;
  }, [blocky, back, height, front]);
  const cells = useMemo(() => {
    if (!blocky) return [];
    const list: VoxelCell[] = [];
    // Borda recortada: ilha e barranco não acabam numa régua.
    const cut = (x: number, z: number) => Boolean(ragged) && z < back + 1.6 && hash(x, z) > 0.55;
    const level = (x: number, z: number) => (z < back || cut(x, z) ? -2 : Math.floor(rise(x, z)));
    for (let x = -17; x <= 17; x += 1) for (let z = Math.ceil(back); z <= front; z += 1) {
      if (cut(x, z)) continue;
      const up = level(x, z);
      const patch = z < -1 && hash(x * 3, z * 5) > 0.82;
      list.push({ x, y: up - 0.5, z, t: patch ? under : top });
      // Debaixo do topo só entra o que um vizinho mais baixo deixa à vista.
      const floor = Math.max(-2, Math.min(level(x - 1, z), level(x + 1, z), level(x, z + 1)));
      for (let y = up - 1; y > floor; y -= 1) list.push({ x, y: y - 0.5, z, t: under });
    }
    // Do mais perto para o mais longe: o teste de profundidade poupa a pintura, que pesa sem placa de vídeo.
    return list.sort((a, b) => b.z - a.z);
  }, [blocky, back, height, top, under, ragged, front]);
  if (blocky) return <VoxelField cells={cells} />;
  const map = finish === 'texel' ? texel(top, 24, Math.ceil((front - back) / 2)) : null;
  return <mesh geometry={geometry!}><Mat color={map ? mix('#FFFFFF', paint.ground, 0.3) : paint.ground} map={map} vertexColors /></mesh>;
};

const Tower: React.FC<{ build: Build; doorway?: boolean }> = ({ build, doorway = false }) => {
  const { blocky, sides } = build;
  const { radius: base, top, bands, step, lantern } = LIGHTHOUSE_TOWER;
  const radius = (i: number) => base - ((base - top) * i) / bands;
  const height = bands * step;
  const rail = top * 1.3;
  return (
    <group>
      {Array.from({ length: bands }, (_, i) => {
        const color = i % 2 ? '#C8403A' : '#EDE8DE';
        // As duas faixas de baixo se abrem onde a porta dá para dentro da torre.
        const open = doorway && i < 2;
        const gap = Math.asin(0.6 / radius(i));
        if (blocky) {
          if (!open) return <Block key={i} at={[0, step * (i + 0.5), 0]} size={[radius(i) * 2, step, radius(i) * 2]} color={color} />;
          const side = radius(i) - 0.55;
          return <React.Fragment key={i}>{[-1, 1].map((s) => <Block key={s} at={[s * (0.55 + side / 2), step * (i + 0.5), 0]} size={[side, step, radius(i) * 2]} color={color} />)}</React.Fragment>;
        }
        return (
          <mesh key={i} position={[0, step * (i + 0.5), 0]}>
            <cylinderGeometry args={[radius(i + 1), radius(i), step, Math.max(20, sides), 1, open, open ? gap : 0, open ? Math.PI * 2 - gap * 2 : Math.PI * 2]} />
            <Mat color={color} />
          </mesh>
        );
      })}
      {/* Seteiras acima da porta. */}
      {[3, 5, 7].map((i) => (
        <group key={i} position={[0, step * (i + 0.5), radius(i) + 0.01]}>
          <Block at={[0, 0, -0.02]} size={[0.3, 0.6, 0.06]} color="#8C8794" />
          <Block at={[0, 0, 0.02]} size={[0.16, 0.44, 0.04]} color="#FFD27A" solid />
        </group>
      ))}
      <Block at={[0, height + 0.09, 0]} size={[rail * 2.1, 0.18, rail * 2.1]} color="#33363F" />
      {[-1, 1].flatMap((x) => [-1, 0, 1].map((z) => <Block key={`${x}${z}`} at={[x * rail, height + 0.4, z * rail]} size={[0.08, 0.44, 0.08]} color="#33363F" />))}
      <Block at={[0, height + 0.6, rail]} size={[rail * 2, 0.07, 0.07]} color="#33363F" />
      {/* Fuste da lanterna, entre a galeria e o vidro. */}
      <Block at={[0, (height + lantern) / 2, 0]} size={[top * 0.9, lantern - height, top * 0.9]} color="#EDE8DE" />
    </group>
  );
};

/** Altura do centro da lanterna sobre a base do farol. */
const LANTERN = LIGHTHOUSE_TOWER.lantern;
const BEAM = 13;

/** Cone aberto que some ao longo do comprimento: somado ao fundo, preto é transparente. */
const fading = (spread: number) => {
  const g = new THREE.CylinderGeometry(spread, spread * 0.1, BEAM, 20, 8, true);
  const spot = g.attributes.position;
  const colors = new Float32Array(spot.count * 3);
  for (let i = 0; i < spot.count; i += 1) colors.fill(Math.max(0, 0.5 - spot.getY(i) / BEAM) ** 1.5, i * 3, i * 3 + 3);
  g.setAttribute('color', new THREE.BufferAttribute(colors, 3));
  return g;
};
/** `[geometria, força]`, do halo largo ao miolo. */
const CONES = ([[1.7, 0.16], [0.95, 0.2], [0.42, 0.34]] as const).map(([spread, opacity]) => [fading(spread), opacity] as const);

/** Lanterna acesa e o facho em volume que varre o mar, girando com o tempo. */
const Beacon: React.FC<{ sec: number; base: V3; build: Build }> = ({ sec, base, build }) => {
  const { paint, blocky, sides } = build;
  const turn = sec * 0.8 + 0.5;
  const cap = blocky ? 4 : Math.max(8, sides);
  return (
    <group position={base}>
      <group position={[0, LANTERN, 0]} scale={1.5}>
        <Block at={[0, 0, 0]} size={[0.7, 0.62, 0.7]} color={paint.accent} solid />
        {[-1, 1].flatMap((x) => [-1, 1].map((z) => <Block key={`${x}${z}`} at={[x * 0.37, 0, z * 0.37]} size={[0.08, 0.66, 0.08]} color="#33363F" />))}
        <mesh position={[0, 0.58, 0]} rotation={[0, Math.PI / 4, 0]}><coneGeometry args={[0.72, 0.52, cap]} /><Mat color="#8E2F2A" /></mesh>
        <Halo at={[0, 0, 0.55]} size={3.4} color={paint.accent} opacity={0.62} />
        <group scale={1 / 1.5} rotation={[0, turn, 0]}>
          {[0, Math.PI].map((side) => (
            <group key={side} rotation={[0, side, 0]}>
              <group rotation={[0, 0, -0.13]}>
                {CONES.map(([cone, opacity]) => (
                  <mesh key={opacity} geometry={cone} position={[BEAM / 2, 0, 0]} rotation={[0, 0, -Math.PI / 2]}>
                    <meshBasicMaterial vertexColors color={paint.accent} transparent opacity={opacity} side={THREE.DoubleSide} depthWrite={false} blending={THREE.AdditiveBlending} fog={false} toneMapped={false} />
                  </mesh>
                ))}
              </group>
            </group>
          ))}
        </group>
      </group>
      {/* Mancha de luz que o facho arrasta sobre a água. */}
      {[0, Math.PI].map((side) => (
        <mesh key={side} position={[Math.cos(turn + side) * 9.5, 0.14, -Math.sin(turn + side) * 9.5]} rotation={[-Math.PI / 2, 0, 0]}>
          <circleGeometry args={[1.5, 20]} />
          <Mat solid additive color={paint.accent} opacity={0.2} />
        </mesh>
      ))}
    </group>
  );
};

interface Tree {
  x: number;
  y: number;
  z: number;
  h: number;
}

/** Pinheiros em camadas; em blocos, tronco e copa empilhados. */
const Pines: React.FC<{ trees: Tree[]; build: Build }> = ({ trees, build }) => {
  const { blocky, sides } = build;
  const texelled = useLook().finish === 'texel';
  const trunks: Spot[] = trees.map((t) => ({ p: [t.x, t.y + t.h * 0.2, t.z], s: [t.h * 0.085, t.h * 0.4, t.h * 0.085] }));
  const layers = (k: number, width: number): Spot[] => trees.map((t) => ({
    p: [t.x, t.y + t.h * (0.34 + k * 0.22), t.z], s: [t.h * width, t.h * (blocky ? 0.2 : 0.34), t.h * width], turn: blocky ? 0 : t.x + k,
  }));
  return (
    <group>
      <Many spots={trunks}><boxGeometry args={[1, 1, 1]} /><Mat map={texelled ? texel('log') : null} color={texelled ? '#FFFFFF' : '#5B3A24'} /></Many>
      {[0.46, 0.35, 0.23].map((width, k) => (
        <Many key={width} spots={layers(k, width)}>
          {blocky ? <boxGeometry args={[1, 1, 1]} /> : <coneGeometry args={[0.55, 1, Math.min(9, sides)]} />}
          <Mat map={texelled ? texel('leaves') : null} color={texelled ? '#C4DCCB' : ['#1F4A36', '#27583F', '#2F6648'][k]} />
        </Many>
      ))}
      {blocky ? <Many spots={layers(3, 0.11)}><boxGeometry args={[1, 1, 1]} /><Mat map={texelled ? texel('leaves') : null} color={texelled ? '#C4DCCB' : '#2F6648'} /></Many> : null}
    </group>
  );
};

const PIECE_HEIGHTS: Record<string, number> = {
  lighthouse: 3.4, pine_tree: 2.8, rock: 0.55, boat: 0.8, dock: 0.4, cactus: 1.7, hospital_bed: 0.95, bench: 0.75, barrel: 0.8, crate: 0.65,
};

/** Desenho por código de uma peça, com a base em y = 0. */
const Shape: React.FC<{ kind: string; h: number; sec: number; build: Build }> = ({ kind, h, sec, build }) => {
  const { paint, blocky, sides } = build;
  if (kind === 'rock') return <Rocks blocky={blocky} color={mix(paint.ground, '#8A8894', 0.35)} spots={[{ p: [0, h * 0.34, 0], s: [h * 1.7, h, h * 1.3] }, { p: [h * 0.9, h * 0.16, h * 0.2], s: [h * 0.8, h * 0.55, h * 0.7] }]} />;
  if (kind === 'pine_tree') return <Pines build={build} trees={[{ x: 0, y: 0, z: 0, h }]} />;
  if (kind === 'boat') return <Boat3D w={h * 2.6} h={h * 0.72} d={h * 1.05} />;
  if (kind === 'lighthouse') return <group scale={h / (LANTERN + 1)}><Tower build={build} /></group>;
  if (kind === 'hospital_bed') return <ProceduralProp3D kind="bed" shape={{ w: h * 1.9, h, d: h * 1.2, z: 0 }} sec={sec} />;
  if (kind === 'barrel') return (
    <group>
      <mesh position={[0, h / 2, 0]}><cylinderGeometry args={[h * 0.32, h * 0.32, h, blocky ? 4 : sides]} /><Mat color="#8A5A34" /></mesh>
      {[0.2, 0.8].map((y) => <mesh key={y} position={[0, h * y, 0]}><cylinderGeometry args={[h * 0.34, h * 0.34, h * 0.08, blocky ? 4 : sides]} /><Mat color="#4A505C" /></mesh>)}
    </group>
  );
  if (kind === 'cactus') return (
    <group>
      <Block at={[0, h / 2, 0]} size={[h * 0.17, h, h * 0.17]} color="#3F7A45" />
      {[[-1, 0.42], [1, 0.58]].map(([s, y]) => (
        <group key={s}>
          <Block at={[s * h * 0.16, h * y, 0]} size={[h * 0.2, h * 0.11, h * 0.11]} color="#3F7A45" />
          <Block at={[s * h * 0.25, h * (y + 0.14), 0]} size={[h * 0.11, h * 0.34, h * 0.11]} color="#4A8A50" />
        </group>
      ))}
    </group>
  );
  if (kind === 'bench') return (
    <group>
      {[-1, 1].map((s) => <Block key={s} at={[s * h * 0.8, h * 0.28, 0]} size={[0.09, h * 0.56, h * 0.6]} color="#33363F" />)}
      <Block at={[0, h * 0.58, 0]} size={[h * 1.9, 0.08, h * 0.64]} color="#A8713E" />
      <Block at={[0, h * 0.92, -h * 0.3]} size={[h * 1.9, h * 0.26, 0.07]} color="#A8713E" />
    </group>
  );
  if (kind === 'dock') return (
    <group>
      <Block at={[0, h, 0]} size={[h * 6, h * 0.3, h * 3]} color="#8A5F3C" />
      {[-1, 1].map((s) => <Block key={s} at={[s * h * 2.6, h * 0.45, 0]} size={[h * 0.4, h * 1.4, h * 0.4]} color="#5B3A24" />)}
    </group>
  );
  return <ProceduralProp3D kind="crate" shape={{ w: h, h, d: h, z: 0 }} sec={sec} />;
};

const SEA_BIOMES: SetBiome[] = ['coast_lighthouse', 'ocean_boat'];

/** Peça do roteiro: modelo do acervo quando há um, desenho por código quando não (e sempre no mundo de blocos). */
const Piece: React.FC<{ piece: StageSetPiece; model: PropModel | null | undefined; sec: number; build: Build; biome: SetBiome; edge: number }> = ({ piece, model, sec, build, biome, edge }) => {
  const h = (PIECE_HEIGHTS[piece.kind] || 0.8) * (piece.scale || 1);
  const afloat = SEA_BIOMES.includes(biome) && piece.z < edge;
  const boat = piece.kind === 'boat';
  const bob = afloat && boat ? swell(piece.x, piece.z, sec) * 0.7 : 0;
  return (
    <group position={[piece.x, (piece.y ?? (afloat ? SEA_Y : 0)) + bob, piece.z]} rotation={[0, piece.rot_y || 0, afloat && boat ? Math.sin(sec * 1.3 + piece.x) * 0.06 : 0]}>
      {model && !build.blocky
        ? <mesh geometry={model.geometry} scale={h}><Mat vertexColors side={THREE.DoubleSide} /></mesh>
        : <Shape kind={piece.kind} h={h} sec={sec} build={build} />}
    </group>
  );
};

interface Scene {
  sec: number;
  build: Build;
  /** O roteiro traz a própria porta. */
  door?: boolean;
}

/** Borda de trás da ilha e do cais: dali em diante é mar. */
const EDGE = -3.6;
/** Base da torre, sobre o promontório ligado à ilha: a porta (`LIGHTHOUSE_DOOR`) fica encaixada na alvenaria. */
const LIGHTHOUSE: V3 = [LIGHTHOUSE_DOOR.x, 0, LIGHTHOUSE_DOOR.z - 0.1 - LIGHTHOUSE_TOWER.radius];
/** Laterais e ponta do promontório. */
const CAPE = { left: -1.5, right: 3.3, tip: -9.2 };

/** Coisinhas espalhadas pelo chão, fora do caminho dos atores. */
const tufts = (seed: number, size: number): Spot[] => Array.from({ length: 26 }, (_, i) => {
  const z = i % 3 ? -1.6 - hash(i, seed) * 1.7 : 1.4 + hash(i, seed) * 2.6;
  const x = (hash(i, seed + 1) - 0.5) * 9;
  const s = size * (0.5 + hash(i, seed + 2));
  return { p: [z > 0 && Math.abs(x) < 1.2 ? x + (x < 0 ? -1.4 : 1.4) : x, s * 0.25, z], s: [s * 1.3, s * 0.8, s], turn: hash(i, seed + 3) * 3 };
});

/** Portal de pedra em arco que encaixa a porta na base da torre. Sem porta no roteiro, a folha fica fechada. */
const Entrance: React.FC<{ sec: number; closed: boolean; blocky: boolean }> = ({ sec, closed, blocky }) => {
  const { x, z } = LIGHTHOUSE_DOOR;
  const stone = '#B4AEB0';
  return (
    <group position={[x, 0, z]}>
      {[-1, 1].map((s) => <Block key={s} at={[s * 0.65, 1.12, -0.2]} size={[0.2, 2.24, 0.5]} color={stone} tex="stone" />)}
      <Block at={[0, 2.32, -0.2]} size={[1.5, 0.18, 0.52]} color={stone} tex="stone" />
      {blocky
        ? [[1.2, 2.5], [0.76, 2.68]].map(([w, y]) => <Block key={y} at={[0, y, -0.24]} size={[w, 0.18, 0.46]} color={stone} tex="stone" />)
        : <mesh position={[0, 2.38, -0.04]}><torusGeometry args={[0.66, 0.09, 6, 20, Math.PI]} /><Mat color={stone} /></mesh>}
      <Block at={[0, 0.04, 0.22]} size={[1.5, 0.08, 0.5]} color="#6E6A76" tex="cobble" />
      {closed ? <ProceduralProp3D kind="door" shape={{ w: 1.1, h: 2.2, d: 0.2, z: 0 }} sec={sec} /> : null}
      <Halo at={[0.92, 2.05, 0.22]} size={1.1} color="#FFC873" opacity={0.55} />
      <Block at={[0.92, 2.05, 0]} size={[0.14, 0.2, 0.12]} color="#FFD27A" solid />
    </group>
  );
};

const Coast: React.FC<Scene> = ({ sec, build, door }) => {
  const { paint, blocky } = build;
  const rocky = mix(paint.ground, '#3A3850', 0.3);
  // Beira da ilha, aberta onde o promontório sai, e as pedras que contornam os lados dele.
  const shore: Spot[] = Array.from({ length: 30 }, (_, i) => {
    const x = (i - 15) * 0.72 + hash(i, 1) * 0.4;
    const s = 0.34 + hash(i, 2) * (Math.abs(x) < 1.6 ? 0.18 : 0.8);
    return { p: [x, -0.1, EDGE + 0.2 + hash(i, 3) * 0.6] as V3, s: [s * 1.3, s, s] as V3, turn: hash(i, 4) * 3 };
  }).filter((r) => r.p[0] < CAPE.left - 0.4 || r.p[0] > CAPE.right + 0.4);
  const flanks: Spot[] = Array.from({ length: 24 }, (_, i) => {
    const s = 0.55 + hash(i, 5) * 0.6;
    const along = (Math.floor(i / 2) + 0.5) / 12;
    const tip = i > 17;
    const x = tip ? CAPE.left + ((i - 18) / 5) * (CAPE.right - CAPE.left) : (i % 2 ? CAPE.right : CAPE.left) + (hash(i, 6) - 0.5) * 0.3;
    return { p: [x, -0.3, tip ? CAPE.tip : EDGE + along * (CAPE.tip - EDGE) * (18 / 12)] as V3, s: [s * 1.2, s, s] as V3, turn: hash(i, 7) * 3 };
  });
  // Calçada de pedra do ponto de partida até a soleira.
  const path: Spot[] = Array.from({ length: 34 }, (_, i) => {
    const k = Math.floor(i / 2) / 16;
    return {
      p: [LIGHTHOUSE_DOOR.x * k + (i % 2 ? 0.24 : -0.24) + (hash(i, 8) - 0.5) * 0.1, 0.012, (LIGHTHOUSE_DOOR.z + 0.4) * k + (hash(i, 9) - 0.5) * 0.12] as V3,
      s: [0.4, 0.035, 0.3] as V3, turn: (hash(i, 10) - 0.5) * 0.5,
    };
  });
  const long = EDGE - CAPE.tip;
  return (
    <group>
      {/* A lente recua longe para caber a torre: a ilha continua por baixo dela. */}
      <Ground build={build} back={EDGE} front={19} top="stone" under="cobble" ragged />
      {/* Seixos e tufos de capim: a ilha não é uma laje lisa. */}
      <Rocks spots={tufts(61, 0.16)} color={rocky} blocky={blocky} tex="cobble" />
      <Rocks spots={tufts(71, 0.11)} color="#4F7A52" blocky={blocky} tex="leaves" />
      <Rocks spots={shore} color={rocky} blocky={blocky} tex="cobble" />
      <Sea sec={sec} near={EDGE} build={build} />
      <Block at={[(CAPE.left + CAPE.right) / 2, -0.55, EDGE - long / 2]} size={[CAPE.right - CAPE.left, 1.096, long + 0.4]} color={paint.ground} tex="stone" />
      <Rocks spots={flanks} color={rocky} blocky={blocky} />
      <Many spots={path}><boxGeometry args={[1, 1, 1]} /><Mat color={mix(paint.ground, '#D8CDB4', 0.55)} /></Many>
      <group position={LIGHTHOUSE}><Tower build={build} doorway={door} /></group>
      <Entrance sec={sec} closed={!door} blocky={blocky} />
      <Beacon sec={sec} base={LIGHTHOUSE} build={build} />
    </group>
  );
};

const forestRise: Height = (x, z) => Math.max(0, -z - 7) * 0.09 + hash(Math.floor(x / 3), Math.floor(z / 3)) * Math.min(1.6, Math.max(0, -z - 6) * 0.2);

const Forest: React.FC<Scene> = ({ sec, build }) => {
  const { paint, blocky } = build;
  const trees = useMemo<Tree[]>(() => Array.from({ length: 60 }, (_, i) => {
    const row = i % 5;
    const z = -5.2 - row * 4.4 - hash(i, 1) * 3;
    let x = (hash(i, 2) - 0.5) * (12 + row * 7);
    // Clareira atrás dos atores: as árvores da frente abrem passagem.
    if (row === 0 && Math.abs(x) < 1.9) x += x < 0 ? -1.9 : 1.9;
    return { x, y: forestRise(x, z) - 0.15, z, h: 2.6 + hash(i, 3) * 2.4 };
  }).sort((a, b) => b.z - a.z), []);
  return (
    <group>
      <Ground build={build} back={-34} height={forestRise} top="grass_top" under="dirt" />
      <Pines trees={trees} build={build} />
      <Rocks blocky={blocky} color="#5C6258" spots={Array.from({ length: 12 }, (_, i) => ({ p: [(hash(i, 8) - 0.5) * 9, 0.08, -2.8 - hash(i, 9) * 5] as V3, s: [0.3, 0.2, 0.28] as V3 }))} />
      {[0, 1, 2].map((i) => <Halo key={i} at={[Math.sin(sec * 0.12 + i * 1.7) * 2.5 + (i - 1) * 2.8, 0.45 + i * 0.25, -5.5 - i * 4]} size={[7, 0.9, 1]} color="#9FB8E0" opacity={0.24} />)}
      {[[-2.6, -9], [2.4, -12]].map(([x, z], i) => (
        <mesh key={x} position={[x, 4.2, z]} rotation={[0, 0, 0.38]}>
          <cylinderGeometry args={[0.15, 0.85, 10, 12, 1, true]} />
          <Mat solid additive color={paint.accent} opacity={0.11 + 0.02 * Math.sin(sec * 0.7 + i * 2)} />
        </mesh>
      ))}
    </group>
  );
};

const DECK = -3.2;

const Harbor: React.FC<Scene> = ({ sec, build }) => {
  const { paint } = build;
  const lights: Spot[] = Array.from({ length: 28 }, (_, i) => ({
    p: [(hash(i, 31) - 0.5) * 36, 0.1 + hash(i, 32) * 0.55, -41 - hash(i, 33) * 4],
    s: [0.16, hash(i, 34) * 0.12 + 0.08 + Math.max(0, Math.sin(sec * 2 + i)) * 0.05, 0.1],
  }));
  return (
    <group>
      <Sea sec={sec} near={DECK} build={build} />
      {/* Cais de tábuas: os atores ficam secos. */}
      {Array.from({ length: 14 }, (_, i) => <Block key={i} at={[(i - 6.5) * 0.8, -0.12, (DECK + 6) / 2]} size={[0.76, 0.24, 6 - DECK]} color={i % 2 ? paint.ground : mix(paint.ground, '#3A2618', 0.22)} />)}
      {[-4.6, -2.7, -1.0, 1.2, 2.9, 4.7].map((x) => (
        <group key={x} position={[x, 0, DECK]}>
          <Block at={[0, 0.05, 0]} size={[0.2, 1.1, 0.2]} color="#4A2F1C" />
          <Block at={[0, 0.63, 0]} size={[0.25, 0.08, 0.25]} color="#C9B08A" />
        </group>
      ))}
      {[[-1.55, -6.2, 1.25], [2.3, -10.5, 1.6]].map(([x, z, k]) => (
        <group key={x} position={[x, SEA_Y + swell(x, z, sec) * 0.8, z]} rotation={[0, x < 0 ? 0.35 : -0.6, Math.sin(sec * 1.1 + x) * 0.07]}>
          <Boat3D w={2 * k} h={0.72 * k} d={0.95 * k} />
          <Halo at={[-0.1 * k, 1.35 * k, 0.1]} size={0.9} color={paint.accent} opacity={0.6} />
        </group>
      ))}
      <Many spots={lights}><boxGeometry args={[1, 1, 1]} /><Mat solid color={paint.accent} fog={false} /></Many>
    </group>
  );
};

const peaksRise: Height = (x, z) => Math.max(0, -z - 9) * 0.05 + hash(Math.floor(x / 2), Math.floor(z / 2)) * Math.min(1.2, Math.max(0, -z - 4) * 0.12);

const Mountains: React.FC<Scene> = ({ build }) => {
  const { paint, blocky, sides } = build;
  const peaks = [[-9, -34, 8], [-2.5, -42, 11], [4.5, -32, 7], [11, -40, 9], [-16, -30, 6], [1.5, -24, 3.6]];
  return (
    <group>
      <Ground build={build} back={-30} height={peaksRise} top="grass_top" />
      {peaks.map(([x, z, h]) => (blocky ? (
        <group key={x} position={[x, 0, z]}>
          {Array.from({ length: 7 }, (_, i) => <Block key={i} at={[0, (h / 7) * (i + 0.5), 0]} size={[h * 1.5 * (1 - i / 7.6), h / 7, h * 0.9 * (1 - i / 7.6)]} color={i > 4 ? '#E8F0FA' : mix('#5A6472', paint.fog, 0.15 + i * 0.03)} />)}
        </group>
      ) : (
        <group key={x} position={[x, 0, z]} rotation={[0, x, 0]}>
          <mesh position={[0, h / 2, 0]}><coneGeometry args={[h * 0.8, h, Math.min(7, sides)]} /><Mat color="#5A6472" /></mesh>
          <mesh position={[0, h * 0.82, 0]}><coneGeometry args={[h * 0.3, h * 0.37, Math.min(7, sides)]} /><Mat color="#E8F0FA" /></mesh>
        </group>
      )))}
      <Pines build={build} trees={Array.from({ length: 16 }, (_, i) => {
        const x = (i % 2 ? 1 : -1) * (2.6 + hash(i, 1) * 8);
        const z = -6 - hash(i, 2) * 14;
        return { x, y: peaksRise(x, z) - 0.1, z, h: 1.6 + hash(i, 3) * 1.6 };
      })} />
      {[0, 1, 2].map((i) => <Halo key={i} at={[(i - 1) * 7, 3 + i * 0.4, -28]} size={[12, 2, 1]} color="#B9C8E8" opacity={0.18} />)}
    </group>
  );
};

const dunes: Height = (x, z) => Math.max(0, Math.sin(x * 0.32 + z * 0.21) + Math.sin(z * 0.36 - x * 0.12)) * Math.min(1.5, Math.max(0, -z - 3) * 0.16);

const Desert: React.FC<Scene> = ({ build }) => (
  <group>
    <Ground build={build} back={-40} height={dunes} top="path" under="path" />
    <Rocks blocky={build.blocky} color="#9A6B42" spots={[[-7, -22, 3.5], [8, -28, 5], [-12, -34, 6]].map(([x, z, s]) => ({ p: [x, s * 0.3, z] as V3, s: [s * 1.6, s, s] as V3 }))} />
  </group>
);

const Cave: React.FC<Scene> = ({ sec, build }) => {
  const { paint, blocky } = build;
  const walls: Spot[] = Array.from({ length: 110 }, (_, i) => {
    const s = 1.1 + hash(i, 41) * 1.4;
    const x = (hash(i, 42) - 0.5) * 16;
    const y = hash(i, 43) * 6.5;
    // A boca da caverna fica livre no meio do paredão.
    const mouth = Math.abs(x - 0.9) < 1.5 && y < 3.2;
    const side = i % 3 === 0;
    return {
      p: side ? [(i % 2 ? 1 : -1) * (4.2 + hash(i, 44)), y, -1 - hash(i, 45) * 7] : [mouth ? x + (x < 0.9 ? -2 : 2) : x, y, -8 - hash(i, 46)],
      s: [s, s, s], turn: hash(i, 47) * 3,
    };
  });
  const spikes = Array.from({ length: 16 }, (_, i) => ({ x: (hash(i, 51) - 0.5) * 8, z: -3 - hash(i, 52) * 4, h: 0.6 + hash(i, 53) * 1.5 }));
  return (
    <group>
      <Ground build={build} back={-14} top="stone" under="cobble" />
      <Rocks spots={walls} color="#4A403A" blocky={blocky} tex="cobble" />
      {spikes.map((s, i) => (
        <mesh key={i} position={[s.x, 5.6 - s.h / 2, s.z]} rotation={[Math.PI, 0, 0]}><coneGeometry args={[s.h * 0.2, s.h, blocky ? 4 : 7]} /><Mat color="#5E524A" /></mesh>
      ))}
      <mesh position={[0.9, 1.6, -11]}><circleGeometry args={[2.4, blocky ? 4 : 24]} /><Mat solid color="#4F6F92" fog={false} /></mesh>
      <Halo at={[0.9, 1.7, -7.6]} size={5.5} color="#7FA8CC" opacity={0.3 + 0.04 * Math.sin(sec * 1.3)} />
      <Halo at={[-2.6, 0.5, -3.4]} size={1.8 + 0.15 * Math.sin(sec * 9)} color={paint.accent} opacity={0.55} />
    </group>
  );
};

const Hospital: React.FC<Scene> = ({ sec, build }) => {
  const { paint } = build;
  return (
    <group>
      {Array.from({ length: 112 }, (_, i) => {
        const [c, r] = [i % 14, Math.floor(i / 14)];
        return <Block key={i} at={[c - 6.5, -0.06, r - 3.6]} size={[0.98, 0.12, 0.98]} color={(c + r) % 2 ? paint.ground : mix(paint.ground, '#FFFFFF', 0.3)} />;
      })}
      <Block at={[0, 3, -4.4]} size={[16, 6, 0.2]} color="#C9D9DC" />
      <Block at={[0, 0.55, -4.26]} size={[16, 1.1, 0.08]} color="#7FA6A8" />
      <Block at={[0, 1.16, -4.24]} size={[16, 0.1, 0.1]} color="#EAF4F5" />
      {[-3.6, 0, 3.6].map((x) => (
        <group key={x} position={[x, 0, -4.2]}>
          <Block at={[0, 1.2, 0]} size={[1.25, 2.4, 0.08]} color="#5E7F8C" />
          <Block at={[0, 1.75, 0.06]} size={[0.5, 0.5, 0.04]} color="#BFE6F5" />
          <Block at={[0.44, 1.1, 0.08]} size={[0.1, 0.1, 0.08]} color="#E9C24A" />
          <Block at={[0, 2.62, 0.05]} size={[0.5, 0.18, 0.05]} color="#3FA36B" solid />
        </group>
      ))}
      <Block at={[1.8, 2.05, -4.2]} size={[0.14, 0.5, 0.05]} color="#C8302A" solid />
      <Block at={[1.8, 2.05, -4.19]} size={[0.5, 0.14, 0.05]} color="#C8302A" solid />
      {[-2.6, 0.4, 3.4].map((x, i) => (
        <group key={x} position={[x, 3.9, -3.4]}>
          <Block at={[0, 0, 0]} size={[1.3, 0.1, 0.5]} color={i === 2 && hash(Math.floor(sec * 9), 3) > 0.88 ? '#8FA6AC' : paint.accent} solid />
          <Halo at={[0, -0.1, 0.3]} size={[2.4, 0.9, 1]} color={paint.accent} opacity={0.35} />
        </group>
      ))}
      {/* Suporte de soro ao lado do leito. */}
      <group position={[-0.95, 0, -3.3]}>
        <Block at={[0, 0.9, 0]} size={[0.05, 1.8, 0.05]} color="#C9D0D8" />
        <Block at={[0, 1.82, 0]} size={[0.36, 0.04, 0.04]} color="#C9D0D8" />
        <Block at={[0.14, 1.62, 0]} size={[0.16, 0.28, 0.08]} color="#BFE6F5" />
      </group>
    </group>
  );
};

const Station: React.FC<Scene> = ({ build }) => {
  const { paint } = build;
  return (
    <group>
      <Ground build={build} back={-3.4} top="concrete" />
      <Block at={[0, 0.005, -3.15]} size={[30, 0.02, 0.22]} color="#E9C24A" />
      <Block at={[0, -0.8, -20]} size={[60, 0.4, 34]} color="#2B2826" />
      {Array.from({ length: 26 }, (_, i) => <Block key={i} at={[(i - 13) * 0.9, -0.55, -6.2]} size={[0.28, 0.12, 2.1]} color="#4A2F1C" />)}
      {[-5.5, -6.9].map((z) => <Block key={z} at={[0, -0.44, z]} size={[30, 0.1, 0.12]} color="#8B95A3" />)}
      {[-6.2, 0.2, 6.6].map((x) => (
        <group key={x} position={[x, -0.4, -6.2]}>
          <Block at={[0, 1.55, 0]} size={[6.1, 2.2, 1.7]} color="#3E5C6E" />
          <Block at={[0, 2.78, 0]} size={[5.8, 0.28, 1.5]} color="#2B3A46" />
          <Block at={[0, 0.78, 0.87]} size={[6.1, 0.18, 0.05]} color="#C8403A" />
          {[-2.1, -0.7, 0.7, 2.1].map((w) => <Block key={w} at={[w, 1.85, 0.87]} size={[0.95, 0.75, 0.05]} color={hash(Math.round(x + w * 3), 6) > 0.3 ? paint.accent : '#2A3948'} solid />)}
          {[-2.2, -1.5, 1.5, 2.2].map((w) => <mesh key={w} position={[w, 0.32, 0.75]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[0.32, 0.32, 0.16, 10]} /><Mat color="#15171C" /></mesh>)}
        </group>
      ))}
      {[-2.7, 2.7].map((x) => (
        <group key={x} position={[x, 0, -3]}>
          <Block at={[0, 1.6, 0]} size={[0.12, 3.2, 0.12]} color="#33363F" />
          <Block at={[0, 3.25, 0.1]} size={[0.42, 0.26, 0.42]} color={paint.accent} solid />
          <Halo at={[0, 3.2, 0.4]} size={2.2} color={paint.accent} opacity={0.45} />
        </group>
      ))}
    </group>
  );
};

const SCENES: Record<SetBiome, React.FC<Scene>> = {
  coast_lighthouse: Coast, forest: Forest, ocean_boat: Harbor, mountain: Mountains, desert: Desert, cave: Cave, hospital: Hospital, train: Station,
};
const ENCLOSED: SetBiome[] = ['cave', 'hospital'];

export const CustomSet3D: React.FC<{ set: StageSet3D; sec: number; screenX: number; models: Map<string, PropModel | null>; door?: boolean; view?: PlaceView }> = ({ set, sec, screenX, models, door, view }) => {
  const build = useBuild(set);
  const anchors = set.shell && view ? <Anchors3D set={set} view={view} models={models} /> : null;
  // Casca interior sem bioma: sala, casco ou salão, montada pelos dados.
  if (set.shell && !set.biome && view) {
    return <group position={[screenX, 0, 0]}><Shell3D set={set} view={view} sec={sec} />{anchors}</group>;
  }
  const biome = biomeOf(set);
  const Biome = SCENES[biome];
  const edge = biome === 'ocean_boat' ? DECK : EDGE;
  return (
    <group position={[screenX, 0, 0]}>
      {ENCLOSED.includes(biome) ? null : (
        <>
          <SkyDome top={build.paint.skyTop} bottom={build.paint.skyBottom} />
          <Heavens time={timeOf(set)} sec={sec} blocky={build.blocky} />
        </>
      )}
      <Biome sec={sec} build={build} door={door} />
      {(set.pieces || []).map((piece) => <Piece key={piece.id} piece={piece} model={piece.glb ? models.get(piece.glb) : null} sec={sec} build={build} biome={biome} edge={edge} />)}
      {anchors}
    </group>
  );
};
