import React, { useMemo } from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  Loop,
  OffthreadVideo,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { ThreeCanvas } from '@remotion/three';
import { useThree } from '@react-three/fiber';
import * as THREE from 'three';
import { ScreenShaderOverlay, getPosterizedFrame } from '../shaders/ScreenShaderOverlay';
import { ThreePostShaderPass } from '../shaders/ThreePostShaderPass';
import { GlbModel3D } from '../components/GlbModel3D';
import {
  MoodleCircleBadge,
  normalizeMoodle,
  type CanonicalMoodle,
} from '../components/PzMoodles';
import {
  AdaptiveText,
  ChapterBanner,
  KineticCaptionBar,
  resolveSceneMood,
} from '../components/SceneKit';
import type { ChartItem, SceneItem, VideoProps } from '../types';

type DemoMode = 'sprint_danger' | 'walk_safe' | 'chart' | 'alert_combat';

function resolveDemoMode(
  scene: SceneItem | undefined,
  moodles: CanonicalMoodle[],
  chartData: ChartItem[]
): DemoMode {
  if (chartData.length > 0 || scene?.visual_type === 'chart') return 'chart';
  const combined = `${scene?.headline || ''} ${scene?.narration || ''}`
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');
  if (
    scene?.visual_type === 'alert' ||
    moodles.includes('bleeding') ||
    moodles.includes('infected') ||
    combined.includes('dano') ||
    combined.includes('morte') ||
    combined.includes('combate')
  ) {
    return 'alert_combat';
  }
  if (
    (combined.includes('andar') || combined.includes('caminh') || combined.includes('calma') || combined.includes('emergencia')) &&
    !moodles.includes('panic') &&
    !moodles.includes('exhausted')
  ) {
    return 'walk_safe';
  }
  if (moodles.includes('panic') || moodles.includes('exhausted') || combined.includes('shift') || combined.includes('corr')) {
    return 'sprint_danger';
  }
  return 'walk_safe';
}

function getSceneTargetTelemetry(scene: SceneItem | undefined): {
  stamina: number;
  noise: number;
  damage: number;
  mode: DemoMode;
} {
  const moodles = (scene?.moodles || [])
    .map(normalizeMoodle)
    .filter((m): m is CanonicalMoodle => m !== null);
  const chartData = Array.isArray(scene?.chart_data) ? scene.chart_data : [];
  const mode = resolveDemoMode(scene, moodles, chartData);
  const isDanger = mode === 'sprint_danger' || mode === 'alert_combat';
  const stamina = moodles.includes('exhausted') ? 18 : isDanger ? 42 : 92;
  const noise = isDanger ? 82 : mode === 'chart' ? 35 : 18;
  const damage = mode === 'alert_combat' ? 12 : moodles.includes('exhausted') ? 50 : 100;
  return { stamina, noise, damage, mode };
}

function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.max(0, Math.min(1, (x - edge0) / Math.max(0.0001, edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

/** Obstáculos fixos da cena para evitar atravessamento de personagens */
const SCENE_OBSTACLES = [
  { x: 4.0, z: -1.35, r: 2.35 },  // Carro abandonado
  { x: -3.8, z: 3.6, r: 1.6 },    // Caixas de suprimentos
];

function repelFromObstacles(x: number, z: number, pad = 0.2): { x: number; z: number } {
  let rx = x;
  let rz = z;
  for (const ob of SCENE_OBSTACLES) {
    const dx = rx - ob.x;
    const dz = rz - ob.z;
    const dist = Math.hypot(dx, dz) || 0.001;
    const minR = ob.r + pad;
    if (dist < minR) {
      const push = minR - dist;
      rx += (dx / dist) * push;
      rz += (dz / dist) * push;
    }
  }
  return { x: rx, z: rz };
}

interface ActorState {
  survX: number;
  survZ: number;
  survFacing: number;
  stridePhase: number;
  isDanger: boolean;
  zombies: Array<{ x: number; z: number; angle: number; alerted: boolean }>;
}

/** Calcula trajetória contínua global sem teleporte entre cenas e sem colisões */
function computeContinuousActors(
  frame: number,
  fps: number,
  safeScenes: SceneItem[],
  activeSceneIdx: number
): ActorState {
  const tSec = frame / Math.max(1, fps);
  const currentMeta = getSceneTargetTelemetry(safeScenes[activeSceneIdx]);
  const isDanger = currentMeta.mode === 'sprint_danger' || currentMeta.mode === 'alert_combat';

  // Velocidade varia suavemente conforme o estado da cena atual (sem reiniciar posição)
  const rawSurvX = Math.sin(tSec * 0.42) * 2.1 - 0.45;
  const rawSurvZ = Math.sin(tSec * 0.84) * 1.15 + 0.35;
  const nextSurvX = Math.sin((tSec + 0.08) * 0.42) * 2.1 - 0.45;
  const nextSurvZ = Math.sin((tSec + 0.08) * 0.84) * 1.15 + 0.35;

  const survSafe = repelFromObstacles(rawSurvX, rawSurvZ, 0.35);
  const survFacing = Math.atan2(nextSurvX - rawSurvX, nextSurvZ - rawSurvZ);

  // Fase de passo contínua (sem salto ao mudar de cena)
  const stridePhase = tSec * (isDanger ? 10.5 : 5.6);

  // Horda em corredores abertos (longe do carro [4.0, -1.35] e caixas [-3.8, 3.6])
  const baseZombies = [
    { bx: -6.2, bz: -0.9, spd: 0.92, offset: 0.0 },
    { bx: -5.4, bz: 1.25, spd: 0.82, offset: 1.4 },
    { bx: -4.8, bz: -1.6, spd: 0.76, offset: 2.7 },
    { bx: -7.1, bz: 0.3, spd: 0.88, offset: 4.1 },
    { bx: 0.6, bz: -6.2, spd: 0.7, offset: 5.0 },
  ];

  const chaseBase = isDanger ? 0.42 : currentMeta.mode === 'chart' ? 0.24 : 0.16;
  const wave = 0.06 * Math.sin(tSec * 0.55);

  const rawZombies = baseZombies.map((z) => {
    const pull = Math.max(0.08, Math.min(0.62, chaseBase + wave * z.spd));
    const tx = z.bx + (survSafe.x - z.bx) * pull + Math.sin(tSec * 0.7 + z.offset) * 0.28;
    const tz = z.bz + (survSafe.z - z.bz) * pull + Math.cos(tSec * 0.65 + z.offset) * 0.22;
    const safe = repelFromObstacles(tx, tz, 0.35);
    return { x: safe.x, z: safe.z, angle: 0, alerted: isDanger };
  });

  // Separação mínima entre zumbis para não empilhar
  for (let i = 0; i < rawZombies.length; i++) {
    for (let j = i + 1; j < rawZombies.length; j++) {
      const dx = rawZombies[j].x - rawZombies[i].x;
      const dz = rawZombies[j].z - rawZombies[i].z;
      const dist = Math.hypot(dx, dz) || 0.001;
      const minDist = 1.05;
      if (dist < minDist) {
        const shift = (minDist - dist) * 0.5;
        rawZombies[i].x -= (dx / dist) * shift;
        rawZombies[i].z -= (dz / dist) * shift;
        rawZombies[j].x += (dx / dist) * shift;
        rawZombies[j].z += (dz / dist) * shift;
      }
    }
  }

  const zombies = rawZombies.map((z) => {
    const clamped = repelFromObstacles(z.x, z.z, 0.35);
    return {
      x: clamped.x,
      z: clamped.z,
      angle: Math.atan2(survSafe.x - clamped.x, survSafe.z - clamped.z),
      alerted: z.alerted,
    };
  });

  return {
    survX: survSafe.x,
    survZ: survSafe.z,
    survFacing,
    stridePhase,
    isDanger,
    zombies,
  };
}

const IsometricCameraRig: React.FC<{
  frame: number;
  fps: number;
  trackX: number;
  trackZ: number;
  isVertical: boolean;
  cameraShake: number;
  isDanger: boolean;
}> = ({ frame, fps, trackX, trackZ, isVertical, cameraShake, isDanger }) => {
  const { camera } = useThree();
  const tSec = frame / Math.max(1, fps);

  // Movimento orbital e de zoom 100% contínuo (zero salto entre cortes de cena)
  const baseZoom = isVertical ? 55 : 68;
  const angle = Math.PI / 4 + Math.sin(tSec * 0.16) * 0.14;
  const radius = 17.5;
  const elevation = 13.8 + Math.cos(tSec * 0.22) * 0.65;
  const zoom = baseZoom + (isDanger ? 4.5 : 0) + Math.sin(tSec * 0.3) * 2.5;

  // Acompanha suavemente o sobrevivente sem perder a composição central
  const targetX = trackX * 0.38;
  const targetZ = trackZ * 0.28;

  const shakeX = cameraShake > 0 && isDanger ? Math.sin(frame * 1.4) * cameraShake * 0.2 : 0;
  const shakeY = cameraShake > 0 && isDanger ? Math.cos(frame * 1.8) * cameraShake * 0.15 : 0;

  camera.position.set(
    targetX + Math.cos(angle) * radius + shakeX,
    elevation + shakeY,
    targetZ + Math.sin(angle) * radius
  );
  if (camera instanceof THREE.OrthographicCamera) {
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
  }
  camera.lookAt(targetX, 1.0, targetZ);

  return null;
};

interface RainDrop {
  x: number;
  z: number;
  offset: number;
  speed: number;
  length: number;
}

const RainField: React.FC<{ frame: number }> = ({ frame }) => {
  const drops = useMemo<RainDrop[]>(() => {
    const items: RainDrop[] = [];
    for (let i = 0; i < 95; i++) {
      const s1 = Math.sin(i * 12.9898) * 43758.5453;
      const s2 = Math.sin(i * 78.233) * 24634.6345;
      const s3 = Math.sin(i * 39.425) * 19191.1234;
      const f1 = s1 - Math.floor(s1);
      const f2 = s2 - Math.floor(s2);
      const f3 = s3 - Math.floor(s3);
      items.push({
        x: (f1 - 0.5) * 22,
        z: (f2 - 0.5) * 22,
        offset: f3 * 14,
        speed: 0.3 + f3 * 0.22,
        length: 0.5 + f1 * 0.4,
      });
    }
    return items;
  }, []);

  return (
    <group>
      {drops.map((drop, idx) => {
        const y = 11.5 - ((frame * drop.speed + drop.offset) % 12.5);
        return (
          <mesh key={idx} position={[drop.x, y, drop.z]} rotation={[0, 0, -0.08]}>
            <boxGeometry args={[0.025, drop.length, 0.025]} />
            <meshBasicMaterial color="#93C5FD" transparent opacity={0.28} />
          </mesh>
        );
      })}
    </group>
  );
};

/** Personagem 3D estilizado (Sobrevivente com mochila + cone de lanterna) */
const SurvivorAgent3D: React.FC<{
  x: number;
  z: number;
  facingAngle: number;
  stridePhase: number;
  isSprinting: boolean;
  accentColor: string;
}> = ({ x, z, facingAngle, stridePhase, isSprinting, accentColor }) => {
  const legSwing = Math.sin(stridePhase) * (isSprinting ? 0.55 : 0.32);
  const bob = Math.abs(Math.sin(stridePhase)) * (isSprinting ? 0.12 : 0.05);
  const ringColor = isSprinting ? '#EF4444' : accentColor;

  return (
    <group position={[x, 0, z]} rotation={[0, facingAngle, 0]}>
      {/* Base tática sob os pés */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.05, 0]}>
        <ringGeometry args={[0.55, 0.72, 28]} />
        <meshBasicMaterial color={ringColor} transparent opacity={0.85} side={THREE.DoubleSide} />
      </mesh>

      {/* Cone de luz da lanterna no chão */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.045, 2.3]}>
        <circleGeometry args={[2.1, 20, Math.PI * 0.32, Math.PI * 0.36]} />
        <meshBasicMaterial color="#FEF08A" transparent opacity={0.22} side={THREE.DoubleSide} />
      </mesh>

      <group position={[0, bob, 0]}>
        {/* Pernas */}
        <mesh position={[-0.14, 0.42, 0]} rotation={[legSwing, 0, 0]}>
          <boxGeometry args={[0.18, 0.72, 0.2]} />
          <meshStandardMaterial color="#3B556E" roughness={0.75} />
        </mesh>
        <mesh position={[0.14, 0.42, 0]} rotation={[-legSwing, 0, 0]}>
          <boxGeometry args={[0.18, 0.72, 0.2]} />
          <meshStandardMaterial color="#3B556E" roughness={0.75} />
        </mesh>
        {/* Tronco (jaqueta tática) */}
        <mesh position={[0, 1.08, 0]}>
          <boxGeometry args={[0.52, 0.68, 0.32]} />
          <meshStandardMaterial color={isSprinting ? '#38BDF8' : '#4ADE80'} roughness={0.55} />
        </mesh>
        {/* Mochila de sobrevivência */}
        <mesh position={[0, 1.08, -0.24]}>
          <boxGeometry args={[0.38, 0.52, 0.2]} />
          <meshStandardMaterial color="#A16207" roughness={0.8} />
        </mesh>
        {/* Braços */}
        <mesh position={[-0.35, 1.04, 0]} rotation={[-legSwing * 0.9, 0, 0]}>
          <boxGeometry args={[0.16, 0.58, 0.16]} />
          <meshStandardMaterial color="#2563EB" roughness={0.65} />
        </mesh>
        <mesh position={[0.35, 1.04, 0.12]} rotation={[-0.7, 0, 0]}>
          <boxGeometry args={[0.16, 0.58, 0.16]} />
          <meshStandardMaterial color="#2563EB" roughness={0.65} />
        </mesh>
        {/* Cabeça */}
        <mesh position={[0, 1.62, 0]}>
          <boxGeometry args={[0.36, 0.36, 0.36]} />
          <meshStandardMaterial color="#F1C27D" roughness={0.6} />
        </mesh>
        {/* Boné / Capacete tático */}
        <mesh position={[0, 1.82, 0.03]}>
          <boxGeometry args={[0.39, 0.12, 0.42]} />
          <meshStandardMaterial color="#1E293B" roughness={0.6} />
        </mesh>
      </group>
    </group>
  );
};

/** Zumbi 3D animado com braços estendidos e olhos brilhantes */
const ZombieAgent3D: React.FC<{
  x: number;
  z: number;
  facingAngle: number;
  phase: number;
  alerted: boolean;
}> = ({ x, z, facingAngle, phase, alerted }) => {
  const sway = Math.sin(phase) * 0.22;
  const step = Math.sin(phase * 1.1) * 0.34;
  return (
    <group position={[x, 0, z]} rotation={[0, facingAngle, 0]}>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.045, 0]}>
        <ringGeometry args={[0.42, 0.54, 20]} />
        <meshBasicMaterial
          color={alerted ? '#EF4444' : '#F59E0B'}
          transparent
          opacity={alerted ? 0.72 : 0.38}
          side={THREE.DoubleSide}
        />
      </mesh>
      <group rotation={[0.12, 0, sway * 0.3]}>
        <mesh position={[-0.13, 0.38, 0]} rotation={[step, 0, 0]}>
          <boxGeometry args={[0.16, 0.66, 0.18]} />
          <meshStandardMaterial color="#374151" roughness={0.9} />
        </mesh>
        <mesh position={[0.13, 0.38, 0]} rotation={[-step, 0, 0]}>
          <boxGeometry args={[0.16, 0.66, 0.18]} />
          <meshStandardMaterial color="#374151" roughness={0.9} />
        </mesh>
        <mesh position={[0, 1.0, 0]}>
          <boxGeometry args={[0.48, 0.64, 0.28]} />
          <meshStandardMaterial color={alerted ? '#7F1D1D' : '#4B5563'} roughness={0.85} />
        </mesh>
        {/* Braços estendidos para frente */}
        <mesh position={[-0.31, 1.12, 0.26]} rotation={[1.35 + sway * 0.25, 0, 0]}>
          <boxGeometry args={[0.14, 0.54, 0.14]} />
          <meshStandardMaterial color="#65A30D" roughness={0.8} />
        </mesh>
        <mesh position={[0.31, 1.12, 0.26]} rotation={[1.35 - sway * 0.25, 0, 0]}>
          <boxGeometry args={[0.14, 0.54, 0.14]} />
          <meshStandardMaterial color="#65A30D" roughness={0.8} />
        </mesh>
        {/* Cabeça */}
        <mesh position={[0, 1.52, 0.04]}>
          <boxGeometry args={[0.34, 0.34, 0.34]} />
          <meshStandardMaterial color="#84CC16" roughness={0.75} />
        </mesh>
        {/* Olhos brilhantes */}
        <mesh position={[-0.08, 1.55, 0.22]}>
          <boxGeometry args={[0.07, 0.05, 0.03]} />
          <meshBasicMaterial color={alerted ? '#FF2E2E' : '#FDE047'} />
        </mesh>
        <mesh position={[0.08, 1.55, 0.22]}>
          <boxGeometry args={[0.07, 0.05, 0.03]} />
          <meshBasicMaterial color={alerted ? '#FF2E2E' : '#FDE047'} />
        </mesh>
      </group>
    </group>
  );
};

/** Carro abandonado com pisca-alerta animado */
const AbandonedCar3D: React.FC<{ frame: number; position: [number, number, number]; rotationY?: number }> = ({
  frame,
  position,
  rotationY = 0,
}) => {
  const hazardOn = Math.floor(frame / 12) % 2 === 0;
  return (
    <group position={position} rotation={[0, rotationY, 0]}>
      {/* Chassi */}
      <mesh position={[0, 0.52, 0]}>
        <boxGeometry args={[1.7, 0.62, 3.5]} />
        <meshStandardMaterial color="#3B5B6D" roughness={0.6} metalness={0.35} />
      </mesh>
      {/* Cabine */}
      <mesh position={[0, 1.05, -0.15]}>
        <boxGeometry args={[1.48, 0.52, 1.75]} />
        <meshStandardMaterial color="#273D4A" roughness={0.5} metalness={0.3} />
      </mesh>
      {/* Para-brisa */}
      <mesh position={[0, 1.04, 0.74]}>
        <planeGeometry args={[1.3, 0.38]} />
        <meshStandardMaterial color="#64748B" roughness={0.2} metalness={0.6} />
      </mesh>
      {/* Rodas */}
      {[
        [-0.86, 0.3, 1.05],
        [0.86, 0.3, 1.05],
        [-0.86, 0.3, -1.05],
        [0.86, 0.3, -1.05],
      ].map((p, idx) => (
        <mesh key={idx} position={p as [number, number, number]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.3, 0.3, 0.24, 12]} />
          <meshStandardMaterial color="#111827" roughness={0.95} />
        </mesh>
      ))}
      {/* Pisca-alerta âmbar pulsante */}
      <mesh position={[-0.64, 0.56, 1.77]}>
        <boxGeometry args={[0.26, 0.16, 0.05]} />
        <meshBasicMaterial color={hazardOn ? '#F59E0B' : '#451A03'} />
      </mesh>
      <mesh position={[0.64, 0.56, 1.77]}>
        <boxGeometry args={[0.26, 0.16, 0.05]} />
        <meshBasicMaterial color={hazardOn ? '#F59E0B' : '#451A03'} />
      </mesh>
      {/* Lanternas traseiras vermelhas */}
      <mesh position={[-0.64, 0.56, -1.77]}>
        <boxGeometry args={[0.3, 0.14, 0.05]} />
        <meshBasicMaterial color="#DC2626" />
      </mesh>
      <mesh position={[0.64, 0.56, -1.77]}>
        <boxGeometry args={[0.3, 0.14, 0.05]} />
        <meshBasicMaterial color="#DC2626" />
      </mesh>
    </group>
  );
};

const SafehouseDiorama: React.FC<{
  frame: number;
  fps: number;
  actors: ActorState;
  accentColor: string;
  models3d?: Record<string, string>;
}> = ({ frame, fps, actors, accentColor, models3d }) => {
  const pulse = 1 + Math.sin(frame * 0.14) * 0.12;
  const isDanger = actors.isDanger;

  // Ondas de som contínuas: maiores e mais rápidas em corrida/alerta; compactas ao andar
  const waveSpeed = isDanger ? 38 : 75;
  const ringExpand1 = ((frame % waveSpeed) / waveSpeed) * (isDanger ? 6.4 : 2.6) + 0.8;
  const ringOpacity1 = Math.max(0, (isDanger ? 0.72 : 0.42) * (1 - (frame % waveSpeed) / waveSpeed));
  const ringExpand2 = (((frame + waveSpeed / 2) % waveSpeed) / waveSpeed) * (isDanger ? 6.4 : 2.6) + 0.8;
  const ringOpacity2 = Math.max(0, (isDanger ? 0.62 : 0.32) * (1 - ((frame + waveSpeed / 2) % waveSpeed) / waveSpeed));

  const { survX, survZ, survFacing, stridePhase, zombies } = actors;

  const buildings = useMemo(
    () => [
      { pos: [-6.4, 2.0, -6.0] as [number, number, number], size: [3.8, 4.0, 3.6] as [number, number, number], color: '#3B4C59', roof: '#24313B', lit: true, boarded: true },
      { pos: [6.2, 2.5, -6.2] as [number, number, number], size: [4.0, 5.0, 3.6] as [number, number, number], color: '#334552', roof: '#1F2C36', lit: true, boarded: false },
      { pos: [-6.6, 1.5, 5.8] as [number, number, number], size: [3.4, 3.0, 3.4] as [number, number, number], color: '#45514A', roof: '#27312C', lit: true, boarded: true },
      { pos: [6.4, 1.8, 6.0] as [number, number, number], size: [3.6, 3.6, 3.2] as [number, number, number], color: '#394846', roof: '#232F2D', lit: true, boarded: true },
    ],
    []
  );

  return (
    <group>
      {/* Terreno / Gramado urbano escuro visível */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.04, 0]}>
        <planeGeometry args={[54, 54]} />
        <meshStandardMaterial color="#1E2D26" roughness={0.95} metalness={0.04} />
      </mesh>

      {/* Calçadas de concreto nos 4 quarteirões */}
      {[
        [-6.5, -6.5],
        [6.5, -6.5],
        [-6.5, 6.5],
        [6.5, 6.5],
      ].map(([cx, cz], idx) => (
        <mesh key={`sw-${idx}`} position={[cx, 0.04, cz]}>
          <boxGeometry args={[7.4, 0.1, 7.4]} />
          <meshStandardMaterial color="#445058" roughness={0.9} />
        </mesh>
      ))}

      {/* Cruzamento de asfalto */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01, 0]}>
        <planeGeometry args={[5.4, 42]} />
        <meshStandardMaterial color="#273038" roughness={0.88} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.012, 0]}>
        <planeGeometry args={[42, 5.4]} />
        <meshStandardMaterial color="#273038" roughness={0.88} />
      </mesh>

      {/* Faixas amarelas tracejadas na avenida */}
      {[-11, -7.5, -4.5, 4.5, 7.5, 11].map((offset, idx) => (
        <React.Fragment key={`lane-${idx}`}>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[offset, 0.025, 0]}>
            <planeGeometry args={[1.5, 0.16]} />
            <meshBasicMaterial color="#EAB308" transparent opacity={0.78} />
          </mesh>
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.025, offset]}>
            <planeGeometry args={[0.16, 1.5]} />
            <meshBasicMaterial color="#EAB308" transparent opacity={0.78} />
          </mesh>
        </React.Fragment>
      ))}

      {/* Faixa de pedestre */}
      {[-1.8, -0.9, 0, 0.9, 1.8].map((s, idx) => (
        <mesh key={`cw-${idx}`} rotation={[-Math.PI / 2, 0, 0]} position={[3.1, 0.024, s]}>
          <planeGeometry args={[0.9, 0.36]} />
          <meshBasicMaterial color="#CBD5E1" transparent opacity={0.52} />
        </mesh>
      ))}

      {/* Grade isométrica tática sutil */}
      <gridHelper args={[34, 34, '#3D6352', '#263B33']} position={[0, 0.02, 0]} />

      {/* Ondas de som / raio de detecção ao redor do sobrevivente */}
      <group position={[survX, 0, survZ]}>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.04, 0]}>
          <ringGeometry args={[Math.max(0.1, ringExpand1 - 0.16), ringExpand1, 48]} />
          <meshBasicMaterial
            color={isDanger ? '#EF4444' : accentColor}
            transparent
            opacity={ringOpacity1}
            side={THREE.DoubleSide}
          />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.038, 0]}>
          <ringGeometry args={[Math.max(0.1, ringExpand2 - 0.14), ringExpand2, 48]} />
          <meshBasicMaterial
            color={isDanger ? '#F97316' : '#38BDF8'}
            transparent
            opacity={ringOpacity2}
            side={THREE.DoubleSide}
          />
        </mesh>
      </group>

      {/* Prédios da Safehouse com tábuas barricadas e janelas iluminadas */}
      {buildings.map((b, idx) => (
        <group key={idx} position={b.pos}>
          <mesh>
            <boxGeometry args={b.size} />
            <meshStandardMaterial color={b.color} roughness={0.8} metalness={0.08} />
          </mesh>
          {/* Telhado / Platibanda */}
          <mesh position={[0, b.size[1] / 2 + 0.12, 0]}>
            <boxGeometry args={[b.size[0] + 0.24, 0.24, b.size[2] + 0.24]} />
            <meshStandardMaterial color={b.roof} roughness={0.75} />
          </mesh>
          {/* Janelas iluminadas */}
          {b.lit ? (
            <>
              <mesh position={[-0.7, 0.35, b.size[2] / 2 + 0.03]}>
                <planeGeometry args={[0.85, 0.65]} />
                <meshBasicMaterial color="#FBBF24" />
              </mesh>
              <mesh position={[0.7, 0.35, b.size[2] / 2 + 0.03]}>
                <planeGeometry args={[0.85, 0.65]} />
                <meshBasicMaterial color="#FDE68A" />
              </mesh>
              <mesh position={[b.size[0] / 2 + 0.03, 0.35, 0]} rotation={[0, Math.PI / 2, 0]}>
                <planeGeometry args={[1.0, 0.65]} />
                <meshBasicMaterial color="#F59E0B" />
              </mesh>
            </>
          ) : null}
          {/* Tábuas de madeira barricando a entrada */}
          {b.boarded ? (
            <>
              <mesh position={[0, -0.75, b.size[2] / 2 + 0.05]} rotation={[0, 0, 0.06]}>
                <boxGeometry args={[1.5, 0.18, 0.08]} />
                <meshStandardMaterial color="#B45309" roughness={0.9} />
              </mesh>
              <mesh position={[0, -1.05, b.size[2] / 2 + 0.05]} rotation={[0, 0, -0.05]}>
                <boxGeometry args={[1.5, 0.18, 0.08]} />
                <meshStandardMaterial color="#92400E" roughness={0.9} />
              </mesh>
            </>
          ) : null}
        </group>
      ))}

      {/* Carro abandonado (usa .glb/.gltf real com fallback estilizado para nunca ficar invisível) */}
      {models3d?.vehicle ? (
        <GlbModel3D
          src={models3d.vehicle}
          position={[4.0, 0, -1.35]}
          rotation={[0, -0.38, 0]}
          targetHeight={1.65}
          frame={frame}
          fps={fps}
          fallback={<AbandonedCar3D frame={frame} position={[4.0, 0, -1.35]} rotationY={-0.38} />}
        />
      ) : (
        <AbandonedCar3D frame={frame} position={[4.0, 0, -1.35]} rotationY={-0.38} />
      )}

      {/* Caixas de suprimentos & barricada de rua */}
      <group position={[-3.8, 0, 3.6]}>
        <mesh position={[0, 0.45, 0]}>
          <boxGeometry args={[0.9, 0.9, 0.9]} />
          <meshStandardMaterial color="#9A6B32" roughness={0.85} />
        </mesh>
        <mesh position={[0.82, 0.35, 0.25]} rotation={[0, 0.3, 0]}>
          <boxGeometry args={[0.7, 0.7, 0.7]} />
          <meshStandardMaterial color="#7C5324" roughness={0.85} />
        </mesh>
      </group>

      {/* Poste central com luz âmbar e poça de luz no asfalto */}
      <group position={[-3.1, 0, -3.1]}>
        <mesh position={[0, 2.3, 0]}>
          <cylinderGeometry args={[0.09, 0.12, 4.6, 8]} />
          <meshStandardMaterial color="#64748B" metalness={0.45} roughness={0.45} />
        </mesh>
        <mesh position={[0.5, 4.5, 0]}>
          <boxGeometry args={[1.0, 0.14, 0.28]} />
          <meshStandardMaterial color="#94A3B8" />
        </mesh>
        <mesh position={[0.85, 4.38, 0]}>
          <sphereGeometry args={[0.18 * pulse * 0.85, 12, 12]} />
          <meshBasicMaterial color="#FEF08A" />
        </mesh>
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0.85, 0.03, 0]}>
          <circleGeometry args={[3.2, 28]} />
          <meshBasicMaterial color="#F59E0B" transparent opacity={0.14} />
        </mesh>
        <pointLight position={[0.85, 4.1, 0]} color="#FBBF24" intensity={24} distance={20} decay={1.4} />
      </group>

      {/* Agentes 3D demonstrativos (usa modelos .glb reais da biblioteca 3D com fallback estilizado) */}
      {models3d?.survivor ? (
        <GlbModel3D
          src={models3d.survivor}
          position={[survX, 0, survZ]}
          rotation={[0, survFacing, 0]}
          targetHeight={1.95}
          frame={frame}
          fps={fps}
          animationSpeed={isDanger ? 1.55 : 0.95}
          fallback={
            <SurvivorAgent3D
              x={survX}
              z={survZ}
              facingAngle={survFacing}
              stridePhase={stridePhase}
              isSprinting={isDanger}
              accentColor={accentColor}
            />
          }
        />
      ) : (
        <SurvivorAgent3D
          x={survX}
          z={survZ}
          facingAngle={survFacing}
          stridePhase={stridePhase}
          isSprinting={isDanger}
          accentColor={accentColor}
        />
      )}
      {zombies.map((z, idx) =>
        models3d?.zombie ? (
          <GlbModel3D
            key={`z-${idx}`}
            src={models3d.zombie}
            position={[z.x, 0, z.z]}
            rotation={[0, z.angle, 0]}
            targetHeight={1.88}
            frame={frame + idx * 14}
            fps={fps}
            animationSpeed={z.alerted ? 1.35 : 0.8}
            fallback={
              <ZombieAgent3D
                x={z.x}
                z={z.z}
                facingAngle={z.angle}
                phase={frame * (z.alerted ? 0.24 : 0.14) + idx * 1.3}
                alerted={z.alerted}
              />
            }
          />
        ) : (
          <ZombieAgent3D
            key={`z-${idx}`}
            x={z.x}
            z={z.z}
            facingAngle={z.angle}
            phase={frame * (z.alerted ? 0.24 : 0.14) + idx * 1.3}
            alerted={z.alerted}
          />
        )
      )}

      <RainField frame={frame} />
    </group>
  );
};

export const ProjectZomboid3D: React.FC<VideoProps> = ({
  audioSrc,
  scenes,
  captions,
  brollMap,
  aspectRatio,
  videoFormat,
  visualPreset,
  sfxEvents,
  sceneVideoMap,
  sceneClipFramesMap,
  sceneNoLoopMap,
  models3d,
  cleanBackgroundOnly,
}) => {
  const rawFrame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const isVertical = aspectRatio === '9:16' || videoFormat === 'short_9_16';

  const posterizeFps = visualPreset?.motion?.posterizeFps || 0;
  const cameraShake = visualPreset?.motion?.cameraShake || 0;
  const cutGlitchFrames = visualPreset?.motion?.cutGlitchFrames || 0;
  const frame = getPosterizedFrame(rawFrame, fps, posterizeFps);

  const accentColor = visualPreset?.palette?.accent || '#B7F34D';
  const fogColor = visualPreset?.palette?.fog || '#162229';
  const bgColor = visualPreset?.palette?.bg || '#111A20';
  const headingFont = visualPreset?.typography?.headingFont || 'Plus Jakarta Sans, Segoe UI, sans-serif';
  const bodyFont = visualPreset?.typography?.bodyFont || 'DM Mono, Consolas, monospace';

  const safeScenes = scenes && scenes.length > 0 ? scenes : [];
  let activeSceneIndex = safeScenes.findIndex(
    (s) => rawFrame >= s.start_frame && rawFrame < s.start_frame + s.duration_frames
  );
  if (activeSceneIndex < 0 && safeScenes.length > 0) {
    // Em eventuais gaps de 1-5 frames entre cenas, mantém a última cena iniciada (zero flash preto)
    let fallbackIdx = 0;
    for (let i = 0; i < safeScenes.length; i++) {
      if (rawFrame >= Math.round(safeScenes[i].start_frame || 0)) {
        fallbackIdx = i;
      }
    }
    activeSceneIndex = fallbackIdx;
  }
  if (activeSceneIndex < 0) activeSceneIndex = 0;
  const currentScene: SceneItem | undefined =
    safeScenes[activeSceneIndex] || safeScenes[safeScenes.length - 1];
  const nextScene: SceneItem | undefined =
    activeSceneIndex + 1 < safeScenes.length ? safeScenes[activeSceneIndex + 1] : undefined;

  const sceneLocalFrame = currentScene
    ? Math.max(0, frame - currentScene.start_frame)
    : frame;
  const sceneDuration = currentScene
    ? Math.max(
        1,
        nextScene
          ? Math.max(currentScene.duration_frames, Math.round(nextScene.start_frame - currentScene.start_frame))
          : currentScene.duration_frames
      )
    : durationInFrames;

  const cutGlitch = safeScenes.reduce((acc, s, idx) => {
    if (idx === 0 || cutGlitchFrames <= 0) return acc;
    const dist = rawFrame - Math.round(s.start_frame || 0);
    if (dist >= 0 && dist < cutGlitchFrames) {
      return Math.max(acc, 1 - dist / cutGlitchFrames);
    }
    return acc;
  }, 0);

  const blenderSceneSrc =
    sceneVideoMap?.[`idx_${activeSceneIndex}`] ||
    (currentScene?.id && sceneVideoMap?.[`id_${currentScene.id}`]) ||
    (currentScene?.id && sceneVideoMap?.[String(currentScene.id)]) ||
    sceneVideoMap?.[String(activeSceneIndex)] ||
    undefined;

  const rawClipLoopFrames =
    sceneClipFramesMap?.[`idx_${activeSceneIndex}`] ||
    (currentScene?.id && sceneClipFramesMap?.[`id_${currentScene.id}`]) ||
    (currentScene?.id && sceneClipFramesMap?.[String(currentScene.id)]) ||
    sceneClipFramesMap?.[String(activeSceneIndex)] ||
    45;
  const clipLoopFrames = Math.max(24, Math.min(90, Math.round(rawClipLoopFrames || 45)));
  const blenderNoLoop = Boolean(
    sceneNoLoopMap?.[`idx_${activeSceneIndex}`] ??
      (currentScene?.id && sceneNoLoopMap?.[`id_${currentScene.id}`]) ??
      (currentScene?.id && sceneNoLoopMap?.[String(currentScene.id)]) ??
      sceneNoLoopMap?.[String(activeSceneIndex)] ??
      false
  );

  const gameplayBroll =
    !blenderSceneSrc &&
    ((currentScene?.broll_tag && brollMap?.[currentScene.broll_tag]) ||
      ((currentScene?.visual_type === 'gameplay' || currentScene?.broll_tag) && brollMap?.default) ||
      undefined);

  const activeMoodles = (currentScene?.moodles || [])
    .map(normalizeMoodle)
    .filter((m): m is CanonicalMoodle => m !== null)
    .slice(0, 4);

  const chartData = Array.isArray(currentScene?.chart_data) ? currentScene.chart_data : [];
  const demoMode = resolveDemoMode(currentScene, activeMoodles, chartData);
  const sceneMood = resolveSceneMood(currentScene);
  const isDangerMode = demoMode === 'sprint_danger' || demoMode === 'alert_combat' || sceneMood === 'urgent';

  // Animação contínua global dos personagens e câmera (zero teleporte entre cenas)
  const continuousActors = computeContinuousActors(rawFrame, fps, safeScenes, activeSceneIndex);

  const headlineSpring = spring({
    frame: activeSceneIndex === 0 ? sceneLocalFrame + 18 : sceneLocalFrame,
    fps,
    config: { damping: 16, stiffness: 160, mass: 0.75 },
  });
  // Fade-out suave nos últimos 8 frames da cena (evita corte seco)
  const exitFade =
    activeSceneIndex < safeScenes.length - 1
      ? 1 - smoothstep(Math.max(1, sceneDuration - 8), sceneDuration, sceneLocalFrame)
      : 1;
  const cardOpacity =
    activeSceneIndex === 0 && sceneLocalFrame === 0
      ? 1
      : Math.max(0, Math.min(1, headlineSpring * exitFade));
  const headlineY = interpolate(headlineSpring, [0, 1], [22, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // Safe zone dos moodles no 9:16: a partir de top=480px e nunca passando de y=960px
  const moodleCount = activeMoodles.length;
  const moodleCircleSize = isVertical ? (moodleCount >= 4 ? 90 : 98) : 78;
  const moodleIconSize = isVertical ? (moodleCount >= 4 ? 42 : 46) : 38;
  const moodleLabelSize = isVertical ? (moodleCount >= 4 ? 20 : 22) : 17;
  const moodleGap = isVertical ? (moodleCount >= 4 ? 16 : 18) : 14;

  const moodleTriggerRegex: Record<CanonicalMoodle, RegExp> = {
    panic: /\b(panico|apavor\w*|desesper\w*|terror|medo|assust\w*)\b/i,
    exhausted: /\b(exaust\w*|cansac\w*|cansad\w*|fadig\w*|folego|stamina)\b/i,
    bleeding: /\b(sangr\w*|sangue|hemorrag\w*|ferid\w*|corte\w*|queimad\w*)\b/i,
    pain: /\b(dor|dores|doendo|machuc\w*|agonia|lesao|lesoes)\b/i,
    hunger: /\b(fome|famint\w*)\b/i,
    thirst: /\b(sede|sedent\w*|desidrat\w*)\b/i,
    heavy_load: /\b(sobrecarg\w*|pesad\w*|mochila)\b/i,
    infected: /\b(infec\w*|doenc\w*|doente|mordid\w*|febre|nausea)\b/i,
  };

  const findMoodleTriggerFrame = (moodleKey: CanonicalMoodle): number => {
    const scStart = currentScene ? Math.round(currentScene.start_frame || 0) : 0;
    const scEnd = scStart + sceneDuration;
    const pat = moodleTriggerRegex[moodleKey];
    if (pat) {
      for (const cue of captions || []) {
        if (cue.end_frame < scStart || cue.start_frame > scEnd) continue;
        for (const w of cue.words || []) {
          const normW = String(w.word || '')
            .toLowerCase()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '');
          if (pat.test(normW)) {
            return Math.max(scStart, Math.round(w.start_frame || scStart));
          }
        }
      }
    }
    return scStart + 4;
  };

  const blenderIsStill = Boolean(blenderSceneSrc && /\.(jpe?g|png|webp)(\?|#|$)/i.test(blenderSceneSrc));
  const camPreset = String(currentScene?.camera_preset || 'zoom_in').toLowerCase();
  // Drift estritamente monotônico e sutil (1.00 -> 1.045), zero oscilação sanfona
  const kenBurnsStartScale = camPreset === 'pull_out' ? 1.045 : 1.0;
  const kenBurnsEndScale = camPreset === 'pull_out' ? 1.0 : 1.045;
  const kenBurnsScale = interpolate(sceneLocalFrame, [0, Math.max(1, sceneDuration)], [kenBurnsStartScale, kenBurnsEndScale], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const kenBurnsX = interpolate(
    sceneLocalFrame,
    [0, Math.max(1, sceneDuration)],
    camPreset === 'pan_left' ? [6, -6] : [-6, 6],
    {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    }
  );

  const maxChartVal = Math.max(
    1,
    ...chartData.map((d) => Math.max(Number(d.max || 0), Number(d.value || 0)))
  );

  return (
    <AbsoluteFill style={{ backgroundColor: bgColor, overflow: 'hidden' }}>
      {/* Camada visual Blender Headless (still ou loop cíclico exato com Ken Burns contínuo em 30fps) */}
      {blenderSceneSrc ? (
        <AbsoluteFill style={{ overflow: 'hidden' }}>
          {blenderIsStill ? (
            <Img
              src={blenderSceneSrc}
              style={{
                width: '100%',
                height: '100%',
                objectFit: 'cover',
                transform: `scale(${kenBurnsScale}) translateX(${kenBurnsX}px)`,
              }}
            />
          ) : (
            <Sequence
              from={currentScene ? Math.max(0, Math.round(currentScene.start_frame || 0)) : 0}
              durationInFrames={sceneDuration}
            >
              <AbsoluteFill
                style={{
                  transform: `scale(${kenBurnsScale}) translateX(${kenBurnsX}px)`,
                  transformOrigin: 'center center',
                }}
              >
                {blenderNoLoop ? (
                  <OffthreadVideo
                    src={blenderSceneSrc}
                    muted
                    style={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                    }}
                  />
                ) : (
                  <Loop durationInFrames={clipLoopFrames}>
                    <OffthreadVideo
                      src={blenderSceneSrc}
                      muted
                      style={{
                        width: '100%',
                        height: '100%',
                        objectFit: 'cover',
                      }}
                    />
                  </Loop>
                )}
              </AbsoluteFill>
            </Sequence>
          )}
        </AbsoluteFill>
      ) : null}

      {/* Camada opcional de gameplay/B-roll por baixo (quando não há clipe Blender) */}
      {!blenderSceneSrc && gameplayBroll ? (
        <AbsoluteFill>
          <OffthreadVideo
            src={gameplayBroll}
            muted
            style={{
              width: '100%',
              height: '100%',
              objectFit: 'cover',
              opacity: 0.62,
              filter: 'contrast(1.1) saturate(0.92) brightness(0.78)',
            }}
          />
        </AbsoluteFill>
      ) : null}

      {/* Camada 3D Isométrica Three.js (+ modelos .glb reais e sombras) quando não há render Blender na cena */}
      {!blenderSceneSrc ? (
        <AbsoluteFill style={{ opacity: gameplayBroll ? 0.76 : 1 }}>
          <ThreeCanvas
            orthographic
            shadows
            width={width}
            height={height}
            camera={{ position: [14, 13.8, 14], zoom: isVertical ? 54 : 68, near: 0.1, far: 140 }}
            gl={{ antialias: true, alpha: Boolean(gameplayBroll) }}
          >
            {!gameplayBroll ? <color attach="background" args={[bgColor]} /> : null}
            <fog attach="fog" args={[fogColor, 28, 72]} />
            <hemisphereLight args={['#9CC3E8', '#253830', 1.25]} />
            <ambientLight intensity={0.65} color="#B8CBE0" />
            <directionalLight castShadow position={[12, 22, 10]} intensity={1.85} color="#E6F0FF" />
            <directionalLight position={[-14, 10, -10]} intensity={0.65} color="#7DD3FC" />
            <pointLight
              position={[0, 6.5, 0]}
              intensity={sceneMood === 'urgent' ? 19 : sceneMood === 'tense' ? 16 : 14}
              color={sceneMood === 'urgent' ? '#EF4444' : isDangerMode ? '#FB923C' : accentColor}
              distance={22}
            />

            <IsometricCameraRig
              frame={rawFrame}
              fps={fps}
              trackX={continuousActors.survX}
              trackZ={continuousActors.survZ}
              isVertical={isVertical}
              cameraShake={cameraShake}
              isDanger={continuousActors.isDanger}
            />
            <SafehouseDiorama
              frame={rawFrame}
              fps={fps}
              actors={continuousActors}
              accentColor={accentColor}
              models3d={models3d}
            />

            {visualPreset?.shader ? (
              <ThreePostShaderPass
                shader={visualPreset.shader}
                frame={rawFrame}
                fps={fps}
                cutGlitch={cutGlitch}
              />
            ) : null}
          </ThreeCanvas>
        </AbsoluteFill>
      ) : null}

      {/* Overlay de shader abaixo do HUD/legendas; desativado quando ThreePostShaderPass já roda no WebGL */}
      {!cleanBackgroundOnly && blenderSceneSrc ? (
        <ScreenShaderOverlay
          shader={visualPreset?.shader}
          cutGlitch={cutGlitch}
          subtleForHud
          isVertical={isVertical}
          zIndex={6}
        />
      ) : null}

      {/* Modo limpo apenas de fundo 3D (para gerar capa ThumbnailStill sem HUD nem texto duplicado) */}
      {!cleanBackgroundOnly ? (
        <>
          {/* Moodles Reativos maiores na lateral direita (safe zone 9:16: y=480px..960px, fora dos botões de Shorts/Reels) */}
          {activeMoodles.length > 0 ? (
            <div
              style={{
                position: 'absolute',
                top: isVertical ? 480 : 120,
                right: isVertical ? 32 : 44,
                maxHeight: isVertical ? 475 : undefined,
                display: 'flex',
                flexDirection: 'column',
                gap: moodleGap,
                zIndex: 18,
              }}
            >
              {activeMoodles.map((moodleKey, idx) => {
                const triggerFrame = findMoodleTriggerFrame(moodleKey);
                if (rawFrame < triggerFrame) return null;
                const pop = spring({
                  frame: Math.max(0, rawFrame - triggerFrame),
                  fps,
                  config: { damping: 12, stiffness: 190, mass: 0.65 },
                });
                const alertPulse = 1 + Math.sin((rawFrame + idx * 8) * 0.2) * 0.04;

                return (
                  <div
                    key={`${moodleKey}-${idx}`}
                    style={{
                      transform: `scale(${pop * alertPulse})`,
                      transformOrigin: 'right center',
                      opacity: Math.max(0, Math.min(1, pop * exitFade)),
                    }}
                  >
                    <MoodleCircleBadge
                      moodle={moodleKey}
                      circleSize={moodleCircleSize}
                      iconSize={moodleIconSize}
                      labelFontSize={moodleLabelSize}
                      fontFamily={bodyFont}
                      labelPosition="left"
                      borderWidth={4}
                    />
                  </div>
                );
              })}
            </div>
          ) : null}

          {/* Banner discreto de capítulo em vídeos longos 16:9 */}
          <ChapterBanner
            chapterTitle={currentScene?.chapter_title}
            accentColor={accentColor}
            textColor="#F8FAFC"
            surfaceColor="#0A1016"
            fontFamily={bodyFont}
            isVertical={isVertical}
          />

          {/* Card editorial limpo (largura ampliada no 9:16 pois os moodles desceram para a lateral média) */}
          {currentScene ? (
            <div
              style={{
                position: 'absolute',
                left: isVertical ? 40 : 48,
                top: isVertical ? 136 : currentScene.chapter_title ? 112 : 48,
                maxWidth: isVertical ? '92%' : '46%',
                transform: `translateY(${headlineY}px)`,
                opacity: cardOpacity,
                zIndex: 16,
                display: 'flex',
                flexDirection: 'column',
                gap: 14,
              }}
            >
              <div
                style={{
                  background: 'rgba(10, 16, 22, 0.86)',
                  borderLeft: `5px solid ${isDangerMode ? '#EF4444' : accentColor}`,
                  borderRadius: '4px 16px 16px 4px',
                  padding: isVertical ? '18px 22px' : '16px 22px',
                  boxShadow: '0 14px 36px rgba(0,0,0,0.45)',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16 }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <AdaptiveText
                      text={currentScene.headline}
                      baseSize={isVertical ? 44 : 40}
                      minSize={26}
                      maxLines={3}
                      color="#FFFFFF"
                      accentColor={accentColor}
                      highlightWords={currentScene.highlight_words}
                      fontFamily={headingFont}
                      fontWeight={900}
                      lineHeight={1.1}
                    />
                    {currentScene.subheadline ? (
                      <AdaptiveText
                        text={currentScene.subheadline}
                        baseSize={isVertical ? 23 : 20}
                        minSize={16}
                        maxLines={2}
                        color="#CBD5E1"
                        accentColor={accentColor}
                        fontFamily={headingFont}
                        fontWeight={500}
                        lineHeight={1.32}
                        style={{ marginTop: 8 }}
                      />
                    ) : null}
                  </div>
                  {currentScene.stat_callout?.value ? (
                    <div
                      style={{
                        flexShrink: 0,
                        background: 'rgba(15, 23, 42, 0.92)',
                        border: `2px solid ${isDangerMode ? '#EF4444' : accentColor}`,
                        borderRadius: 12,
                        padding: '8px 14px',
                        textAlign: 'center',
                      }}
                    >
                      <div style={{ fontFamily: headingFont, fontSize: isVertical ? 34 : 30, fontWeight: 900, color: isDangerMode ? '#FCA5A5' : accentColor, lineHeight: 1 }}>
                        {currentScene.stat_callout.value}
                      </div>
                      {currentScene.stat_callout.label ? (
                        <div style={{ fontFamily: bodyFont, fontSize: 12, color: '#E2E8F0', marginTop: 4, maxWidth: 140 }}>
                          {currentScene.stat_callout.label}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </div>

              {/* Comparativo lado a lado para cenas split_compare com 2 dados */}
              {currentScene.layout_variant === 'split_compare' && chartData.length === 2 ? (
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                  {chartData.slice(0, 2).map((item, idx) => {
                    const col = item.color || (idx === 0 ? '#EF4444' : accentColor);
                    return (
                      <div
                        key={`${item.label}-${idx}`}
                        style={{
                          background: 'rgba(10, 16, 22, 0.88)',
                          borderTop: `4px solid ${col}`,
                          borderRadius: 12,
                          padding: '12px 14px',
                          fontFamily: bodyFont,
                        }}
                      >
                        <div style={{ fontSize: isVertical ? 17 : 15, color: '#CBD5E1' }}>{item.label}</div>
                        <div style={{ fontSize: isVertical ? 30 : 26, fontWeight: 900, color: col, marginTop: 4 }}>
                          {`${item.value}${item.unit ? ` ${item.unit}` : ''}`}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : chartData.length > 0 ? (
                <div
                  style={{
                    background: 'rgba(10, 16, 22, 0.88)',
                    border: '1.5px solid rgba(148, 163, 184, 0.35)',
                    borderRadius: 14,
                    padding: '16px 18px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 10,
                    fontFamily: bodyFont,
                  }}
                >
                  {chartData.slice(0, 5).map((item, idx) => {
                    const grow = spring({
                      frame: Math.max(0, sceneLocalFrame - 4 - idx * 4),
                      fps,
                      config: { damping: 14, stiffness: 135 },
                    });
                    const pctWidth = Math.max(6, (Number(item.value || 0) / maxChartVal) * 100 * grow);
                    const paletteCycle = [accentColor, '#F59E0B', '#F97316', '#EF4444', '#38BDF8'];
                    const barColor = item.color || paletteCycle[idx % paletteCycle.length];
                    return (
                      <div key={`${item.label}-${idx}`} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                        <div
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            fontSize: isVertical ? 20 : 17,
                            color: '#F1F5F9',
                          }}
                        >
                          <span>{item.label}</span>
                          <strong style={{ color: barColor }}>
                            {`${item.value}${item.unit ? ` ${item.unit}` : ''}`}
                          </strong>
                        </div>
                        <div style={{ width: '100%', height: 10, borderRadius: 99, background: 'rgba(255,255,255,0.12)', overflow: 'hidden' }}>
                          <div style={{ width: `${pctWidth}%`, height: '100%', borderRadius: 99, background: barColor }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Legendas sincronizadas unificadas dentro das SAFE_ZONES com highlight_words */}
          <KineticCaptionBar
            captions={captions || []}
            highlightWords={currentScene?.highlight_words}
            accentColor={accentColor}
            textColor="#FFFFFF"
            surfaceColor="#080D12"
            fontFamily={headingFont}
            isVertical={isVertical}
            posterizeFps={posterizeFps}
          />

          {/* Apenas elementos de moldura (letterbox / HUD CCTV) ficam acima do HUD */}
          <ScreenShaderOverlay
            shader={visualPreset?.shader}
            cutGlitch={cutGlitch}
            subtleForHud
            isVertical={isVertical}
            zIndex={40}
            hudOnly
          />
        </>
      ) : null}

      {/* Narração principal */}
      {!cleanBackgroundOnly && audioSrc ? <Audio src={audioSrc} /> : null}

      {/* Eventos SFX sincronizados */}
      {!cleanBackgroundOnly
        ? (sfxEvents || []).map((ev, idx) =>
            ev.src ? (
              <Sequence
                key={ev.id || `sfx-${idx}`}
                from={Math.max(0, Math.round(ev.fromFrame || 0))}
                durationInFrames={Math.max(5, Math.round(ev.durationInFrames || 30))}
              >
                <Audio src={ev.src} volume={ev.volume ?? 0.25} loop={Boolean(ev.loop)} />
              </Sequence>
            ) : null
          )
        : null}
    </AbsoluteFill>
  );
};
